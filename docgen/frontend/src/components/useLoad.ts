import { useCallback, useEffect, useState } from "react";

/** Load data when `ready` is true and whenever any key changes; `reload` refreshes on demand. */
export function useLoad<T>(fn: () => Promise<T>, keys: unknown[], ready = true) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try {
      setData(await fn());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, keys); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (ready) reload(); }, [reload, ready]);
  return { data, error, reload, setError };
}
