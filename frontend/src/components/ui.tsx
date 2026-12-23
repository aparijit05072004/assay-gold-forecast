"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { useLive, usePrefs } from "./Providers";
import { inr, toInr10g, usd } from "@/lib/format";

/** Converts USD/oz values into the user's chosen display unit. */
export function useUnit() {
  const { unit } = usePrefs();
  const { live } = useLive();
  const fx = live?.usdinr ?? null;
  const inrMode = unit === "INR_10G" && fx != null;
  const costs = live?.assumptions;
  const conv = (usdOz: number, fxAt?: number) => (inrMode && costs ? toInr10g(usdOz, fxAt ?? fx!, costs) : usdOz);
  const fmt = (usdOz: number | null | undefined, digits?: number) =>
    usdOz == null ? "—" : inrMode ? inr(conv(usdOz), digits ?? 0) : usd(usdOz, digits ?? 2);
  return { unit, inrMode, fx, conv, fmt, suffix: inrMode ? "₹ per 10g, 24K" : "US$ per troy oz" };
}

export function Skeleton({ h = 16, w = "100%", className = "" }: { h?: number; w?: number | string; className?: string }) {
  return <div className={`skeleton ${className}`} style={{ height: h, width: w }} />;
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="inset flex items-start gap-3 p-4 text-[14px]">
      <AlertTriangle size={18} className="mt-0.5 shrink-0" style={{ color: "var(--down)" }} />
      <div className="flex-1">
        <div>{message}</div>
        {message.includes("port 8000") && (
          <div className="muted mt-1 text-[13px]">Run <code>npm run dev</code> from the project root, or start the backend with <code>uvicorn app.main:app --port 8000</code>.</div>
        )}
      </div>
      {onRetry && <button className="btn btn-quiet btn-sm" onClick={onRetry}><RefreshCw size={14} /> Retry</button>}
    </div>
  );
}

/** Number that briefly tints green/red when it ticks up/down. */
export function TickNumber({ value, children, className = "", style }: { value: number | null | undefined; children: React.ReactNode; className?: string; style?: React.CSSProperties }) {
  const prev = useRef<number | null | undefined>(value);
  const [cls, setCls] = useState("");
  useEffect(() => {
    if (prev.current != null && value != null && value !== prev.current) {
      setCls(value > prev.current ? "flash-up" : "flash-down");
      const t = setTimeout(() => setCls(""), 900);
      prev.current = value;
      return () => clearTimeout(t);
    }
    prev.current = value;
  }, [value]);
  return <span className={`${className} ${cls}`} style={style}>{children}</span>;
}

export function Sparkline({ values, width = 220, height = 44 }: { values: number[]; width?: number; height?: number }) {
  if (values.length < 2) return <div style={{ width, height }} />;
  const min = Math.min(...values), max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * width, height - 3 - ((v - min) / span) * (height - 6)]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("");
  const up = values[values.length - 1] >= values[0];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden style={{ maxWidth: "100%" }}>
      <path d={`${d}L${width} ${height}L0 ${height}Z`} fill={up ? "var(--up)" : "var(--down)"} opacity={0.08} />
      <path d={d} fill="none" stroke={up ? "var(--up)" : "var(--down)"} strokeWidth={1.4} />
      <circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r={2.6} fill={up ? "var(--up)" : "var(--down)"} />
    </svg>
  );
}

/** Horizontal P10–P90 range with P50 tick and current-price marker, on a shared scale. */
export function RangeBar({ lo, mid, hi, base, min, max }: { lo: number; mid: number; hi: number; base: number; min: number; max: number }) {
  const x = (v: number) => `${((v - min) / (max - min || 1)) * 100}%`;
  return (
    <div className="relative h-6 w-full" aria-hidden>
      <div className="absolute top-1/2 h-px w-full -translate-y-1/2" style={{ background: "rgb(var(--line) / .14)" }} />
      <div className="absolute top-1/2 h-[10px] -translate-y-1/2" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})`, background: "rgb(var(--accent-rgb) / .22)", border: "1px solid rgb(var(--accent-rgb) / .55)", borderRadius: 3 }} />
      <div className="absolute top-1/2 h-[18px] w-[2px] -translate-y-1/2" style={{ left: x(mid), background: "var(--accent)" }} />
      <div className="absolute top-1/2 h-[18px] w-0 -translate-y-1/2" style={{ left: x(base), borderLeft: "1.5px dashed var(--ink2)" }} />
    </div>
  );
}

export function Stat({ label, value, sub, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: string }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className={`numeral mt-1 text-[26px] leading-none ${tone ?? ""}`}>{value}</div>
      {sub && <div className="muted mt-1.5 text-[12.5px]">{sub}</div>}
    </div>
  );
}

export function PageHead({ title, lede, children }: { title: string; lede?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-6">
      <div>
        <h1 className="h-page">{title}</h1>
        {lede && <p className="lede mt-3">{lede}</p>}
      </div>
      {children}
    </div>
  );
}

/** Rupee forecasts are dollar forecasts at one exchange rate; say so wherever a band is shown. */
export function RupeeNote() {
  const { inrMode, fx } = useUnit();
  if (!inrMode || fx == null) return null;
  return (
    <p className="muted mt-3 text-[12.5px]">
      Rupee figures convert the dollar forecast at today&apos;s ₹{fx.toFixed(2)}. The band does not include exchange-rate risk.
    </p>
  );
}

export function Disclaimer({ compact = false }: { compact?: boolean }) {
  return (
    <p className={`muted ${compact ? "text-[12.5px]" : "text-[13px]"}`} style={{ maxWidth: "80ch" }}>
      Forecasts are statistical estimates for information and education only, not investment or financial advice.
      The shaded band is where the model expects the price to land 80% of the time.
    </p>
  );
}
