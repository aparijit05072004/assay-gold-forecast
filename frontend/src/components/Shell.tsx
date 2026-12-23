"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Bell, LogOut, Menu, SlidersHorizontal, X } from "lucide-react";
import { useAuth, useLive, usePrefs } from "./Providers";
import ThemeCustomizer from "./ThemeCustomizer";
import Engraving from "./Engraving";
import { DEMO, REPO_URL, demoMeta } from "@/lib/demo";
import { dateLong, inr, num, pct, signClass, sourceLabel, usd } from "@/lib/format";

const NAV = [
  { href: "/", label: "Dashboard" },
  { href: "/forecast", label: "Forecast" },
  { href: "/accuracy", label: "Track record" },
  { href: "/converter", label: "Converter" },
  { href: "/alerts", label: "Alerts" },
  { href: "/system", label: "System" },
];

export function Mark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size * 1.45} height={size} viewBox="0 0 58 40" aria-hidden>
      <path d="M8 1h42l7 19-7 19H8L1 20z" fill="none" stroke="var(--accent)" strokeWidth="1.6" />
      <path d="M11.5 5h35l5.5 15-5.5 15h-35L6 20z" fill="none" stroke="var(--accent)" strokeWidth="0.7" strokeOpacity=".6" />
      <text x="29" y="27" textAnchor="middle" fontFamily="var(--font-display)" fontSize="19" fill="var(--accent)">Au</text>
    </svg>
  );
}

function Tape() {
  const { live, status } = useLive();
  const items = live
    ? [
        { k: "XAU/USD", v: usd(live.xauusd), c: live.change_24h_pct },
        { k: "24K ₹/10g", v: inr(live.inr_per_10g["24K"]), c: live.inr_change_pct["24K"] },
        { k: "22K ₹/10g", v: inr(live.inr_per_10g["22K"]), c: live.inr_change_pct["22K"] },
        { k: "USD/INR", v: num(live.usdinr, 3), c: live.usdinr_change_pct },
        { k: "XAG/USD", v: usd(live.xagusd), c: live.xagusd_change_pct },
        { k: "DXY", v: num(live.dxy, 2), c: live.dxy_change_pct },
      ]
    : [];
  const dot = status === "live" ? "var(--up)" : status === "polling" ? "var(--accent)" : "var(--down)";
  const statusText =
    status === "live" ? (live?.market_open === false ? "Market closed" : "Streaming")
    : status === "polling" ? "Polling every 5s" : status === "connecting" ? "Connecting" : "API offline";
  return (
    <div className="tape relative z-10">
      <div className="mx-auto flex max-w-[1320px] items-center gap-6 px-5 py-2 text-[13px] scroll-x">
        <span className="flex shrink-0 items-center gap-2 muted">
          <span className={`dot ${status === "live" ? "dot-live" : ""}`} style={{ color: dot }} />
          {statusText}
        </span>
        {live && (
          <span className="shrink-0" style={{ color: "var(--accent)" }} title="Where prices come from">
            {sourceLabel(live.data_source)}{live.source === "simulated" ? live.data_source === "synthetic" ? "" : ", simulated ticks" : ", live quotes"}
          </span>
        )}
        {items.map((it) => (
          <span key={it.k} className="flex shrink-0 items-baseline gap-2">
            <span className="muted">{it.k}</span>
            <span style={{ fontVariantNumeric: "tabular-nums" }}>{it.v}</span>
            <span className={signClass(it.c)}>{pct(it.c)}</span>
          </span>
        ))}

      </div>
    </div>
  );
}

/** Always visible in the static demo, so nobody mistakes synthetic numbers for the gold price. */
function DemoBanner() {
  const [made, setMade] = useState("");
  useEffect(() => { demoMeta().then((m) => setMade(dateLong(m.generated_at))).catch(() => {}); }, []);
  return (
    <div className="relative z-20 px-5 py-2 text-center text-[13.5px]" style={{ background: "var(--accent)", color: "var(--accent-ink)" }}>
      <strong style={{ fontWeight: 600 }}>Demo with made-up prices.</strong> This is a synthetic market{made && `, generated ${made}`}, not real gold rates.{" "}
      <a href={REPO_URL} style={{ textDecoration: "underline", textUnderlineOffset: 3 }}>Run the full app from GitHub</a>
    </div>
  );
}

function UnitToggle() {
  const { unit, setUnit } = usePrefs();
  return (
    <div className="seg" role="group" aria-label="Display unit">
      <button aria-pressed={unit === "USD_OZ"} onClick={() => setUnit("USD_OZ")}>$ / oz</button>
      <button aria-pressed={unit === "INR_10G"} onClick={() => setUnit("INR_10G")}>₹ / 10g</button>
    </div>
  );
}

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { user, signOut } = useAuth();
  const [custom, setCustom] = useState(false);
  const [menu, setMenu] = useState(false);
  const firstRender = useRef(true);
  useEffect(() => {
    if (firstRender.current) { firstRender.current = false; return; }
    setMenu(false);
  }, [path]);

  return (
    <>
      <Engraving />
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 btn btn-primary">Skip to content</a>
      {DEMO && <DemoBanner />}
      <header className="relative z-20" style={{ background: "rgb(var(--surface) / calc(var(--surface-alpha) * 0.6))", backdropFilter: "blur(var(--blur))", WebkitBackdropFilter: "blur(var(--blur))", borderBottom: "1px solid rgb(var(--line) / .1)" }}>
        <div className="mx-auto flex h-16 max-w-[1320px] items-center gap-4 px-5">
          <Link href="/" className="flex items-center gap-3" aria-label="Assay home">
            <Mark />
            <span className="display text-[22px]">Assay</span>
          </Link>
          <nav className="ml-6 hidden items-center gap-1 lg:flex" aria-label="Main">
            {NAV.map((n) => {
              const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
              return (
                <Link key={n.href} href={n.href} aria-current={active ? "page" : undefined}
                  className="relative rounded-md px-3 py-2 text-[14px] transition-colors"
                  style={{ color: active ? "var(--ink)" : "var(--ink2)" }}>
                  {n.label}
                  {active && <span className="absolute inset-x-3 -bottom-[13px] h-[2px]" style={{ background: "var(--accent)" }} />}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <div className="hidden sm:block"><UnitToggle /></div>
            <button className="btn btn-quiet btn-sm" onClick={() => setCustom(true)} aria-label="Customize appearance">
              <SlidersHorizontal size={15} /> <span className="hidden md:inline">Appearance</span>
            </button>
            {DEMO ? null : user ? (
              <>
                <Link href="/alerts" className="btn btn-ghost btn-sm hidden md:inline-flex"><Bell size={15} /> {user.display_name || user.email.split("@")[0]}</Link>
                <button className="btn btn-ghost btn-sm btn-icon" onClick={signOut} aria-label="Sign out" title="Sign out"><LogOut size={15} /></button>
              </>
            ) : (
              <Link href="/login" className="btn btn-primary btn-sm">Sign in</Link>
            )}
            <button className="btn btn-ghost btn-sm btn-icon lg:hidden" onClick={() => setMenu((m) => !m)} aria-label="Menu" aria-expanded={menu}>
              {menu ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>
        {menu && (
          <nav className="border-t px-5 pb-4 pt-2 lg:hidden hairline" aria-label="Mobile">
            <div className="mb-3 sm:hidden"><UnitToggle /></div>
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className="block py-2 text-[15px]" style={{ color: path === n.href ? "var(--accent)" : "var(--ink)" }}>{n.label}</Link>
            ))}
          </nav>
        )}
      </header>
      <Tape />
      <main id="main" className="relative z-10 mx-auto max-w-[1320px] px-5 pb-20 pt-8">{children}</main>
      <footer className="relative z-10" style={{ background: "var(--bg2)", borderTop: "1px solid rgb(var(--line) / .1)" }}>
        <div className="mx-auto grid max-w-[1320px] gap-6 px-5 py-10 md:grid-cols-[1fr_2fr]">
          <div className="flex items-start gap-3">
            <Mark size={26} />
            <div>
              <div className="display text-[20px]">Assay</div>
              <div className="muted text-[13px]">Gold price forecasting, tested in the open.</div>
            </div>
          </div>
          <p className="muted text-[13px] leading-relaxed" style={{ maxWidth: "78ch" }}>
            <strong style={{ color: "var(--ink)", fontWeight: 600 }}>Not investment advice.</strong> Forecasts on this site are
            statistical estimates produced by machine-learning models for information and education only. They can be wrong,
            sometimes by a wide margin. Past accuracy does not guarantee future results. INR rates include configurable import duty
            and GST assumptions and will differ from your jeweller&apos;s quote. Consult a registered adviser before making financial decisions.
          </p>
        </div>
      </footer>
      {custom && <ThemeCustomizer onClose={() => setCustom(false)} />}
    </>
  );
}
