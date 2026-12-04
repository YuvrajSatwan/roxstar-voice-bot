import { useCallback, useEffect, useState } from 'react';

/**
 * Admin view state kept in the URL query string (tab, window, filters, open drawers), so a view can be
 * bookmarked, shared and survives a reload. Values are plain strings; an empty value removes the key.
 */
export type UrlParams = Record<string, string>;

function read(): UrlParams {
  const out: UrlParams = {};
  new URLSearchParams(window.location.search).forEach((v, k) => {
    out[k] = v;
  });
  return out;
}

export function useUrlState(): [UrlParams, (patch: Record<string, string | number | boolean | null | undefined>, opts?: { replace?: boolean; reset?: boolean }) => void] {
  const [params, setParams] = useState<UrlParams>(read);

  useEffect(() => {
    const onPop = () => setParams(read());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const update = useCallback((patch: Record<string, string | number | boolean | null | undefined>, opts?: { replace?: boolean; reset?: boolean }) => {
    const next: UrlParams = opts?.reset ? {} : read();
    Object.entries(patch).forEach(([k, v]) => {
      if (v === null || v === undefined || v === '' || v === false) delete next[k];
      else next[k] = String(v);
    });
    const qs = new URLSearchParams(next).toString();
    const url = `${window.location.pathname}${qs ? `?${qs}` : ''}`;
    try {
      if (opts?.replace) window.history.replaceState(null, '', url);
      else window.history.pushState(null, '', url);
    } catch {
      /* history can be unavailable in sandboxed frames; state still updates in memory */
    }
    setParams(next);
  }, []);

  return [params, update];
}
