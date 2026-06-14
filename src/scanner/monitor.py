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
from src.config.loader import get_config, get_watchlists, load_watchlist_excel, append_watchlists_to_excel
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
        using Excel as the whitelist source of truth.

        Excel columns: A=watchlist_name, B=threshold_pct (%), C=enabled (1/0)
        - enabled=1 -- scanned with its threshold_pct
        - enabled=0 -- excluded (skipped entirely)
        - Not in Excel -- auto-appended with default threshold + enabled=1, skipped this scan

        Returns (all_symbols, wl_map) where wl_map[sym] = (wl_name, threshold_pct).
        """
        from src.config.loader import load_watchlist_excel, append_watchlists_to_excel

        # Step 1: Load whitelist from Excel
        excel_wl = load_watchlist_excel()  # {name: (threshold_pct, enabled)}

        # Step 2: Get live watchlists from IBKR
        ib_wls = self._ibkr.get_watchlists()

        # Step 3: Classify each IBKR watchlist against the Excel whitelist
        new_names: set[str] = set()
        enabled_wls: dict[str, float] = {}  # name -> threshold_pct (enabled only)

        for wl in ib_wls:
            name = wl.name
            if name in excel_wl:
                threshold, enabled = excel_wl[name]
                if enabled:
                    enabled_wls[name] = threshold
                else:
                    logger.debug(f"Watchlist '{name}' disabled in Excel, skipping")
            else:
                # New watchlist -- will be appended to Excel after this scan
                new_names.add(name)
                logger.info(f"New watchlist discovered: '{name}' (will be added to Excel)")

        # Step 4: Append new watchlists to Excel (with default threshold + enabled=1)
        if new_names:
            append_watchlists_to_excel(new_names)

        # Step 5: Build symbol -> (wl_name, threshold) map for enabled watchlists
        all_symbols = []
        wl_map: dict[str, tuple[str, float]] = {}
        for wl in ib_wls:
            name = wl.name
            if name not in enabled_wls:
                continue
            threshold = enabled_wls[name]
            for sym in wl.symbols:
                s = sym.strip().upper()
                if s:
                    wl_map[s] = (name, threshold)
                    all_symbols.append(s)

        skipped = len(ib_wls) - len(enabled_wls) - len(new_names)
        logger.info(
            f"WL map built: {len(enabled_wls)} enabled, {skipped} disabled, "
            f"{len(new_names)} new, {len(wl_map)} symbols total"
        )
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


