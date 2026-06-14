"""
M8: Cascade Analyzer - determines analysis mode (MACRO / SECTOR / STOCK).
"""
from __future__ import annotations
from enum import Enum
from typing import List, Dict
from collections import defaultdict

from src.scanner.monitor import TriggeredStock
from src.config.loader import get_config
from src.utils.logger import logger


class AnalysisMode(str, Enum):
    MACRO_MODE = "MACRO_MODE"
    SECTOR_MODE = "SECTOR_MODE"
    STOCK_MODE = "STOCK_MODE"


def analyze(triggered: List[TriggeredStock]) -> tuple[AnalysisMode, Dict]:
    """
    Analyze triggered stocks and determine the analysis mode.

    Returns (mode, context) where context contains:
    - affected_watchlists: list of WL names (MACRO_MODE)
    - sector_name: single WL name (SECTOR_MODE)
    - stocks: list of TriggeredStock (STOCK_MODE)
    """
    cfg = get_config().cascade
    multi_wl_count = cfg.multi_wl_count  # >= 4
    multi_wl_each = cfg.multi_wl_each  # >= 5 per WL
    single_wl_count = cfg.single_wl_count  # >= 7 in one WL

    # Count triggers per watchlist
    wl_counts: Dict[str, int] = defaultdict(int)
    wl_stocks: Dict[str, List[TriggeredStock]] = defaultdict(list)
    for ts in triggered:
        wl_counts[ts.watchlist_name] += 1
        wl_stocks[ts.watchlist_name].append(ts)

    # Check MACRO condition: >=4 WLs each have >=5 triggers
    qualifying_wls = [
        name for name, count in wl_counts.items() if count >= multi_wl_each
    ]
    if len(qualifying_wls) >= multi_wl_count:
        logger.info(f"Cascade: MACRO_MODE - {len(qualifying_wls)} WLs qualifying")
        return AnalysisMode.MACRO_MODE, {"affected_watchlists": qualifying_wls}

    # Check SECTOR condition: single WL >=7 triggers
    for name, count in wl_counts.items():
        if count >= single_wl_count:
            logger.info(f"Cascade: SECTOR_MODE - {name} ({count} triggers)")
            return AnalysisMode.SECTOR_MODE, {
                "sector_name": name,
                "stocks": wl_stocks[name],
            }

    # Default: STOCK_MODE
    logger.info(f"Cascade: STOCK_MODE - {len(triggered)} individual stocks")
    return AnalysisMode.STOCK_MODE, {"stocks": triggered}



