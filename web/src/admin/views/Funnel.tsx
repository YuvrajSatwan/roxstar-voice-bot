import { useCallback, useEffect, useState } from 'react';
import { adminApi, type OverviewData } from '../api';
import { EXIT_LABELS } from '../constants';
import { Empty, ErrorBox, Skeleton, type OnDrill } from './parts';

export function Funnel({ days, refreshKey, onDrill }: { days: number; refreshKey: number; onDrill: OnDrill }) {
  const [ov, setOv] = useState<OverviewData | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    let alive = true;
    setError('');
    adminApi
      .overview(days)
      .then((o) => alive && setOv(o))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [days, refreshKey]);
  useEffect(load, [load]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!ov) return <Skeleton rows={4} />;

  const n = ov.hero.valid_calls;
  const base = { scope: 'real', days };
  const leak = n >= ov.min_calls_to_compare ? ov.stage_exit.reduce((a, b) => (b.not_handed_off > a.not_handed_off ? b : a)) : null;
  const cols = ov.exit_columns.filter((c) => ov.stage_exit.some((r) => (r.by_exit[c] || 0) > 0));
  const maxCell = Math.max(1, ...ov.stage_exit.flatMap((r) => cols.map((c) => r.by_exit[c] || 0)));
  const ex = ov.excluded;

  return (
    <>
      <section className="card">
        <h3>How far valid calls get</h3>
        {n === 0 ? (
          <Empty>No valid calls from real users in this window.</Empty>
        ) : (
          <div className="funnel">
            {ov.stages.map((s) => (
              <div className="funnel__row" key={s.stage}>
                <span className="funnel__label">{s.label}</span>
                <div className="funnel__bar" aria-hidden>
                  <div className="funnel__fill" style={{ width: `${Math.max((100 * s.calls) / n, 1.5)}%` }} />
                </div>
                <span className="funnel__num">
                  {s.calls} <em>of {n}</em>
                </span>
                <span className={`funnel__drop ${s.drop_off_pct !== null && s.drop_off_pct >= 30 ? 'funnel__drop--high' : ''}`}>
                  {s.stage === 1 ? '' : s.drop_off_pct === null ? 'few calls' : `${s.drop_off_pct >= 30 ? '▼ ' : ''}-${s.drop_off_pct}%`}
                </span>
              </div>
            ))}
          </div>
        )}
        <p className="muted small">n = {n} valid calls from real users. Drop-off percentages appear once there are {ov.min_calls_to_compare}+ calls at that step.</p>
      </section>

      <section className="card">
        <h3>Where calls end, and how</h3>
        <p className="muted small">Rows are the furthest phase reached; columns are how the call ended. Click a number to open exactly those calls.</p>
        {n === 0 ? (
          <Empty>Nothing to break down yet.</Empty>
        ) : (
          <div className="scroll">
            <table className="table matrix">
              <thead>
                <tr>
                  <th>Furthest phase</th>
                  {cols.map((c) => (
                    <th key={c}>{EXIT_LABELS[c] || c}</th>
                  ))}
                  <th>Total</th>
                </tr>
              </thead>
              <tbody>
                {ov.stage_exit.map((r) => (
                  <tr key={r.stage}>
                    <th scope="row" data-label="Furthest phase">
                      {r.label}
                      {leak && leak.stage === r.stage && leak.not_handed_off > 0 && <span className="tag tag--leak">Biggest leak</span>}
                    </th>
                    {cols.map((c) => {
                      const v = r.by_exit[c] || 0;
                      return (
                        <td key={c} data-label={EXIT_LABELS[c] || c} style={{ ['--fill' as string]: `${Math.round((100 * v) / maxCell)}%` }} className={v ? 'cell cell--has' : 'cell'}>
                          {v ? (
                            <button type="button" className="cell__btn" onClick={() => onDrill({ ...base, final_stage: r.stage, exit_reason: c })} aria-label={`${v} calls, ${r.label}, ${EXIT_LABELS[c] || c}. Open them.`}>
                              {v}
                            </button>
                          ) : (
                            <span className="muted">0</span>
                          )}
                        </td>
                      );
                    })}
                    <td data-label="Total">
                      <strong>{r.calls}</strong>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h3>Left out of the numbers above</h3>
        <p className="muted small">These calls are shown here so nothing is hidden, but they never count towards a percentage.</p>
        <div className="chips">
          <button type="button" className="chip chip--btn" disabled={!ex.ghost} onClick={() => onDrill({ days, call_kind: 'ghost' })}>
            Ghost calls (nobody spoke, or under 15 s): <strong>{ex.ghost}</strong>
          </button>
          <button type="button" className="chip chip--btn" disabled={!ex.unclosed} onClick={() => onDrill({ days, call_kind: 'unclosed' })}>
            Unclosed (never ended cleanly): <strong>{ex.unclosed}</strong>
          </button>
          <button type="button" className="chip chip--btn" disabled={!ex.in_progress} onClick={() => onDrill({ days, call_kind: 'live' })}>
            In progress now: <strong>{ex.in_progress}</strong>
          </button>
          <span className="chip">
            From internal or test users: <strong>{ex.internal}</strong>
          </span>
        </div>
      </section>
    </>
  );
}
