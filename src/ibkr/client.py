"""
M2: IBKR Client Portal Gateway Client — REST API.
Replaces ib_insync with Client Portal Web API (port 5000/5010).
Supports: watchlist reading, market data, news, analyst ratings.
"""
from __future__ import annotations
import os
import time
import json
import urllib3
from typing import List, Optional
from datetime import datetime
from pathlib import Path

import requests
import pytz

from src.ibkr.models import MarketSnapshot, WatchlistData, NewsItem, RatingChange
from src.config.loader import get_config, get_watchlists
from src.utils.logger import logger


# Disable SSL warnings for self-signed certs
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# IBKR Gateway market data field codes
# https://interactivebrokers.github.io/cpwebapi/endpoints
_MARKET_FIELDS = {
    "LAST_PRICE":      "31",    # Current last price
    "HIGH":            "70",    # Session high
    "LOW":             "71",    # Session low
    "OPEN":            "72",    # Session open
    "PREV_CLOSE":      "7295",  # Previous close
    "ANALYST_NAME":    "6508",  # Analyst/consensus name
    "ANALYST_RATING":  "6509",  # Analyst rating value
    "PRICE_TARGET":    "6550",  # Consensus price target
}

_EST = pytz.timezone("US/Eastern")

# Gateway base URL (Live: 5000, Paper: 5010)
_GATEWAY_HOST = os.environ.get("GATEWAY_HOST", "localhost")
_GATEWAY_PORT = os.environ.get("GATEWAY_PORT", "5000")
_GATEWAY_BASE = f"https://{_GATEWAY_HOST}:{_GATEWAY_PORT}/v1/api"


class IBKRClient:
    """Client Portal Gateway REST client — replaces ib_insync entirely."""

    def __init__(self):
        self._connected = False
        self._session: Optional[requests.Session] = None
        self._account_id: Optional[str] = None
        self._conid_cache: dict[str, int] = {}  # symbol → conid

    # ─── Connection lifecycle ───────────────────────────────

    def connect(self) -> bool:
        """Connect to Client Portal Gateway and verify authentication."""
        self._session = requests.Session()
        self._session.verify = False  # Gateway uses self-signed certs
        self._session.headers.update({"Content-Type": "application/json"})

        logger.info(f"Connecting to Client Portal Gateway at {_GATEWAY_BASE}")

        # Check auth status
        for attempt in range(3):
            try:
                resp = self._session.get(f"{_GATEWAY_BASE}/iserver/auth/status", timeout=10, verify=False)
                data = resp.json()
                if data.get("authenticated"):
                    self._connected = True
                    self._load_account_id()
                    logger.info("Connected to Client Portal Gateway (authenticated)")
                    return True
                elif data.get("connected"):
                    # Gateway is running but not logged in — user needs to auth
                    logger.warning("Gateway connected but not authenticated. "
                                   "Please log in via the browser at https://localhost:5000")
                    self._connected = False
                    return False
                else:
                    logger.warning(f"Auth attempt {attempt+1}/3: not ready yet")
            except requests.exceptions.ConnectionError:
                logger.warning(f"Cannot reach Gateway at {_GATEWAY_BASE} (attempt {attempt+1}/3)")
                if attempt < 2:
                    time.sleep(2)
            except Exception as e:
                logger.warning(f"Auth check failed: {e}")
                if attempt < 2:
                    time.sleep(2)

        raise ConnectionError(
            f"Cannot connect to Client Portal Gateway at {_GATEWAY_BASE}. "
            "Ensure the Gateway is running (java -jar bin/run.jar root/conf.yaml) "
            "and you have logged in via the browser."
        )

    def _load_account_id(self):
        """Fetch and cache the primary account ID."""
        try:
            resp = self._session.get(f"{_GATEWAY_BASE}/portfolio/accounts", timeout=10, verify=False)
            accounts = resp.json()
            if accounts and len(accounts) > 0:
                self._account_id = accounts[0].get("id") or accounts[0].get("accountId")
                logger.info(f"Account ID: {self._account_id}")
        except Exception as e:
            logger.warning(f"Failed to fetch account ID: {e}")

    def is_connected(self) -> bool:
        """Check if session is still authenticated."""
        if not self._session:
            return False
        try:
            resp = self._session.get(f"{_GATEWAY_BASE}/iserver/auth/status", timeout=5, verify=False)
            data = resp.json()
            self._connected = data.get("authenticated", False)
            return self._connected
        except Exception:
            self._connected = False
            return False

    def disconnect(self):
        """Log out from the Gateway."""
        if self._session:
            try:
                self._session.post(f"{_GATEWAY_BASE}/iserver/auth/logout", timeout=10, verify=False)
            except Exception:
                pass
            self._session.close()
        self._connected = False
        logger.info("Disconnected from Client Portal Gateway")

    # ─── Watchlist reading — NOW SUPPORTED! ─────────────────

    def get_watchlists(self) -> List[WatchlistData]:
        """
        Reads watchlists LIVE from Gateway via the correct endpoints:
        - GET /iserver/watchlists        -> list of all watchlists
        - GET /iserver/watchlist?id=XXX  -> symbols in one watchlist

        Returns list of WatchlistData (name + symbols).
        """
        if not self.is_connected():
            logger.warning("Not connected; falling back to config-based watchlists")
            return self._config_watchlists_fallback()

        try:
            # Step 1: Get all watchlists from /iserver/watchlists
            resp = self._session.get(
                f"{_GATEWAY_BASE}/iserver/watchlists",
                verify=False,
                timeout=15,
            )
            if resp.status_code != 200:
                logger.warning(f"Watchlist list endpoint returned {resp.status_code}")
                return self._config_watchlists_fallback()

            data = resp.json()
            # Response shape: {"data": {"user_lists": [...], "system_lists": [...]}}
            inner = data.get("data", data)
            user_lists = inner.get("user_lists", [])
            if not user_lists:
                logger.info("No user watchlists found in Gateway; falling back to config")
                return self._config_watchlists_fallback()

            logger.info(f"Found {len(user_lists)} watchlists via /iserver/watchlists")

            results = []
            for wl_entry in user_lists:
                wl_id = wl_entry.get("id")
                wl_name = wl_entry.get("name", f"WL_{wl_id}")
                # Step 2: Get symbols for this watchlist via /iserver/watchlist?id=XXX
                symbols = self._fetch_watchlist_symbols(wl_id)
                results.append(WatchlistData(name=wl_name, symbols=symbols))
                logger.info(f"Watchlist '{wl_name}': {len(symbols)} symbols")

            if results:
                logger.info(f"Loaded {len(results)} watchlists from Gateway API")
                return results

        except Exception as e:
            logger.warning(f"Gateway watchlist API failed: {e}")

        return self._config_watchlists_fallback()

    def _fetch_watchlist_symbols(self, wl_id: str) -> list[str]:
        """
        Fetch symbol list for one watchlist via GET /iserver/watchlist?id=XXX.
        Returns list of uppercase ticker strings.
        """
        try:
            resp = self._session.get(
                f"{_GATEWAY_BASE}/iserver/watchlist",
                params={"id": wl_id},
                verify=False,
                timeout=15,
            )
            if resp.status_code != 200 or not resp.text.strip():
                return []

            data = resp.json()
            # Response shape: {"data": {"instruments": [{"ticker": "NVDA", ...}, ...]}}
            inner = data.get("data", data)
            instruments = inner.get("instruments", [])
            symbols = [
                inst.get("ticker", "").upper()
                for inst in instruments
                if inst.get("ticker")
            ]
            return symbols
        except Exception as e:
            logger.warning(f"Failed to fetch symbols for watchlist {wl_id}: {e}")
            return []

    def _config_watchlists_fallback(self) -> List[WatchlistData]:
        """Fallback: read watchlists from config/watchlists.yaml."""
        from src.config.loader import get_watchlists as cfg_get_wl
        config_wls = cfg_get_wl()
        return [
            WatchlistData(name=wl.name, symbols=wl.symbols)
            for wl in config_wls.watchlists
        ]

    def _resolve_conids(self, symbols: List[str]) -> dict[str, int]:
        """Batch resolve symbols to conids in a single request.
        IBKR Gateway supports comma-separated symbols in secdef/search.
        """
        need_resolve = [s for s in symbols if s.upper() not in self._conid_cache]
        if not need_resolve:
            return {s.upper(): self._conid_cache[s.upper()] for s in symbols if s.upper() in self._conid_cache}

        try:
            # Single batch request with comma-separated symbols
            resp = self._session.post(
                f"{_GATEWAY_BASE}/iserver/secdef/search",
                json={"symbol": ",".join(need_resolve), "name": True, "secType": "STK"},
                verify=False,
                timeout=15,
            )
            result = resp.json()
            items = result if isinstance(result, list) else result.get("data", [])
            for item in items:
                sym = item.get("symbol", "").upper()
                conid = item.get("conid")
                if sym and conid:
                    self._conid_cache[sym] = int(conid)
        except Exception as e:
            logger.warning(f"Batch conid resolution failed, falling back to serial: {e}")
            for sym in need_resolve:
                try:
                    resp = self._session.post(
                        f"{_GATEWAY_BASE}/iserver/secdef/search",
                        json={"symbol": sym, "name": True, "secType": "STK"},
                        verify=False,
                        timeout=10,
                    )
                    result = resp.json()
                    items = result if isinstance(result, list) else result.get("data", [])
                    if items:
                        conid = items[0].get("conid")
                        if conid:
                            self._conid_cache[sym.upper()] = int(conid)
                except Exception:
                    continue

        return {s: c for s, c in self._conid_cache.items() if s.upper() in [x.upper() for x in symbols]}

    # ─── Market Data ────────────────────────────────────────

    def get_market_data_batch(self, symbols: List[str]) -> List[MarketSnapshot]:
        """Fetch market data snapshots via Gateway REST API.
        Only requests the 3 fields needed for volatility monitoring:
        OPEN, LAST_PRICE, PREV_CLOSE.
        """
        if not self.is_connected():
            raise ConnectionError("Not connected to Client Portal Gateway")

        # Resolve conids
        conid_map = self._resolve_conids(symbols)
        conids = [c for c in conid_map.values() if c]

        if not conids:
            logger.warning("No conids resolved; returning empty snapshots")
            return [MarketSnapshot(ticker=sym) for sym in symbols]

        # Only request: Open, Last Price, Prev Close
        fields = [
            _MARKET_FIELDS["OPEN"],
            _MARKET_FIELDS["LAST_PRICE"],
            _MARKET_FIELDS["PREV_CLOSE"],
        ]
        try:
            resp = self._session.post(
                f"{_GATEWAY_BASE}/iserver/marketdata/snapshot",
                json={"conids": conids, "fields": fields},
                timeout=15,
            )
            raw = resp.json()
        except Exception as e:
            logger.warning(f"Market data request failed: {e}")
            return [MarketSnapshot(ticker=sym) for sym in symbols]

        # Map conid back to symbol and build snapshots
        conid_to_sym = {int(c): s for s, c in conid_map.items()}
        snapshots = []
        for item in raw if isinstance(raw, list) else []:
            conid_raw = item.get("conid", 0) or item.get("conidEx", "")
            conid = int(conid_raw) if conid_raw else 0
            sym = conid_to_sym.get(conid, "") or ""
            if not sym:
                continue

            open_val = float(item.get(_MARKET_FIELDS["OPEN"], 0) or 0)
            snap = MarketSnapshot(
                ticker=sym,
                open=open_val if open_val != 0 else float(item.get(_MARKET_FIELDS["LAST_PRICE"], 0) or 0),
                last=float(item.get(_MARKET_FIELDS["LAST_PRICE"], 0) or 0),
                prev_close=float(item.get(_MARKET_FIELDS["PREV_CLOSE"], 0) or 0),
                timestamp=datetime.now(_EST),
            )
            snapshots.append(snap)

        # Fill missing symbols with empty snapshots
        resolved_set = {s.ticker for s in snapshots}
        for sym in symbols:
            if sym.upper() not in {s.upper() for s in resolved_set}:
                snapshots.append(MarketSnapshot(ticker=sym))

        return snapshots

    # ─── News ───────────────────────────────────────────────

    def get_news_for_symbol(self, symbol: str, max_items: int = 20) -> List[NewsItem]:
        """Fetch news headlines via Gateway REST API."""
        if not self.is_connected():
            return []

        try:
            resp = self._session.get(
                f"{_GATEWAY_BASE}/iserver/news",
                verify=False,
                params={"symbol": symbol, "max": max_items},
                timeout=15,
            )
            data = resp.json()
            news_list = []
            items = data.get("news", []) or data.get("items", []) or (data if isinstance(data, list) else [])
            for item in items[:max_items]:
                news_list.append(NewsItem(
                    title=item.get("title", ""),
                    url=item.get("url", item.get("link", "")),
                    source=item.get("source", item.get("provider", "IBKR")),
                    published=datetime.fromtimestamp(item["time"] / 1000, tz=_EST) if item.get("time") else None,
                    summary=item.get("body", item.get("summary", "")),
                ))
            return news_list
        except Exception as e:
            logger.warning(f"News fetch failed for {symbol}: {e}")
            return []

    # ─── Analyst Ratings ────────────────────────────────────

    def get_analyst_ratings(self, symbol: str) -> List[RatingChange]:
        """Fetch analyst rating changes via Gateway REST API (simplified)."""
        if not self.is_connected():
            return []

        try:
            conid_map = self._resolve_conids([symbol])
            conid = conid_map.get(symbol.upper())
            if not conid:
                return []

            # Use market data with analyst-specific fields
            resp = self._session.post(
                f"{_GATEWAY_BASE}/iserver/marketdata/snapshot",
                json={"conids": [conid], "fields": [
                    _MARKET_FIELDS["ANALYST_NAME"],
                    _MARKET_FIELDS["ANALYST_RATING"],
                    _MARKET_FIELDS["PRICE_TARGET"],
                    "6551",
                ]},
                timeout=10,
            )
            raw = resp.json()
            item = raw[0] if isinstance(raw, list) and len(raw) > 0 else raw

            # Parse analyst fields (field codes from IBKR API docs)
            changes = []
            rating_text = item.get(_MARKET_FIELDS["ANALYST_RATING"], "")
            target_text = item.get(_MARKET_FIELDS["PRICE_TARGET"], "")

            if rating_text or target_text:
                changes.append(RatingChange(
                    ticker=symbol,
                    analyst=item.get(_MARKET_FIELDS["ANALYST_NAME"], "Consensus"),
                    old_rating=item.get("6508_old", ""),
                    new_rating=rating_text,
                    old_target=float(item.get("6550_old", 0) or 0),
                    new_target=float(item.get("6550", 0) or 0),
                    change_date=datetime.now(_EST),
                ))

            return changes
        except Exception as e:
            logger.warning(f"Rating fetch failed for {symbol}: {e}")
            return []

    def _ensure_connected(self):
        """Raises if not connected."""
        if not self.is_connected():
            raise ConnectionError("Not connected to Client Portal Gateway. Call connect() first.")
