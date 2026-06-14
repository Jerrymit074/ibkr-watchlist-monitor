"""
M1: Config Loader - YAML loading with Pydantic validation and hot-reload via watchdog.
"""
from __future__ import annotations
import os
import threading
from pathlib import Path
from typing import Optional, Callable, List
import yaml

from src.config.schema import AppConfig, WatchlistsConfig
from src.utils.logger import logger


# --- Excel file lock (concurrent access protection) ---
import time as _time

def _acquire_excel_lock(excel_path: Path, timeout_seconds: int = 10) -> bool:
    """
    Acquire a .lock file before writing to Excel.
    Prevents corruption when the user has the file open or multiple processes write simultaneously.
    Returns True if lock acquired, False if timed out.
    """
    lock_path = excel_path.with_suffix(excel_path.suffix + ".lock")
    deadline = _time.time() + timeout_seconds
    while _time.time() < deadline:
        try:
            # Create lock file exclusively
            lock_path.touch(exist_ok=False)
            return True
        except FileExistsError:
            # Check if stale lock (>30s old)
            try:
                age = _time.time() - lock_path.stat().st_mtime
                if age > 30:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            _time.sleep(0.5)
    logger.warning(f"Could not acquire Excel lock for {excel_path} within {timeout_seconds}s")
    return False


def _release_excel_lock(excel_path: Path) -> None:
    """Release the .lock file after Excel write completes."""
    lock_path = excel_path.with_suffix(excel_path.suffix + ".lock")
    lock_path.unlink(missing_ok=True)


_CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
_SETTINGS_PATH = _CONFIG_DIR / "settings.yaml"
_WATCHLISTS_PATH = _CONFIG_DIR / "watchlists.yaml"


def _load_yaml(path: Path, model_cls: type) -> object:
    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if raw is None:
        raise ValueError(f"YAML file is empty or invalid: {path}")
    return model_cls(**raw)


class ConfigManager:
    """Singleton config manager with hot-reload support."""

    _instance: Optional["ConfigManager"] = None
    _lock = threading.Lock()
    _config: Optional[AppConfig] = None
    _watchlists: Optional[WatchlistsConfig] = None
    _observers: List[Callable] = []
    _observer: Optional[object] = None  # watchdog observer

    def __new__(cls) -> "ConfigManager":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    @classmethod
    def load(cls) -> None:
        """Load or reload configuration from disk."""
        try:
            cls._config = _load_yaml(_SETTINGS_PATH, AppConfig)
            cls._watchlists = _load_yaml(_WATCHLISTS_PATH, WatchlistsConfig)
            logger.info("Configuration loaded successfully", 
                       watchlists=len(cls._watchlists.watchlists))
        except Exception as e:
            logger.error(f"Failed to load configuration: {e}")
            raise

    @classmethod
    def get_config(cls) -> AppConfig:
        if cls._config is None:
            cls.load()
        return cls._config

    @classmethod
    def get_watchlists(cls) -> WatchlistsConfig:
        if cls._watchlists is None:
            cls.load()
        return cls._watchlists

    @classmethod
    def start_hot_reload(cls) -> None:
        """Start watchdog file monitoring for hot-reload on YAML changes."""
        try:
            from watchdog.observers import Observer
            from watchdog.events import FileSystemEventHandler

            class ConfigChangeHandler(FileSystemEventHandler):
                def on_modified(self, event):
                    if event.src_path.endswith((".yaml", ".yml")):
                        logger.info(f"Config file changed: {event.src_path}, reloading...")
                        cls.load()
                        cls._notify_observers()

            cls._observer = Observer()
            cls._observer.schedule(
                ConfigChangeHandler(),
                str(_CONFIG_DIR),
                recursive=False
            )
            cls._observer.start()
            logger.info("Hot-reload file watcher started")
        except ImportError:
            logger.warning("watchdog not installed; hot-reload disabled")

    @classmethod
    def stop_hot_reload(cls) -> None:
        if cls._observer is not None:
            cls._observer.stop()
            cls._observer.join()
            cls._observer = None

    @classmethod
    def subscribe(cls, callback: Callable) -> None:
        cls._observers.append(callback)

    @classmethod
    def _notify_observers(cls) -> None:
        for cb in cls._observers:
            try:
                cb()
            except Exception as e:
                logger.error(f"Observer callback failed: {e}")


def get_config() -> AppConfig:
    return ConfigManager.get_config()


def get_watchlists() -> WatchlistsConfig:
    return ConfigManager.get_watchlists()


def get_threshold_for_ticker(ticker: str) -> Optional[float]:
    """Return the threshold_pct for the watchlist containing the given ticker."""
    wl_config = get_watchlists()
    for wl in wl_config.watchlists:
        if ticker.upper() in [s.upper() for s in wl.symbols]:
            return wl.threshold_pct
    return None

# --- Watchlist Excel (openpyxl) ---

def load_watchlist_excel() -> dict[str, tuple[float, bool]]:
    """
    Load watchlist thresholds from Excel.

    Excel columns: A=watchlist_name, B=threshold_pct, C=enabled (1/0)
    Returns: dict[name] = (threshold_pct, enabled)
    Creates the Excel file with header row if it does not exist.
    """
    cfg = get_config().watchlist_excel
    excel_path = Path(cfg.path)
    if not excel_path.is_absolute():
        excel_path = _CONFIG_DIR.parent / excel_path

    if not excel_path.exists():
        logger.info(f"Watchlist Excel not found, creating: {excel_path}")
        _create_default_excel(excel_path)
        return {}

    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(excel_path))
        ws = wb.active
        result: dict[str, tuple[float, bool]] = {}
        for row in ws.iter_rows(min_row=2, max_col=3, values_only=True):
            name = str(row[0]).strip() if row[0] else ""
            if not name:
                continue
            threshold = float(row[1]) if row[1] is not None else cfg.default_threshold_pct
            enabled_raw = row[2] if len(row) >= 3 else 1
            enabled = bool(int(enabled_raw)) if enabled_raw is not None else True
            result[name] = (threshold, enabled)
        wb.close()
        logger.info(f"Loaded {len(result)} watchlists from Excel")
        return result
    except Exception as e:
        logger.error(f"Failed to read watchlist Excel: {e}")
        return {}


def append_watchlists_to_excel(new_names: set[str]) -> None:
    """
    Append newly discovered watchlist names to the Excel.
    Each new entry gets default_threshold_pct and enabled=1.
    """
    if not new_names:
        return

    cfg = get_config().watchlist_excel
    excel_path = Path(cfg.path)
    if not excel_path.is_absolute():
        excel_path = _CONFIG_DIR.parent / excel_path

    try:
        import openpyxl
        if excel_path.exists():
            wb = openpyxl.load_workbook(str(excel_path))
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(["watchlist_name", "threshold_pct", "enabled"])
        ws = wb.active
        for name in sorted(new_names):
            ws.append([name, cfg.default_threshold_pct, 1])
        if not _acquire_excel_lock(excel_path):
            wb.close()
            logger.warning("Skipping Excel append: could not acquire lock")
            return
        try:
            wb.save(str(excel_path))
        finally:
            _release_excel_lock(excel_path)
        wb.close()
        logger.info(f"Appended {len(new_names)} new watchlists to Excel: {new_names}")
    except Exception as e:
        logger.error(f"Failed to write watchlist Excel: {e}")


def _create_default_excel(path: Path) -> None:
    """Create a new watchlist Excel with header row only."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["watchlist_name", "threshold_pct", "enabled"])
    wb.save(str(path))
    wb.close()

def update_watchlist_company_counts(counts: dict[str, int]) -> None:
    """
    Write each watchlist''s company count to column D of the watchlist Excel.
    Column D header: ''company_count''

    Args:
        counts: dict of {watchlist_name: company_count}
    """
    if not counts:
        return

    cfg = get_config().watchlist_excel
    excel_path = Path(cfg.path)
    if not excel_path.is_absolute():
        excel_path = _CONFIG_DIR.parent / excel_path

    if not excel_path.exists():
        logger.warning(f"Watchlist Excel not found, cannot update D column: {excel_path}")
        return

    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(excel_path))
        ws = wb.active

        # Ensure D1 header
        if ws.cell(1, 4).value != "company_count":
            ws.cell(1, 4, "company_count")

        # Build name -> row index map (skip header)
        name_to_row: dict[str, int] = {}
        for row in ws.iter_rows(min_row=2, max_col=1, values_only=False):
            name = str(row[0].value).strip() if row[0].value else ""
            if name:
                name_to_row[name] = row[0].row

        # Update D column for each known name
        updated = 0
        for name, count in counts.items():
            if name in name_to_row:
                ws.cell(name_to_row[name], 4, count)
                updated += 1

        if not _acquire_excel_lock(excel_path):
            wb.close()
            logger.warning("Skipping D column update: could not acquire lock")
            return
        try:
            wb.save(str(excel_path))
        finally:
            _release_excel_lock(excel_path)
        wb.close()
        if updated:
            logger.info(f"Updated company counts in Excel D column: {updated} watchlists")
    except Exception as e:
        logger.error(f"Failed to update D column in Excel: {e}")