// Thin typed client for the FastAPI backend.
import { DEMO, demoApi } from "./demo";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL || API_URL.replace(/^http/, "ws") + "/ws/spot-ticker";

export const TOKEN_KEY = "assay.token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function detailMessage(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg).replace(/^Value error, /, "");
  }
  if (status === 0) return "Can't reach the API. Start the backend on port 8000.";
  return `Request failed (${status}).`;
}

export async function api<T>(path: string, init: RequestInit & { auth?: boolean } = {}): Promise<T> {
  if (DEMO) return demoApi<T>(path, init);
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("content-type")) headers.set("content-type", "application/json");
  if (init.auth && typeof window !== "undefined") {
    const t = localStorage.getItem(TOKEN_KEY);
    if (t) headers.set("authorization", `Bearer ${t}`);
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/v1${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, detailMessage(null, 0));
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, detailMessage(body, res.status));
  return body as T;
}

// ------------------------------------------------------------------ contracts
export type Live = {
  type: "tick";
  ts: string;
  source: string;
  market_open: boolean;
  xauusd: number;
  usdinr: number;
  xagusd: number;
  dxy: number;
  change_24h_pct: number | null;
  usdinr_change_pct: number | null;
  xagusd_change_pct: number | null;
  dxy_change_pct: number | null;
  prev_close: number;
  day_high: number | null;
  day_low: number | null;
  inr_per_10g: Record<"24K" | "22K" | "18K", number>;
  inr_change_pct: Record<"24K" | "22K" | "18K", number>;
  spark: number[];
  data_source: string;
  alerts_active: boolean;
  assumptions: { import_duty_pct: number; gst_pct: number; local_premium_pct: number };
};

export type Candle = { time: string; open: number; high: number; low: number; close: number; volume: number };
export type History = { symbol: string; interval: string; data_source: string; candles: Candle[] };

export type Driver = {
  driver: string;
  contribution_pct: number;
  direction: "up" | "down";
  lead_feature: string;
  lead_feature_value: number | null;
  detail: string;
  features: { name: string; contribution_pct: number }[];
};

export type Forecast = {
  horizon_days: number;
  as_of_date: string;
  target_date: string;
  generated_at: string;
  base_price: number;
  p10: number;
  p50: number;
  p90: number;
  expected_change_pct: number;
  band_width_pct: number;
  bias: "bullish" | "bearish" | "neutral";
  inr_per_10g_24k: { p10: number | null; p50: number | null; p90: number | null };
  drivers: Driver[];
  driver_summary: string;
  model: {
    id: string; name: string; version: string; trained_at: string; weight: number;
    backtest: { mae: number; mape: number; directional_accuracy: number; coverage_p10_p90: number; n: number };
  } | null;
};
export type LatestForecasts = { forecasts: Forecast[]; data_source: string; disclaimer: string };

export type Summary = {
  n: number; mae?: number; mape?: number; rmse?: number; directional_accuracy?: number;
  band_coverage?: number; bias_pct?: number;
};
export type LedgerRow = {
  as_of_date: string; target_date: string; base: number; p10: number; p50: number; p90: number;
  actual: number; pct_error: number; direction_correct: boolean; within_band: boolean; backfill: boolean;
};
export type Accuracy = {
  horizons: { horizon_days: number; rolling_30d: Summary; rolling_90d: Summary; all_time: Summary; series: LedgerRow[] }[];
  pending: { horizon_days: number; as_of_date: string; target_date: string; p10: number; p50: number; p90: number; base: number }[];
  drift: Record<string, { rolling_30d_mape: number | null; threshold: number | null; n: number; drifted: boolean }>;
  notes: string;
  data_source: string;
};

export type MacroItem = {
  code: string; label: string; value: number; unit: string; as_of: string;
  change_1d_pct?: number | null; change_5d_pct?: number | null; change_1d_bp?: number; change_5d_bp?: number;
};

export type User = {
  id: string; email: string; display_name: string | null;
  preferred_currency: "USD" | "INR"; preferred_unit: "oz" | "10g"; created_at: string;
};
export type Alert = {
  id: number; symbol: "XAUUSD" | "XAU24K" | "XAU22K" | "XAU18K"; unit: string; condition: "ABOVE" | "BELOW";
  target_value: number; status: "ACTIVE" | "TRIGGERED"; note: string | null; created_at: string;
  triggered_at: string | null; triggered_price: number | null;
};

export type Metrics = {
  n: number; mae: number; rmse: number; mape: number; directional_accuracy: number;
  coverage_p10_p90?: number; avg_band_width_pct?: number; no_change_mae?: number;
};
export type RegistryModel = {
  id: string; model_name: string; version: string; horizon_days: number; is_production: boolean;
  trained_at: string; train_end: string | null; artifact_uri: string; features: string[];
  metrics: { model: Metrics; baseline: Metrics; ensemble: Metrics; weight_model: number; conformal_qhat: number;
    folds: number; seconds: number; oos_start: string; oos_end: string };
};

export type SystemStatus = {
  pipeline: { stage: string; message: string; progress: number; running: boolean; last_error: string | null };
  data_source: string; live_mode: string; alerts_active: boolean; cache_backend: string; database: string; ws_clients: number;
  freshness: { last_daily_bar: string | null; last_tick_at: string | null; tick_age_seconds: number | null; tick_stale: boolean };
  quality: Record<string, string | number | boolean>;
  counts: Record<string, number>;
  drift: Accuracy["drift"];
  schedule: { daily_pipeline_utc_hour: number; horizons: number[] };
  runs: { id: number; kind: string; status: string; started_at: string; finished_at: string | null; detail: Record<string, unknown> }[];
};
