// Theme engine: presets + user overrides, all expressed as CSS custom properties.
// The same data drives the no-flash boot script in layout.tsx and the customizer.

export type ThemePreset = {
  id: string;
  name: string;
  note: string;
  mode: "dark" | "light";
  bg: string;       // page
  bg2: string;      // deepest layer (tape, footer)
  surface: string;  // "r g b" panel base (alpha applied separately)
  ink: string;
  ink2: string;
  line: string;     // "r g b" hairline base
  accent: string;
  accentInk: string;
  up: string;
  down: string;
};

export const PRESETS: ThemePreset[] = [
  {
    id: "smelt", name: "Smelt", note: "Warm crucible dark", mode: "dark",
    bg: "#17120c", bg2: "#100c08", surface: "36 28 19", ink: "#efe4cc", ink2: "#a8997c",
    line: "239 228 204", accent: "#d9a441", accentInk: "#1a1206", up: "#73b89d", down: "#d6694d",
  },
  {
    id: "sapphire", name: "Sapphire Vault", note: "Deep navy and bullion", mode: "dark",
    bg: "#0d1626", bg2: "#09101c", surface: "21 33 55", ink: "#e6eaf2", ink2: "#8c9ab3",
    line: "214 224 240", accent: "#e1b866", accentInk: "#141006", up: "#5bc0a6", down: "#e3755d",
  },
  {
    id: "verdigris", name: "Verdigris", note: "Patina green and brass", mode: "dark",
    bg: "#0e1d1b", bg2: "#091412", surface: "21 43 40", ink: "#e3eee8", ink2: "#8fa9a0",
    line: "214 236 228", accent: "#cfa95e", accentInk: "#151005", up: "#84d4b4", down: "#e3805f",
  },
  {
    id: "rose", name: "Rose Gold", note: "Plum dark, copper alloy", mode: "dark",
    bg: "#1b1216", bg2: "#130c0f", surface: "45 29 35", ink: "#f3e3e3", ink2: "#b39a9f",
    line: "243 227 227", accent: "#e6a68c", accentInk: "#1d0f0a", up: "#8fc9a8", down: "#e66f6f",
  },
  {
    id: "ledger", name: "Ledger", note: "Banknote green paper", mode: "light",
    bg: "#e3eae3", bg2: "#d4ddd5", surface: "247 250 246", ink: "#13261c", ink2: "#4f6657",
    line: "19 38 28", accent: "#8f6b1f", accentInk: "#fffaf0", up: "#1f7a55", down: "#a8412f",
  },
  {
    id: "platinum", name: "Platinum", note: "Cool silver daylight", mode: "light",
    bg: "#e5e7eb", bg2: "#d7dae0", surface: "251 252 253", ink: "#15181e", ink2: "#596070",
    line: "21 24 30", accent: "#9a6b10", accentInk: "#fffaf0", up: "#1d7a5c", down: "#b23a2e",
  },
];

export const ACCENTS = ["#d9a441", "#e1b866", "#c8963e", "#e6a68c", "#b8c0cc", "#8fb3a0", "#d98c5f"];

export const FONT_PAIRS = {
  engraved: { name: "Engraved", display: "'Bodoni Moda Variable', 'Bodoni Moda', Didot, serif", body: "'Hanken Grotesk Variable', 'Hanken Grotesk', system-ui, sans-serif" },
  ledger: { name: "Ledger", display: "'Newsreader Variable', Newsreader, Georgia, serif", body: "'IBM Plex Sans', system-ui, sans-serif" },
  precise: { name: "Precise", display: "'Sora Variable', Sora, system-ui, sans-serif", body: "'Sora Variable', Sora, system-ui, sans-serif" },
} as const;
export type FontPair = keyof typeof FONT_PAIRS;

export type ThemeSettings = {
  preset: string;
  accent: string | null;      // null = preset accent
  buttonStyle: "solid" | "glass" | "outline";
  buttonAlpha: number;        // 0..100 fill opacity of primary buttons
  surfaceAlpha: number;       // 20..100 panel opacity
  blur: number;               // 0..28 px backdrop blur
  radius: number;             // 0..22 px panel radius
  engraving: number;          // 0..100 guilloche visibility
  fonts: FontPair;
  density: "comfortable" | "compact";
  reduceMotion: boolean;
};

export const DEFAULT_THEME: ThemeSettings = {
  preset: "smelt",
  accent: null,
  buttonStyle: "solid",
  buttonAlpha: 100,
  surfaceAlpha: 72,
  blur: 14,
  radius: 10,
  engraving: 55,
  fonts: "engraved",
  density: "comfortable",
  reduceMotion: false,
};

export const STORAGE_KEY = "assay.theme.v1";

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Compute every CSS variable for a settings object. Pure, so it also runs in the boot script. */
export function themeVars(s: ThemeSettings): Record<string, string> {
  const p = PRESETS.find((x) => x.id === s.preset) ?? PRESETS[0];
  const accent = s.accent ?? p.accent;
  const accentInk = luminance(accent) > 0.35 ? "#16100a" : "#fffaf0";
  const a = Math.max(0, Math.min(100, s.buttonAlpha)) / 100;
  const style = s.buttonStyle;
  const fill = style === "outline" ? 0 : style === "glass" ? Math.min(a, 0.45) : a;
  // Text on the primary button follows its fill: accent ink when opaque, accent colour when see-through.
  const btnInk = fill >= 0.6 ? accentInk : p.mode === "dark" ? accent : p.ink;
  const fonts = FONT_PAIRS[s.fonts] ?? FONT_PAIRS.engraved;
  const [ar, ag, ab] = hexToRgb(accent);
  return {
    "--bg": p.bg,
    "--bg2": p.bg2,
    "--surface": p.surface,
    "--surface-alpha": String(Math.max(0.2, Math.min(1, s.surfaceAlpha / 100))),
    "--ink": p.ink,
    "--ink2": p.ink2,
    "--line": p.line,
    "--accent": accent,
    "--accent-rgb": `${ar} ${ag} ${ab}`,
    "--accent-ink": accentInk,
    "--up": p.up,
    "--down": p.down,
    "--btn-fill": String(fill),
    "--btn-ink": btnInk,
    "--btn-border": style === "solid" && fill >= 0.98 ? "0" : "1",
    "--blur": `${s.blur}px`,
    "--radius": `${s.radius}px`,
    "--radius-sm": `${Math.round(s.radius * 0.6)}px`,
    "--engraving": String(s.engraving / 100),
    "--font-display": fonts.display,
    "--font-body": fonts.body,
    "--density": s.density === "compact" ? "0.78" : "1",
    "color-scheme": p.mode,
  };
}

export function presetMode(id: string): "dark" | "light" {
  return (PRESETS.find((x) => x.id === id) ?? PRESETS[0]).mode;
}
