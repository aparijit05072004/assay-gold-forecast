// Static demo mode (GitHub Pages). There is no server: reads come from JSON files that
// the real backend exported, ticks are generated here, and alerts stay in this browser.
import { ApiError, type Accuracy, type Alert, type Live, type SystemStatus, type User } from "./api";

export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const REPO_URL = "https://github.com/aparijit05072004/assay-gold-forecast";
const BASE = process.env.NEXT_PUBLIC_BASE_PATH || "";
const ALERTS_KEY = "assay.demo.alerts";
const TICK_MS = 3000;

export const DEMO_USER: User = {
  id: "demo", email: "demo", display_name: "Demo visitor", preferred_currency: "INR", preferred_unit: "10g",
  created_at: "2026-01-01T00:00:00Z",
};

const files = new Map<string, Promise<unknown>>();
function file<T>(name: string): Promise<T> {
  let p = files.get(name);
  if (!p) {
    p = fetch(`${BASE}/demo/${name}.json`).then((r) => {
      if (!r.ok) throw new ApiError(r.status, "This part of the demo isn't available. Reload the page to try again.");
      return r.json();
    });
    p.catch(() => files.delete(name));
    files.set(name, p);
  }
  return p as Promise<T>;
}
export const demoMeta = () => file<{ generated_at: string; last_close: string }>("meta");

/* ------------------------------------------------------------------ alerts (this browser only) */
function readAlerts(): Alert[] {
  try { return JSON.parse(localStorage.getItem(ALERTS_KEY) || "[]"); } catch { return []; }
}
function writeAlerts(a: Alert[]) {
  try { localStorage.setItem(ALERTS_KEY, JSON.stringify(a)); } catch { /* storage may be blocked */ }
}
const priceOf = (l: Live, s: Alert["symbol"]) => (s === "XAUUSD" ? l.xauusd : l.inr_per_10g[s.slice(3) as "24K"]);
const passed = (a: Pick<Alert, "condition" | "target_value">, v: number) =>
  a.condition === "ABOVE" ? v >= a.target_value : v <= a.target_value;

function assertUsable(a: Pick<Alert, "symbol" | "condition" | "target_value">) {
  if (readAlerts().filter((x) => x.status === "ACTIVE").length >= 25) throw new ApiError(422, "You can keep up to 25 active alerts. Delete one to add another.");
  if (!now) return;
  const v = priceOf(now, a.symbol);
  if (a.target_value < v * 0.3 || a.target_value > v * 3) throw new ApiError(422, "Target must be within 30%–300% of the current price.");
  if (passed(a, v)) throw new ApiError(422, "The price is already past this target, so the alert would fire immediately.");
}

/* ------------------------------------------------------------------ simulated ticks */
let now: Live | null = null;
let start: Live | null = null;

function gauss() {
  return Math.sqrt(-2 * Math.log(1 - Math.random())) * Math.cos(2 * Math.PI * Math.random());
}
function step(l: Live, s: Live): Live {
  const walk = (p: number, anchor: number, vol: number) => p * Math.exp(0.02 * Math.log(anchor / p) + vol * gauss());
  const change = (v: number, before: number, pct: number | null) => (pct == null ? null : ((v / before) * (1 + pct / 100) - 1) * 100);
  const g = walk(l.xauusd, s.xauusd, 0.00022), fx = walk(l.usdinr, s.usdinr, 0.00004);
  const ag = walk(l.xagusd, s.xagusd, 0.0004), dxy = walk(l.dxy, s.dxy, 0.00006);
  const k = (g * fx) / (s.xauusd * s.usdinr);
  const rates = { ...s.inr_per_10g }, rateChange = { ...s.inr_change_pct };
  for (const p of ["24K", "22K", "18K"] as const) {
    rates[p] = s.inr_per_10g[p] * k;
    rateChange[p] = change(k, 1, s.inr_change_pct[p]) ?? 0;
  }
  return {
    ...l, ts: new Date().toISOString(), xauusd: g, usdinr: fx, xagusd: ag, dxy, inr_per_10g: rates, inr_change_pct: rateChange,
    change_24h_pct: change(g, s.xauusd, s.change_24h_pct), usdinr_change_pct: change(fx, s.usdinr, s.usdinr_change_pct),
    xagusd_change_pct: change(ag, s.xagusd, s.xagusd_change_pct), dxy_change_pct: change(dxy, s.dxy, s.dxy_change_pct),
    day_high: Math.max(l.day_high ?? g, g), day_low: Math.min(l.day_low ?? g, g), spark: [...l.spark, g].slice(-120),
  };
}

export function startDemoFeed(onTick: (l: Live) => void, onAlert: (message: string) => void): () => void {
  let timer: ReturnType<typeof setInterval> | undefined;
  let stopped = false;
  file<Live>("live").then((l) => {
    if (stopped) return;
    start = l;
    now = now ?? { ...l, ts: new Date().toISOString() };
    onTick(now);
    timer = setInterval(() => {
      now = step(now!, start!);
      const alerts = readAlerts();
      const fired = alerts.filter((a) => a.status === "ACTIVE" && passed(a, priceOf(now!, a.symbol)));
      for (const a of fired) {
        Object.assign(a, { status: "TRIGGERED", triggered_at: now.ts, triggered_price: priceOf(now, a.symbol) });
        onAlert(`${a.symbol === "XAUUSD" ? "Spot gold" : `${a.symbol.slice(3)} gold`} went ${a.condition.toLowerCase()} your target.`);
      }
      if (fired.length) writeAlerts(alerts);
      onTick(now);
    }, TICK_MS);
  }).catch(() => { /* the page shows its own loading state */ });
  return () => { stopped = true; clearInterval(timer); };
}

/* ------------------------------------------------------------------ request routing */
export async function demoApi<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = new URL(path, "http://demo");
  const q = url.searchParams;
  const method = (init.method || "GET").toUpperCase();
  const reply = (v: unknown) => v as T;

  if (url.pathname.startsWith("/alerts")) {
    const [, , id, action] = url.pathname.split("/");
    const alerts = readAlerts();
    if (method === "GET") return reply(alerts);
    if (method === "POST" && !id) {
      const body = JSON.parse(String(init.body));
      assertUsable(body);
      const a: Alert = { ...body, id: Date.now(), unit: body.symbol === "XAUUSD" ? "oz" : "10g", status: "ACTIVE",
        created_at: new Date().toISOString(), triggered_at: null, triggered_price: null };
      writeAlerts([a, ...alerts]);
      return reply(a);
    }
    if (method === "DELETE") { writeAlerts(alerts.filter((a) => a.id !== Number(id))); return reply(undefined); }
    if (action === "rearm") {
      const a = alerts.find((x) => x.id === Number(id));
      if (!a) throw new ApiError(404, "Alert not found.");
      assertUsable(a);
      Object.assign(a, { status: "ACTIVE", triggered_at: null, triggered_price: null });
      writeAlerts(alerts);
      return reply(a);
    }
  }
  if (method !== "GET") throw new ApiError(403, "This is a static demo with no server. Run the project locally to use this.");

  switch (url.pathname) {
    case "/prices/live": return reply(now ?? await file<Live>("live"));
    case "/prices/history": return file<T>(`history-${q.get("symbol")}-${q.get("interval")}`);
    case "/prices/macro": return file<T>("macro");
    case "/predictions/latest": return file<T>("forecasts");
    case "/models": return file<T>("models");
    case "/predictions/accuracy": {
      const a = await file<Accuracy>("accuracy");
      const h = Number(q.get("horizon"));
      return reply(h ? { ...a, horizons: a.horizons.filter((x) => x.horizon_days === h) } : a);
    }
    case "/system/status": {
      const s = await file<SystemStatus>("status");
      return reply({ ...s, ws_clients: 0, counts: { ...s.counts, active_alerts: readAlerts().filter((a) => a.status === "ACTIVE").length },
        freshness: { ...s.freshness, last_tick_at: now?.ts ?? new Date().toISOString(), tick_age_seconds: 0, tick_stale: false } });
    }
  }
  throw new ApiError(404, "Not part of the static demo.");
}
