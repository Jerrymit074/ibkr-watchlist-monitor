"""
M7: Main Scheduler - APScheduler-based daily scan orchestrator.
"""
from __future__ import annotations
import sys
import signal
from datetime import datetime
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler

from src.config.loader import ConfigManager, get_config, get_watchlists
from src.market.session import is_trading_day, current_et_time, next_session_time
from src.ibkr.client import IBKRClient
from src.scanner.monitor import ScanMonitor
from src.scanner.cascade import analyze, AnalysisMode
from src.news.fetcher import fetch_news_parallel
from src.news.deduper import dedup_news
from src.analysis.analyzer import AISurfaceAnalyzer
from src.report.generator import generate_surface_pdf
from src.deep_analysis.dispatcher import DeepAnalysisDispatcher
from src.rating.scanner import WeeklyRatingScanner
from src.utils.logger import logger


class WatchlistMonitorApp:
    """Main application orchestrating all pipelines."""

    def __init__(self, dry_run: bool = False):
        self._dry_run = dry_run
        self._scheduler: BackgroundScheduler | None = None
        self._ibkr: IBKRClient | None = None
        self._scanner: ScanMonitor | None = None
        self._analyzer = AISurfaceAnalyzer()
        self._deep_dispatcher = DeepAnalysisDispatcher()
        self._weekly_scanner: WeeklyRatingScanner | None = None
        self._running = False

    def start(self):
        """Load config, connect, and start the scheduler."""
        ConfigManager.load()
        ConfigManager.start_hot_reload()
        logger.info("Watchlist Monitor starting...")

        if self._dry_run:
            self._print_schedule()
            return

        # Connect to IBKR
        self._ibkr = IBKRClient()
        self._ibkr.connect()
        self._scanner = ScanMonitor(self._ibkr)
        self._weekly_scanner = WeeklyRatingScanner(self._ibkr)

        # Set up APScheduler
        self._scheduler = BackgroundScheduler(timezone="US/Eastern")
        cfg = get_config()

        morning_h, morning_m = map(int, cfg.markets.us.sessions.morning.split(":"))
        afternoon_h, afternoon_m = map(int, cfg.markets.us.sessions.afternoon.split(":"))

        # Daily morning scan
        self._scheduler.add_job(
            self._job_morning_scan,
            "cron",
            hour=morning_h,
            minute=morning_m,
            day_of_week="mon-fri",
            id="morning_scan",
        )

        # Daily afternoon scan
        self._scheduler.add_job(
            self._job_afternoon_scan,
            "cron",
            hour=afternoon_h,
            minute=afternoon_m,
            day_of_week="mon-fri",
            id="afternoon_scan",
        )

        # Weekly rating scan (Friday)
        self._scheduler.add_job(
            self._job_weekly_rating,
            "cron",
            hour=afternoon_h,
            minute=afternoon_m,
            day_of_week="fri",
            id="weekly_rating",
        )

        # Graceful shutdown
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

        self._scheduler.start()
        self._running = True

        logger.info("Scheduler started. Waiting for scan triggers...")
        logger.info(f"Next morning scan: {morning_h:02d}:{morning_m:02d} ET")
        logger.info(f"Next afternoon scan: {afternoon_h:02d}:{afternoon_m:02d} ET")

        # Keep main thread alive
        try:
            while self._running:
                import time
                time.sleep(60)
        except KeyboardInterrupt:
            self._handle_shutdown()

    def _handle_shutdown(self, *args):
        """Graceful shutdown: finish current job, disconnect, stop scheduler."""
        logger.info("Shutdown signal received. Completing current job...")
        self._running = False
        if self._scheduler:
            self._scheduler.shutdown(wait=True)
        if self._ibkr:
            try:
                self._ibkr.disconnect()
            except Exception:
                pass
        ConfigManager.stop_hot_reload()
        logger.info("Watchlist Monitor stopped.")
        sys.exit(0)

    def _print_schedule(self):
        """Dry-run mode: print schedule and try to read live watchlists from Gateway."""
        cfg = get_config()
        morning = cfg.markets.us.sessions.morning
        afternoon = cfg.markets.us.sessions.afternoon
        print(f"=== Dry Run Mode ===")
        print(f"Schedule (ET):")
        print(f"  Mon-Fri {morning}: morning scan")
        print(f"  Mon-Fri {afternoon}: afternoon scan")
        print(f"  Fri {afternoon}: weekly rating scan")

        # Try reading live watchlists from Gateway
        live_wls = None
        try:
            from src.ibkr.client import IBKRClient
            gw = IBKRClient()
            if gw.connect():
                live_wls = gw.get_watchlists()
                gw.disconnect()
        except Exception as e:
            logger.debug(f"Gateway not reachable: {e}")

        if live_wls:
            print(f"Watchlists (from Gateway): {len(live_wls)}")
            for wl in live_wls:
                threshold = cfg.deep_analysis.skip_on[0]  # placeholder
                print(f"  {wl.name}: {len(wl.symbols)} symbols")
        else:
            print(f"Watchlists (from config): {len(get_watchlists().watchlists)}")
            for wl in get_watchlists().watchlists:
                print(f"  {wl.name}: {len(wl.symbols)} symbols, threshold={wl.threshold_pct}%")
        print(f"Next session: {next_session_time()}")

    def _job_morning_scan(self):
        """Morning scan job (10:00 ET)."""
        self._run_scan(is_morning=True)

    def _job_afternoon_scan(self):
        """Afternoon scan job (16:00+ ET)."""
        self._run_scan(is_morning=False)

    def _run_scan(self, is_morning: bool):
        """Execute a full scan pipeline (orchestrator only)."""
        if not is_trading_day():
            logger.info("Not a trading day. Skipping scan.")
            return

        scan_time = current_et_time()
        logger.info(f"Starting {'morning' if is_morning else 'afternoon'} scan at {scan_time}")

        # Phase 1: Scan
        triggered = self._scanner.run_scan(is_morning=is_morning)
        if not triggered:
            logger.info("No stocks triggered. Scan complete.")
            return

        # Phase 2: Cascade analysis
        mode, context = analyze(triggered)

        # Phase 3: News (returns str for macro/sector, dict for stock)
        news_data = self._fetch_news_real(mode, context)
        scan_time_str = scan_time.strftime("%Y-%m-%d %H:%M ET")

        # Phase 4: Dispatch to mode-specific handler
        self._dispatch_analysis(mode, context, triggered, news_data, scan_time, scan_time_str)

        # Phase 5: Update D column (company counts) in Excel
        self._update_wl_company_counts()

        logger.info(f"{'Morning' if is_morning else 'Afternoon'} scan complete.")

    def _dispatch_analysis(
        self, mode, context, triggered, news_data, scan_time, scan_time_str
    ):
        """Route triggered stocks to the correct analysis handler.
        news_data: str for MACRO/SECTOR, dict[str,str] for STOCK.
        """
        if mode == AnalysisMode.MACRO_MODE:
            self._handle_macro(context, triggered, news_data, scan_time, scan_time_str)
        elif mode == AnalysisMode.SECTOR_MODE:
            self._handle_sector(context, triggered, news_data, scan_time, scan_time_str)
        else:
            self._handle_stock(context, triggered, news_data, scan_time, scan_time_str)

    def _handle_macro(self, context, triggered, news_text, scan_time, scan_time_str):
        """MACRO_MODE: analyze across multiple watchlists."""
        report = self._analyzer.analyze_macro(
            affected_watchlists=context["affected_watchlists"],
            triggered=triggered,
            news_text=news_text,
            scan_time=scan_time_str,
        )
        if not report.error:
            surface_path = generate_surface_pdf(report, scan_time, AnalysisMode.MACRO_MODE, len(triggered))
            self._conditionally_trigger_deep(AnalysisMode.MACRO_MODE, triggered, surface_path)

    def _handle_sector(self, context, triggered, news_text, scan_time, scan_time_str):
        """SECTOR_MODE: analyze a single sector/watchlist."""
        report = self._analyzer.analyze_sector(
            sector_name=context["sector_name"],
            stocks=context["stocks"],
            news_text=news_text,
            scan_time=scan_time_str,
        )
        if not report.error:
            surface_path = generate_surface_pdf(report, scan_time, AnalysisMode.SECTOR_MODE, len(triggered))
            self._conditionally_trigger_deep(AnalysisMode.SECTOR_MODE, triggered, surface_path)

    def _handle_stock(self, context, triggered, news_data, scan_time, scan_time_str):
        """STOCK_MODE: analyze each triggered stock individually with per-ticker news."""
        for ts in context["stocks"]:
            # Use ticker-specific news if available, otherwise fallback to generic
            if isinstance(news_data, dict):
                ticker_news = news_data.get(ts.ticker, "No news articles available from sources.")
            else:
                ticker_news = news_data  # fallback for legacy callers
            r = self._analyzer.analyze_company(
                stock=ts,
                news_text=ticker_news,
                scan_time=scan_time_str,
            )
            if not r.error:
                generate_surface_pdf(r, scan_time, AnalysisMode.STOCK_MODE, len(context["stocks"]))

    def _conditionally_trigger_deep(self, mode, triggered, surface_path):
        """Trigger deep analysis if conditions are met."""
        direction = "DOWN" if all(t.direction == "DOWN" for t in triggered) else "UP"
        if self._deep_dispatcher.should_trigger(mode, direction, triggered):
            logger.info("Triggering deep analysis pipeline...")
            self._deep_dispatcher.run_deep_analysis_pipeline(
                mode=mode,
                triggered=triggered,
                surface_report_path=surface_path,
            )

    def _update_wl_company_counts(self):
        """Write each watchlist's company count to Excel D column."""
        try:
            from src.config.loader import update_watchlist_company_counts
            wl_counts: dict[str, int] = {}
            ib_wls = self._ibkr.get_watchlists()
            for wl in ib_wls:
                wl_counts[wl.name] = len(wl.symbols)
            if wl_counts:
                update_watchlist_company_counts(wl_counts)
        except Exception as e:
            logger.debug(f"Failed to update company counts in Excel: {e}")

        """Write each watchlist's company count to Excel D column."""
        try:
            from src.config.loader import update_watchlist_company_counts
            wl_counts: dict[str, int] = {}
            ib_wls = self._ibkr.get_watchlists()
            for wl in ib_wls:
                wl_counts[wl.name] = len(wl.symbols)
            if wl_counts:
                update_watchlist_company_counts(wl_counts)
        except Exception as e:
            logger.debug(f"Failed to update company counts in Excel: {e}")

    def _job_weekly_rating(self):
        """Weekly rating scan (Friday)."""
        if not is_trading_day():
            logger.info("Not a trading day. Skipping weekly rating.")
            return

        logger.info("Starting weekly rating scan...")
        changes = self._weekly_scanner.scan()

        if not changes:
            logger.info("No rating changes this week. No output generated.")
            return

        # Generate weekly rating report
        scan_time = current_et_time()
        from src.report.generator import generate_surface_pdf
        from src.analysis.analyzer import AIReport

        report = AIReport(
            mode=AnalysisMode.STOCK_MODE,
            analysis_text=f"Weekly Rating Report\n\n{len(changes)} analyst rating changes detected.\n\n"
                         + "\n".join(
                             f"? {c['ticker']}: {c.get('old_rating', 'N/A')} �� {c.get('new_rating', 'N/A')}"
                             for c in changes
                         ),
        )
        generate_surface_pdf(report, scan_time, AnalysisMode.STOCK_MODE, len(changes))

        logger.info(f"Weekly rating scan complete: {len(changes)} changes")

    def _fetch_news_real(self, mode: AnalysisMode, context: dict):
        """Real news pipeline: M9 (parallel fetch) + M10 (4-stage dedup) + ticker-aware routing.

        Returns:
            - MACRO/SECTOR mode: str (all news as formatted text)
            - STOCK mode: dict[str, str] ({ticker: ticker_specific_news_text})
        """
        if mode == AnalysisMode.MACRO_MODE:
            return self._fetch_news_for_mode(keyword="macro economic market news")
        elif mode == AnalysisMode.SECTOR_MODE:
            tickers = [ts.ticker for ts in context.get("stocks", [])]
            return self._fetch_news_for_mode(symbols=tickers)
        else:
            # STOCK_MODE: per-ticker news routing
            tickers = [ts.ticker for ts in context.get("stocks", [])]
            return self._fetch_news_per_ticker(tickers)

    def _fetch_news_for_mode(self, keyword: str = None, symbols: list[str] = None) -> str:
        """Fetch and format news for MACRO/SECTOR modes (single text blob)."""
        raw_news = fetch_news_parallel(
            ibkr_client=self._ibkr,
            symbols=symbols or [],
            keyword=keyword,
            max_per_symbol=5,
        )
        deduped = dedup_news(raw_news, max_articles=3)
        return self._format_news_items(deduped)

    def _fetch_news_per_ticker(self, tickers: list[str]) -> dict[str, str]:
        """
        Fetch news for all tickers, then route each article to the ticker(s) it mentions.

        Routing rules:
        - Article mentions >=3 different tickers -> "shared pool" (add to every ticker as context)
        - Article mentions 1-2 tickers -> assign to those specific tickers
        - Article mentions no tickers -> shared pool

        Each ticker gets: up to 2 specific articles + up to 1 shared article = max 3 total.
        """
        import re

        # Fetch all news in parallel
        raw_news = fetch_news_parallel(
            ibkr_client=self._ibkr,
            symbols=tickers,
            keyword=None,
            max_per_symbol=5,
        )
        deduped = dedup_news(raw_news, max_articles=len(tickers) * 3)

        if not deduped:
            return {t: "No news articles available from sources." for t in tickers}

        # Build ticker set for matching
        ticker_set = {t.upper() for t in tickers}

        # Categorize each article
        shared_pool = []
        per_ticker: dict[str, list] = {t: [] for t in tickers}

        for item in deduped:
            text = (item.title + " " + (item.summary or "")).upper()
            mentioned = [t for t in ticker_set if re.search(r'\b' + re.escape(t) + r'\b', text)]
            count = len(mentioned)
            if count >= 3:
                shared_pool.append(item)
            elif count >= 1:
                for t in mentioned:
                    original_ticker = next(tk for tk in tickers if tk.upper() == t)
                    per_ticker[original_ticker].append(item)
            else:
                shared_pool.append(item)

        # Build per-ticker news: 2 specific + 1 shared (most recent first)
        from datetime import datetime as dt
        shared_sorted = sorted(shared_pool, key=lambda x: x.published or dt.min, reverse=True)
        result = {}
        for ticker in tickers:
            specific = per_ticker[ticker][:2]
            shared = [a for a in shared_sorted if a not in specific][:1]
            combined = specific + shared
            result[ticker] = self._format_news_items(combined)

        return result

    def _format_news_items(self, items) -> str:
        """Format a list of NewsItem into AI-consumable text."""
        if not items:
            return "No news articles available from sources."
        lines = []
        for i, item in enumerate(items, 1):
            source_tag = f"[{item.source}]" if item.source else ""
            date_str = item.published.strftime("%Y-%m-%d %H:%M") if item.published else ""
            lines.append(f"### Article {i}: {item.title} {source_tag} {date_str}")
            if item.summary:
                lines.append(item.summary)
            lines.append("")
        return "\n".join(lines)

    def _update_wl_company_counts(self):
        """Write each watchlist's company count to Excel D column."""
        try:
            from src.config.loader import update_watchlist_company_counts
            wl_counts: dict[str, int] = {}
            ib_wls = self._ibkr.get_watchlists()
            for wl in ib_wls:
                wl_counts[wl.name] = len(wl.symbols)
            if wl_counts:
                update_watchlist_company_counts(wl_counts)
        except Exception as e:
            logger.debug(f"Failed to update company counts in Excel: {e}")
