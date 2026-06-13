"""
M15: Interactive Selection - user chooses deep analysis targets when >10 Class_A stocks trigger.
"""
from __future__ import annotations
import sys
import signal
from typing import List
from dataclasses import dataclass

from src.scanner.monitor import TriggeredStock
from src.utils.logger import logger


@dataclass
class SelectableStock:
    ticker: str
    watchlist_name: str
    delta_pct: float
    class_letter: str


class TimeoutError(Exception):
    pass


class InteractiveSelector:
    """Handles user interaction for selecting deep analysis targets."""

    def __init__(self, timeout_minutes: int = 15):
        self._timeout = timeout_minutes * 60

    def select(
        self,
        candidates: List[SelectableStock],
    ) -> List[SelectableStock]:
        """
        Present candidates to user and return selected stocks.

        If <=7 candidates, auto-select all.
        If >10, show top 7 by abs(delta) and ask user to pick <=3.
        """
        # Sort by absolute delta descending
        candidates.sort(key=lambda x: abs(x.delta_pct), reverse=True)

        if len(candidates) <= 7:
            logger.info(f"Auto-selecting all {len(candidates)} candidates (<=7)")
            return candidates

        # Show top 7
        display = candidates[:7]

        print("\n" + "=" * 60)
        print(f"  Deep Analysis: {len(candidates)} Class_A stocks triggered")
        print(f"  Showing top 7 by volatility. Select up to 3.")
        print("=" * 60)
        print(f"{'#':<3} {'Ticker':<8} {'WL':<18} {'Change':>8}  {'Class':<6}")
        print("-" * 60)
        for i, s in enumerate(display, 1):
            direction = "▼" if s.delta_pct < 0 else "▲"
            print(f"{i:<3} {s.ticker:<8} {s.watchlist_name:<18} {direction} {abs(s.delta_pct):>6.2f}% {s.class_letter:<6}")
        print("-" * 60)

        # Set up timeout
        signal.signal(signal.SIGALRM, lambda s, f: self._timeout_handler())
        signal.alarm(self._timeout)

        try:
            choice = input(
                f"\nEnter numbers (1-{len(display)}, comma-separated, max 3) or press Enter for top 3: "
            ).strip()
            signal.alarm(0)

            if not choice:
                selected = display[:3]
                logger.info(f"User defaulted to top 3: {[s.ticker for s in selected]}")
                return selected

            indices = []
            for part in choice.split(","):
                part = part.strip()
                try:
                    idx = int(part) - 1
                    if 0 <= idx < len(display):
                        indices.append(idx)
                except ValueError:
                    continue

            indices = indices[:3]  # cap at 3
            selected = [display[i] for i in indices]
            if not selected:
                logger.warning("No valid selection; defaulting to top 3")
                selected = display[:3]

            logger.info(f"User selected: {[s.ticker for s in selected]}")
            return selected

        except (TimeoutError, KeyboardInterrupt):
            signal.alarm(0)
            logger.warning("Selection timed out; auto-selecting top 3")
            return display[:3]

    def _timeout_handler(self):
        raise TimeoutError("Selection timed out")
