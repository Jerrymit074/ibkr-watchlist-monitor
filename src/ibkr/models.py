"""
M2: IBKR Data Models - pydantic/dataclass models for IBKR data.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class MarketSnapshot:
    ticker: str
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    last: float = 0.0
    prev_close: float = 0.0
    volume: int = 0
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
