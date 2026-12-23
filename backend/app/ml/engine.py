"""Hybrid quantile forecasting engine (blueprint section 3.3).

Per horizon (1D / 7D / 30D):
  * LightGBM quantile regressors for P10 / P50 / P90 of the forward log return
  * a statistical baseline (random walk with drift + empirical volatility bands)
  * a blend of the two, weighted by inverse walk-forward MAE; LightGBM gets no
    weight at a horizon where it has not beaten the baseline
  * conformalized quantile regression (CQR) that aims the blended P10–P90 band
    at 80% coverage, calibrated on earlier out-of-sample forecasts
  * TreeSHAP contributions (LightGBM `pred_contrib`) for driver explainability

Validation is strictly expanding-window walk-forward with a purge gap equal
to the horizon — never random K-fold.
"""
from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ..config import ARTIFACT_DIR
from .features import build_dataset, group_of

log = logging.getLogger("assay.ml")
QUANTILES = (0.1, 0.5, 0.9)
NOMINAL_COVERAGE = 0.8
NUM_BOOST_ROUND = 260
MIN_TRAIN_ROWS = 500
MIN_CALIBRATION_ROWS = 60
LGB_PARAMS = dict(
    learning_rate=0.03,
    num_leaves=15,
    min_data_in_leaf=40,
    bagging_fraction=0.8,
    bagging_freq=1,
    feature_fraction=0.8,
    lambda_l2=1.0,
    verbosity=-1,
    num_threads=2,
)


def purge_rows(horizon_days: int) -> int:
    """Trading rows whose targets overlap the test window and must be dropped."""
    return int(math.ceil(horizon_days * 5 / 7)) + 1


def fit_quantiles(X: pd.DataFrame, y: pd.Series, seed: int = 42) -> dict[float, lgb.Booster]:
    models = {}
    for q in QUANTILES:
        params = {"objective": "quantile", "alpha": q, "seed": seed, **LGB_PARAMS}
        models[q] = lgb.train(params, lgb.Dataset(X, y, free_raw_data=True), num_boost_round=NUM_BOOST_ROUND)
    return models


def baseline_quantiles(y_hist: pd.Series, horizon_days: int) -> tuple[float, float, float]:
    """Random walk with drift; band from the empirical forward-return distribution."""
    recent = y_hist.dropna().tail(504)
    if len(recent) < 30:
        return 0.0, 0.0, 0.0
    drift = float(recent.mean()) * 0.5  # shrink drift toward zero
    lo, hi = np.quantile(recent - recent.mean(), [0.1, 0.9])
    return drift + float(lo), drift, drift + float(hi)


def blend(model_q: np.ndarray, base_q: np.ndarray, weight: float, margin: float) -> tuple[float, float, float]:
    """Served (low, median, high) log returns from the two sets of quantiles."""
    lo, mid, hi = weight * np.asarray(model_q) + (1 - weight) * np.asarray(base_q)
    return min(lo - margin, mid), mid, max(hi + margin, mid)


# --------------------------------------------------------------------------- metrics
def price_metrics(base: np.ndarray, actual_lr: np.ndarray, pred_lr: np.ndarray,
                  lo_lr: np.ndarray | None = None, hi_lr: np.ndarray | None = None) -> dict:
    actual = base * np.exp(actual_lr)
    pred = base * np.exp(pred_lr)
    err = pred - actual
    out = {
        "n": int(len(actual)),
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "mape": float(np.mean(np.abs(err) / actual) * 100),
        "directional_accuracy": float(np.mean(np.sign(pred_lr) == np.sign(actual_lr)) * 100),
    }
    if lo_lr is not None and hi_lr is not None:
        out["coverage_p10_p90"] = float(np.mean((actual_lr >= lo_lr) & (actual_lr <= hi_lr)) * 100)
        out["avg_band_width_pct"] = float(np.mean(np.exp(hi_lr) - np.exp(lo_lr)) * 100)
    return out


# --------------------------------------------------------------------------- walk-forward
@dataclass
class WalkForwardResult:
    horizon_days: int
    oos: pd.DataFrame  # index=date: base, y, q10, q50, q90, b10, b50, b90, ens50, lo, hi, target_date
    metrics_model: dict
    metrics_baseline: dict
    metrics_ensemble: dict
    weight_model: float
    conformal_qhat: float
    seconds: float
    folds: int = 0


def blend_weight(err_model: np.ndarray, err_base: np.ndarray) -> float:
    """Share given to LightGBM: inverse error, or nothing if it has not beaten the baseline."""
    mae_m, mae_b = float(np.mean(err_model)), float(np.mean(err_base))
    return 0.0 if mae_m >= mae_b else (1 / mae_m) / (1 / mae_m + 1 / mae_b)


def conformal_margin(model_q: np.ndarray, base_q: np.ndarray, y: np.ndarray, weight: float, horizon_days: int) -> float:
    """CQR correction for the blended band.

    Forecasts made on consecutive days share most of their target window, so the level
    is raised using the number of non-overlapping outcomes rather than the row count.
    """
    band = weight * model_q + (1 - weight) * base_q
    scores = np.maximum(band[:, 0] - y, y - band[:, 2])
    independent = len(y) / max(1.0, horizon_days * 5 / 7)
    return float(np.quantile(scores, min(1.0, NOMINAL_COVERAGE * (1 + 1 / independent))))


def walk_forward(df: pd.DataFrame, horizon_days: int, test_days: int, step: int,
                 calibration_days: int = 0) -> WalkForwardResult:
    """Expanding-window backtest.

    The first `calibration_days` out-of-sample rows only feed the blend weight and the band
    correction. Metrics and the ledger use the `test_days` rows after them.
    """
    t0 = time.time()
    X, y, tpos = build_dataset(df, horizon_days)
    known = y.notna()
    Xk, yk = X[known], y[known]
    n = len(Xk)
    purge = purge_rows(horizon_days)
    test_start = n - test_days
    start = max(test_start - calibration_days, MIN_TRAIN_ROWS + purge)
    if test_start - start < MIN_CALIBRATION_ROWS + purge:
        raise RuntimeError(f"Not enough price history to backtest the {horizon_days}-day horizon "
                           f"({n} usable days). Increase HISTORY_YEARS.")
    records = []
    folds = 0
    s = start
    while s < n:
        # Calibration rows matter in bulk, so they are refitted half as often.
        e = min(s + 2 * step, test_start) if s < test_start else min(s + step, n)
        train_end = s - purge
        models = fit_quantiles(Xk.iloc[:train_end], yk.iloc[:train_end])
        b10, b50, b90 = baseline_quantiles(yk.iloc[:train_end], horizon_days)
        Xt = Xk.iloc[s:e]
        preds = {q: m.predict(Xt) for q, m in models.items()}
        for i, d in enumerate(Xt.index):
            q = sorted([preds[0.1][i], preds[0.5][i], preds[0.9][i]])
            records.append({
                "date": d, "base": float(df.loc[d, "close"]), "y": float(yk.loc[d]),
                "q10": q[0], "q50": q[1], "q90": q[2], "b10": b10, "b50": b50, "b90": b90,
                "target_date": df.index[int(tpos.loc[d])],
            })
        folds += 1
        s = e
    oos = pd.DataFrame(records).set_index("date")

    model_q = oos[["q10", "q50", "q90"]].to_numpy()
    base_q = oos[["b10", "b50", "b90"]].to_numpy()
    ya = oos["y"].to_numpy()
    err_m, err_b = np.abs(model_q[:, 1] - ya), np.abs(base_q[:, 1] - ya)

    # Each reported row uses only outcomes already known when it was made.
    first = test_start - start
    served = np.empty((len(oos) - first, 3))
    for k, i in enumerate(range(first, len(oos))):
        seen = i - purge
        w = blend_weight(err_m[:seen], err_b[:seen])
        margin = conformal_margin(model_q[:seen], base_q[:seen], ya[:seen], w, horizon_days)
        served[k] = blend(model_q[i], base_q[i], w, margin)
    weight = blend_weight(err_m, err_b)
    margin = conformal_margin(model_q, base_q, ya, weight, horizon_days)

    oos = oos.iloc[first:].copy()
    oos["lo"], oos["ens50"], oos["hi"] = served.T
    base, yt = oos["base"].to_numpy(), oos["y"].to_numpy()
    m_model = price_metrics(base, yt, oos["q50"].to_numpy(), oos["q10"].to_numpy(), oos["q90"].to_numpy())
    m_base = price_metrics(base, yt, oos["b50"].to_numpy(), oos["b10"].to_numpy(), oos["b90"].to_numpy())
    m_ens = price_metrics(base, yt, served[:, 1], served[:, 0], served[:, 2])
    m_ens["no_change_mae"] = float(np.mean(base * np.abs(np.expm1(yt))))
    return WalkForwardResult(horizon_days, oos, m_model, m_base, m_ens, weight, margin,
                             round(time.time() - t0, 2), folds)


# --------------------------------------------------------------------------- production models
@dataclass
class HorizonModel:
    horizon_days: int
    models: dict[float, lgb.Booster]
    feature_names: list[str]
    weight_model: float
    conformal_qhat: float
    baseline: tuple[float, float, float]
    version: str

    def predict(self, X_row: pd.DataFrame) -> dict:
        Xr = X_row[self.feature_names]
        q = sorted(float(self.models[a].predict(Xr)[0]) for a in QUANTILES)
        lo, p50, hi = map(float, blend(q, self.baseline, self.weight_model, self.conformal_qhat))
        contrib = self.models[0.5].predict(Xr, pred_contrib=True)[0]
        return {"lr_p10": lo, "lr_p50": p50, "lr_p90": hi, "contrib": contrib}


def train_production(df: pd.DataFrame, horizon_days: int, wf: WalkForwardResult, version: str) -> tuple[HorizonModel, Path]:
    X, y, _ = build_dataset(df, horizon_days)
    known = y.notna()
    models = fit_quantiles(X[known], y[known])
    baseline = baseline_quantiles(y[known], horizon_days)
    out_dir = ARTIFACT_DIR / "models" / version
    out_dir.mkdir(parents=True, exist_ok=True)
    boosters = {}
    for q, m in models.items():
        path = out_dir / f"h{horizon_days}_q{int(q * 100)}.txt"
        m.save_model(str(path))
        boosters[q] = lgb.Booster(model_file=str(path))
    meta = {
        "horizon_days": horizon_days, "feature_names": list(X.columns), "weight_model": wf.weight_model,
        "conformal_qhat": wf.conformal_qhat, "baseline": baseline, "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(), "train_rows": int(known.sum()),
        "params": LGB_PARAMS | {"num_boost_round": NUM_BOOST_ROUND},
    }
    meta_path = out_dir / f"h{horizon_days}_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2))
    hm = HorizonModel(horizon_days, boosters, list(X.columns), wf.weight_model, wf.conformal_qhat, baseline, version)
    return hm, out_dir


def load_horizon_model(artifact_dir: str | Path, horizon_days: int) -> HorizonModel:
    d = Path(artifact_dir)
    meta = json.loads((d / f"h{horizon_days}_meta.json").read_text())
    boosters = {q: lgb.Booster(model_file=str(d / f"h{horizon_days}_q{int(q * 100)}.txt")) for q in QUANTILES}
    return HorizonModel(horizon_days, boosters, meta["feature_names"], meta["weight_model"],
                        meta["conformal_qhat"], tuple(meta["baseline"]), meta["version"])


# --------------------------------------------------------------------------- explainability
def describe_feature(name: str, value: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    pct = lambda v: f"{v * 100:+.2f}%"  # noqa: E731
    if name.startswith(("ret_", "dxy_", "usdinr_", "xag_", "wti_", "spx_")):
        span = name.rsplit("_", 1)[-1]
        return f"{pct(value)} over {span}d"
    if name.startswith(("sma_", "ema_")):
        return f"price {pct(value)} vs {name.split('_')[1]}-day average"
    if name.startswith("us10y_chg") or name.startswith("real_yield_chg") or name.startswith("fedrate_chg"):
        return f"{value * 100:+.0f} bp"
    if name in ("us10y_level", "real_yield", "fedrate_level", "cpi_yoy"):
        return f"{value:.2f}%"
    if name == "rsi_14":
        return f"RSI {value:.0f}"
    if name.startswith("vol_"):
        return f"{name.split('_')[1]}d daily volatility {value * 100:.2f}%"
    if name == "atr_14":
        return f"ATR {value * 100:.2f}% of price"
    if name == "bb_width":
        return f"Bollinger width {value * 100:.1f}%"
    if name == "bb_pos":
        return f"{value:+.2f}σ inside Bollinger band"
    if name.startswith("macd"):
        return f"MACD {value * 100:+.2f}%"
    if name == "range_pos_20":
        return f"{value * 100:.0f}% of 20-day range"
    if name == "gsr_z_63":
        return f"gold/silver ratio z {value:+.2f}"
    if name in ("festive_window", "wedding_season"):
        return "in season" if value >= 1 else "off season"
    if name == "month":
        return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][int(value) - 1]
    if name == "dow":
        return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][int(value)]
    return f"{value:.3f}"


def explain(contrib: np.ndarray, feature_names: list[str], X_row: pd.DataFrame, top: int = 6) -> list[dict]:
    """Aggregate TreeSHAP contributions into readable driver groups."""
    values = contrib[:-1]
    groups: dict[str, dict] = {}
    for name, c in zip(feature_names, values):
        g = groups.setdefault(group_of(name), {"group": group_of(name), "contribution": 0.0, "features": []})
        g["contribution"] += float(c)
        g["features"].append((name, float(c)))
    drivers = []
    for g in groups.values():
        feats = sorted(g["features"], key=lambda t: -abs(t[1]))[:3]
        lead = feats[0][0]
        val = float(X_row.iloc[0][lead]) if lead in X_row else float("nan")
        pct = (math.exp(g["contribution"]) - 1) * 100
        drivers.append({
            "driver": g["group"],
            "contribution_pct": round(pct, 3),
            "direction": "up" if pct >= 0 else "down",
            "lead_feature": lead,
            "lead_feature_value": None if math.isnan(val) else round(val, 6),
            "detail": describe_feature(lead, val),
            "features": [{"name": n, "contribution_pct": round((math.exp(c) - 1) * 100, 3)} for n, c in feats],
        })
    drivers.sort(key=lambda d: -abs(d["contribution_pct"]))
    return drivers[:top]


def summarize_drivers(drivers: list[dict]) -> str:
    if not drivers:
        return ""
    ups = [d for d in drivers[:4] if d["direction"] == "up"]
    downs = [d for d in drivers[:4] if d["direction"] == "down"]
    up_pct = sum(d["contribution_pct"] for d in ups[:2])  # totals cover exactly the names shown
    dn_pct = sum(d["contribution_pct"] for d in downs[:2])
    parts = []
    if ups:
        parts.append(f"{' and '.join(d['driver'] for d in ups[:2])} {'add' if len(ups) > 1 else 'adds'} {up_pct:+.2f}%")
    if downs:
        parts.append(f"{' and '.join(d['driver'] for d in downs[:2])} {'subtract' if len(downs) > 1 else 'subtracts'} {abs(dn_pct):.2f}%")
    return "; ".join(parts) + "."

