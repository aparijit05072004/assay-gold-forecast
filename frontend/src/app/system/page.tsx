"use client";

import { useState } from "react";
import { Play, RefreshCw } from "lucide-react";
import { useToast } from "@/components/Providers";
import { ErrorNote, PageHead, Skeleton, Stat } from "@/components/ui";
import { api, ApiError, RegistryModel, SystemStatus } from "@/lib/api";
import { DEMO } from "@/lib/demo";
import { useApi } from "@/lib/hooks";
import { num, sourceLabel, timeAgo } from "@/lib/format";

const LABELS: Record<string, string> = {
  ok: "Checks passed", rows: "Gold daily bars", first: "First bar", last: "Last bar",
  non_positive: "Non-positive prices", calendar_gaps_gt_5d: "Gaps longer than 5 days",
  spikes_gt_8pct: "Daily moves above 8%", daily_bars: "Daily bars, all symbols", predictions: "Forecasts stored",
  evaluations: "Forecasts scored", users: "Accounts", active_alerts: "Active alerts",
};
const label = (k: string) => LABELS[k] ?? k.replace(/_/g, " ");

const FLOW = [
  { t: "Ingestion", d: "Spot gold, USD/INR and macro series are upserted on (symbol, time) by one worker." },
  { t: "Point-in-time features", d: "Technicals, cross-asset moves and macro prints joined on their release time." },
  { t: "Forecasting engine", d: "Quantile models per horizon, blended with a baseline and conformalized." },
  { t: "Serving layer", d: "Cached REST endpoints plus a WebSocket ticker fanned out from one source." },
  { t: "Dashboard and alerts", d: "Fan chart, drivers, track record, converter and tick-time alerts." },
];

export default function SystemPage() {
  const st = useApi<SystemStatus>("/system/status", { refreshMs: 4000 });
  const reg = useApi<{ models: RegistryModel[] }>("/models", { refreshMs: 30_000 });
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [askToken, setAskToken] = useState<"daily" | "retrain" | null>(null);
  const [token, setToken] = useState(""); // kept in memory only, never stored
  const s = st.data;

  async function run(mode: "daily" | "retrain") {
    setBusy(true);
    try {
      const r = await api<{ accepted: boolean; message?: string }>(`/system/pipeline/run?mode=${mode}`,
        { method: "POST", headers: token ? { "X-Admin-Token": token } : undefined });
      setAskToken(null);
      push({ title: r.accepted ? (mode === "retrain" ? "Retraining started" : "Daily pipeline started") : "Pipeline is busy", body: r.message ?? (mode === "retrain" ? "The new models take over from the next daily close." : undefined) });
      st.reload();
    } catch (e) {
      if ((e as ApiError).status === 403) setAskToken(mode);
      push({ title: "Couldn't start the pipeline", body: (e as ApiError).message, tone: "down" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHead title="System" lede="Data freshness, model lineage and pipeline runs. This is the operations view of the forecasting platform.">
        {!DEMO && <div className="flex flex-wrap gap-2">
          <button className="btn btn-quiet" disabled={busy || s?.pipeline.running} onClick={() => run("daily")}><Play size={15} /> Run daily pipeline</button>
          <button className="btn btn-primary" disabled={busy || s?.pipeline.running} onClick={() => run("retrain")}><RefreshCw size={15} /> Retrain models</button>
        </div>}
      </PageHead>
      {askToken && (
        <form className="panel mb-6 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); run(askToken); }}>
          <div className="min-w-[260px] flex-1">
            <label htmlFor="admin-token" className="label mb-1.5 block">Admin token (ADMIN_TOKEN on the server)</label>
            <input id="admin-token" type="password" className="field" value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" required />
          </div>
          <button className="btn btn-primary" disabled={busy}>Run with token</button>
          <button type="button" className="btn btn-ghost" onClick={() => { setAskToken(null); setToken(""); }}>Cancel</button>
        </form>
      )}

      {st.error && <ErrorNote message={st.error.message} onRetry={st.reload} />}
      {!s && !st.error && <Skeleton h={300} />}

      {s && (
        <>
          <section className="panel">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="label">Pipeline</div>
                <div className="display mt-1 text-[24px]">{s.pipeline.message || "Idle"}</div>
              </div>
              <span className={`chip ${s.pipeline.stage === "error" ? "chip-down" : s.pipeline.running ? "chip-accent" : "chip-up"}`}>
                <span className={`dot ${s.pipeline.running ? "dot-live" : ""}`} />{s.pipeline.running ? "Running" : s.pipeline.stage === "error" ? "Failed" : "Ready"}
              </span>
            </div>
            <div className="mt-4 h-[5px] overflow-hidden rounded" style={{ background: "rgb(var(--line) / .08)" }}>
              <div className="h-full transition-all" style={{ width: `${s.pipeline.progress * 100}%`, background: s.pipeline.stage === "error" ? "var(--down)" : "var(--accent)" }} />
            </div>
            {s.pipeline.last_error && <p className="mt-3 text-[13.5px]" style={{ color: "var(--down)" }}>{s.pipeline.last_error}</p>}
            <div className="mt-6 grid grid-cols-2 gap-6 md:grid-cols-4 lg:grid-cols-6">
              <Stat label="Market data" value={<span className="text-[19px]">{sourceLabel(s.data_source)}</span>} />
              <Stat label="Live feed" value={<span className="text-[19px]">{s.live_mode === "simulated" ? "Simulated" : "Yahoo poll"}</span>} sub={`last tick ${timeAgo(s.freshness.last_tick_at)}`} tone={s.freshness.tick_stale ? "down" : ""} />
              <Stat label="Last daily bar" value={<span className="text-[19px]">{s.freshness.last_daily_bar?.slice(0, 10) ?? "—"}</span>} />
              <Stat label="Database" value={<span className="text-[19px]">{s.database === "postgresql" ? "PostgreSQL" : "SQLite"}</span>} />
              <Stat label="Cache" value={<span className="text-[19px]">{s.cache_backend === "redis" ? "Redis" : "In-process"}</span>} />
              <Stat label="Live clients" value={s.ws_clients} />
            </div>
          </section>

          <div className="mt-6 grid gap-6 lg:grid-cols-2">
            <section className="panel">
              <h2 className="h-section mb-4">Data quality</h2>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5 text-[14px]">
                {Object.entries(s.quality).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="muted">{label(k)}</dt>
                    <dd style={{ fontVariantNumeric: "tabular-nums" }}>{v === true ? "Yes" : v === false ? "No" : String(v)}</dd>
                  </div>
                ))}
                {Object.entries(s.counts).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="muted">{label(k)}</dt>
                    <dd style={{ fontVariantNumeric: "tabular-nums" }}>{num(v, 0)}</dd>
                  </div>
                ))}
              </dl>
            </section>
            <section className="panel">
              <h2 className="h-section mb-4">Model drift</h2>
              <div className="scroll-x"><table className="table">
                <thead><tr><th>Horizon</th><th className="num">30-day MAPE</th><th className="num">Limit</th><th className="num">Scored</th><th>Status</th></tr></thead>
                <tbody>
                  {Object.entries(s.drift).map(([h, d]) => (
                    <tr key={h}>
                      <td>{h === "1" ? "1 day" : `${h} days`}</td>
                      <td className="num">{d.rolling_30d_mape == null ? "—" : `${num(d.rolling_30d_mape, 2)}%`}</td>
                      <td className="num muted">{d.threshold == null ? "—" : `${num(d.threshold, 2)}%`}</td>
                      <td className="num muted">{d.n}</td>
                      <td className={d.drifted ? "down" : "up"}>{d.drifted ? "Retrain due" : "Healthy"}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
              <p className="muted mt-4 text-[13px]">The daily job runs on weekdays at {s.schedule.daily_pipeline_utc_hour}:05 UTC after COMEX settlement. It retrains when the 30-day error rises well above the model&apos;s own backtest error, or when models are older than 30 days.</p>
            </section>
          </div>

          <section className="panel mt-6">
            <h2 className="h-section mb-4">Model registry</h2>
            {!reg.data ? <Skeleton h={160} /> : (
              <div className="scroll-x">
                <table className="table">
                  <thead><tr><th>Version</th><th>Horizon</th><th>Status</th><th>Trained</th><th className="num">Folds</th><th className="num">Ensemble MAPE</th><th className="num">Baseline MAPE</th><th className="num">Direction</th><th className="num">Band hit</th></tr></thead>
                  <tbody>
                    {reg.data.models.map((m) => (
                      <tr key={m.id}>
                        <td>{m.version}</td>
                        <td>{m.horizon_days}d</td>
                        <td>{m.is_production ? <span className="chip chip-accent">Production</span> : <span className="chip">Archived</span>}</td>
                        <td className="muted">{timeAgo(m.trained_at)}</td>
                        <td className="num muted">{m.metrics.folds}</td>
                        <td className="num">{num(m.metrics.ensemble.mape, 2)}%</td>
                        <td className="num muted">{num(m.metrics.baseline.mape, 2)}%</td>
                        <td className="num">{num(m.metrics.ensemble.directional_accuracy, 1)}%</td>
                        <td className="num">{num(m.metrics.ensemble.coverage_p10_p90, 1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <section className="panel">
              <h2 className="h-section mb-4">How data flows</h2>
              <ol className="grid gap-4" role="list">
                {FLOW.map((f, i) => (
                  <li key={f.t} className="grid grid-cols-[34px_1fr] gap-3">
                    <span className="numeral grid h-[30px] w-[30px] place-items-center rounded-full text-[15px]" style={{ border: "1px solid rgb(var(--accent-rgb) / .5)", color: "var(--accent)" }}>{i + 1}</span>
                    <div>
                      <div className="text-[14.5px]">{f.t}</div>
                      <div className="muted text-[13.5px]">{f.d}</div>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
            <section className="panel">
              <h2 className="h-section mb-4">Recent runs</h2>
              <div className="scroll-x">
                <table className="table">
                  <thead><tr><th>Run</th><th>Kind</th><th>Status</th><th>Started</th><th>Detail</th></tr></thead>
                  <tbody>
                    {s.runs.map((r) => (
                      <tr key={r.id}>
                        <td className="muted">#{r.id}</td>
                        <td>{r.kind}</td>
                        <td className={r.status === "success" ? "up" : r.status === "failed" ? "down" : ""}>{r.status}</td>
                        <td className="muted">{timeAgo(r.started_at)}</td>
                        <td className="muted text-[12.5px]" style={{ maxWidth: 280, overflow: "hidden", textOverflow: "ellipsis" }}>
                          {String(r.detail?.source ?? r.detail?.version ?? r.detail?.reason ?? "")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      )}
    </>
  );
}
