"""Live spot worker (blueprint section 3.4).

A single background task produces ticks — either by polling Yahoo Finance or
by simulating micro-moves around the last close — then:
  * caches the latest snapshot (served by GET /api/v1/prices/live)
  * fans ticks out to WebSocket clients
  * rolls ticks into 1-minute and 1-hour OHLC bars
  * evaluates every ACTIVE price alert on each tick

Simulated ticks over real history are display-only: they are never stored as
bars and never trigger an alert.
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select

from ..cache import cache
from ..config import get_settings
from ..data.ingest import current_source
from ..db import session_scope
from ..market_clock import last_settled_session, market_open, session_date
from ..models import MarketPrice, PriceAlert, User
from . import conversion
from .broadcaster import broadcaster
from .notifications import send_email

log = logging.getLogger("assay.ticker")
SYMBOLS = ("XAUUSD", "USDINR", "XAGUSD", "DXY")
VOL_PER_TICK = {"XAUUSD": 0.00022, "USDINR": 0.00004, "XAGUSD": 0.0004, "DXY": 0.00006}
_mailer = ThreadPoolExecutor(max_workers=2, thread_name_prefix="assay-mail")


class Ticker:
    def __init__(self) -> None:
        self.prices: dict[str, float] = {}
        self.closes: dict[str, list[tuple[date, float]]] = {}  # newest first, up to two
        self.data_source = "none"
        self.session: date | None = None
        self.day_high = 0.0
        self.day_low = math.inf
        self.history: deque[tuple[float, float]] = deque(maxlen=240)
        self.last_tick_at: datetime | None = None
        self.bar_1m: dict | None = None
        self.alerts: list[dict] = []
        self.alerts_loaded_at = 0.0
        self.source = "simulated"
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    # ------------------------------------------------------------------ lifecycle
    def load_reference(self) -> bool:
        with session_scope() as db:
            source = current_source(db)
            if source != self.data_source:  # history was replaced; old prices mean nothing now
                self.data_source = source
                self.prices, self.closes, self.bar_1m, self.session = {}, {}, None, None
                self.history.clear()
            for sym in SYMBOLS:
                rows = db.scalars(
                    select(MarketPrice).where(MarketPrice.symbol == sym, MarketPrice.interval == "1d")
                    .order_by(MarketPrice.time.desc()).limit(2)
                ).all()
                if not rows:
                    continue
                self.closes[sym] = [(r.time.date(), r.close) for r in rows]
                self.prices.setdefault(sym, rows[0].close)
        return "XAUUSD" in self.prices

    @property
    def mode(self) -> str:
        """Effective live mode: "auto" follows the history, so real data gets real quotes."""
        configured = get_settings().live_mode
        if configured != "auto":
            return configured
        return "yfinance" if self.data_source == "yfinance" else "simulated"

    @property
    def trusted(self) -> bool:
        """Ticks may be stored and alerted on only if they match the history they extend."""
        return (self.source == "yfinance") == (self.data_source == "yfinance")

    @staticmethod
    def _display_session() -> date:
        return session_date() if market_open() else last_settled_session()

    def prev_close(self, sym: str) -> float | None:
        """Close of the session before the one on screen."""
        rows = self.closes.get(sym)
        if not rows:
            return None
        if rows[0][0] < self._display_session() or len(rows) == 1:
            return rows[0][1]
        return rows[1][1]

    def start(self) -> None:
        if self._task is None:
            self._stop.clear()
            self._task = asyncio.create_task(self._run(), name="assay-ticker")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None

    async def _run(self) -> None:
        s = get_settings()
        while not self._stop.is_set():
            try:
                if not self.prices and not await asyncio.to_thread(self.load_reference):
                    await asyncio.sleep(2)
                    continue
                if self.mode == "yfinance":
                    # A failed poll is not a tick: freshness must show the feed is stale.
                    if await asyncio.to_thread(self._poll_yahoo):
                        await self._on_tick()
                    await asyncio.sleep(s.poll_seconds)
                else:
                    self._simulate()
                    await self._on_tick()
                    await asyncio.sleep(s.tick_seconds)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("ticker iteration failed")
                await asyncio.sleep(5)

    # ------------------------------------------------------------------ sources
    def _simulate(self) -> None:
        self.source = "simulated"
        for sym in SYMBOLS:
            if sym not in self.prices:
                continue
            p = self.prices[sym]
            a = self.closes[sym][0][1] if self.closes.get(sym) else p
            pull = 0.02 * math.log(a / p)  # mean-revert so the tape never drifts far
            self.prices[sym] = p * math.exp(pull + random.gauss(0, VOL_PER_TICK[sym]))

    def _poll_yahoo(self) -> bool:
        """Refresh quotes. True when gold itself was updated."""
        from ..data.sources import YAHOO_TICKERS, yahoo_last_price

        gold_updated = False
        for sym in SYMBOLS:
            try:
                self.prices[sym] = yahoo_last_price(YAHOO_TICKERS[sym])
                gold_updated = gold_updated or sym == "XAUUSD"
            except Exception as exc:  # noqa: BLE001
                log.warning("live poll %s failed: %s", sym, exc)
        if gold_updated:
            self.source = "yfinance"
        return gold_updated

    # ------------------------------------------------------------------ tick handling
    def snapshot(self) -> dict:
        g, fx = self.prices.get("XAUUSD"), self.prices.get("USDINR")
        if not g or not fx:
            return {}
        def chg(sym: str) -> float | None:
            pc = self.prev_close(sym)
            return round((self.prices[sym] / pc - 1) * 100, 4) if pc and sym in self.prices else None
        rates = conversion.all_rates(g, fx)
        prev_gold = self.prev_close("XAUUSD") or g
        prev_rates = conversion.all_rates(prev_gold, self.prev_close("USDINR") or fx)
        return {
            "type": "tick",
            "ts": (self.last_tick_at or datetime.now(timezone.utc)).isoformat(),
            "source": self.source,
            "data_source": self.data_source,
            "alerts_active": self.trusted,
            "assumptions": conversion.assumptions(),
            "market_open": market_open(),
            "xauusd": round(g, 2),
            "usdinr": round(fx, 4),
            "xagusd": round(self.prices.get("XAGUSD", 0), 3),
            "dxy": round(self.prices.get("DXY", 0), 3),
            "change_24h_pct": chg("XAUUSD"),
            "usdinr_change_pct": chg("USDINR"),
            "xagusd_change_pct": chg("XAGUSD"),
            "dxy_change_pct": chg("DXY"),
            "prev_close": round(prev_gold, 2),
            "day_high": round(self.day_high, 2) if self.day_high else None,
            "day_low": round(self.day_low, 2) if math.isfinite(self.day_low) else None,
            "inr_per_10g": rates,
            "inr_change_pct": {k: round((rates[k] / prev_rates[k] - 1) * 100, 4) for k in rates},
            "spark": [round(p, 2) for _, p in list(self.history)[-120:]],
        }

    async def _on_tick(self) -> None:
        now = datetime.now(timezone.utc)
        self.last_tick_at = now
        g = self.prices["XAUUSD"]
        session = self._display_session()
        if session != self.session:
            self.session, self.day_high, self.day_low = session, 0.0, math.inf
        self.day_high = max(self.day_high, g)
        self.day_low = min(self.day_low, g)
        self.history.append((now.timestamp(), g))
        snap = self.snapshot()
        cache.set_json("spot:latest", snap, ttl=None)
        broadcaster.publish(snap)
        if not self.trusted:
            return
        if market_open(now):
            await asyncio.to_thread(self._roll_bars, now, g)
        await asyncio.to_thread(self._evaluate_alerts, snap)

    def _roll_bars(self, now: datetime, price: float) -> None:
        minute = now.replace(second=0, microsecond=0)
        b = self.bar_1m
        if b and b["time"] == minute:
            b["high"], b["low"], b["close"] = max(b["high"], price), min(b["low"], price), price
            return
        if b:  # minute rolled — persist the finished bar and fold it into the hour bar
            with session_scope() as db:
                db.merge(MarketPrice(symbol="XAUUSD", interval="1m", volume=0.0, **b))
                hour = b["time"].replace(minute=0)
                hb = db.get(MarketPrice, ("XAUUSD", "1h", hour))
                if hb is None:
                    db.add(MarketPrice(symbol="XAUUSD", interval="1h", time=hour, open=b["open"],
                                       high=b["high"], low=b["low"], close=b["close"], volume=0.0))
                else:
                    hb.high, hb.low, hb.close = max(hb.high, b["high"]), min(hb.low, b["low"]), b["close"]
                db.execute(delete(MarketPrice).where(
                    MarketPrice.symbol == "XAUUSD", MarketPrice.interval == "1m",
                    MarketPrice.time < now - timedelta(days=3)))
        self.bar_1m = {"time": minute, "open": price, "high": price, "low": price, "close": price}

    # ------------------------------------------------------------------ alerts
    def refresh_alerts(self) -> None:
        self.alerts_loaded_at = 0.0

    def _evaluate_alerts(self, snap: dict) -> None:
        if time.time() - self.alerts_loaded_at > 15:
            with session_scope() as db:
                self.alerts = [
                    {"id": a.id, "user_id": a.user_id, "symbol": a.symbol, "condition": a.condition,
                     "target": a.target_value}
                    for a in db.scalars(select(PriceAlert).where(PriceAlert.status == "ACTIVE"))
                ]
            self.alerts_loaded_at = time.time()
        if not self.alerts:
            return
        values = {"XAUUSD": snap["xauusd"], "XAU24K": snap["inr_per_10g"]["24K"],
                  "XAU22K": snap["inr_per_10g"]["22K"], "XAU18K": snap["inr_per_10g"]["18K"]}
        fired = [a for a in self.alerts if (v := values.get(a["symbol"])) is not None and (
            (a["condition"] == "ABOVE" and v >= a["target"]) or (a["condition"] == "BELOW" and v <= a["target"]))]
        if not fired:
            return
        outbox: list[tuple[str, str, dict]] = []  # sent only once the change is committed
        with session_scope() as db:
            for a in fired:
                row = db.get(PriceAlert, a["id"])
                if not row or row.status != "ACTIVE":
                    continue
                price = values[a["symbol"]]
                row.status, row.triggered_at, row.triggered_price = "TRIGGERED", datetime.now(timezone.utc), price
                user = db.get(User, row.user_id)
                label = "XAU/USD per oz" if row.symbol == "XAUUSD" else f"{row.symbol[3:]} gold per 10g"
                cur = "$" if row.symbol == "XAUUSD" else "₹"
                msg = f"{label} is {cur}{price:,.2f}, {row.condition.lower()} your {cur}{row.target_value:,.2f} target."
                outbox.append((row.user_id, user.email if user else "", {
                    "type": "alert", "alert_id": row.id, "message": msg, "price": price,
                    "ts": row.triggered_at.isoformat()}))
        for user_id, email, event in outbox:
            broadcaster.publish(event, user_id=user_id)
            if email:  # off the tick path: a slow mail provider must not stall prices
                _mailer.submit(send_email, email, "Your gold price alert triggered", f"<p>{event['message']}</p>")
        self.alerts = [a for a in self.alerts if a not in fired]


ticker = Ticker()
