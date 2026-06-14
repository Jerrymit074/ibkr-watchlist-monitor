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
        """Execute a full scan pipeline."""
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

        # Phase 3: News (M9 parallel fetch �� M10 4-stage dedup) + Surface AI (M11)
        news_text = self._fetch_news_real(mode, context)
        scan_time_str = scan_time.strftime("%Y-%m-%d %H:%M ET")

        if mode == AnalysisMode.MACRO_MODE:
            report = self._analyzer.analyze_macro(
                affected_watchlists=context["affected_watchlists"],
                triggered=triggered,
                news_text=news_text,
                scan_time=scan_time_str,
            )
        elif mode == AnalysisMode.SECTOR_MODE:
            report = self._analyzer.analyze_sector(
                sector_name=context["sector_name"],
                stocks=context["stocks"],
                news_text=news_text,
                scan_time=scan_time_str,
            )
        else:
            # STOCK_MODE: analyze each stock
            reports = []
            for ts in context["stocks"]:
                r = self._analyzer.analyze_company(
                    stock=ts,
                    news_text=news_text,
                    scan_time=scan_time_str,
                )
                reports.append(r)
                # Generate individual PDF
                if not r.error:
                    generate_surface_pdf(r, scan_time, mode, len(context["stocks"]))
            report = reports[0] if reports else None

        # Generate surface PDF for macro/sector
        if mode != AnalysisMode.STOCK_MODE and report and not report.error:
            surface_path = generate_surface_pdf(report, scan_time, mode, len(triggered))

            # Phase 4: Deep analysis (if applicable)
            direction = "DOWN" if all(t.direction == "DOWN" for t in triggered) else "UP"
            if self._deep_dispatcher.should_trigger(mode, direction, triggered):
                logger.info("Triggering deep analysis pipeline...")
                self._deep_dispatcher.run_deep_analysis_pipeline(
                    mode=mode,
                    triggered=triggered,
                    surface_report_path=surface_path,
                )

        logger.info(f"{'Morning' if is_morning else 'Afternoon'} scan complete.")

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

    def _fetch_news_real(self, mode: AnalysisMode, context: dict) -> str:
        """Real news pipeline: M9 (parallel fetch) �� M10 (4-stage dedup) �� formatted text."""
        all_symbols = set()
        keyword = None

        if mode == AnalysisMode.MACRO_MODE:
            # Macro mode: search by keyword (macro events) not individual symbols
            keyword = "macro economic market news"
        elif mode == AnalysisMode.SECTOR_MODE:
            for ts in context.get("stocks", []):
                all_symbols.add(ts.ticker)
        else:  # STOCK_MODE
            for ts in context.get("stocks", []):
                all_symbols.add(ts.ticker)

        # M9: Fetch news from all sources in parallel
        symbols_list = list(all_symbols) if all_symbols else []
        raw_news = fetch_news_parallel(
            ibkr_client=self._ibkr,
            symbols=symbols_list,
            keyword=keyword,
            max_per_symbol=5,
        )

        # M10: 4-stage dedup �� max 3 diverse articles
        deduped = dedup_news(raw_news, max_articles=3)

        # Format for AI consumption
        if not deduped:
            return "No news articles available from sources."

        lines = []
        for i, item in enumerate(deduped, 1):
            source_tag = f"[{item.source}]" if item.source else ""
            date_str = item.published.strftime("%Y-%m-%d %H:%M") if item.published else ""
            lines.append(f"### Article {i}: {item.title} {source_tag} {date_str}")
            if item.summary:
                lines.append(item.summary)
            lines.append("")
        return "\n".join(lines)

