import { useCallback, useEffect, useState } from "react";

/**
 * Run an async loader on mount (and when deps change). Returns { data, error, loading, refreshing, reload }.
 * `loading` is true only until the first data arrives; later reloads (filters, live updates) keep showing
 * the current data and set `refreshing` instead, so screens do not flash.
 */
export function useApi(loader, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true, refreshing: false });

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(loader, deps);

  const reload = useCallback(() => {
    let cancelled = false;
    setState((s) => ({ ...s, loading: s.data === null, refreshing: s.data !== null, error: null }));
    run()
      .then((data) => !cancelled && setState({ data, error: null, loading: false, refreshing: false }))
      .catch((error) => !cancelled && setState({ data: null, error, loading: false, refreshing: false }));
    return () => {
      cancelled = true;
    };
  }, [run]);

  useEffect(() => reload(), [reload]);

  return { ...state, reload };
}
