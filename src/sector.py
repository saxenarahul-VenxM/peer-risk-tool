"""The sector line: what an equal mix of the chosen peers did each day."""


def sector_returns(peer_returns):
    """Equal-weighted average of the peers' returns on each day."""
    return peer_returns.mean(axis=1)


def to_index(returns, start=100):
    """Compound daily returns into a line that starts at 100."""
    return start * (1 + returns).cumprod()
