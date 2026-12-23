"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, Live, TOKEN_KEY, User, WS_URL } from "@/lib/api";
import { DEMO, DEMO_USER, startDemoFeed } from "@/lib/demo";
import { DEFAULT_THEME, STORAGE_KEY, ThemeSettings, presetMode, themeVars } from "@/lib/themes";

/* ================================================================== theme */
type ThemeCtx = { theme: ThemeSettings; set: (p: Partial<ThemeSettings>) => void; reset: () => void; version: number };
const ThemeContext = createContext<ThemeCtx | null>(null);

function applyTheme(t: ThemeSettings) {
  const root = document.documentElement;
  const vars = themeVars(t);
  for (const [k, v] of Object.entries(vars)) root.style.setProperty(k, v);
  root.dataset.mode = presetMode(t.preset);
  root.dataset.motion = t.reduceMotion ? "reduce" : "full";
  // Cached so the boot script in <head> can paint the right theme before React loads.
  try {
    localStorage.setItem(STORAGE_KEY + ".vars", JSON.stringify({ vars, mode: root.dataset.mode, motion: root.dataset.motion }));
  } catch { /* noop */ }
}

function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<ThemeSettings>(DEFAULT_THEME);
  const [version, setVersion] = useState(0);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) setTheme({ ...DEFAULT_THEME, ...JSON.parse(raw) });
    } catch { /* ignore corrupt settings */ }
    setLoaded(true);
  }, []);

  useEffect(() => {
    if (!loaded) return; // the boot script already painted the saved theme
    applyTheme(theme);
    setVersion((v) => v + 1);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(theme)); } catch { /* storage may be blocked */ }
  }, [theme, loaded]);

  const set = useCallback((p: Partial<ThemeSettings>) => setTheme((t) => ({ ...t, ...p })), []);
  const reset = useCallback(() => setTheme(DEFAULT_THEME), []);
  return <ThemeContext.Provider value={{ theme, set, reset, version }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const c = useContext(ThemeContext);
  if (!c) throw new Error("useTheme outside provider");
  return c;
}

/* ================================================================== display unit */
export type Unit = "USD_OZ" | "INR_10G";
type PrefsCtx = { unit: Unit; setUnit: (u: Unit) => void };
const PrefsContext = createContext<PrefsCtx>({ unit: "USD_OZ", setUnit: () => {} });

function PrefsProvider({ children }: { children: React.ReactNode }) {
  const [unit, setUnitState] = useState<Unit>("USD_OZ");
  useEffect(() => {
    const u = localStorage.getItem("assay.unit");
    if (u === "USD_OZ" || u === "INR_10G") setUnitState(u);
  }, []);
  const setUnit = useCallback((u: Unit) => {
    setUnitState(u);
    try { localStorage.setItem("assay.unit", u); } catch { /* noop */ }
  }, []);
  return <PrefsContext.Provider value={{ unit, setUnit }}>{children}</PrefsContext.Provider>;
}
export const usePrefs = () => useContext(PrefsContext);

/* ================================================================== toasts */
type Toast = { id: number; title: string; body?: string; tone?: "info" | "up" | "down" };
type ToastCtx = { push: (t: Omit<Toast, "id">) => void };
const ToastContext = createContext<ToastCtx>({ push: () => {} });

function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs.slice(-3), { ...t, id }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), 7000);
  }, []);
  return (
    <ToastContext.Provider value={{ push }}>
      {children}
      <div className="toast-wrap" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className="panel toast" style={{ borderLeftColor: t.tone === "down" ? "var(--down)" : t.tone === "up" ? "var(--up)" : undefined }}>
            <div style={{ fontWeight: 600 }}>{t.title}</div>
            {t.body && <div className="muted" style={{ fontSize: 14, marginTop: 2 }}>{t.body}</div>}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
export const useToast = () => useContext(ToastContext);

/* ================================================================== auth */
type AuthCtx = {
  user: User | null;
  ready: boolean;
  signIn: (token: string, user: User) => void;
  signOut: () => void;
};
const AuthContext = createContext<AuthCtx>({ user: null, ready: false, signIn: () => {}, signOut: () => {} });

function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (DEMO) { setUser(DEMO_USER); setReady(true); return; }
    const t = localStorage.getItem(TOKEN_KEY);
    if (!t) { setReady(true); return; }
    api<User>("/auth/me", { auth: true })
      .then(setUser)
      .catch((e) => { if (e instanceof ApiError && e.status === 401) localStorage.removeItem(TOKEN_KEY); })
      .finally(() => setReady(true));
  }, []);
  const signIn = useCallback((token: string, u: User) => {
    localStorage.setItem(TOKEN_KEY, token);
    setUser(u);
  }, []);
  const signOut = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setUser(null);
  }, []);
  return <AuthContext.Provider value={{ user, ready, signIn, signOut }}>{children}</AuthContext.Provider>;
}
export const useAuth = () => useContext(AuthContext);

/* ================================================================== live ticker */
type LiveState = { live: Live | null; status: "connecting" | "live" | "polling" | "offline"; lastAt: number };
const LiveContext = createContext<LiveState>({ live: null, status: "connecting", lastAt: 0 });

function LiveProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<LiveState>({ live: null, status: "connecting", lastAt: 0 });
  const { user } = useAuth();
  const { push } = useToast();
  const socket = useRef<WebSocket | null>(null);

  // Tells the server whose alerts to send here. Runs on connect and whenever the account changes.
  const identify = useCallback(() => {
    if (socket.current?.readyState === WebSocket.OPEN) {
      socket.current.send(JSON.stringify({ type: "auth", token: localStorage.getItem(TOKEN_KEY) ?? "" }));
    }
  }, []);
  useEffect(() => { if (!DEMO) identify(); }, [user, identify]);

  useEffect(() => {
    if (DEMO) {
      return startDemoFeed(
        (live) => setState({ live, status: "live", lastAt: Date.now() }),
        (body) => push({ title: "Price alert triggered", body, tone: "up" }),
      );
    }
    let ws: WebSocket | null = null;
    let retry = 0;
    let closed = false;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const poll = async () => {
      try {
        const l = await api<Live>("/prices/live");
        setState({ live: l, status: "polling", lastAt: Date.now() });
      } catch {
        setState((s) => ({ ...s, status: "offline" }));
      }
    };
    const startPolling = () => {
      if (!pollTimer) { poll(); pollTimer = setInterval(poll, 5000); }
    };
    const stopPolling = () => { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } };

    const connect = () => {
      if (closed) return;
      try { ws = new WebSocket(WS_URL); } catch { startPolling(); return; }
      socket.current = ws;
      ws.onopen = () => { retry = 0; stopPolling(); identify(); };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "tick") {
          setState({ live: msg, status: "live", lastAt: Date.now() });
        } else if (msg.type === "alert") {
          push({ title: "Price alert triggered", body: msg.message, tone: "up" });
        }
      };
      ws.onclose = () => {
        if (closed) return;
        startPolling();
        retry = Math.min(retry + 1, 6);
        reconnectTimer = setTimeout(connect, 1000 * 2 ** retry);
      };
      ws.onerror = () => ws?.close();
    };
    connect();
    return () => {
      closed = true;
      stopPolling();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [push, identify]);

  return <LiveContext.Provider value={state}>{children}</LiveContext.Provider>;
}
export const useLive = () => useContext(LiveContext);

/* ================================================================== root */
export default function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider>
      <PrefsProvider>
        <ToastProvider>
          <AuthProvider>
            <LiveProvider>{children}</LiveProvider>
          </AuthProvider>
        </ToastProvider>
      </PrefsProvider>
    </ThemeProvider>
  );
}

export function useMounted() {
  const [m, setM] = useState(false);
  useEffect(() => setM(true), []);
  return m;
}

export function useCssVar(name: string, version: number) {
  return useMemo(() => {
    if (typeof window === "undefined") return "";
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name, version]);
}
