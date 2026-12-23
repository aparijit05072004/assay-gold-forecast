"use client";

import { useState } from "react";
import MarketPanel from "@/components/MarketPanel";
import { Drivers, MoreLink, TermStructure, driverNote, leanSentence } from "@/components/forecast-parts";
import { Disclaimer, ErrorNote, PageHead, RupeeNote, Skeleton, Stat, useUnit } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { LatestForecasts, RegistryModel } from "@/lib/api";
import { dateLong, num, pct, signClass, sourceLabel, timeAgo } from "@/lib/format";

function MetricsTable({ m }: { m: RegistryModel["metrics"] }) {
  const rows = [
    { k: "Ensemble (served)", v: m.ensemble },
    { k: "LightGBM quantiles", v: m.model },
    { k: "Random-walk baseline", v: m.baseline },
  ];
  return (
    <div className="scroll-x">
      <table className="table">
        <thead>
          <tr><th>Model</th><th className="num">MAE ($)</th><th className="num">RMSE ($)</th><th className="num">MAPE</th><th className="num">Direction</th><th className="num">80% band hit</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.k}>
              <td style={{ color: r.k.startsWith("Ensemble") ? "var(--accent)" : undefined }}>{r.k}</td>
              <td className="num">{num(r.v.mae, 1)}</td>
              <td className="num">{num(r.v.rmse, 1)}</td>
              <td className="num">{num(r.v.mape, 2)}%</td>
              <td className="num">{num(r.v.directional_accuracy, 1)}%</td>
              <td className="num">{num(r.v.coverage_p10_p90, 1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function ForecastPage() {
  const fc = useApi<LatestForecasts>("/predictions/latest", { refreshMs: 120_000 });
  const reg = useApi<{ models: RegistryModel[] }>("/models");
  const [h, setH] = useState(7);
  const { fmt } = useUnit();
  const f = fc.data?.forecasts.find((x) => x.horizon_days === h);
  const model = reg.data?.models.find((m) => m.horizon_days === h && m.is_production);

  return (
    <>
      <PageHead title="Forecast" lede="Three horizons, each a full distribution rather than a single number. Pick a horizon to see its fan, its drivers and how the model behind it performed out of sample.">
        <div className="seg" role="group" aria-label="Horizon">
          {[1, 7, 30].map((x) => (
            <button key={x} aria-pressed={h === x} onClick={() => setH(x)}>{x === 1 ? "1 day" : `${x} days`}</button>
          ))}
        </div>
      </PageHead>

      {fc.error && <ErrorNote message={fc.error.message} onRetry={fc.reload} />}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,8fr)_minmax(0,4fr)]">
        <section className="panel">
          <MarketPanel forecasts={fc.data?.forecasts} only={h} defaultRange={h === 30 ? 365 : h === 7 ? 120 : 60} height={460} />
        </section>
        <section className="panel flex flex-col gap-6">
          {f ? (
            <>
              <div>
                <div className="label">Median for {dateLong(f.target_date)}</div>
                <div className="numeral mt-2 text-[52px] leading-none">{fmt(f.p50)}</div>
                <div className={`mt-2 text-[15px] ${signClass(f.expected_change_pct)}`}>{pct(f.expected_change_pct)} vs the {fmt(f.base_price)} close</div>
              </div>
              <div className="grid grid-cols-2 gap-5">
                <Stat label="Low (P10)" value={fmt(f.p10)} sub="9 in 10 closes above this" />
                <Stat label="High (P90)" value={fmt(f.p90)} sub="9 in 10 closes below this" />
                <Stat label="Band width" value={`${num(f.band_width_pct, 1)}%`} sub="of today's price" />
                <Stat label="Lean" value={f.bias[0].toUpperCase() + f.bias.slice(1)} tone={f.bias === "bullish" ? "up" : f.bias === "bearish" ? "down" : "muted"} />
              </div>
              <p className="muted text-[14px]">{leanSentence(f)}.{f.model?.weight ? ` ${f.driver_summary}` : ""}</p>
              <p className="muted mt-auto text-[12.5px]">Generated {timeAgo(f.generated_at)} from the {dateLong(f.as_of_date)} close. {sourceLabel(fc.data?.data_source)}.</p>
            </>
          ) : <div className="grid gap-4"><Skeleton h={60} /><Skeleton h={120} /><Skeleton h={60} /></div>}
        </section>
      </div>

      <section className="panel mt-6">
        <h2 className="h-section mb-4">All horizons</h2>
        {fc.data ? <><TermStructure forecasts={fc.data.forecasts} selected={h} onSelect={setH} /><RupeeNote /></> : <Skeleton h={150} />}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section className="panel">
          <h2 className="h-section">{f?.model?.weight === 0 ? "What the model sees" : `Drivers behind the ${h}-day median`}</h2>
          <p className="muted mb-5 mt-1 text-[14px]">
            {f && driverNote(f)} Features are grouped into families; chips show the individual ones inside each.
          </p>
          {f ? <Drivers drivers={f.drivers} max={8} showFeatures /> : <Skeleton h={300} />}
        </section>

        <section className="panel">
          <h2 className="h-section">Model card</h2>
          {model ? (
            <>
              <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-[14px]">
                <dt className="muted">Version</dt><dd>{model.version}</dd>
                <dt className="muted">Method</dt><dd>LightGBM quantile regression + random-walk baseline, conformalized</dd>
                <dt className="muted">Trained</dt><dd>{timeAgo(model.trained_at)}, data to {model.train_end}</dd>
                <dt className="muted">Features</dt><dd>{model.features.length} technical, macro and calendar inputs</dd>
                <dt className="muted">Ensemble weight</dt><dd>{num(model.metrics.weight_model * 100, 0)}% model, {num((1 - model.metrics.weight_model) * 100, 0)}% baseline</dd>
                <dt className="muted">Band correction</dt><dd>±{num(model.metrics.conformal_qhat * 100, 2)}% (CQR)</dd>
              </dl>
              <h3 className="display mt-7 text-[18px]">Walk-forward backtest</h3>
              <p className="muted mb-3 mt-1 text-[13.5px]">
                {model.metrics.ensemble.n} out-of-sample forecasts from {model.metrics.oos_start} to {model.metrics.oos_end},
                refit regularly on an expanding window with a purge gap ({model.metrics.folds} refits, including earlier calibration rows).
                Errors are in US$ per ounce.{model.metrics.ensemble.no_change_mae != null && ` Assuming no price change at all would miss by $${num(model.metrics.ensemble.no_change_mae, 1)} on average.`}
              </p>
              <MetricsTable m={model.metrics} />
              <p className="muted mt-4 text-[13px]">
                The baseline matters: if the served ensemble does not beat a random walk with drift, the honest reading is that the market
                is close to efficient at this horizon. <MoreLink href="/accuracy">See every forecast scored</MoreLink>.
              </p>
            </>
          ) : <Skeleton h={320} className="mt-4" />}
        </section>
      </div>
      <div className="mt-8"><Disclaimer /></div>
    </>
  );
}
