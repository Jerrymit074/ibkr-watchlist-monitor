"""
M9: News Source Configuration - source priority, timeout, and rate-limit settings.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import List


@dataclass
class NewsSource:
    name: str
    priority: int  # lower = higher priority
    timeout_seconds: int
    rate_limit_per_minute: int
    enabled: bool = True


DEFAULT_SOURCES: List[NewsSource] = [
    NewsSource(name="ibkr", priority=1, timeout_seconds=10, rate_limit_per_minute=30),
    NewsSource(name="newsapi", priority=2, timeout_seconds=10, rate_limit_per_minute=100),
    NewsSource(name="yahoo_rss", priority=3, timeout_seconds=8, rate_limit_per_minute=30),
    NewsSource(name="google_rss", priority=4, timeout_seconds=8, rate_limit_per_minute=30),
]


def get_enabled_sources(configured_names: List[str]) -> List[NewsSource]:
    """Return enabled sources matching the configured names, sorted by priority."""
    name_set = set(n.lower() for n in configured_names)
    sources = [s for s in DEFAULT_SOURCES if s.name.lower() in name_set and s.enabled]
    sources.sort(key=lambda s: s.priority)
    return sources
