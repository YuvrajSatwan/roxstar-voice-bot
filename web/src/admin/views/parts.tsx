import type { ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';

/** Where a click-through should land in the Conversations list. Keys match the URL and the API filters. */
export type Drill = Record<string, string | number | undefined>;
export type OnDrill = (filters: Drill) => void;

export function Kpi({ label, value, hint, onClick, title }: { label: string; value: string; hint?: ReactNode; onClick?: () => void; title?: string }) {
  const body = (
    <>
      <span className="kpi__label">{label}</span>
      <strong className="kpi__value">{value}</strong>
      {hint && <span className="kpi__hint">{hint}</span>}
    </>
  );
  return onClick ? (
    <button type="button" className="kpi kpi--click" onClick={onClick} title={title}>
      {body}
    </button>
  ) : (
    <div className="kpi" title={title}>
      {body}
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-wrap" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="state state--error" role="alert">
      <p className="error">{message}</p>
      <button type="button" className="btn btn--small" onClick={onRetry}>
        <RefreshCw size={13} /> Try again
      </button>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="state muted">{children}</div>;
}
