"""
M2: IBKR Data Models - pydantic/dataclass models for IBKR data.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class MarketSnapshot:
    """Core market data needed for volatility monitoring (gap + threshold)."""
    ticker: str
    open: float = 0.0         # Session open (for gap engine)
    last: float = 0.0         # Latest price (for delta calculation)
    prev_close: float = 0.0   # Previous close (baseline for both)
    timestamp: Optional[datetime] = None


@dataclass
class WatchlistData:
    name: str
    symbols: list[str] = field(default_factory=list)


@dataclass
class NewsItem:
    title: str
    url: str
    source: str
    published: Optional[datetime] = None
    summary: str = ""
    body: str = ""


@dataclass
class RatingChange:
    ticker: str
    analyst: str = ""
    firm: str = ""
    old_rating: str = ""
    new_rating: str = ""
    old_target: float = 0.0
    new_target: float = 0.0
    change_date: Optional[datetime] = None
