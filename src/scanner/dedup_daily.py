"""
M6: Same-Day Dedup Table - in-memory set, cleared daily.
"""
from __future__ import annotations
from datetime import datetime


class DailyDedupTable:
    """Tracks tickers that already triggered deep analysis today."""

    def __init__(self):
        self._table: set[str] = set()
        self._date: str = ""

    def _check_date(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if today != self._date:
            self._table.clear()
            self._date = today

    def add(self, ticker: str):
        self._check_date()
        self._table.add(ticker.upper())

    def contains(self, ticker: str) -> bool:
        self._check_date()
        return ticker.upper() in self._table

    def clear(self):
        self._table.clear()

    def __len__(self) -> int:
        self._check_date()
        return len(self._table)


# Global singleton instance
dedup_table = DailyDedupTable()
