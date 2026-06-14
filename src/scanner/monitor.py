"""
M6: Scanner Monitor - main scan orchestration: gap �� threshold �� triggered list.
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

    def __init__(self, ibkr_client: "IBKRClient"):
        self._ibkr = ibkr_client
        self._morning_triggered: DailyDedupTable = DailyDedupTable()

    def _build_wl_map(self) -> tuple[list[str], dict]:
        """
        Build symbol list and threshold map from IBKR live watchlists,
        merging threshold_pct from config yaml (by WL name).
        Returns (all_symbols, wl_map) where wl_map[sym] = (wl_name, threshold_pct).
        """
        from src.config.loader import get_watchlists as get_config_wl

        # Get live watchlists from IBKR
        ib_wls = self._ibkr.get_watchlists()

        # Build IBKR name �� symbols map
        wl_name_to_ib_symbols: dict[str, set] = {}
        ib_sym_to_name: dict[str, str] = {}
        for wl in ib_wls:
            name = wl.name
            symbols_set = set(s.upper() for s in wl.symbols if s.strip())
            wl_name_to_ib_symbols[name] = symbols_set
            for sym in symbols_set:
                ib_sym_to_name[sym] = name

        # Build threshold map from config (matches by WL name)
        config_wls = get_config_wl()
        name_to_threshold: dict[str, float] = {}
        for cwl in config_wls.watchlists:
            name_to_threshold[cwl.name] = cwl.threshold_pct

        # Merge: a symbol gets its WL's threshold_pct if the WL name matches config
        all_symbols = []
        wl_map: dict[str, tuple[str, float]] = {}
        for sym, wl_name in ib_sym_to_name.items():
            threshold = name_to_threshold.get(wl_name, 5.0)  # default 5% if not in config
            wl_map[sym] = (wl_name, threshold)
            all_symbols.append(sym)

        logger.info(f"Built WL map: {len(wl_map)} symbols across {len(ib_wls)} IBKR watchlists")
        return all_symbols, wl_map

    def run_scan(self, is_morning: bool = True) -> List[TriggeredStock]:
        """
        Execute a full scan across all IBKR watchlists.
        Returns list of triggered stocks.
        """
        triggered: List[TriggeredStock] = []

        # Build symbol list and threshold map from IBKR live watchlists
        all_symbols, wl_map = self._build_wl_map()
        if not all_symbols:
            logger.warning("No symbols found in IBKR watchlists; scan skipped")
            return triggered

        # Batch fetch market data
        logger.info(f"Fetching market data for {len(all_symbols)} symbols")
        snapshots = self._ibkr.get_market_data_batch(all_symbols)

        # Two-stage filter: gap �� threshold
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


