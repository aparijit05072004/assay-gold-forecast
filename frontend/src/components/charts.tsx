"use client";

import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  IChartApi,
  ISeriesApi,
  ISeriesPrimitive,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  LineSeries,
  LineStyle,
  SeriesAttachedParameter,
  SeriesType,
  Time,
  UTCTimestamp,
  createChart,
} from "lightweight-charts";
import type { CanvasRenderingTarget2D } from "fancy-canvas";
import { useTheme } from "./Providers";

export const toTs = (iso: string): UTCTimestamp =>
  Math.floor(new Date(iso.length === 10 ? iso + "T00:00:00Z" : iso).getTime() / 1000) as UTCTimestamp;

/* ------------------------------------------------------------------ theme bridge */
function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
function rgba(triplet: string, a: number) {
  const [r, g, b] = triplet.split(/\s+/).map(Number);
  return `rgba(${r}, ${g}, ${b}, ${a})`;
}
function hexA(hex: string, a: number) {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}
export function palette() {
  return {
    ink: cssVar("--ink"),
    ink2: cssVar("--ink2"),
    line: cssVar("--line"),
    accent: cssVar("--accent"),
    up: cssVar("--up"),
    down: cssVar("--down"),
    font: cssVar("--font-body"),
  };
}
function chartOptions(height: number) {
  const p = palette();
  return {
    height,
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: "transparent" },
      textColor: p.ink2,
      fontFamily: p.font,
      fontSize: 12,
      attributionLogo: false,
    },
    grid: {
      vertLines: { color: rgba(p.line, 0.05) },
      horzLines: { color: rgba(p.line, 0.06) },
    },
    rightPriceScale: { borderColor: rgba(p.line, 0.12), scaleMargins: { top: 0.08, bottom: 0.08 } },
    timeScale: { borderColor: rgba(p.line, 0.12), rightOffset: 4, timeVisible: false },
    crosshair: {
      mode: CrosshairMode.Normal,
      vertLine: { color: rgba(p.line, 0.35), labelBackgroundColor: p.accent, style: LineStyle.Dashed },
      horzLine: { color: rgba(p.line, 0.35), labelBackgroundColor: p.accent, style: LineStyle.Dashed },
    },
    localization: { priceFormatter: (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: v > 1000 ? 0 : 2 }) },
  };
}

/* ------------------------------------------------------------------ fan primitive */
export type BandPoint = { time: UTCTimestamp; lo: number; hi: number };

class BandRenderer implements IPrimitivePaneRenderer {
  constructor(private pts: { x: number; lo: number; hi: number }[], private fill: string, private edge: string) {}
  draw(target: CanvasRenderingTarget2D) {
    if (this.pts.length < 2) return;
    target.useBitmapCoordinateSpace(({ context: ctx, horizontalPixelRatio: hr, verticalPixelRatio: vr }) => {
      ctx.beginPath();
      this.pts.forEach((p, i) => (i ? ctx.lineTo(p.x * hr, p.hi * vr) : ctx.moveTo(p.x * hr, p.hi * vr)));
      for (let i = this.pts.length - 1; i >= 0; i--) ctx.lineTo(this.pts[i].x * hr, this.pts[i].lo * vr);
      ctx.closePath();
      ctx.fillStyle = this.fill;
      ctx.fill();
      ctx.lineWidth = 1 * hr;
      ctx.strokeStyle = this.edge;
      ctx.setLineDash([4 * hr, 4 * hr]);
      for (const key of ["hi", "lo"] as const) {
        ctx.beginPath();
        this.pts.forEach((p, i) => (i ? ctx.lineTo(p.x * hr, p[key] * vr) : ctx.moveTo(p.x * hr, p[key] * vr)));
        ctx.stroke();
      }
      ctx.setLineDash([]);
    });
  }
}

export class FanBand implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private view: IPrimitivePaneView;
  constructor(private points: BandPoint[], private fill: string, private edge: string) {
    const self = this;
    this.view = {
      zOrder: () => "bottom",
      renderer() {
        if (!self.chart || !self.series) return null;
        const ts = self.chart.timeScale();
        const pts: { x: number; lo: number; hi: number }[] = [];
        for (const p of self.points) {
          const x = ts.timeToCoordinate(p.time);
          const lo = self.series.priceToCoordinate(p.lo);
          const hi = self.series.priceToCoordinate(p.hi);
          if (x !== null && lo !== null && hi !== null) pts.push({ x, lo, hi });
        }
        return new BandRenderer(pts, self.fill, self.edge);
      },
    };
  }
  attached(p: SeriesAttachedParameter<Time>) {
    this.chart = p.chart as IChartApi;
    this.series = p.series as ISeriesApi<SeriesType>;
    this.requestUpdate = p.requestUpdate;
  }
  detached() { this.chart = null; this.series = null; }
  setPoints(points: BandPoint[]) { this.points = points; this.requestUpdate?.(); }
  paneViews() { return [this.view]; }
  updateAllViews() {}
  autoscaleInfo() {
    if (!this.points.length) return null;
    return {
      priceRange: {
        minValue: Math.min(...this.points.map((p) => p.lo)),
        maxValue: Math.max(...this.points.map((p) => p.hi)),
      },
    };
  }
}

/* ------------------------------------------------------------------ market chart */
export type OHLC = { time: UTCTimestamp; open: number; high: number; low: number; close: number };
export type FanPoint = { time: UTCTimestamp; p10: number; p50: number; p90: number };

export function MarketChart({
  candles, fan, levels, height = 420, range,
}: {
  candles: OHLC[];
  fan?: FanPoint[];
  levels?: { price: number; title: string; kind: "p10" | "p50" | "p90" }[];
  height?: number;
  range?: number; // days of history to show (0 = all)
}) {
  const el = useRef<HTMLDivElement>(null);
  const { version } = useTheme();

  useEffect(() => {
    if (!el.current || candles.length === 0) return;
    const p = palette();
    const chart = createChart(el.current, chartOptions(height));
    const cs = chart.addSeries(CandlestickSeries, {
      upColor: p.up, downColor: p.down, borderUpColor: p.up, borderDownColor: p.down,
      wickUpColor: hexA(p.up, 0.8), wickDownColor: hexA(p.down, 0.8), priceLineColor: p.accent,
    });
    cs.setData(candles);

    if (fan && fan.length > 1) {
      const mid = chart.addSeries(LineSeries, {
        color: p.accent, lineWidth: 2, lineStyle: LineStyle.Solid, priceLineVisible: false, lastValueVisible: true,
        crosshairMarkerRadius: 4, title: "P50",
      });
      mid.setData(fan.map((f) => ({ time: f.time, value: f.p50 })));
      mid.attachPrimitive(new FanBand(fan.map((f) => ({ time: f.time, lo: f.p10, hi: f.p90 })), hexA(p.accent, 0.14), hexA(p.accent, 0.55)));
    }
    for (const lv of levels ?? []) {
      cs.createPriceLine({
        price: lv.price, title: lv.title, color: lv.kind === "p50" ? p.accent : hexA(p.accent, 0.6),
        lineStyle: lv.kind === "p50" ? LineStyle.Solid : LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true,
      });
    }
    const last = candles[candles.length - 1].time;
    const end = fan && fan.length ? fan[fan.length - 1].time : last;
    if (range && range > 0) {
      chart.timeScale().setVisibleRange({ from: (last - range * 86400) as UTCTimestamp, to: end });
    } else {
      chart.timeScale().fitContent();
    }
    return () => chart.remove();
  }, [candles, fan, levels, height, range, version]);

  return <div ref={el} style={{ height, width: "100%" }} />;
}

/* ------------------------------------------------------------------ ledger chart */
export function LedgerChart({
  actual, predicted, height = 340,
}: {
  actual: { time: UTCTimestamp; value: number }[];
  predicted: FanPoint[];
  height?: number;
}) {
  const el = useRef<HTMLDivElement>(null);
  const { version } = useTheme();
  useEffect(() => {
    if (!el.current || actual.length === 0) return;
    const p = palette();
    const chart = createChart(el.current, chartOptions(height));
    const a = chart.addSeries(LineSeries, { color: p.ink, lineWidth: 2, title: "Actual", priceLineVisible: false });
    a.setData(actual);
    const m = chart.addSeries(LineSeries, {
      color: p.accent, lineWidth: 2, lineStyle: LineStyle.Dotted, title: "Forecast P50", priceLineVisible: false, lastValueVisible: false,
    });
    m.setData(predicted.map((f) => ({ time: f.time, value: f.p50 })));
    m.attachPrimitive(new FanBand(predicted.map((f) => ({ time: f.time, lo: f.p10, hi: f.p90 })), hexA(p.accent, 0.12), hexA(p.accent, 0.4)));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [actual, predicted, height, version]);
  return <div ref={el} style={{ height, width: "100%" }} />;
}
