"""
M2: IBKR Gateway Client - connection lifecycle, market data, watchlists, news.
"""
from __future__ import annotations
import asyncio
import time
from typing import List, Optional
from datetime import datetime
import pytz, os

from ib_insync import IB, Stock, MarketOrder, util
from src.config.loader import get_config
from src.ibkr.models import MarketSnapshot, WatchlistData, NewsItem, RatingChange
from src.utils.logger import logger


_EST = pytz.timezone("US/Eastern")


class IBKRClient:
    """Async-compatible IBKR client wrapper with auto-reconnect."""

    def __init__(self, host: str = "", port: int = 0, client_id: int = 0):
        self._host = host
        self._port = port
        self._host = host or os.environ.get("IBKR_HOST", "127.0.0.1")
        self._port = port or int(os.environ.get("IBKR_PORT", "7496"))
        self._client_id = client_id or int(os.environ.get("IBKR_CLIENT_ID", "1"))
        self._ib: Optional[IB] = None
        self._connected = False
        self._retry_delays = [1, 2, 4, 8, 16, 30]  # exponential backoff capped at 30s

    @property
    def ib(self) -> Optional[IB]:
        return self._ib

    def is_connected(self) -> bool:
        return self._connected and self._ib is not None and self._ib.isConnected()

    def connect(self) -> bool:
        """
        Connect to TWS/IB Gateway. Retries automatically with exponential backoff.
        """
        self._ib = IB()
        for delay in self._retry_delays:
            try:
                logger.info(f"Connecting to IBKR at {self._host}:{self._port} clientId={self._client_id}")
                self._ib.connect(self._host, self._port, clientId=self._client_id)
                self._connected = True
                logger.info("Connected to IBKR successfully")
                return True
            except ConnectionError as e:
                logger.warning(f"Connection failed (retry in {delay}s): {e}")
                time.sleep(delay)
            except Exception as e:
                logger.warning(f"Connection failed (retry in {delay}s): {e}")
                time.sleep(delay)
        raise ConnectionError(
            f"Could not connect to TWS/IB Gateway at {self._host}:{self._port}. "
            "Please ensure TWS or IB Gateway is running and API connections are enabled."
        )

    def disconnect(self):
        if self._ib and self._ib.isConnected():
            self._ib.disconnect()
        self._connected = False
        logger.info("Disconnected from IBKR")

    def get_watchlists(self) -> List[WatchlistData]:
        """
        Retrieve watchlists from config yaml.
        Note: IBKR TWS API does not expose user-defined watchlists,
        so we use the config/watchlists.yaml file as the source of truth.
        """
        from src.config.loader import get_watchlists as get_config_wl
        wl_config = get_config_wl()
        results = []
        for wl in wl_config.watchlists:
            results.append(WatchlistData(name=wl.name, symbols=wl.symbols))
        logger.info(f"Loaded {len(results)} watchlists from config")
        return results

    def get_market_data_batch(self, symbols: List[str]) -> List[MarketSnapshot]:
        """
        Fetch market data snapshots for a batch of symbols.
        Returns list of MarketSnapshot in the same order.
        """
        self._ensure_connected()
        contracts = [Stock(sym, "SMART", "USD") for sym in symbols]
        snapshots = []

        for contract in contracts:
            try:
                md = self._ib.reqMktData(contract, "", False, False)
                util.sleep(0.1)  # brief yield for data to arrive
                snap = MarketSnapshot(
                    ticker=contract.symbol,
                    open=md.open if md.open else 0.0,
                    high=md.high if md.high else 0.0,
                    low=md.low if md.low else 0.0,
                    last=md.last if md.last else 0.0,
                    prev_close=md.close if md.close else 0.0,
                    volume=int(md.volume) if md.volume else 0,
                    timestamp=datetime.now(_EST),
                )
                snapshots.append(snap)
                self._ib.cancelMktData(contract)
            except Exception as e:
                logger.warning(f"Failed to get market data for {contract.symbol}: {e}")
                snapshots.append(MarketSnapshot(ticker=contract.symbol))

        return snapshots

    def get_news_for_symbol(self, symbol: str, max_items: int = 20) -> List[NewsItem]:
        """Fetch news headlines for a single symbol."""
        self._ensure_connected()
        contract = Stock(symbol, "SMART", "USD")
        try:
            providers = self._ib.reqNewsProviders()
            news_list = []
            for provider in providers:
                try:
                    headlines = self._ib.reqHistoricalNews(
                        contract.conId, provider.code, "", "", max_items
                    )
                    for h in headlines:
                        news_list.append(NewsItem(
                            title=h.headline,
                            url=f"ibkr://news/{h.articleId}",
                            source=provider.name,
                            published=datetime.fromtimestamp(h.time) if h.time else None,
                            summary=h.headline,
                        ))
                except Exception:
                    continue
            return news_list
        except Exception as e:
            logger.warning(f"News fetch failed for {symbol}: {e}")
            return []

    def get_analyst_ratings(self, symbol: str) -> List[RatingChange]:
        """Fetch analyst rating changes for a symbol."""
        self._ensure_connected()
        # IBKR provides analyst data through reqMktData with generic tick types
        # This is a simplified implementation
        contract = Stock(symbol, "SMART", "USD")
        try:
            md = self._ib.reqMktData(contract, "456", False, False)
            util.sleep(0.5)
            changes = []
            if md:
                changes.append(RatingChange(
                    ticker=symbol,
                    analyst="Consensus",
                    change_date=datetime.now(_EST),
                ))
            self._ib.cancelMktData(contract)
            return changes
        except Exception as e:
            logger.warning(f"Rating fetch failed for {symbol}: {e}")
            return []

    def _ensure_connected(self):
        if not self.is_connected():
            raise ConnectionError("Not connected to IBKR. Call connect() first.")
