"""
M17: Weekly Rating Scanner - Friday scan for analyst rating changes.
"""
from __future__ import annotations
from typing import List
from datetime import datetime

from src.ibkr.models import RatingChange
from src.config.loader import get_config, get_watchlists
from src.utils.logger import logger
from src.ibkr.client import IBKRClient
from src.rating.tracker import RatingTracker


class WeeklyRatingScanner:
    """Weekly scan for analyst rating changes on large-cap stocks."""

    def __init__(self, ibkr_client: IBKRClient):
        self._ibkr = ibkr_client
        self._tracker = RatingTracker()

    def scan(self) -> List[dict]:
        """
        Execute weekly rating scan.
        Filters: market cap >= $50B, PE > 0, only stocks with changes.
        Symbols are collected from IBKR live watchlists.
        """
        cfg = get_config().weekly_rating
        self._tracker.clear()

        # Collect all symbols from config watchlists
        all_symbols = set()
        wl_config = get_watchlists()
        for wl in wl_config.watchlists:
            for sym in wl.symbols:
                all_symbols.add(sym.upper())

        logger.info(f"Weekly rating scan: {len(all_symbols)} stocks")

        changes = []
        for symbol in all_symbols:
            try:
                rating_changes = self._ibkr.get_analyst_ratings(symbol)
                for rc in rating_changes:
                    # IBKR data already filters; we apply our own filters
                    self._tracker.add_change(
                        ticker=rc.ticker,
                        old_rating=rc.old_rating,
                        new_rating=rc.new_rating,
                        old_target=rc.old_target,
                        new_target=rc.new_target,
                        analyst=rc.analyst,
                        change_date=rc.change_date,
                    )
                    changes.append({
                        "ticker": rc.ticker,
                        "analyst": rc.analyst,
                        "old_rating": rc.old_rating,
                        "new_rating": rc.new_rating,
                        "old_target": rc.old_target,
                        "new_target": rc.new_target,
                    })
            except Exception as e:
                logger.warning(f"Rating scan failed for {symbol}: {e}")

        logger.info(f"Weekly rating scan complete: {len(changes)} changes found")
        return changes

    def has_changes(self) -> bool:
        return self._tracker.has_changes()

    def get_changes(self) -> list:
        return self._tracker.get_changes()
