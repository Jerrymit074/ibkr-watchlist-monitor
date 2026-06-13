"""
M6: Scanner Monitor - main scan orchestration: gap ¡ú threshold ¡ú triggered list.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional
import time

from src.ibkr.models import MarketSnapshot
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from src.ibkr.client import IBKRClient
from src.market.gapper import classify_gap, GapStatus
from src.scanner.dedup_daily import DailyDedupTable
from src.scanner.threshold import compute_delta, is_triggered
from src.config.loader import get_config, get_watchlists
from src.utils.logger import logger


@dataclass
class TriggeredStock:
    ticker: str
    watchlist_name: str
    delta_pct: float
    direction: str  # "UP" or "DOWN"
    gap_status: GapStatus
    is_class_a: bool = False


class ScanMonitor:
    """Orchestrates the full scan pipeline for a single session."""

    def __init__(self, ibkr_client: IBKRClient):
        self._ibkr = ibkr_client
        self._morning_triggered: DailyDedupTable = DailyDedupTable()

    def run_scan(self, is_morning: bool = True) -> List[TriggeredStock]:
        """
        Execute a full scan across all watchlists.
        Returns list of triggered stocks.
        """
        cfg = get_config()
        wl_config = get_watchlists()
        triggered: List[TriggeredStock] = []

        # Collect all unique symbols
        all_symbols = []
        wl_map = {}
        for wl in wl_config.watchlists:
            for sym in wl.symbols:
                sym_upper = sym.upper()
                if sym_upper not in wl_map:
                    wl_map[sym_upper] = (wl.name, wl.threshold_pct)
                    all_symbols.append(sym_upper)

        # Batch fetch market data
        logger.info(f"Fetching market data for {len(all_symbols)} symbols")
        snapshots = self._ibkr.get_market_data_batch(all_symbols)

        # Two-stage filter: gap ¡ú threshold
        for snap in snapshots:
            ticker = snap.ticker.upper()
            if ticker not in wl_map:
                continue

            wl_name, threshold_pct = wl_map[ticker]

            # Same-day dedup: tickers triggered in morning are skipped at afternoon
            if not is_morning and self._morning_triggered.contains(ticker):
                logger.debug(f"{ticker}: already triggered in morning scan, skipping afternoon")
                continue

            # Stage 1: Gap filter
            gap = classify_gap(snap)
            if gap == GapStatus.GAP_STAGNANT and is_morning:
                logger.debug(f"{ticker}: gap stagnant, skip morning scan")
                continue
            if gap == GapStatus.GAP_STAGNANT and not is_morning:
                # Close scan: stagnant = effective resistance, skip
                logger.debug(f"{ticker}: gap stagnant (close), skip")
                continue

            # Skip tickers with no gap fill/directional and no meaningful move
            if gap == GapStatus.NO_GAP:
                if not is_triggered(snap, threshold_pct):
                    continue

            # Stage 2: WL-specific threshold
            if not is_triggered(snap, threshold_pct):
                continue

            delta = compute_delta(snap)
            direction = "DOWN" if delta < 0 else "UP"

            ts = TriggeredStock(
                ticker=ticker,
                watchlist_name=wl_name,
                delta_pct=delta,
                direction=direction,
                gap_status=gap,
            )
            triggered.append(ts)
            if is_morning:
                self._morning_triggered.add(ticker)
            logger.info(f"Triggered: {ticker} ({wl_name}) delta={delta:+.2f}% gap={gap.value}")

        logger.info(f"Scan complete: {len(triggered)} stocks triggered")
        return triggered


