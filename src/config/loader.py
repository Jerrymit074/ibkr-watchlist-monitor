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
