"use client";

import { useEffect, useRef } from "react";
import { RotateCcw, X } from "lucide-react";
import { useTheme } from "./Providers";
import { ACCENTS, FONT_PAIRS, FontPair, PRESETS, ThemeSettings } from "@/lib/themes";

function Slider({ label, value, min, max, step = 1, unit = "", onChange, hint }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string;
  onChange: (v: number) => void; hint?: string;
}) {
  const id = `s-${label.replace(/\W+/g, "-")}`;
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between">
        <label htmlFor={id} className="text-[14px]">{label}</label>
        <span className="muted text-[13px]" style={{ fontVariantNumeric: "tabular-nums" }}>{value}{unit}</span>
      </div>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
      {hint && <p className="muted mt-1 text-[12.5px]">{hint}</p>}
    </div>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-4 py-5" style={{ borderTop: "1px solid rgb(var(--line) / .1)" }}>
      <h3 className="display text-[18px]">{title}</h3>
      {children}
    </section>
  );
}

export default function ThemeCustomizer({ onClose }: { onClose: () => void }) {
  const { theme, set, reset } = useTheme();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    panel.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const preset = PRESETS.find((p) => p.id === theme.preset) ?? PRESETS[0];
  const accent = theme.accent ?? preset.accent;

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Appearance settings" ref={panel} tabIndex={-1}>
        <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-4" style={{ background: "inherit", borderBottom: "1px solid rgb(var(--line) / .1)" }}>
          <div>
            <h2 className="display text-[24px]">Appearance</h2>
            <p className="muted text-[13px]">Saved on this device. Changes apply instantly.</p>
          </div>
          <button className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>

        <div className="px-6 pb-8">
          <section className="grid gap-3 py-5">
            <h3 className="display text-[18px]">Theme</h3>
            <div className="grid grid-cols-2 gap-2">
              {PRESETS.map((p) => {
                const on = p.id === theme.preset;
                return (
                  <button key={p.id} onClick={() => set({ preset: p.id, accent: null })} aria-pressed={on}
                    className="flex items-center gap-3 p-2 text-left transition-colors"
                    style={{ borderRadius: "var(--radius-sm)", border: `1px solid ${on ? "var(--accent)" : "rgb(var(--line) / .12)"}`, background: on ? "rgb(var(--accent-rgb) / .08)" : "transparent", cursor: "pointer", color: "var(--ink)" }}>
                    <span className="relative h-10 w-10 shrink-0 overflow-hidden" style={{ borderRadius: 6, background: p.bg, border: "1px solid rgb(127 127 127 / .3)" }}>
                      <span className="absolute bottom-1 left-1 right-1 h-3" style={{ background: `rgb(${p.surface})`, borderRadius: 3 }} />
                      <span className="absolute right-1 top-1 h-3 w-3 rounded-full" style={{ background: p.accent }} />
                    </span>
                    <span>
                      <span className="block text-[14px]">{p.name}</span>
                      <span className="block muted text-[12px] leading-tight">{p.note}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <Group title="Accent metal">
            <div className="flex flex-wrap items-center gap-2">
              {[preset.accent, ...ACCENTS.filter((a) => a !== preset.accent)].slice(0, 7).map((a) => (
                <button key={a} onClick={() => set({ accent: a === preset.accent ? null : a })} aria-label={`Accent ${a}`} aria-pressed={accent === a}
                  className="h-8 w-8 rounded-full" style={{ background: a, cursor: "pointer", border: accent === a ? "2px solid var(--ink)" : "2px solid transparent", outline: "1px solid rgb(var(--line) / .2)", outlineOffset: 2 }} />
              ))}
              <label className="ml-1 flex items-center gap-2 text-[13px] muted">
                <input type="color" value={accent} onChange={(e) => set({ accent: e.target.value })} className="h-8 w-10 cursor-pointer rounded border-0 bg-transparent p-0" aria-label="Custom accent colour" />
                Custom
              </label>
            </div>
          </Group>

          <Group title="Buttons">
            <div className="seg w-fit" role="group" aria-label="Button style">
              {(["solid", "glass", "outline"] as const).map((s) => (
                <button key={s} aria-pressed={theme.buttonStyle === s} onClick={() => set({ buttonStyle: s })}>
                  {s[0].toUpperCase() + s.slice(1)}
                </button>
              ))}
            </div>
            <Slider label="Button opacity" value={theme.buttonAlpha} min={0} max={100} unit="%" onChange={(v) => set({ buttonAlpha: v })}
              hint={theme.buttonStyle === "outline" ? "Outline buttons have no fill; switch to Solid or Glass to use this." : theme.buttonStyle === "glass" ? "Glass caps the fill at 45% so the engraving shows through." : "Lower it for see-through buttons."} />
            <div className="flex flex-wrap gap-2 rounded-md p-3" style={{ background: "rgb(var(--line) / .04)" }}>
              <button className="btn btn-primary btn-sm">Create alert</button>
              <button className="btn btn-quiet btn-sm">Export</button>
              <button className="btn btn-ghost btn-sm">Cancel</button>
            </div>
          </Group>

          <Group title="Panels & glass">
            <Slider label="Panel opacity" value={theme.surfaceAlpha} min={20} max={100} unit="%" onChange={(v) => set({ surfaceAlpha: v })} />
            <Slider label="Background blur" value={theme.blur} min={0} max={28} unit="px" onChange={(v) => set({ blur: v })} />
            <Slider label="Corner radius" value={theme.radius} min={0} max={22} unit="px" onChange={(v) => set({ radius: v })} />
            <Slider label="Engraving" value={theme.engraving} min={0} max={100} unit="%" onChange={(v) => set({ engraving: v })}
              hint="The guilloche rosette behind the page." />
          </Group>

          <Group title="Typography & layout">
            <div className="grid gap-2">
              {(Object.keys(FONT_PAIRS) as FontPair[]).map((k) => (
                <button key={k} onClick={() => set({ fonts: k })} aria-pressed={theme.fonts === k}
                  className="flex items-baseline justify-between px-3 py-2 text-left"
                  style={{ borderRadius: "var(--radius-sm)", cursor: "pointer", color: "var(--ink)", border: `1px solid ${theme.fonts === k ? "var(--accent)" : "rgb(var(--line) / .12)"}`, background: "transparent" }}>
                  <span style={{ fontFamily: FONT_PAIRS[k].display, fontSize: 22 }}>4,182.40</span>
                  <span className="muted text-[13px]" style={{ fontFamily: FONT_PAIRS[k].body }}>{FONT_PAIRS[k].name}</span>
                </button>
              ))}
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[14px]">Density</span>
              <div className="seg" role="group" aria-label="Density">
                {(["comfortable", "compact"] as ThemeSettings["density"][]).map((d) => (
                  <button key={d} aria-pressed={theme.density === d} onClick={() => set({ density: d })}>{d[0].toUpperCase() + d.slice(1)}</button>
                ))}
              </div>
            </div>
            <label className="flex cursor-pointer items-center justify-between text-[14px]">
              Reduce motion
              <input type="checkbox" checked={theme.reduceMotion} onChange={(e) => set({ reduceMotion: e.target.checked })} style={{ accentColor: "var(--accent)", width: 18, height: 18 }} />
            </label>
          </Group>

          <button className="btn btn-quiet mt-2 w-full" onClick={reset}><RotateCcw size={15} /> Reset to default</button>
        </div>
      </aside>
    </>
  );
}
