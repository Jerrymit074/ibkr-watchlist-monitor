"""
M9: News Fetcher - multi-source parallel news fetching (IBKR News, NewsAPI, Yahoo RSS, Google RSS).
"""
from __future__ import annotations
import concurrent.futures
from typing import List, Optional
from datetime import datetime

import requests
import feedparser
from bs4 import BeautifulSoup

from src.ibkr.models import NewsItem
from src.config.loader import get_config
from src.utils.logger import logger


def fetch_ibkr_news(ibkr_client, symbol: str, max_items: int = 20) -> List[NewsItem]:
    """Fetch news from IBKR native news feed."""
    try:
        if ibkr_client and ibkr_client.is_connected():
            return ibkr_client.get_news_for_symbol(symbol, max_items=max_items)
    except Exception as e:
        logger.warning(f"IBKR news fetch failed for {symbol}: {e}")
    return []


def fetch_newsapi(symbol: str, api_key: Optional[str] = None, max_items: int = 10) -> List[NewsItem]:
    """Fetch news from NewsAPI.org."""
    import os
    key = api_key or os.environ.get("NEWSAPI_KEY")
    if not key:
        logger.debug("NEWSAPI_KEY not set; skipping NewsAPI source")
        return []

    try:
        url = (
            f"https://newsapi.org/v2/everything"
            f"?q={symbol}&language=en&sortBy=publishedAt&pageSize={max_items}&apiKey={key}"
        )
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        articles = []
        for a in data.get("articles", []):
            articles.append(NewsItem(
                title=a.get("title", ""),
                url=a.get("url", ""),
                source=a.get("source", {}).get("name", "NewsAPI"),
                published=datetime.fromisoformat(a["publishedAt"].replace("Z", "+00:00"))
                    if a.get("publishedAt") else None,
                summary=a.get("description", ""),
                body=a.get("content", ""),
            ))
        logger.debug(f"NewsAPI: {len(articles)} articles for {symbol}")
        return articles
    except Exception as e:
        logger.warning(f"NewsAPI fetch failed for {symbol}: {e}")
        return []


def fetch_yahoo_rss(symbol: str, max_items: int = 10) -> List[NewsItem]:
    """Fetch news from Yahoo Finance RSS feed."""
    try:
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={symbol}&region=US&lang=en-US"
        feed = feedparser.parse(url)

        articles = []
        for entry in feed.entries[:max_items]:
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(*entry.published_parsed[:6])
            articles.append(NewsItem(
                title=entry.get("title", ""),
                url=entry.get("link", ""),
                source="Yahoo Finance",
                published=published,
                summary=entry.get("summary", ""),
            ))
        logger.debug(f"Yahoo RSS: {len(articles)} articles for {symbol}")
        return articles
    except Exception as e:
        logger.warning(f"Yahoo RSS fetch failed for {symbol}: {e}")
        return []


def fetch_google_rss(symbol: str, max_items: int = 10) -> List[NewsItem]:
    """Fetch news from Google News RSS feed."""
    try:
        url = f"https://news.google.com/rss/search?q={symbol}+stock&hl=en-US&gl=US&ceid=US:en"
        feed = feedparser.parse(url)

        articles = []
        for entry in feed.entries[:max_items]:
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                published = datetime(*entry.published_parsed[:6])
            articles.append(NewsItem(
                title=entry.get("title", ""),
                url=entry.get("link", ""),
                source="Google News",
                published=published,
                summary=entry.get("summary", ""),
            ))
        logger.debug(f"Google RSS: {len(articles)} articles for {symbol}")
        return articles
    except Exception as e:
        logger.warning(f"Google RSS fetch failed for {symbol}: {e}")
        return []


def fetch_news_parallel(
    ibkr_client,
    symbols: List[str],
    keyword: Optional[str] = None,
    max_per_symbol: int = 5,
    timeout_seconds: int = 10,
) -> List[NewsItem]:
    """
    Fetch news from all configured sources in parallel for a set of symbols (or a keyword).
    Returns a deduplicated-by-URL list of NewsItems.

    If keyword is provided (macro/sector mode), search by keyword instead of symbols.
    """
    cfg = get_config().news
    sources = cfg.sources
    timeout = cfg.timeout_seconds

    all_news: List[NewsItem] = []
    seen_urls: set[str] = set()

    search_terms = [keyword] if keyword else symbols[:10]  # cap at 10 symbols for news

    def _collect(items: List[NewsItem]):
        for item in items:
            if item.url and item.url not in seen_urls:
                seen_urls.add(item.url)
                all_news.append(item)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        futures = []
        for term in search_terms:
            if "ibkr" in sources:
                futures.append(executor.submit(fetch_ibkr_news, ibkr_client, term, max_per_symbol))
            if "newsapi" in sources:
                futures.append(executor.submit(fetch_newsapi, term, max_per_symbol))
            if "yahoo_rss" in sources:
                futures.append(executor.submit(fetch_yahoo_rss, term, max_per_symbol))
            if "google_rss" in sources:
                futures.append(executor.submit(fetch_google_rss, term, max_per_symbol))

        for future in concurrent.futures.as_completed(futures):
            try:
                result = future.result(timeout=timeout)
                _collect(result)
            except concurrent.futures.TimeoutError:
                logger.debug("News source timed out; skipping")
            except Exception as e:
                logger.debug(f"News source failed: {e}")

    logger.info(f"News fetch complete: {len(all_news)} unique articles from {len(search_terms)} sources")
    return all_news
