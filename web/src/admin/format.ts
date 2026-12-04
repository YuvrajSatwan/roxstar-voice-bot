/** Formatting helpers shared by every admin screen. */
export const fmtDuration = (s: number | null) =>
  s === null ? '–' : s >= 60 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s` : `${Math.round(s)}s`;
export const fmtMs = (v: number | null) => (v === null ? '–' : v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${Math.round(v)}ms`);
export const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '–';
export const fmtPct = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${v}%`);
