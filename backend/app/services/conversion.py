"""Unit & purity converter (blueprint section 3.4)."""
from __future__ import annotations

from ..config import get_settings

TROY_OUNCE_G = 31.1034768
PURITY = {"24K": 0.999, "22K": 0.916, "18K": 0.750}


def inr_per_10g(usd_per_oz: float, usdinr: float, karat: str = "24K", *, duty_pct: float | None = None,
                gst_pct: float | None = None, premium_pct: float | None = None) -> float:
    s = get_settings()
    duty = s.import_duty_pct if duty_pct is None else duty_pct
    gst = s.gst_pct if gst_pct is None else gst_pct
    prem = s.local_premium_pct if premium_pct is None else premium_pct
    per_gram_usd = usd_per_oz / TROY_OUNCE_G
    landed = per_gram_usd * 10 * usdinr * (1 + duty / 100) * (1 + prem / 100) * (1 + gst / 100)
    return landed * PURITY[karat]


def all_rates(usd_per_oz: float, usdinr: float) -> dict[str, float]:
    return {k: round(inr_per_10g(usd_per_oz, usdinr, k), 2) for k in PURITY}


def assumptions() -> dict:
    s = get_settings()
    return {
        "troy_ounce_grams": TROY_OUNCE_G,
        "import_duty_pct": s.import_duty_pct,
        "gst_pct": s.gst_pct,
        "local_premium_pct": s.local_premium_pct,
        "purity": PURITY,
    }
