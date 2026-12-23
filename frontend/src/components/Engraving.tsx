"use client";

import { useMemo } from "react";

/**
 * Guilloche rosette — the engraved line-work found on banknotes, bullion
 * certificates and assay papers. Generated procedurally (no image assets):
 * each ring is a closed curve whose radius is modulated by two harmonics.
 * Visibility is controlled by the "Engraving" setting in the customizer.
 */
function rosette(size: number, rings: number, petals: number, seed: number): string[] {
  const c = size / 2;
  const paths: string[] = [];
  const steps = 900;
  for (let i = 0; i < rings; i++) {
    const base = size * 0.16 + i * (size * 0.3) / rings;
    const amp = size * (0.028 + 0.012 * Math.sin(i * 0.7 + seed));
    const phase = (i * Math.PI) / rings;
    let d = "";
    for (let s = 0; s <= steps; s++) {
      const t = (s / steps) * Math.PI * 2;
      const r =
        base +
        amp * Math.sin(petals * t + phase) +
        amp * 0.45 * Math.sin((petals * 3 + 1) * t - phase * 2);
      const x = c + r * Math.cos(t);
      const y = c + r * Math.sin(t);
      d += (s === 0 ? "M" : "L") + x.toFixed(1) + " " + y.toFixed(1);
    }
    paths.push(d + "Z");
  }
  return paths;
}

export default function Engraving() {
  const paths = useMemo(() => rosette(1000, 34, 18, 1.3), []);
  const inner = useMemo(() => rosette(1000, 14, 36, 2.1).map((p) => p), []);
  return (
    <div className="engraving" aria-hidden>
      <svg
        viewBox="0 0 1000 1000"
        style={{ width: "min(1100px, 120vw)", height: "auto", top: "-280px", right: "-300px" }}
      >
        <g fill="none" stroke="currentColor" strokeWidth={0.6} strokeOpacity={0.22}>
          {paths.map((d, i) => <path key={i} d={d} />)}
        </g>
        <g fill="none" stroke="currentColor" strokeWidth={0.5} strokeOpacity={0.16} transform="translate(500 500) scale(0.5) translate(-500 -500)">
          {inner.map((d, i) => <path key={i} d={d} />)}
        </g>
      </svg>
    </div>
  );
}
