#!/usr/bin/env python3
"""
IBKR Watchlist Monitor — Entry Point
"""
from __future__ import annotations
import sys
import argparse
from pathlib import Path

# Ensure project root is on path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.main import WatchlistMonitorApp


def main():
    parser = argparse.ArgumentParser(
        description="IBKR Watchlist Volatility Monitor & AI Analysis System"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print schedule and exit without connecting to IBKR",
    )
    parser.add_argument(
        "--backfill",
        type=str,
        metavar="YYYY-MM-DD",
        help="Backfill scan for a specific date",
    )
    args = parser.parse_args()

    app = WatchlistMonitorApp(dry_run=args.dry_run)

    if args.backfill:
        print(f"Backfill mode for {args.backfill} (not yet implemented)")
        return

    app.start()


if __name__ == "__main__":
    main()
