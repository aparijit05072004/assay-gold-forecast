export const TROY_OZ_G = 31.1034768;

const nf = (min: number, max: number, locale = "en-US") =>
  new Intl.NumberFormat(locale, { minimumFractionDigits: min, maximumFractionDigits: max });

export function usd(v: number | null | undefined, digits = 2): string {
  if (v == null || !isFinite(v)) return "—";
  return "$" + nf(digits, digits).format(v);
}

export function inr(v: number | null | undefined, digits = 0): string {
  if (v == null || !isFinite(v)) return "—";
  return "₹" + nf(digits, digits, "en-IN").format(v);
}

export function num(v: number | null | undefined, digits = 2, locale = "en-US"): string {
  if (v == null || !isFinite(v)) return "—";
  return nf(digits, digits, locale).format(v);
}

export function pct(v: number | null | undefined, digits = 2, signed = true): string {
  if (v == null || !isFinite(v)) return "—";
  const s = nf(digits, digits).format(Math.abs(v));
  if (!signed) return `${s}%`;
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${s}%`;
}

export function signClass(v: number | null | undefined): string {
  if (v == null || !isFinite(v) || Math.abs(v) < 1e-9) return "muted";
  return v > 0 ? "up" : "down";
}

export function dateShort(iso: string): string {
  const d = new Date(iso.length === 10 ? iso + "T00:00:00Z" : iso);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

export function dateLong(iso: string): string {
  const d = new Date(iso.length === 10 ? iso + "T00:00:00Z" : iso);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 5) return "just now";
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function horizonLabel(h: number): string {
  return h === 1 ? "Next session" : `${h} days`;
}

export function sourceLabel(s: string | undefined): string {
  if (!s) return "Unknown source";
  if (s === "yfinance") return "Yahoo Finance + FRED";
  if (s === "synthetic") return "Synthetic demo market";
  if (s === "simulated") return "Simulated ticks";
  return s;
}

/** USD/oz -> INR per 10 g at a purity, with duty/GST multipliers. */
export function toInr10g(usdOz: number, usdInr: number, purity = 0.999, duty = 6, gst = 3, premium = 0): number {
  return (usdOz / TROY_OZ_G) * 10 * usdInr * (1 + duty / 100) * (1 + premium / 100) * (1 + gst / 100) * purity;
}
