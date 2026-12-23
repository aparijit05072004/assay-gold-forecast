"use client";

import { useState } from "react";
import { Check, Minus } from "lucide-react";
import { useLive } from "@/components/Providers";
import MarketPanel from "@/components/MarketPanel";
import { Drivers, MacroBoard, MoreLink, TermStructure, driverNote, leanSentence } from "@/components/forecast-parts";
import { Disclaimer, ErrorNote, RupeeNote, Skeleton, Sparkline, TickNumber, useUnit } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Accuracy, LatestForecasts, MacroItem } from "@/lib/api";
import { dateShort, inr, num, pct, signClass, sourceLabel, usd } from "@/lib/format";

function AssaySlip() {
  const { live, status } = useLive();
  const { inrMode } = useUnit();
  if (!live) {
    return (
      <div className="panel grid gap-4">
        <Skeleton h={14} w={120} /><Skeleton h={72} w="80%" /><Skeleton h={14} w="60%" /><Skeleton h={90} />
        {status === "offline" && <ErrorNote message="Can't reach the API. Start the backend on port 8000." />}
      </div>
    );
  }
  const main = inrMode ? live.inr_per_10g["24K"] : live.xauusd;
  const chg = inrMode ? live.inr_change_pct["24K"] : live.change_24h_pct;
  const absChg = inrMode ? live.inr_per_10g["24K"] * (1 - 1 / (1 + (chg ?? 0) / 100)) : live.xauusd - live.prev_close;
  const lo = live.day_low ?? live.xauusd, hi = live.day_high ?? live.xauusd;
  const pos = hi > lo ? ((live.xauusd - lo) / (hi - lo)) * 100 : 50;
  const stamps: { k: "24K" | "22K" | "18K"; mark: string }[] = [
    { k: "24K", mark: "999" }, { k: "22K", mark: "916" }, { k: "18K", mark: "750" },
  ];

  return (
    <div className="panel flex h-full flex-col">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-[15px]" style={{ fontWeight: 500 }}>{inrMode ? "24K gold, per 10 grams" : "Gold spot, per troy ounce"}</h1>
        {live.source === "simulated" ? (
          <span className="chip chip-accent" title="These ticks are generated around the last close. They are not market quotes.">Simulated ticks</span>
        ) : (
          <span className={`chip ${live.market_open ? "chip-up" : ""}`}>
            <span className={`dot ${live.market_open ? "dot-live" : ""}`} />{live.market_open ? "Market open" : "Market closed"}
          </span>
        )}
      </div>

      <TickNumber value={main} className="numeral mt-4 block" style={{ fontSize: "clamp(52px, 6.4vw, 86px)", lineHeight: 0.95 }}>
        {inrMode ? inr(main) : usd(main)}
      </TickNumber>
      <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[15px]">
        <span className={signClass(chg)}>{absChg >= 0 ? "+" : "−"}{inrMode ? inr(Math.abs(absChg)) : usd(Math.abs(absChg))}</span>
        <span className={signClass(chg)}>{pct(chg)}</span>
        <span className="muted">since previous close</span>
      </div>
      <div className="muted mt-1 text-[13.5px]">
        {inrMode ? <>Spot {usd(live.xauusd)} per oz at ₹{num(live.usdinr, 2)} per dollar</> : <>₹{num(live.usdinr, 2)} per dollar</>}
      </div>

      <div className="mt-6">
        <div className="flex justify-between text-[12.5px] muted"><span>Session low {usd(lo)}</span><span>High {usd(hi)}</span></div>
        <div className="relative mt-1.5 h-[4px] rounded" style={{ background: "rgb(var(--line) / .1)" }}>
          <div className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full" style={{ left: `${pos}%`, background: "var(--accent)", boxShadow: "0 0 0 3px rgb(var(--accent-rgb) / .2)" }} />
        </div>
      </div>

      <hr className="rule my-6" />
      <div className="grid gap-3.5">
        {stamps.map((s) => (
          <div key={s.k} className="flex items-center gap-4">
            <span className="hallmark" title={`${s.k} hallmark fineness ${s.mark}`}>{s.mark}</span>
            <div className="flex-1">
              <div className="text-[13px] muted">{s.k} per 10g</div>
              <TickNumber value={live.inr_per_10g[s.k]} className="numeral text-[24px] leading-tight">{inr(live.inr_per_10g[s.k])}</TickNumber>
            </div>
            <span className={`text-[13px] ${signClass(live.inr_change_pct[s.k])}`}>{pct(live.inr_change_pct[s.k])}</span>
          </div>
        ))}
      </div>
      <p className="muted mt-4 text-[12.5px]">Includes {num(live.assumptions.import_duty_pct, 1)}% import duty and {num(live.assumptions.gst_pct, 1)}% GST. Adjust these in the <MoreLink href="/converter">converter</MoreLink>.</p>

      <div className="mt-auto pt-6">
        <Sparkline values={live.spark} width={420} height={46} />
        <div className="muted mt-1 flex justify-between text-[12px]">
          <span>Last {live.spark.length} ticks</span>
          <span>{sourceLabel(live.data_source)}</span>
        </div>
      </div>
    </div>
  );
}

function TrackStrip() {
  const { data } = useApi<Accuracy>("/predictions/accuracy?horizon=1", { refreshMs: 300_000 });
  const h = data?.horizons[0];
  if (!h || !h.series.length) return null;
  const last = h.series.slice(-20);
  return (
    <section className="panel mt-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="h-section">Track record</h2>
          <p className="muted mt-1 text-[14px]">The last {last.length} next-session forecasts, scored against the close that followed.</p>
        </div>
        <div className="flex gap-8">
          <div><div className="label">Direction right, 30d</div><div className="numeral text-[26px]">{num(h.rolling_30d.directional_accuracy, 0)}%</div></div>
          <div><div className="label">Inside band, 30d</div><div className="numeral text-[26px]">{num(h.rolling_30d.band_coverage, 0)}%</div></div>
          <div><div className="label">Avg. miss, 30d</div><div className="numeral text-[26px]">{num(h.rolling_30d.mape, 2)}%</div></div>
        </div>
      </div>
      <div className="mt-5 grid grid-cols-10 gap-1.5 md:grid-cols-20">
        {last.map((r) => (
          <div key={r.as_of_date} title={`${dateShort(r.target_date)}: forecast ${usd(r.p50)}, actual ${usd(r.actual)} (${pct(r.pct_error)})`}
            className="grid place-items-center py-2" style={{
              borderRadius: "var(--radius-sm)",
              background: r.direction_correct ? "color-mix(in srgb, var(--up) 16%, transparent)" : "rgb(var(--line) / .05)",
              border: `1px solid ${r.within_band ? "rgb(var(--accent-rgb) / .45)" : "rgb(var(--line) / .1)"}`,
            }}>
            {r.direction_correct ? <Check size={14} className="up" /> : <Minus size={14} className="muted" />}
            <span className="muted mt-0.5 text-[10.5px]">{dateShort(r.target_date).split(" ")[0]}</span>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3 text-[12.5px] muted">
        <span>Tick = direction called correctly. Gold outline = close landed inside the 80% band.</span>
        <MoreLink href="/accuracy">Full ledger and error metrics</MoreLink>
      </div>
    </section>
  );
}

export default function Dashboard() {
  const fc = useApi<LatestForecasts>("/predictions/latest", { refreshMs: 120_000 });
  const macro = useApi<{ items: MacroItem[] }>("/prices/macro", { refreshMs: 300_000 });
  const [h, setH] = useState(7);
  const { fmt } = useUnit();
  const forecasts = fc.data?.forecasts;
  const sel = forecasts?.find((f) => f.horizon_days === h) ?? forecasts?.[0];

  return (
    <>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)]">
        <AssaySlip />
        <div className="panel">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="h-section">Price and forecast fan</h2>
            {forecasts && <span className="muted text-[13px]">Conditioned on the {dateShort(forecasts[0].as_of_date)} close</span>}
          </div>
          <MarketPanel forecasts={forecasts} height={470} />
        </div>
      </div>

      <section className="panel mt-6">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="h-section">Where the model expects gold to settle</h2>
            {sel ? (
              <p className="muted mt-1 text-[14.5px]" style={{ maxWidth: "75ch" }}>
                {leanSentence(sel)}: median {fmt(sel.p50)}, with an 80% chance of landing between {fmt(sel.p10)} and {fmt(sel.p90)}.
              </p>
            ) : <Skeleton h={14} w={420} className="mt-2" />}
          </div>
          <MoreLink href="/forecast">Forecast detail and model card</MoreLink>
        </div>
        {fc.error ? <ErrorNote message={fc.error.message} onRetry={fc.reload} />
          : forecasts ? <><TermStructure forecasts={forecasts} selected={h} onSelect={setH} /><RupeeNote /></>
          : <div className="grid gap-3"><Skeleton h={44} /><Skeleton h={44} /><Skeleton h={44} /></div>}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <section className="panel">
          <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
            <h2 className="h-section">{sel?.model?.weight === 0 ? "What the model sees" : "What is moving the forecast"}</h2>
            <div className="seg" role="group" aria-label="Horizon">
              {(forecasts ?? []).map((f) => (
                <button key={f.horizon_days} aria-pressed={h === f.horizon_days} onClick={() => setH(f.horizon_days)}>
                  {f.horizon_days === 1 ? "1D" : `${f.horizon_days}D`}
                </button>
              ))}
            </div>
          </div>
          <p className="muted mb-5 text-[14px]" style={{ maxWidth: "68ch" }}>
            {sel?.model?.weight ? `${sel.driver_summary} ` : ""}{sel && driverNote(sel)}
          </p>
          {sel ? <Drivers drivers={sel.drivers} /> : <div className="grid gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} h={30} />)}</div>}
        </section>
        <section className="panel">
          <h2 className="h-section mb-1">Macro board</h2>
          <p className="muted mb-4 text-[14px]">The cross-asset inputs the model reads each day.</p>
          {macro.data ? <MacroBoard items={macro.data.items} /> : macro.error ? <ErrorNote message={macro.error.message} /> : <Skeleton h={260} />}
          {fc.data && <p className="muted mt-4 text-[12.5px]">Source: {sourceLabel(fc.data.data_source)}</p>}
        </section>
      </div>

      <TrackStrip />
      <div className="mt-8"><Disclaimer /></div>
    </>
  );
}
