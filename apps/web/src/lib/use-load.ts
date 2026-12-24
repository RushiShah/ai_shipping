import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

type Query = Record<string, string | number | undefined>;

/** GET a resource, re-fetching when the path or query changes. Stale responses are ignored. */
export function useLoad<T>(path: string, query: Query = {}) {
  const key = JSON.stringify([path, query]);
  const [result, setResult] = useState<{ key: string; data?: T; error?: Error } | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let current = true;
    const [url, params] = JSON.parse(key) as [string, Query];
    api<T>(url, { query: params }).then(
      (data) => current && setResult({ key, data }),
      (error: Error) => current && setResult({ key, error }),
    );
    return () => {
      current = false;
    };
  }, [key, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const fresh = result?.key === key ? result : null;
  return { data: fresh?.data, error: fresh?.error, loading: !fresh, reload };
}
