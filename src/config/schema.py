"""
M1: Config Schema - Pydantic models for config validation.
"""
from __future__ import annotations
from pydantic import BaseModel, Field
from typing import List, Optional


class MarketSessionConfig(BaseModel):
    morning: str = "10:00"
    afternoon: str = "16:00"


class MarketUSConfig(BaseModel):
    timezone: str = "America/New_York"
    sessions: MarketSessionConfig = Field(default_factory=MarketSessionConfig)


class MarketsConfig(BaseModel):
    us: MarketUSConfig = Field(default_factory=MarketUSConfig)


class GapIndicatorConfig(BaseModel):
    mode: str = "directional"
    threshold_pct: float = Field(ge=0.1, le=50.0, default=1.5)
    fill_ratio: float = Field(ge=0.01, le=1.0, default=0.5)


class CascadeConfig(BaseModel):
    multi_wl_count: int = Field(ge=2, default=4)
    multi_wl_each: int = Field(ge=2, default=5)
    single_wl_count: int = Field(ge=2, default=7)


class ScannerConfig(BaseModel):
    same_day_skip: bool = True
    cooldown_minutes: int = Field(ge=1, default=30)


class NewsConfig(BaseModel):
    timeout_seconds: int = 10
    max_articles: int = Field(ge=1, le=10, default=3)
    sources: List[str] = Field(default_factory=lambda: ["ibkr", "newsapi", "yahoo_rss", "google_rss"])


class OutputConfig(BaseModel):
    path: str = "output/"
    summary_line: bool = True


class WeeklyRatingConfig(BaseModel):
    min_market_cap_b: float = Field(ge=0, default=50)
    positive_pe_only: bool = True
    changes_only: bool = True


class WatchlistExcelConfig(BaseModel):
    path: str = "config/watchlist_thresholds.xlsx"
    default_threshold_pct: float = Field(ge=0.1, le=50.0, default=5.0)


class BinderConfig(BaseModel):
    normalize_case: bool = True


class DeepAnalysisConfig(BaseModel):
    model: str = "gemini"
    auto_fallback: bool = True
    output_path: str = "Investor_opportunity/"
    prompt_file: str = "analyst.txt"
    max_user_select: int = Field(ge=1, le=7, default=3)
    skip_on: List[str] = Field(default_factory=lambda: ["major", "fundamental"])
    structured_output: bool = True
    output_format: str = "markdown"


class AppConfig(BaseModel):
    markets: MarketsConfig = Field(default_factory=MarketsConfig)
    gap_indicator: GapIndicatorConfig = Field(default_factory=GapIndicatorConfig)
    cascade: CascadeConfig = Field(default_factory=CascadeConfig)
    scanner: ScannerConfig = Field(default_factory=ScannerConfig)
    news: NewsConfig = Field(default_factory=NewsConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    weekly_rating: WeeklyRatingConfig = Field(default_factory=WeeklyRatingConfig)
    binder: BinderConfig = Field(default_factory=BinderConfig)
    watchlist_excel: WatchlistExcelConfig = Field(default_factory=WatchlistExcelConfig)
    deep_analysis: DeepAnalysisConfig = Field(default_factory=DeepAnalysisConfig)


class WatchlistEntry(BaseModel):
    name: str
    threshold_pct: float = Field(ge=0.1, le=50.0)
    symbols: List[str]


class WatchlistsConfig(BaseModel):
    watchlists: List[WatchlistEntry]
