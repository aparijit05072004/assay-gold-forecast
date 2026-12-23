"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, ApiError, User } from "@/lib/api";
import { DEMO } from "@/lib/demo";
import { useAuth } from "./Providers";
import { Mark } from "./Shell";

/** Only follow ?next= to a page on this site, so a crafted link can't send people elsewhere. */
function safeNext(raw: string | null): string {
  if (!raw || typeof window === "undefined") return "/alerts";
  try {
    const u = new URL(raw, window.location.origin);
    return u.origin === window.location.origin && raw.startsWith("/") ? u.pathname + u.search + u.hash : "/alerts";
  } catch {
    return "/alerts";
  }
}

export default function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { signIn } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const register = mode === "register";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ access_token: string; user: User }>(register ? "/auth/register" : "/auth/login", {
        method: "POST",
        body: JSON.stringify(register ? { email, password, display_name: name || null } : { email, password }),
      });
      signIn(res.access_token, res.user);
      router.push(next);
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  if (DEMO) {
    return (
      <div className="panel mx-auto max-w-[480px]" style={{ padding: 32 }}>
        <Mark size={34} />
        <h1 className="h-page mt-5" style={{ fontSize: 34 }}>No account needed</h1>
        <p className="muted mt-3 text-[14.5px]">The demo has no server, so there is nothing to sign in to. Alerts work without an account and stay in this browser.</p>
        <Link href="/alerts" className="btn btn-primary mt-6">Try price alerts</Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[440px] py-6">
      <div className="panel" style={{ padding: 32 }}>
        <Mark size={34} />
        <h1 className="h-page mt-5" style={{ fontSize: 34 }}>{register ? "Create your account" : "Sign in"}</h1>
        <p className="muted mt-2 text-[14.5px]">
          {register ? "An account lets you set price alerts and get notified when gold crosses them." : "Sign in to manage your price alerts."}
        </p>
        <form onSubmit={submit} className="mt-6 grid gap-4" noValidate>
          {register && (
            <div>
              <label htmlFor="name" className="label mb-1.5 block">Name (optional)</label>
              <input id="name" className="field" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} />
            </div>
          )}
          <div>
            <label htmlFor="email" className="label mb-1.5 block">Email</label>
            <input id="email" className="field" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </div>
          <div>
            <label htmlFor="password" className="label mb-1.5 block">Password</label>
            <input id="password" className="field" type="password" required minLength={register ? 8 : 1} value={password}
              onChange={(e) => setPassword(e.target.value)} autoComplete={register ? "new-password" : "current-password"} />
            {register && <p className="muted mt-1 text-[12.5px]">At least 8 characters.</p>}
          </div>
          {error && <p role="alert" className="text-[14px]" style={{ color: "var(--down)" }}>{error}</p>}
          <button className="btn btn-primary mt-1 w-full" disabled={busy}>
            {busy ? (register ? "Creating account…" : "Signing in…") : register ? "Create account" : "Sign in"}
          </button>
        </form>
        <p className="muted mt-6 text-[14px]">
          {register ? "Already have an account? " : "New to Assay? "}
          <Link href={`${register ? "/login" : "/register"}${next !== "/alerts" ? `?next=${encodeURIComponent(next)}` : ""}`} style={{ color: "var(--accent)" }}>
            {register ? "Sign in" : "Create an account"}
          </Link>
        </p>
      </div>
    </div>
  );
}
