"use client";

import { useMemo, useState } from "react";
import { FanPoint, MarketChart, OHLC, toTs } from "./charts";
import type { UTCTimestamp } from "lightweight-charts";
import { ErrorNote, Skeleton, useUnit } from "./ui";
import { useApi } from "@/lib/hooks";
import type { Forecast, History } from "@/lib/api";
import { dateShort } from "@/lib/format";

const RANGES = [
  { d: 90, l: "3M" }, { d: 180, l: "6M" }, { d: 365, l: "1Y" }, { d: 1825, l: "5Y" }, { d: 0, l: "All" },
];

/**
 * The chart's time axis is spaced by bar, not by calendar, so the fan needs a
 * point for every future session. Quantiles between horizon knots are
 * interpolated in sqrt(time), the way uncertainty grows for a random walk.
 */
function interpolateFan(list: Forecast[]): FanPoint[] {
  const f0 = list[0];
  const t0 = toTs(f0.as_of_date);
  const knots = [{ t: 0, p10: f0.base_price, p50: f0.base_price, p90: f0.base_price },
    ...list.map((f) => ({ t: (toTs(f.target_date) - t0) / 86400, p10: f.p10, p50: f.p50, p90: f.p90 }))];
  const end = knots[knots.length - 1].t;
  const out: FanPoint[] = [];
  for (let d = 0; d <= end; d++) {
    const ts = (t0 + d * 86400) as UTCTimestamp;
    const wd = new Date(ts * 1000).getUTCDay();
    const isKnot = knots.some((k) => k.t === d);
    if ((wd === 0 || wd === 6) && !isKnot) continue;
    let i = knots.findIndex((k) => k.t >= d);
    if (i <= 0) i = 1;
    const a = knots[i - 1], b = knots[i];
    const w = (Math.sqrt(d) - Math.sqrt(a.t)) / (Math.sqrt(b.t) - Math.sqrt(a.t) || 1);
    const lerp = (x: number, y: number) => x + (y - x) * Math.min(1, Math.max(0, w));
    out.push({ time: ts, p10: lerp(a.p10, b.p10), p50: lerp(a.p50, b.p50), p90: lerp(a.p90, b.p90) });
  }
  return out;
}

export default function MarketPanel({
  forecasts, height = 430, defaultRange = 180, only,
}: { forecasts: Forecast[] | undefined; height?: number; defaultRange?: number; only?: number }) {
  const [interval, setIv] = useState<"1d" | "1h">("1d");
  const [range, setRange] = useState(defaultRange);
  const { inrMode, conv, fx, suffix } = useUnit();

  const gold = useApi<History>(`/prices/history?symbol=XAUUSD&interval=${interval}&limit=${interval === "1d" ? 5000 : 1500}`,
    { refreshMs: interval === "1h" ? 60_000 : 300_000 });
  const inrHist = useApi<History>(inrMode && interval === "1d" ? "/prices/history?symbol=USDINR&interval=1d&limit=5000" : null);

  const candles: OHLC[] = useMemo(() => {
    if (!gold.data) return [];
    const fxByDay = new Map<string, number>();
    inrHist.data?.candles.forEach((c) => fxByDay.set(c.time.slice(0, 10), c.close));
    let lastFx = fx ?? 0;
    return gold.data.candles.map((c) => {
      const day = c.time.slice(0, 10);
      if (fxByDay.has(day)) lastFx = fxByDay.get(day)!;
      const k = (v: number) => (inrMode ? conv(v, interval === "1d" && fxByDay.size ? lastFx : undefined) : v);
      return { time: toTs(c.time), open: k(c.open), high: k(c.high), low: k(c.low), close: k(c.close) };
    });
    // fx intentionally excluded: re-converting every tick would rebuild the chart constantly
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gold.data, inrHist.data, inrMode, interval]);

  const list = useMemo(() => (forecasts ?? []).filter((f) => !only || f.horizon_days === only)
    .sort((a, b) => a.horizon_days - b.horizon_days), [forecasts, only]);

  const fan: FanPoint[] | undefined = useMemo(() => {
    if (interval !== "1d" || !list.length) return undefined;
    return interpolateFan(list).map((p) => ({ time: p.time, p10: conv(p.p10), p50: conv(p.p50), p90: conv(p.p90) }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, interval, inrMode]);

  const levels = useMemo(() => {
    if (interval !== "1h") return undefined;
    const f = (forecasts ?? []).find((x) => x.horizon_days === 1);
    if (!f) return undefined;
    return [
      { price: conv(f.p90), title: "1D P90", kind: "p90" as const },
      { price: conv(f.p50), title: "1D P50", kind: "p50" as const },
      { price: conv(f.p10), title: "1D P10", kind: "p10" as const },
    ];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forecasts, interval, inrMode]);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="seg" role="group" aria-label="Candle interval">
            <button aria-pressed={interval === "1d"} onClick={() => setIv("1d")}>Daily</button>
            <button aria-pressed={interval === "1h"} onClick={() => setIv("1h")}>Hourly</button>
          </div>
          {interval === "1d" && (
            <div className="seg" role="group" aria-label="History range">
              {RANGES.map((r) => (
                <button key={r.l} aria-pressed={range === r.d} onClick={() => setRange(r.d)}>{r.l}</button>
              ))}
            </div>
          )}
        </div>
        <span className="muted text-[12.5px]">{suffix}</span>
      </div>
      {gold.error ? (
        <ErrorNote message={gold.error.message} onRetry={gold.reload} />
      ) : !gold.data ? (
        <Skeleton h={height} />
      ) : (
        <MarketChart candles={candles} fan={fan} levels={levels} height={height} range={interval === "1d" ? range : 0} />
      )}
      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-[12.5px] muted">
        <span className="flex items-center gap-2"><span className="inline-block h-[2px] w-5" style={{ background: "var(--accent)" }} /> Median forecast (P50)</span>
        <span className="flex items-center gap-2"><span className="inline-block h-3 w-5" style={{ background: "rgb(var(--accent-rgb) / .18)", border: "1px dashed rgb(var(--accent-rgb) / .6)" }} /> 80% band (P10 to P90)</span>
        {list.length > 0 && interval === "1d" && <span>Fan ends {dateShort(list[list.length - 1].target_date)}</span>}
        {interval === "1h" && <span>Hourly bars; next-session forecast drawn as levels</span>}
      </div>
    </div>
  );
}
