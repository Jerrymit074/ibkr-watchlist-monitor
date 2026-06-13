"""
M17: Rating Tracker - tracks analyst rating changes over time.
"""
from __future__ import annotations
from datetime import datetime


class RatingTracker:
    """Simple tracker for analyst rating changes within a week."""

    def __init__(self):
        self._changes: list = []

    def add_change(self, ticker: str, old_rating: str, new_rating: str,
                   old_target: float, new_target: float, analyst: str = "",
                   change_date: datetime = None):
        self._changes.append({
            "ticker": ticker,
            "analyst": analyst,
            "old_rating": old_rating,
            "new_rating": new_rating,
            "old_target": old_target,
            "new_target": new_target,
            "change_date": change_date or datetime.now(),
        })

    def has_changes(self) -> bool:
        return len(self._changes) > 0

    def get_changes(self) -> list:
        return self._changes

    def clear(self):
        self._changes.clear()
