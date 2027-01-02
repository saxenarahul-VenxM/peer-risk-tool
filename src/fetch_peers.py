"""Build-time job that saves StockScans peers. The dashboard never runs this.

StockScans is only reachable through its signed-in Claude connector, so Claude makes the
calls and this script does the rest:

    python -m src.fetch_peers next 25        which companies to fetch now (largest first)
    python -m src.fetch_peers ingest FILE    save the answers found in a text file or Claude log
    python -m src.fetch_peers check          compare screener lists with the getPeers answers
    python -m src.fetch_peers build          save screener lists for companies without an answer
    python -m src.fetch_peers unresolved     peers whose NSE symbol is still unknown
    python -m src.fetch_peers status         progress so far

Answers are saved company by company, so the job can stop and resume on any day.

getPeers returns the companies nearest in size within one StockScans industry. The screener lists
every company with its industry and size, 200 at a time, so the same lists can be built from it.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from src import store

IST = timezone(timedelta(hours=5, minutes=30))
CALLS_PER_MINUTE = 50  # StockScans allows 60; leave some room
HEADER = re.compile(r'Companies: "[^"]*" → .*?\(companyKey (\d+), ([^)]+)\)')
INDUSTRY = re.compile(r"^## Peers — (.+) \(by market cap\)", re.MULTILINE)
QUOTA = re.compile(r"(quota|rate limit|too many requests).{0,80}", re.IGNORECASE)


def today():
    return datetime.now(IST).date().isoformat()


def to_number(text):
    """Turn '62,645' or '-7.2%' into a number. A dash means the value is missing."""
    text = text.replace(",", "").replace("%", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def answer_rows(text):
    """Every company in a getPeers answer, including the company itself."""
    lines = [[cell.strip() for cell in line.strip().strip("|").split("|")]
             for line in text.splitlines() if line.strip().startswith("|")]
    rows = [dict(zip(lines[0], cells)) for cells in lines[2:]]
    return [{"peer_key": row["Key"], "peer_name": row["Company"].strip("*"),
             "market_cap_cr": to_number(row["Mcap (₹ Cr)"]),
             "debt_to_equity": to_number(row.get("D/E", "")),
             "return_1y_pct": to_number(row.get("Ret 1Y", ""))}
            for row in rows if row["Key"] != "—"]  # the median row has no key


def parse_peers(text):
    """Read one getPeers answer. Returns (company symbol, list of peer rows)."""
    header = HEADER.search(text)
    if not header:
        return None, []
    company_key, company = header.groups()
    return company, [row for row in answer_rows(text) if row["peer_key"] != company_key]


def parse_screen(text):
    """Read one screenStocks answer: every company with its industry, size and NSE symbol."""
    lines = [[cell.strip() for cell in line.strip().strip("|").split("|")]
             for line in text.splitlines() if line.strip().startswith("|")]
    companies = []
    for cells in lines[2:]:
        row = dict(zip(lines[0], cells))
        exchange, symbol = row["Link"].rsplit("/", 1)[1].split(":", 1)
        companies.append((row["companyKey"], row["Name"], row["Industry"], to_number(row["Market Capitalization"]),
                          to_number(row.get("Debt To Equity", "")), to_number(row.get("Returns 1Y", "")),
                          symbol if exchange == "NSE" else None))
    return companies


def nearest(ranked, position, count=20):
    """The companies around one position in a list sorted by size, as getPeers picks them."""
    start = max(0, min(position - count // 2, len(ranked) - count - 1))
    return [item for item in ranked[start:start + count + 1] if item != ranked[position]]


def screener_lists(path=None):
    """Yield (company, its peers) for every NSE company the screener returned."""
    companies = store.read_table(
        "SELECT *, name AS peer_name FROM stockscans_companies ORDER BY market_cap_cr DESC", path=path)
    symbols = nse_symbols(companies, path)
    for _, group in companies.groupby("industry"):
        ranked = group.to_dict("records")
        for position, company in enumerate(ranked):
            if symbol := symbols[company["peer_key"]]:
                yield symbol, nearest(ranked, position)


def build_from_screener(path=None):
    """Save peers for every company without a getPeers answer as new as the screener data. Returns the companies saved."""
    # an answer older than the screener data is replaced, so a refresh leaves no list behind
    fetched = store.read_table("""SELECT company FROM peer_coverage WHERE status = 'done' AND
                                  date_fetched >= (SELECT MAX(date_fetched) FROM stockscans_companies)""", path=path)
    already = set(fetched["company"])
    saved = []
    for company, peers in screener_lists(path):
        if company not in already:
            save_peers(company, peers, path=path, status="done (screener)")
            saved.append(company)
    resolve_symbols(path)
    return sorted(saved)


def check_screener(path=None):
    """How many getPeers answers the screener lists reproduce. Returns (matches, differences)."""
    answers = store.read_table("""SELECT company, peer_key FROM peers WHERE company IN
                                  (SELECT company FROM peer_coverage WHERE status = 'done')""", path=path)
    answers = answers.groupby("company")["peer_key"].agg(set).to_dict()
    built = {company: {peer["peer_key"] for peer in peers} for company, peers in screener_lists(path)}
    differences = {company: (sorted(keys - built.get(company, set())), sorted(built.get(company, set()) - keys))
                   for company, keys in answers.items() if built.get(company) != keys}
    return len(answers) - len(differences), differences


def simple_name(name):
    """'R R Kabel Ltd' and 'R R Kabel Limited' both become 'rrkabel'."""
    name = name.lower().replace("&", " and ")
    name = re.sub(r"\b(limited|ltd|the)\b", " ", name)
    return re.sub(r"[^a-z0-9]", "", name)


def nse_symbols(companies, path=None):
    """{StockScans key: NSE symbol or None}, from NSE links, then exact names, then tickers StockScans gave us."""
    universe = store.read_table("SELECT symbol, name FROM universe", path=path)
    universe["simple"] = universe["name"].map(simple_name)
    listed_names = dict(zip(universe["symbol"], universe["simple"]))
    unique = universe.drop_duplicates("simple", keep=False)  # an ambiguous name matches nobody
    by_name = dict(zip(unique["simple"], unique["symbol"]))
    known = store.read_table("SELECT * FROM peer_symbols", path=path)
    by_key = dict(zip(known["peer_key"], known["symbol"]))
    screened = store.read_table("SELECT peer_key, symbol FROM stockscans_companies", path=path)
    nse_link = {key: symbol for key, symbol in zip(screened["peer_key"], screened["symbol"]) if symbol in listed_names}
    symbols = {}
    for key, name in zip(companies["peer_key"], companies["peer_name"]):
        symbols[key] = nse_link.get(key) or by_name.get(simple_name(name))
        ticker = by_key.get(key)
        # A BSE-only ticker can equal another company's NSE symbol, so the names must agree too.
        if not symbols[key] and listed_names.get(ticker, "")[:4] == simple_name(name)[:4]:
            symbols[key] = ticker
    return symbols


def resolve_symbols(path=None):
    """Fill in the NSE symbol of every saved peer that has one."""
    peers = store.read_table("SELECT DISTINCT peer_key, peer_name FROM peers", path=path)
    rows = [(symbol, key) for key, symbol in nse_symbols(peers, path).items()]
    store.write_rows("UPDATE peers SET symbol = ? WHERE peer_key = ?", rows, path)


def parse_tickers(text):
    """Read (company key, ticker) pairs from a findCompany answer."""
    return re.findall(r"^\| (\d+) \| [^|]+ \| ([^| ]+) \|", text, re.MULTILINE)


def save_peers(company, peers, day=None, path=None, status="done"):
    status = status if peers else "no peers"
    with store.closing(store.connect(path)) as db, db:
        if peers:
            db.execute("DELETE FROM peers WHERE company = ?", (company,))
        db.executemany(
            """INSERT OR REPLACE INTO peers (company, rank, peer_key, peer_name, market_cap_cr,
               debt_to_equity, return_1y_pct) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [(company, rank, peer["peer_key"], peer["peer_name"], peer["market_cap_cr"],
              peer["debt_to_equity"], peer["return_1y_pct"]) for rank, peer in enumerate(peers, 1)])
        db.execute("INSERT OR REPLACE INTO peer_coverage VALUES (?, ?, ?, ?)",
                   (company, day or today(), len(peers), status))


def tool_answers(file):
    """All (company asked for, answer, date) in a file. A Claude session log (.jsonl) holds one JSON object per line."""
    text = Path(file).read_text(encoding="utf-8")
    if not str(file).endswith(".jsonl"):
        return [(None, text, today())]
    calls, answers = {}, []
    for line in text.splitlines():
        entry = json.loads(line)
        if "timestamp" not in entry:  # a repeated copy, not an original answer
            continue
        content = (entry.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                calls[block["id"]] = block
            if block.get("type") == "tool_result":
                call = calls.get(block["tool_use_id"], {})
                name = call.get("name", "")
                if name.endswith(("__getPeers", "__findCompany", "__screenStocks")):
                    body = block.get("content")
                    if isinstance(body, list):
                        body = "\n".join(part.get("text", "") for part in body)
                    day = pd.Timestamp(entry["timestamp"]).tz_convert(IST).date().isoformat()
                    answers.append((call["input"].get("companyKey"), body or "", day))
    return answers


def ingest(file, path=None):
    """Save every answer in the file. Record a quota message so the job stops for the day."""
    listed = set(store.read_table("SELECT symbol FROM universe", path=path)["symbol"])
    saved = []
    # Within a day, screens that show debt come last, so one without that column cannot blank the figure.
    for asked_for, answer, day in sorted(tool_answers(file), key=lambda item: (item[2], "Debt To Equity" in item[1])):
        if answer.startswith("## Stock screen"):
            store.write_rows("INSERT OR REPLACE INTO stockscans_companies VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             [(*row, day) for row in parse_screen(answer)], path)
            continue
        company, peers = parse_peers(answer)
        if company and asked_for in listed and company != asked_for:
            note_problem(asked_for, day, f"StockScans matched {company} instead", path)
        elif company in listed:
            save_peers(company, peers, day, path)
            save_answer_companies(answer, company, day, path)
            saved.append(company)
        elif quota := QUOTA.search(answer[:500]):
            store.set_meta("stockscans_stopped", f"{day} {quota.group(0)}", path)
        elif asked_for in listed:
            note_problem(asked_for, day, "not found", path)
        else:
            store.write_rows("INSERT OR REPLACE INTO peer_symbols VALUES (?, ?)",
                             parse_tickers(answer), path)
    resolve_symbols(path)
    return list(dict.fromkeys(saved))


def save_answer_companies(answer, company, day, path=None):
    """Remember who an answer was about, and any company in it that the screener has not shown us."""
    store.write_rows("INSERT OR REPLACE INTO peer_symbols VALUES (?, ?)",
                     [(HEADER.search(answer).group(1), company)], path)
    if industry := INDUSTRY.search(answer):
        store.write_rows("INSERT OR IGNORE INTO stockscans_companies VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
                         [(row["peer_key"], row["peer_name"], industry.group(1), row["market_cap_cr"],
                           row["debt_to_equity"], row["return_1y_pct"], day) for row in answer_rows(answer)], path)


def note_problem(company, day, status, path=None):
    store.write_rows("INSERT OR IGNORE INTO peer_coverage VALUES (?, ?, 0, ?)",
                     [(company, day, status)], path)


def save_index_members(symbols, path=None):
    """Replace the saved Nifty 500 list. These companies are fetched before all others."""
    with store.closing(store.connect(path)) as db, db:
        db.execute("DELETE FROM index_members")
        db.executemany("INSERT INTO index_members VALUES (?)", [(symbol,) for symbol in symbols])


def next_batch(size=CALLS_PER_MINUTE, path=None):
    """Companies not fetched yet: the Nifty 500 first, then the rest, largest first. Empty if today's quota has run out."""
    stopped = store.get_meta("stockscans_stopped", path) or ""
    if stopped.startswith(today()):
        print("Stopped for today. StockScans said:", stopped)
        return []
    return store.read_table(
        """SELECT symbol FROM universe WHERE symbol NOT IN (SELECT company FROM peer_coverage)
           ORDER BY symbol IN (SELECT symbol FROM index_members) DESC,
                    market_cap_cr DESC NULLS LAST LIMIT ?""",
        [min(size, CALLS_PER_MINUTE)], path)["symbol"].tolist()


def unresolved(path=None):
    return store.read_table(
        "SELECT DISTINCT peer_key, peer_name FROM peers WHERE symbol IS NULL ORDER BY peer_name", path=path)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    command, *rest = sys.argv[1:] or ["status"]
    if command == "next":
        print(" ".join(next_batch(int(rest[0]) if rest else CALLS_PER_MINUTE)))
    elif command == "ingest":
        print("Saved:", " ".join(ingest(rest[0])))
    elif command == "check":
        matches, differences = check_screener()
        print(matches, "lists match;", len(differences), "differ")
        for company, (missing, extra) in differences.items():
            print(company, "| only in getPeers:", *missing, "| only in screener:", *extra)
    elif command == "build":
        print("Saved:", len(build_from_screener()))
    elif command == "unresolved":
        print(unresolved().to_string(index=False))
    else:
        print(store.read_table("SELECT status, COUNT(*) AS companies FROM peer_coverage GROUP BY status"))
        print(store.read_table("SELECT COUNT(*) AS companies_in_universe FROM universe"))
