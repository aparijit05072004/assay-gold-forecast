"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

/** Minimal SWR-style fetcher with polling and manual refresh. */
export function useApi<T>(path: string | null, opts: { refreshMs?: number; auth?: boolean } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const alive = useRef(true);

  const load = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path, { auth: opts.auth });
      if (alive.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (alive.current) setError(e as ApiError);
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [path, opts.auth]);

  useEffect(() => {
    alive.current = true;
    setLoading(Boolean(path));
    load();
    if (!opts.refreshMs) return () => { alive.current = false; };
    const id = setInterval(load, opts.refreshMs);
    return () => {
      alive.current = false;
      clearInterval(id);
    };
  }, [load, opts.refreshMs, path]);

  return { data, error, loading, reload: load, setData };
}

export function usePrevious<T>(v: T): T | undefined {
  const r = useRef<T | undefined>(undefined);
  useEffect(() => { r.current = v; }, [v]);
  return r.current;
}
