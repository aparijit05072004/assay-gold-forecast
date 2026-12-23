"use client";

import Link from "next/link";
import type { Driver, Forecast, MacroItem } from "@/lib/api";
import { dateShort, horizonLabel, num, pct, signClass } from "@/lib/format";
import { RangeBar, useUnit } from "./ui";

/* ------------------------------------------------------------------ term structure */
export function TermStructure({ forecasts, selected, onSelect }: {
  forecasts: Forecast[]; selected?: number; onSelect?: (h: number) => void;
}) {
  const { fmt, conv } = useUnit();
  const min = Math.min(...forecasts.map((f) => conv(f.p10)), conv(forecasts[0]?.base_price ?? 0));
  const max = Math.max(...forecasts.map((f) => conv(f.p90)), conv(forecasts[0]?.base_price ?? 0));
  const pad = (max - min) * 0.06;
  return (
    <div className="scroll-x">
      <table className="table">
        <thead>
          <tr>
            <th>Horizon</th>
            <th>Target date</th>
            <th className="num">Low (P10)</th>
            <th className="num">Median (P50)</th>
            <th className="num">High (P90)</th>
            <th style={{ minWidth: 220 }}>Range vs today</th>
            <th className="num">Expected</th>
            <th className="num" title="Walk-forward backtest: share of up/down moves called correctly">Hit rate</th>
          </tr>
        </thead>
        <tbody>
          {forecasts.map((f) => {
            const on = selected === f.horizon_days;
            return (
              <tr key={f.horizon_days} onClick={onSelect ? () => onSelect(f.horizon_days) : undefined}
                style={{ cursor: onSelect ? "pointer" : undefined, background: on ? "rgb(var(--accent-rgb) / .07)" : undefined }}
                aria-selected={on || undefined}>
                <td>
                  <div className="display text-[19px]">{f.horizon_days === 1 ? "1 day" : `${f.horizon_days} days`}</div>
                  {f.horizon_days === 1 && <div className="muted text-[12px]">{horizonLabel(1)}</div>}
                </td>
                <td className="muted">{dateShort(f.target_date)}</td>
                <td className="num muted">{fmt(f.p10)}</td>
                <td className="num"><span className="numeral text-[18px]">{fmt(f.p50)}</span></td>
                <td className="num muted">{fmt(f.p90)}</td>
                <td><RangeBar lo={conv(f.p10)} mid={conv(f.p50)} hi={conv(f.p90)} base={conv(f.base_price)} min={min - pad} max={max + pad} /></td>
                <td className={`num ${signClass(f.expected_change_pct)}`}>{pct(f.expected_change_pct)}</td>
                <td className="num muted">{f.model ? `${num(f.model.backtest.directional_accuracy, 0)}%` : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------ drivers */
export function Drivers({ drivers, max = 6, showFeatures = false }: { drivers: Driver[]; max?: number; showFeatures?: boolean }) {
  const list = drivers.slice(0, max);
  const scale = Math.max(...list.map((d) => Math.abs(d.contribution_pct)), 0.01);
  return (
    <ul className="grid gap-3.5" role="list">
      {list.map((d) => {
        const w = (Math.abs(d.contribution_pct) / scale) * 50;
        const up = d.direction === "up";
        return (
          <li key={d.driver}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[14.5px]">{d.driver}</span>
              <span className={`text-[14px] ${up ? "up" : "down"}`} style={{ fontVariantNumeric: "tabular-nums" }}>{pct(d.contribution_pct, 2)}</span>
            </div>
            <div className="relative mt-1.5 h-[6px]" style={{ background: "rgb(var(--line) / .06)", borderRadius: 3 }}>
              <div className="absolute top-[-3px] h-[12px] w-px" style={{ left: "50%", background: "rgb(var(--line) / .3)" }} />
              <div className="absolute top-0 h-full" style={{
                left: up ? "50%" : `${50 - w}%`, width: `${w}%`, borderRadius: 3,
                background: up ? "var(--up)" : "var(--down)", opacity: 0.85,
              }} />
            </div>
            {d.detail && <div className="muted mt-1 text-[12.5px]">{d.detail}</div>}
            {showFeatures && (
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {d.features.map((f) => (
                  <span key={f.name} className="chip" style={{ height: 22, fontSize: 11.5 }}>
                    {f.name} <span className={signClass(f.contribution_pct)}>{pct(f.contribution_pct, 2)}</span>
                  </span>
                ))}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

export function leanSentence(f: Forecast): string {
  const dir = f.bias === "bullish" ? "leans higher" : f.bias === "bearish" ? "leans lower" : "is roughly flat";
  return `Over ${f.horizon_days === 1 ? "the next session" : `${f.horizon_days} days`} the forecast ${dir}`;
}

/** Says how much the drivers count, including when the baseline has replaced the model. */
export function driverNote(f: Forecast): string {
  const w = f.model?.weight ?? 0;
  if (w === 0) return `At this horizon the ML model has not beaten the simple baseline, so the forecast uses the baseline alone. The bars show what the model sees; they do not move the ${f.horizon_days}-day median.`;
  return `Bars show each driver's push on the ${f.horizon_days}-day median, measured with SHAP values and scaled by the model's ${Math.round(w * 100)}% share of the blend.`;
}

/* ------------------------------------------------------------------ macro board */
export function MacroBoard({ items }: { items: MacroItem[] }) {
  return (
    <div className="scroll-x"><table className="table">
      <thead>
        <tr><th>Driver</th><th className="num">Latest</th><th className="num">1 day</th><th className="num">5 days</th></tr>
      </thead>
      <tbody>
        {items.map((m) => {
          const bp = m.change_1d_bp !== undefined;
          return (
            <tr key={m.code}>
              <td>{m.label}</td>
              <td className="num">{m.unit === "%" ? `${num(m.value, 2)}%` : num(m.value, m.value > 1000 ? 0 : 2)}</td>
              <td className={`num ${signClass(bp ? m.change_1d_bp : m.change_1d_pct)}`}>
                {bp ? `${(m.change_1d_bp ?? 0) > 0 ? "+" : ""}${num(m.change_1d_bp, 0)} bp` : m.change_1d_pct == null ? "—" : pct(m.change_1d_pct)}
              </td>
              <td className={`num ${signClass(bp ? m.change_5d_bp : m.change_5d_pct)}`}>
                {bp ? `${(m.change_5d_bp ?? 0) > 0 ? "+" : ""}${num(m.change_5d_bp, 0)} bp` : m.change_5d_pct == null ? "—" : pct(m.change_5d_pct)}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

export function MoreLink({ href, children }: { href: string; children: React.ReactNode }) {
  return <Link href={href} className="text-[13.5px] underline decoration-1 underline-offset-4" style={{ color: "var(--accent)", textDecorationColor: "rgb(var(--accent-rgb) / .4)" }}>{children}</Link>;
}
