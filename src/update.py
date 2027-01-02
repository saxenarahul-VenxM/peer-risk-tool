"""The update job. Run it by hand, or every night:  python -m src.update"""
import sys

from src import fallback_peers, fetch_actions, fetch_candles, fetch_prices, precompute, store, universe
from src.indices import INDICES


MAX_MISSING = 0.20  # more than this means Yahoo refused us, not that the stocks are gone


def stop_if_incomplete(symbols, missing):
    """Results from half an update would be wrong, so keep yesterday's results instead."""
    if store.NIFTY in missing or len(missing) > MAX_MISSING * len(symbols):
        raise SystemExit("Too many prices are missing, so the saved results were left as they were. "
                         "Run the update again later.")


def main():
    print("Companies on NSE:", universe.refresh_universe())
    print("New in the Nifty 500:", " ".join(universe.refresh_index_members()) or "none")
    tagged, failed = fallback_peers.refresh_industry_tags()
    print("Industry tags refreshed:", tagged)
    if failed:
        print(f"{len(failed)} industries could not be refreshed, so their saved tags are kept. First error: {failed[0]}")
    symbols = store.read_table("SELECT symbol FROM universe")["symbol"].tolist()
    missing = fetch_prices.update_prices([*symbols, *INDICES])
    print(f"Not updated by Yahoo {len(missing)}:", " ".join(missing))
    stop_if_incomplete(symbols, missing)
    members = store.read_table("SELECT symbol FROM index_members")["symbol"]
    print("Candles not updated:", " ".join(fetch_candles.update_candles([s for s in members if s in symbols])) or "none")
    fetch_actions.update()
    print("Companies with results:", precompute.precompute_all())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
