"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BellRing, RotateCcw, Trash2 } from "lucide-react";
import { useAuth, useLive, useToast } from "@/components/Providers";
import { ErrorNote, PageHead, Skeleton } from "@/components/ui";
import { api, Alert, ApiError } from "@/lib/api";
import { DEMO } from "@/lib/demo";
import { useApi } from "@/lib/hooks";
import { dateShort, inr, timeAgo, usd } from "@/lib/format";

const SYMBOLS: { id: Alert["symbol"]; label: string; cur: "USD" | "INR" }[] = [
  { id: "XAU24K", label: "24K gold, ₹ per 10g", cur: "INR" },
  { id: "XAU22K", label: "22K gold, ₹ per 10g", cur: "INR" },
  { id: "XAU18K", label: "18K gold, ₹ per 10g", cur: "INR" },
  { id: "XAUUSD", label: "Spot gold, US$ per oz", cur: "USD" },
];

export default function AlertsPage() {
  const { user, ready } = useAuth();
  const { live } = useLive();
  const { push } = useToast();
  const list = useApi<Alert[]>(user ? "/alerts" : null, { auth: true, refreshMs: 15_000 });
  const [symbol, setSymbol] = useState<Alert["symbol"]>("XAU24K");
  const [condition, setCondition] = useState<"ABOVE" | "BELOW">("BELOW");
  const [target, setTarget] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const current = live ? (symbol === "XAUUSD" ? live.xauusd : live.inr_per_10g[symbol.slice(3) as "24K"]) : null;
  const meta = SYMBOLS.find((s) => s.id === symbol)!;
  const fmt = (v: number | null) => (v == null ? "—" : meta.cur === "USD" ? usd(v) : inr(v));

  useEffect(() => {
    if (current && !target) setTarget(String(Math.round(current * (condition === "BELOW" ? 0.98 : 1.02))));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, current == null]);

  if (!ready) return <Skeleton h={300} />;
  if (!user) {
    return (
      <div className="mx-auto max-w-[620px] py-10 text-center">
        <BellRing size={30} style={{ color: "var(--accent)", margin: "0 auto" }} />
        <h1 className="h-page mt-4">Price alerts</h1>
        <p className="lede mx-auto mt-3">Get told the moment 24K gold drops below your buying price, or spot crosses a level you care about. Alerts are checked on every price tick.</p>
        <div className="mt-6 flex justify-center gap-3">
          <Link href="/register?next=/alerts" className="btn btn-primary">Create an account</Link>
          <Link href="/login?next=/alerts" className="btn btn-quiet">Sign in</Link>
        </div>
      </div>
    );
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const v = parseFloat(target);
    if (!isFinite(v) || v <= 0) { setError("Enter a target price above zero."); return; }
    setBusy(true);
    try {
      await api<Alert>("/alerts", { method: "POST", auth: true, body: JSON.stringify({ symbol, condition, target_value: v, note: note || null }) });
      push({ title: "Alert created", body: `${meta.label} ${condition.toLowerCase()} ${fmt(v)}` });
      setNote("");
      list.reload();
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(a: Alert) {
    try {
      await api(`/alerts/${a.id}`, { method: "DELETE", auth: true });
      push({ title: "Alert deleted" });
      list.reload();
    } catch (err) { push({ title: "Couldn't delete alert", body: (err as ApiError).message, tone: "down" }); }
  }
  async function rearm(a: Alert) {
    try {
      await api(`/alerts/${a.id}/rearm`, { method: "POST", auth: true });
      push({ title: "Alert re-armed" });
      list.reload();
    } catch (err) { push({ title: "Couldn't re-arm alert", body: (err as ApiError).message, tone: "down" }); }
  }

  const alerts = list.data ?? [];
  const active = alerts.filter((a) => a.status === "ACTIVE");
  const fired = alerts.filter((a) => a.status === "TRIGGERED");

  return (
    <>
      <PageHead title="Price alerts" lede={DEMO ? "Alerts are checked on every simulated tick while this page is open, and saved only in this browser." : "Alerts are checked on every tick. When one fires you'll see it here and as a notification in any open Assay tab; with e-mail configured on the server, it is also sent to your inbox."} />
      {live && !live.alerts_active && (
        <div className="mb-6"><ErrorNote message="Alerts are paused. The live feed is simulated while the price history is real, so a simulated move can't set one off. Set LIVE_MODE=auto on the server to use real quotes." /></div>
      )}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <form className="panel grid content-start gap-4" onSubmit={create}>
          <h2 className="h-section">New alert</h2>
          <div>
            <label htmlFor="sym" className="label mb-1.5 block">Price to watch</label>
            <select id="sym" className="field" value={symbol} onChange={(e) => { setSymbol(e.target.value as Alert["symbol"]); setTarget(""); }}>
              {SYMBOLS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
            <p className="muted mt-1.5 text-[13px]">Now {fmt(current)}</p>
          </div>
          <div>
            <span className="label mb-1.5 block">Notify me when it goes</span>
            <div className="seg" role="group" aria-label="Condition">
              <button type="button" aria-pressed={condition === "BELOW"} onClick={() => setCondition("BELOW")}>Below</button>
              <button type="button" aria-pressed={condition === "ABOVE"} onClick={() => setCondition("ABOVE")}>Above</button>
            </div>
          </div>
          <div>
            <label htmlFor="target" className="label mb-1.5 block">Target ({meta.cur === "USD" ? "US$" : "₹"})</label>
            <input id="target" className="field" type="number" inputMode="decimal" step="any" value={target} onChange={(e) => setTarget(e.target.value)} required />
            {current && target && isFinite(parseFloat(target)) && (
              <p className="muted mt-1.5 text-[13px]">{(((parseFloat(target) / current) - 1) * 100).toFixed(2)}% from the current price</p>
            )}
          </div>
          <div>
            <label htmlFor="note" className="label mb-1.5 block">Note (optional)</label>
            <input id="note" className="field" value={note} onChange={(e) => setNote(e.target.value)} maxLength={140} placeholder="e.g. Buy coins for Dhanteras" />
          </div>
          {error && <p role="alert" className="text-[14px]" style={{ color: "var(--down)" }}>{error}</p>}
          <button className="btn btn-primary" disabled={busy}>{busy ? "Creating…" : "Create alert"}</button>
          <p className="muted text-[12.5px]">Up to 25 active alerts. Targets must be within 30%–300% of the current price.</p>
        </form>

        <section className="panel">
          <div className="flex items-baseline justify-between">
            <h2 className="h-section">Watching</h2>
            <span className="muted text-[13px]">{active.length} active</span>
          </div>
          {list.error && <div className="mt-4"><ErrorNote message={list.error.message} onRetry={list.reload} /></div>}
          {!list.data && !list.error && <Skeleton h={140} className="mt-4" />}
          {list.data && active.length === 0 && (
            <p className="muted mt-4 text-[14.5px]">No active alerts. Create one on the left and it starts watching straight away.</p>
          )}
          <ul className="mt-3" role="list">
            {active.map((a) => {
              const m = SYMBOLS.find((s) => s.id === a.symbol)!;
              const cur = live ? (a.symbol === "XAUUSD" ? live.xauusd : live.inr_per_10g[a.symbol.slice(3) as "24K"]) : null;
              const dist = cur ? (a.target_value / cur - 1) * 100 : null;
              return (
                <li key={a.id} className="flex items-center gap-4 py-3" style={{ borderBottom: "1px solid rgb(var(--line) / .08)" }}>
                  <span className="chip chip-accent" style={{ minWidth: 64, justifyContent: "center" }}>{a.condition === "ABOVE" ? "Above" : "Below"}</span>
                  <div className="flex-1">
                    <div className="numeral text-[20px]">{m.cur === "USD" ? usd(a.target_value) : inr(a.target_value)}</div>
                    <div className="muted text-[13px]">{m.label}{a.note ? `, ${a.note}` : ""}</div>
                  </div>
                  {dist != null && <span className="muted text-[13px]">{Math.abs(dist).toFixed(2)}% away</span>}
                  <button className="btn btn-ghost btn-sm btn-icon" onClick={() => remove(a)} aria-label="Delete alert"><Trash2 size={15} /></button>
                </li>
              );
            })}
          </ul>

          {fired.length > 0 && (
            <>
              <h3 className="display mt-8 text-[18px]">Triggered</h3>
              <ul className="mt-2" role="list">
                {fired.map((a) => {
                  const m = SYMBOLS.find((s) => s.id === a.symbol)!;
                  return (
                    <li key={a.id} className="flex items-center gap-4 py-3" style={{ borderBottom: "1px solid rgb(var(--line) / .08)" }}>
                      <BellRing size={16} style={{ color: "var(--accent)" }} />
                      <div className="flex-1">
                        <div className="text-[14.5px]">{m.label} went {a.condition.toLowerCase()} {m.cur === "USD" ? usd(a.target_value) : inr(a.target_value)}</div>
                        <div className="muted text-[13px]">Hit {m.cur === "USD" ? usd(a.triggered_price) : inr(a.triggered_price)} {timeAgo(a.triggered_at)}{a.triggered_at ? `, ${dateShort(a.triggered_at)}` : ""}</div>
                      </div>
                      <button className="btn btn-quiet btn-sm" onClick={() => rearm(a)}><RotateCcw size={14} /> Re-arm</button>
                      <button className="btn btn-ghost btn-sm btn-icon" onClick={() => remove(a)} aria-label="Delete alert"><Trash2 size={15} /></button>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </section>
      </div>
    </>
  );
}
