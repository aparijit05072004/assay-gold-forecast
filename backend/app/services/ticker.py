"""Live spot worker (blueprint section 3.4).

A single background task produces ticks — either by polling Yahoo Finance or
by simulating micro-moves around the last close — then:
  * caches the latest snapshot (served by GET /api/v1/prices/live)
  * fans ticks out to WebSocket clients
  * rolls ticks into 1-minute and 1-hour OHLC bars
  * evaluates every ACTIVE price alert on each tick
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from collections import deque
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from ..cache import cache
from ..config import get_settings
from ..db import session_scope
from ..models import MarketPrice, PriceAlert, User
from . import conversion
from .broadcaster import broadcaster
from .notifications import send_email

log = logging.getLogger("assay.ticker")
SYMBOLS = ("XAUUSD", "USDINR", "XAGUSD", "DXY")
VOL_PER_TICK = {"XAUUSD": 0.00022, "USDINR": 0.00004, "XAGUSD": 0.0004, "DXY": 0.00006}


def market_open(now: datetime | None = None) -> bool:
    """COMEX gold trades Sun 23:00 – Fri 22:00 UTC with a daily 22:00–23:00 UTC break."""
    now = now or datetime.now(timezone.utc)
    wd, h = now.weekday(), now.hour
    if wd == 5 or (wd == 6 and h < 23) or (wd == 4 and h >= 22):
        return False
    return h != 22


class Ticker:
    def __init__(self) -> None:
        self.prices: dict[str, float] = {}
        self.prev_close: dict[str, float] = {}
        self.anchor: dict[str, float] = {}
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
            for sym in SYMBOLS:
                rows = db.scalars(
                    select(MarketPrice).where(MarketPrice.symbol == sym, MarketPrice.interval == "1d")
                    .order_by(MarketPrice.time.desc()).limit(2)
                ).all()
                if not rows:
                    continue
                last = rows[0]
                self.anchor[sym] = last.close
                self.prev_close[sym] = rows[1].close if len(rows) > 1 else last.close
                self.prices.setdefault(sym, last.close)
        return "XAUUSD" in self.prices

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
                if s.live_mode == "yfinance":
                    await asyncio.to_thread(self._poll_yahoo)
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
            p, a = self.prices[sym], self.anchor.get(sym, self.prices[sym])
            pull = 0.02 * math.log(a / p)  # mean-revert so the tape never drifts far
            self.prices[sym] = p * math.exp(pull + random.gauss(0, VOL_PER_TICK[sym]))

    def _poll_yahoo(self) -> None:
        from ..data.sources import YAHOO_TICKERS, yahoo_last_price

        for sym in ("XAUUSD", "USDINR", "XAGUSD", "DXY"):
            try:
                self.prices[sym] = yahoo_last_price(YAHOO_TICKERS[sym])
                self.source = "yfinance"
            except Exception as exc:  # noqa: BLE001
                log.warning("live poll %s failed: %s", sym, exc)

    # ------------------------------------------------------------------ tick handling
    def snapshot(self) -> dict:
        g, fx = self.prices.get("XAUUSD"), self.prices.get("USDINR")
        if not g or not fx:
            return {}
        def chg(sym: str) -> float | None:
            pc = self.prev_close.get(sym)
            return round((self.prices[sym] / pc - 1) * 100, 4) if pc and sym in self.prices else None
        rates = conversion.all_rates(g, fx)
        prev_rates = conversion.all_rates(self.prev_close.get("XAUUSD", g), self.prev_close.get("USDINR", fx))
        return {
            "type": "tick",
            "ts": (self.last_tick_at or datetime.now(timezone.utc)).isoformat(),
            "source": self.source,
            "market_open": market_open(),
            "xauusd": round(g, 2),
            "usdinr": round(fx, 4),
            "xagusd": round(self.prices.get("XAGUSD", 0), 3),
            "dxy": round(self.prices.get("DXY", 0), 3),
            "change_24h_pct": chg("XAUUSD"),
            "usdinr_change_pct": chg("USDINR"),
            "xagusd_change_pct": chg("XAGUSD"),
            "dxy_change_pct": chg("DXY"),
            "prev_close": round(self.prev_close.get("XAUUSD", g), 2),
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
        self.day_high = max(self.day_high, g)
        self.day_low = min(self.day_low, g)
        self.history.append((now.timestamp(), g))
        snap = self.snapshot()
        cache.set_json("spot:latest", snap, ttl=None)
        broadcaster.publish(snap)
        if cache.kind == "redis":
            try:
                cache.backend.r.publish("assay:ticks", __import__("json").dumps(snap))
            except Exception:  # noqa: BLE001
                pass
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
                broadcaster.publish({"type": "alert", "user_id": row.user_id, "alert_id": row.id, "message": msg,
                                     "price": price, "ts": row.triggered_at.isoformat()})
                if user:
                    send_email(user.email, "Your gold price alert triggered", f"<p>{msg}</p>")
        self.alerts = [a for a in self.alerts if a not in fired]


ticker = Ticker()
