"use client";

import { useMemo, useState } from "react";
import { Check, X } from "lucide-react";
import { LedgerChart, toTs } from "@/components/charts";
import { Disclaimer, ErrorNote, PageHead, Skeleton, Stat, useUnit } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Accuracy, Summary } from "@/lib/api";
import { dateShort, num, pct, sourceLabel } from "@/lib/format";

const PAGE = 15;

function Window({ title, s }: { title: string; s: Summary }) {
  if (!s.n) return <div className="inset p-4 muted text-[14px]">{title}: no scored forecasts yet.</div>;
  return (
    <div className="inset grid grid-cols-2 gap-5 p-5">
      <div className="col-span-2 flex items-baseline justify-between">
        <h3 className="display text-[18px]">{title}</h3>
        <span className="muted text-[12.5px]">{s.n} forecasts</span>
      </div>
      <Stat label="Direction right" value={`${num(s.directional_accuracy, 0)}%`} sub="50% = coin flip" />
      <Stat label="Inside 80% band" value={`${num(s.band_coverage, 0)}%`} sub="target 80%" />
      <Stat label="MAPE" value={`${num(s.mape, 2)}%`} sub={`MAE $${num(s.mae, 1)}`} />
      <Stat label="Bias" value={pct(s.bias_pct)} sub={(s.bias_pct ?? 0) > 0 ? "forecasts ran high" : "forecasts ran low"} />
    </div>
  );
}

export default function AccuracyPage() {
  const { data, error, reload } = useApi<Accuracy>("/predictions/accuracy", { refreshMs: 300_000 });
  const [h, setH] = useState(1);
  const [page, setPage] = useState(0);
  const { fmt, conv } = useUnit();
  const hz = data?.horizons.find((x) => x.horizon_days === h);

  const chart = useMemo(() => {
    if (!hz) return null;
    const seen = new Set<number>();
    const actual = hz.series.map((r) => ({ time: toTs(r.target_date), value: conv(r.actual) }))
      .filter((p) => (seen.has(p.time) ? false : (seen.add(p.time), true)));
    const seen2 = new Set<number>();
    const predicted = hz.series.map((r) => ({ time: toTs(r.target_date), p10: conv(r.p10), p50: conv(r.p50), p90: conv(r.p90) }))
      .filter((p) => (seen2.has(p.time) ? false : (seen2.add(p.time), true)));
    return { actual, predicted };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hz, fmt]);

  const rows = hz ? [...hz.series].reverse() : [];
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const drift = data?.drift?.[String(h)];

  return (
    <>
      <PageHead title="Track record" lede="Every forecast is kept and scored when its target date closes. Nothing is deleted or re-fitted after the fact, so this page shows how the model actually performs, including when it is wrong.">
        <div className="seg" role="group" aria-label="Horizon">
          {[1, 7, 30].map((x) => (
            <button key={x} aria-pressed={h === x} onClick={() => { setH(x); setPage(0); }}>{x === 1 ? "1 day" : `${x} days`}</button>
          ))}
        </div>
      </PageHead>

      {error && <ErrorNote message={error.message} onRetry={reload} />}
      {!data && !error && <Skeleton h={420} />}

      {hz && (
        <>
          <div className="grid gap-4 lg:grid-cols-3">
            <Window title="Last 30 days" s={hz.rolling_30d} />
            <Window title="Last 90 days" s={hz.rolling_90d} />
            <Window title="All time" s={hz.all_time} />
          </div>

          <section className="panel mt-6">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
              <h2 className="h-section">Forecast against outcome</h2>
              {drift && (
                <span className={`chip ${drift.drifted ? "chip-down" : "chip-up"}`}>
                  <span className="dot" />
                  {drift.drifted ? "Drift detected, retraining scheduled" : `No drift: 30-day MAPE ${num(drift.rolling_30d_mape, 2)}%, limit ${num(drift.threshold, 2)}%`}
                </span>
              )}
            </div>
            {chart && <LedgerChart actual={chart.actual} predicted={chart.predicted} height={360} />}
            <div className="muted mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[12.5px]">
              <span className="flex items-center gap-2"><span className="inline-block h-[2px] w-5" style={{ background: "var(--ink)" }} /> Actual close on target date</span>
              <span className="flex items-center gap-2"><span className="inline-block w-5 border-t-2 border-dotted" style={{ borderColor: "var(--accent)" }} /> Forecast median, plotted at its target date</span>
              <span className="flex items-center gap-2"><span className="inline-block h-3 w-5" style={{ background: "rgb(var(--accent-rgb) / .16)" }} /> Forecast 80% band</span>
            </div>
          </section>

          <section className="panel mt-6">
            <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="h-section">Ledger</h2>
                <p className="muted mt-1 text-[13.5px]" style={{ maxWidth: "80ch" }}>{data?.notes}</p>
              </div>
              <span className="muted text-[12.5px]">{sourceLabel(data?.data_source)}</span>
            </div>
            <div className="scroll-x">
              <table className="table">
                <thead>
                  <tr>
                    <th>Made on</th><th>Target</th><th className="num">Close then</th><th className="num">Forecast P50</th>
                    <th className="num">Band</th><th className="num">Actual</th><th className="num">Error</th><th>Direction</th><th>In band</th><th>Kind</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(page * PAGE, page * PAGE + PAGE).map((r) => (
                    <tr key={r.as_of_date + r.target_date}>
                      <td>{dateShort(r.as_of_date)}</td>
                      <td>{dateShort(r.target_date)}</td>
                      <td className="num muted">{fmt(r.base)}</td>
                      <td className="num">{fmt(r.p50)}</td>
                      <td className="num muted">{fmt(r.p10, 0)} to {fmt(r.p90, 0)}</td>
                      <td className="num">{fmt(r.actual)}</td>
                      <td className="num">{pct(r.pct_error)}</td>
                      <td>{r.direction_correct ? <Check size={16} className="up" aria-label="Correct" /> : <X size={16} className="down" aria-label="Wrong" />}</td>
                      <td>{r.within_band ? <Check size={16} className="up" aria-label="Inside band" /> : <X size={16} className="muted" aria-label="Outside band" />}</td>
                      <td className="muted text-[12.5px]">{r.backfill ? "Backtest" : "Live"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-4 flex items-center justify-between text-[13px]">
              <span className="muted">Page {page + 1} of {pages}, {rows.length} scored forecasts</span>
              <div className="flex gap-2">
                <button className="btn btn-quiet btn-sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Newer</button>
                <button className="btn btn-quiet btn-sm" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>Older</button>
              </div>
            </div>
          </section>

          {data && data.pending.filter((p) => p.horizon_days === h).length > 0 && (
            <section className="panel mt-6">
              <h2 className="h-section mb-3">Waiting to be scored</h2>
              <div className="scroll-x"><table className="table">
                <thead><tr><th>Made on</th><th>Target</th><th className="num">Forecast P50</th><th className="num">Band</th></tr></thead>
                <tbody>
                  {data.pending.filter((p) => p.horizon_days === h).map((p) => (
                    <tr key={p.as_of_date}><td>{dateShort(p.as_of_date)}</td><td>{dateShort(p.target_date)}</td>
                      <td className="num">{fmt(p.p50)}</td><td className="num muted">{fmt(p.p10, 0)} to {fmt(p.p90, 0)}</td></tr>
                  ))}
                </tbody>
              </table></div>
            </section>
          )}
        </>
      )}
      <div className="mt-8"><Disclaimer /></div>
    </>
  );
}
