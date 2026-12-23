"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

/** Minimal SWR-style fetcher with polling and manual refresh. */
export function useApi<T>(path: string | null, opts: { refreshMs?: number; auth?: boolean } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const current = useRef(0); // only the newest path may write state

  const load = useCallback(async () => {
    if (!path) return;
    const mine = current.current;
    try {
      const d = await api<T>(path, { auth: opts.auth });
      if (current.current === mine) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (current.current === mine) setError(e as ApiError);
    } finally {
      if (current.current === mine) setLoading(false);
    }
  }, [path, opts.auth]);

  useEffect(() => {
    current.current += 1;
    setData(null);
    setError(null);
    setLoading(Boolean(path));
    load();
    const id = opts.refreshMs ? setInterval(load, opts.refreshMs) : undefined;
    return () => {
      current.current += 1;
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
