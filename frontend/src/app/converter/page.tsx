"use client";

import { useEffect, useMemo, useState } from "react";
import { RotateCcw } from "lucide-react";
import { useLive } from "@/components/Providers";
import { PageHead, Skeleton } from "@/components/ui";
import { TROY_OZ_G, inr, num, usd } from "@/lib/format";

const UNITS = [
  { id: "g", label: "Grams", grams: 1 },
  { id: "10g", label: "10 grams", grams: 10 },
  { id: "tola", label: "Tola (11.66 g)", grams: 11.6638 },
  { id: "sovereign", label: "Sovereign / pavan (8 g)", grams: 8 },
  { id: "oz", label: "Troy ounces", grams: TROY_OZ_G },
  { id: "kg", label: "Kilograms", grams: 1000 },
];
const PURITIES = [
  { id: "24K", label: "24K (999)", f: 0.999 },
  { id: "22K", label: "22K (916)", f: 0.916 },
  { id: "18K", label: "18K (750)", f: 0.75 },
  { id: "14K", label: "14K (585)", f: 0.585 },
];

function NumField({ id, label, value, onChange, step = "any", suffix }: { id: string; label: string; value: number; onChange: (v: number) => void; step?: string; suffix?: string }) {
  return (
    <div>
      <label htmlFor={id} className="label mb-1.5 block">{label}</label>
      <div className="relative">
        <input id={id} className="field" type="number" inputMode="decimal" step={step} value={Number.isFinite(value) ? value : ""}
          onChange={(e) => onChange(parseFloat(e.target.value))} />
        {suffix && <span className="muted pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px]">{suffix}</span>}
      </div>
    </div>
  );
}

export default function ConverterPage() {
  const { live } = useLive();
  const [qty, setQty] = useState(10);
  const [unit, setUnit] = useState("g");
  const [purity, setPurity] = useState("22K");
  const [usdOz, setUsdOz] = useState<number | null>(null);
  const [fx, setFx] = useState<number | null>(null);
  const [duty, setDuty] = useState(6);
  const [gst, setGst] = useState(3);
  const [premium, setPremium] = useState(0);
  const [making, setMaking] = useState(0);
  const [followLive, setFollowLive] = useState(true);
  const costs = live?.assumptions;

  useEffect(() => { // start from the server's configured rates, once
    if (!costs) return;
    setDuty(costs.import_duty_pct);
    setGst(costs.gst_pct);
    setPremium(costs.local_premium_pct);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [costs === undefined]);

  useEffect(() => {
    if (live && followLive) {
      setUsdOz(Math.round(live.xauusd * 100) / 100);
      setFx(Math.round(live.usdinr * 1e4) / 1e4);
    }
  }, [live, followLive]);

  const calc = useMemo(() => {
    if (!usdOz || !fx) return null;
    const grams = qty * (UNITS.find((u) => u.id === unit)?.grams ?? 1);
    const f = PURITIES.find((p) => p.id === purity)?.f ?? 0.999;
    const fine = grams * f;
    const metalUsd = (usdOz / TROY_OZ_G) * fine;
    const metalInr = metalUsd * fx;
    const dutyInr = metalInr * duty / 100;
    const premiumInr = (metalInr + dutyInr) * premium / 100;
    const makingInr = (metalInr + dutyInr + premiumInr) * making / 100;
    const gstInr = (metalInr + dutyInr + premiumInr + makingInr) * gst / 100;
    const total = metalInr + dutyInr + premiumInr + makingInr + gstInr;
    return { grams, fine, metalUsd, metalInr, dutyInr, premiumInr, makingInr, gstInr, total, perGram: total / grams };
  }, [qty, unit, purity, usdOz, fx, duty, gst, premium, making]);

  const parts = calc ? [
    { k: "Gold value at spot", v: calc.metalInr },
    { k: `Import duty ${num(duty, 1)}%`, v: calc.dutyInr },
    { k: `Dealer premium ${num(premium, 1)}%`, v: calc.premiumInr },
    { k: `Making charges ${num(making, 1)}%`, v: calc.makingInr },
    { k: `GST ${num(gst, 1)}%`, v: calc.gstInr },
  ] : [];

  return (
    <>
      <PageHead title="Unit and purity converter" lede="Turn the international spot price into what a piece of gold costs in India. Spot and the rupee rate follow the live feed until you type your own." />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <section className="panel grid content-start gap-5">
          <div className="grid grid-cols-[1fr_1.3fr] gap-3">
            <NumField id="qty" label="Quantity" value={qty} onChange={setQty} />
            <div>
              <label htmlFor="unit" className="label mb-1.5 block">Unit</label>
              <select id="unit" className="field" value={unit} onChange={(e) => setUnit(e.target.value)}>
                {UNITS.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
              </select>
            </div>
          </div>
          <div>
            <span className="label mb-1.5 block">Purity</span>
            <div className="seg" role="group" aria-label="Purity">
              {PURITIES.map((p) => <button key={p.id} aria-pressed={purity === p.id} onClick={() => setPurity(p.id)}>{p.label}</button>)}
            </div>
          </div>
          <hr className="rule" />
          <div className="flex items-center justify-between">
            <span className="text-[14px]">Market inputs</span>
            {followLive ? <span className="chip chip-up"><span className="dot dot-live" />Following live</span> : (
              <button className="btn btn-ghost btn-sm" onClick={() => setFollowLive(true)}><RotateCcw size={14} /> Use live prices</button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <NumField id="usdoz" label="Gold, US$ per oz" value={usdOz ?? NaN} onChange={(v) => { setFollowLive(false); setUsdOz(v); }} />
            <NumField id="fx" label="Rupees per US$" value={fx ?? NaN} onChange={(v) => { setFollowLive(false); setFx(v); }} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <NumField id="duty" label="Import duty" value={duty} onChange={setDuty} suffix="%" />
            <NumField id="gst" label="GST" value={gst} onChange={setGst} suffix="%" />
            <NumField id="prem" label="Dealer premium" value={premium} onChange={setPremium} suffix="%" />
            <NumField id="making" label="Making charges" value={making} onChange={setMaking} suffix="%" />
          </div>
          <p className="muted text-[12.5px]">{costs && <>Defaults: {num(costs.import_duty_pct, 1)}% customs duty on gold and {num(costs.gst_pct, 1)}% GST. </>}Jewellers add making charges (often 8–25%) before GST.</p>
        </section>

        <section className="panel">
          {!calc ? <Skeleton h={360} /> : (
            <>
              <div className="label">You would pay about</div>
              <div className="numeral mt-2 text-[clamp(44px,6vw,72px)] leading-none">{inr(calc.total)}</div>
              <div className="muted mt-3 text-[14.5px]">
                for {num(qty, qty % 1 ? 2 : 0)} {UNITS.find((u) => u.id === unit)?.label.toLowerCase()} of {purity} gold, which is {num(calc.fine, 3)} g of fine gold.
                That is {inr(calc.perGram)} per gram, or {usd(calc.total / (fx || 1))} at today&apos;s rupee rate.
              </div>

              <h2 className="display mt-8 text-[18px]">How the price builds up</h2>
              <div className="mt-3 grid gap-2.5">
                {parts.map((p) => (
                  <div key={p.k} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1">
                    <span className="text-[14px]">{p.k}</span>
                    <span className="text-[14px]" style={{ fontVariantNumeric: "tabular-nums" }}>{inr(p.v)}</span>
                    <div className="col-span-2 h-[5px] rounded" style={{ background: "rgb(var(--line) / .07)" }}>
                      <div className="h-full rounded" style={{ width: `${(p.v / calc.total) * 100}%`, background: "var(--accent)", opacity: p.k.startsWith("Gold") ? 1 : 0.55 }} />
                    </div>
                  </div>
                ))}
              </div>

              <h2 className="display mt-8 text-[18px]">Quick reference at these inputs</h2>
              <div className="scroll-x mt-2">
                <table className="table">
                  <thead><tr><th>Purity</th><th className="num">1 g</th><th className="num">8 g</th><th className="num">10 g</th><th className="num">1 tola</th><th className="num">100 g</th></tr></thead>
                  <tbody>
                    {PURITIES.slice(0, 3).map((p) => {
                      const g1 = (usdOz! / TROY_OZ_G) * p.f * fx! * (1 + duty / 100) * (1 + premium / 100) * (1 + making / 100) * (1 + gst / 100);
                      return (
                        <tr key={p.id}>
                          <td>{p.label}</td>
                          {[1, 8, 10, 11.6638, 100].map((g) => <td key={g} className="num">{inr(g1 * g)}</td>)}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
    </>
  );
}
