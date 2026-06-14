"""
M11: Surface AI Analyzer - routes to GPT-4o with mode-specific prompts.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional
import json, os
import time

from openai import OpenAI
from src.config.loader import get_config
from src.scanner.cascade import AnalysisMode
from src.scanner.monitor import TriggeredStock
from src.analysis.prompts_macro import MACRO_PROMPT
from src.analysis.prompts_sector import SECTOR_PROMPT
from src.analysis.prompts_company import COMPANY_PROMPT
from src.utils.logger import logger


@dataclass
class AIReport:
    mode: AnalysisMode
    ticker: Optional[str] = None
    watchlist_name: Optional[str] = None
    sector_name: Optional[str] = None
    affected_watchlists: List[str] = field(default_factory=list)
    analysis_text: str = ""
    root_cause: str = ""
    sentiment: str = ""
    error: Optional[str] = None


class AISurfaceAnalyzer:
    """Surface-level AI analysis using GPT-4o."""

    def __init__(self):
        cfg = get_config().deep_analysis
        self._client: Optional[OpenAI] = None
        # Map routing name to actual API model name
        _model_map = {"deepseek": "deepseek-chat", "gemini": "gpt-4o"}
        self._model = _model_map.get(cfg.model, "gpt-4o")
        self._max_retries = 3
        self._retry_delays = [1, 2, 4]

    def _get_client(self) -> OpenAI:
        if self._client is None:
            import os
            api_key = os.environ.get("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OPENAI_API_KEY environment variable not set")
            self._client = OpenAI(api_key=api_key, base_url=os.environ.get("AZURE_ENDPOINT", ""))
        return self._client

    def _call_llm(self, prompt: str) -> str:
        """Call LLM with retry logic."""
        for attempt in range(self._max_retries):
            try:
                client = self._get_client()
                resp = client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {"role": "system", "content": "You are a professional financial analyst. Respond in English with structured analysis."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.3,
                    max_tokens=2000,
                )
                return resp.choices[0].message.content or ""
            except Exception as e:
                logger.warning(f"LLM call attempt {attempt+1}/{self._max_retries} failed: {e}")
                if attempt < self._max_retries - 1:
                    time.sleep(self._retry_delays[attempt])
        raise RuntimeError("All LLM retry attempts exhausted")

    def analyze_macro(
        self,
        affected_watchlists: List[str],
        triggered: List[TriggeredStock],
        news_text: str,
        scan_time: str,
    ) -> AIReport:
        prompt = MACRO_PROMPT.format(
            affected_watchlists=", ".join(affected_watchlists),
            triggered_count=len(triggered),
            scan_time=scan_time,
            direction="Mixed" if any(t.direction == "UP" for t in triggered) and any(t.direction == "DOWN" for t in triggered) else "DOWN" if all(t.direction == "DOWN" for t in triggered) else "UP",
            news_articles=news_text,
        )
        try:
            result = self._call_llm(prompt)
            return AIReport(
                mode=AnalysisMode.MACRO_MODE,
                affected_watchlists=affected_watchlists,
                analysis_text=result,
            )
        except Exception as e:
            logger.error(f"Macro analysis failed: {e}")
            return AIReport(mode=AnalysisMode.MACRO_MODE, error=str(e))

    def analyze_sector(
        self,
        sector_name: str,
        stocks: List[TriggeredStock],
        news_text: str,
        scan_time: str,
    ) -> AIReport:
        prompt = SECTOR_PROMPT.format(
            sector_name=sector_name,
            triggered_count=len(stocks),
            triggered_symbols=", ".join([s.ticker for s in stocks]),
            scan_time=scan_time,
            direction="DOWN" if all(s.direction == "DOWN" for s in stocks) else "UP",
            news_articles=news_text,
        )
        try:
            result = self._call_llm(prompt)
            return AIReport(
                mode=AnalysisMode.SECTOR_MODE,
                sector_name=sector_name,
                analysis_text=result,
            )
        except Exception as e:
            logger.error(f"Sector analysis failed: {e}")
            return AIReport(mode=AnalysisMode.SECTOR_MODE, error=str(e))

    def analyze_company(
        self,
        stock: TriggeredStock,
        news_text: str,
        scan_time: str,
    ) -> AIReport:
        prompt = COMPANY_PROMPT.format(
            ticker=stock.ticker,
            watchlist_name=stock.watchlist_name,
            delta_pct=stock.delta_pct,
            direction=stock.direction,
            gap_status=stock.gap_status.value,
            scan_time=scan_time,
            news_articles=news_text,
        )
        try:
            result = self._call_llm(prompt)
            return AIReport(
                mode=AnalysisMode.STOCK_MODE,
                ticker=stock.ticker,
                watchlist_name=stock.watchlist_name,
                analysis_text=result,
            )
        except Exception as e:
            logger.error(f"Company analysis for {stock.ticker} failed: {e}")
            return AIReport(mode=AnalysisMode.STOCK_MODE, ticker=stock.ticker, error=str(e))
