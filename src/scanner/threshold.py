"""
M6: Threshold Engine - WL-specific threshold comparison.
"""
from __future__ import annotations
from src.ibkr.models import MarketSnapshot


def compute_delta(snapshot: MarketSnapshot) -> float:
    """Compute intraday change percentage."""
    if snapshot.prev_close == 0:
        return 0.0
    return (snapshot.last - snapshot.prev_close) / snapshot.prev_close * 100.0


def is_triggered(snapshot: MarketSnapshot, threshold_pct: float) -> bool:
    """Check if the symbol's absolute delta exceeds the WL threshold."""
    return abs(compute_delta(snapshot)) >= threshold_pct
