"""
M18: File Binder - Ticker case normalization and deep-report file matching.
"""
from __future__ import annotations
import re
from pathlib import Path
from typing import Optional
from datetime import datetime

from src.utils.logger import logger


_CLASS_DIRS = {
    "A": "Company in-depth analysis results/Class_A",
    "B": "Company in-depth analysis results/Class_B",
    "C": "Company in-depth analysis results/Class_C",
}

# Flexible ticker extraction: 2+ uppercase ASCII letters at filename start, followed by any separator.
# Supports: TICKER-YYYY-MM-DD.docx, TICKER description.docx, TICKER_report_YYYY-MM-DD.docx, etc.
_TICKER_PATTERN = re.compile(r'^([A-Z]{2,})[-_ 一-鿿]')
_DATE_PATTERN = re.compile(r'(\d{4}-\d{2}-\d{2})')


def _resolve_class_dir(class_letter: str) -> Path:
    """Resolve the absolute path for a given class folder."""
    base = Path(__file__).resolve().parent.parent.parent
    subpath = _CLASS_DIRS.get(class_letter.upper())
    if subpath is None:
        raise ValueError(f"Unknown class: {class_letter}")
    return base / subpath


def find_report(ticker: str, directory: Path) -> Optional[Path]:
    """
    Find the most recent .docx report for a ticker in the given directory.
    Ticker matching is case-insensitive. Supports flexible filenames:
      - LRCX-2026-06-01.docx     (ticker + date)
      - TTI company report.docx  (ticker + Chinese description)
      - LRCX_report_2026-06-01.docx (ticker + label + date)

    Returns the path or None if no match.
    """
    ticker_upper = ticker.upper()
    candidates: list[tuple[datetime, Path]] = []

    if not directory.exists():
        logger.warning(f"Directory does not exist: {directory}")
        return None

    for f in directory.iterdir():
        if not f.is_file() or f.suffix.lower() != ".docx":
            continue
        name = f.name
        m = _TICKER_PATTERN.match(name)
        if not m:
            continue
        file_ticker = m.group(1).upper()
        if file_ticker != ticker_upper:
            continue
        # Extract date if present, otherwise use min date for priority
        date_match = _DATE_PATTERN.search(name)
        if date_match:
            try:
                dt = datetime.strptime(date_match.group(1), "%Y-%m-%d")
            except ValueError:
                dt = datetime.min
        else:
            dt = datetime.min
        candidates.append((dt, f))

    if not candidates:
        logger.warning(f"No .docx report matched for ticker {ticker} in {directory}")
        return None

    # Return the path with the most recent date (or first found if no dates)
    candidates.sort(key=lambda x: x[0], reverse=True)
    matched = candidates[0][1]
    logger.info(f"Found report for {ticker}: {matched}")
    return matched


def find_report_by_class(ticker: str, class_letter: str) -> Optional[Path]:
    """Convenience: find report for a ticker within a class directory."""
    return find_report(ticker, _resolve_class_dir(class_letter))


def find_report_any_class(ticker: str) -> Optional[Path]:
    """Search all three class directories and return the first match."""
    for letter in ("A", "B", "C"):
        result = find_report_by_class(ticker, letter)
        if result is not None:
            return result
    return None
