"""
M10: News Dedup Pipeline - 4-stage deduplication: URL → SimHash → Cosine → Perspective classification.
"""
from __future__ import annotations
import re
from typing import List, Tuple
from collections import defaultdict

from src.ibkr.models import NewsItem
from src.config.loader import get_config
from src.utils.logger import logger


# Try importing simhash; fall back gracefully
try:
    from simhash import Simhash
    _SIMHASH_AVAILABLE = True
except ImportError:
    _SIMHASH_AVAILABLE = False
    logger.warning("simhash-py not installed; SimHash dedup will be skipped (install: pip install simhash-py)")


def _tokenize(text: str) -> List[str]:
    """Simple tokenization for SimHash."""
    return re.findall(r'\w+', text.lower())


def _simhash_similar(a: str, b: str, threshold: int = 3) -> bool:
    """Check if two texts are similar via SimHash Hamming distance."""
    if not _SIMHASH_AVAILABLE:
        return False
    try:
        h1 = Simhash(_tokenize(a))
        h2 = Simhash(_tokenize(b))
        return h1.distance(h2) <= threshold
    except Exception:
        return False


def _cosine_similar(a: str, b: str, threshold: float = 0.85) -> bool:
    """Check if two texts are similar via TF-IDF Cosine similarity."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity
        vectorizer = TfidfVectorizer(stop_words="english")
        tfidf = vectorizer.fit_transform([a, b])
        sim = cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0]
        return sim >= threshold
    except Exception:
        return False


# Perspective classification keywords
_MACRO_KEYWORDS = [
    "fed", "fomc", "interest rate", "inflation", "cpi", "gdp", "non-farm", "unemployment",
    "treasury", "yield", "recession", "tariff", "trade war", "geopolitical", "war",
    "sanction", "energy crisis", "oil price", "pandemic", "vix", "systemic", "regulation",
    "dollar index", "central bank", "ecb", "imf", "world bank",
]

_SECTOR_KEYWORDS = [
    "sector", "industry", "semiconductor", "chip", "healthcare", "pharma", "fda",
    "energy", "oil", "gas", "banking", "financial", "tech", "consumer", "retail",
    "auto", "aerospace", "defense", "real estate", "supply chain",
]


def _classify_perspective(title: str, summary: str) -> str:
    """Classify article perspective: 'macro', 'sector', or 'company'."""
    text = (title + " " + summary).lower()
    macro_hits = sum(1 for kw in _MACRO_KEYWORDS if kw in text)
    sector_hits = sum(1 for kw in _SECTOR_KEYWORDS if kw in text)

    if macro_hits >= 2:
        return "macro"
    if sector_hits >= 1 and macro_hits == 0:
        return "sector"
    return "company"


def dedup_news(news_list: List[NewsItem], max_articles: int = 3) -> List[NewsItem]:
    """
    Execute the 4-stage dedup pipeline and return <= max_articles of diverse perspective.

    Stage 1: URL exact dedup
    Stage 2: SimHash fast fingerprint dedup
    Stage 3: Cosine semantic fine comparison
    Stage 4: Perspective classification → pick best per category
    """
    if not news_list:
        return []

    cfg = get_config().news
    max_out = min(max_articles, cfg.max_articles)
    removed_count = 0

    # Stage 1: URL exact dedup
    seen_urls: set[str] = set()
    stage1: List[NewsItem] = []
    for item in news_list:
        if item.url and item.url not in seen_urls:
            seen_urls.add(item.url)
            stage1.append(item)
    removed_count += len(news_list) - len(stage1)
    logger.debug(f"Dedup Stage 1 (URL): {len(stage1)} remaining ({len(news_list) - len(stage1)} removed)")

    # Stage 2: SimHash fast dedup
    if _SIMHASH_AVAILABLE:
        stage2: List[NewsItem] = []
        for item in stage1:
            text_a = (item.title + " " + item.summary).strip()
            duplicate = False
            for kept in stage2:
                text_b = (kept.title + " " + kept.summary).strip()
                if _simhash_similar(text_a, text_b):
                    duplicate = True
                    break
            if not duplicate:
                stage2.append(item)
        removed_count += len(stage1) - len(stage2)
        logger.debug(f"Dedup Stage 2 (SimHash): {len(stage2)} remaining ({len(stage1) - len(stage2)} removed)")
    else:
        stage2 = stage1

    # Stage 3: Cosine fine comparison (on remaining if > max_out*2)
    if len(stage2) > max_out * 2:
        stage3: List[NewsItem] = [stage2[0]]
        for item in stage2[1:]:
            text_a = (item.title + " " + item.summary).strip()
            duplicate = False
            for kept in stage3:
                text_b = (kept.title + " " + kept.summary).strip()
                if _cosine_similar(text_a, text_b):
                    duplicate = True
                    break
            if not duplicate:
                stage3.append(item)
        removed_count += len(stage2) - len(stage3)
        logger.debug(f"Dedup Stage 3 (Cosine): {len(stage3)} remaining ({len(stage2) - len(stage3)} removed)")
    else:
        stage3 = stage2

    # Stage 4: Perspective classification → pick best per category
    categorized: dict[str, List[NewsItem]] = defaultdict(list)
    for item in stage3:
        perspective = _classify_perspective(item.title, item.summary)
        categorized[perspective].append(item)

    result: List[NewsItem] = []
    # Priority: macro → sector → company (one each)
    for cat in ("macro", "sector", "company"):
        if categorized[cat] and len(result) < max_out:
            result.append(categorized[cat][0])

    # Fill remaining slots from any category
    all_sorted = sorted(stage3, key=lambda x: len(x.summary or ""), reverse=True)
    for item in all_sorted:
        if len(result) >= max_out:
            break
        if item not in result:
            result.append(item)

    logger.info(
        f"Dedup complete: {len(news_list)} → {len(result)} articles "
        f"({removed_count} removed, perspectives: {[p for p in categorized.keys()]})"
    )
    return result[:max_out]
