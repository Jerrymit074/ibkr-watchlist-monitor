"""M5: Gap Filter Engine - overnight gap indicator analysis."""
from __future__ import annotations
from enum import Enum

from src.config.loader import get_config
from src.ibkr.models import MarketSnapshot


class GapStatus(str, Enum):
    NO_GAP = "NO_GAP"
    GAP_FILLED = "GAP_FILLED"
    GAP_DIRECTIONAL = "GAP_DIRECTIONAL"
    GAP_STAGNANT = "GAP_STAGNANT"


def compute_gap_pct(snapshot: MarketSnapshot) -> float:
    """Compute overnight gap percentage."""
    if snapshot.prev_close == 0:
        return 0.0
    return (snapshot.open - snapshot.prev_close) / snapshot.prev_close * 100.0


def classify_gap(snapshot: MarketSnapshot) -> GapStatus:
    """
    Classify the overnight gap status for a market snapshot.

    B scheme: directional-consistent or gap-filled → allow trigger;
    stagnant within gap zone → skip (for morning scan, re-evaluate at close).
    """
    cfg = get_config().gap_indicator
    threshold = cfg.threshold_pct
    fill_ratio = cfg.fill_ratio

    gap_pct = compute_gap_pct(snapshot)

    # No meaningful gap
    if abs(gap_pct) < threshold:
        return GapStatus.NO_GAP

    # Gap filled: price back near prev_close
    last = snapshot.last if snapshot.last else snapshot.open
    if snapshot.prev_close > 0:
        retrace = abs(last - snapshot.prev_close) / snapshot.prev_close * 100.0
        if retrace <= abs(gap_pct) * fill_ratio:
            return GapStatus.GAP_FILLED

    # Directional: gap and current move same direction
    gap_down = gap_pct < 0
    last_move = last - snapshot.open
    if (gap_down and last_move < 0) or (not gap_down and last_move > 0):
        return GapStatus.GAP_DIRECTIONAL

    # Stagnant: price still within gap zone
    return GapStatus.GAP_STAGNANT
