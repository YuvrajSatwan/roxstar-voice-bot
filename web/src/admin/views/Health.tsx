import { useCallback, useEffect, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Info, Minus, TriangleAlert } from 'lucide-react';
import { adminApi, type Metrics, type OverviewData } from '../api';
import { fmtDuration } from '../format';
import { DailyBars } from './charts';
import { Empty, ErrorBox, Kpi, Skeleton, type OnDrill } from './parts';

export function Health({ days, refreshKey, onDrill }: { days: number; refreshKey: number; onDrill: OnDrill }) {
  const [ov, setOv] = useState<OverviewData | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    let alive = true;
    setError('');
    Promise.all([adminApi.overview(days), adminApi.metrics(days, 'real')])
      .then(([o, m]) => {
        if (alive) {
          setOv(o);
          setMetrics(m);
        }
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [days, refreshKey]);
  useEffect(load, [load]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!ov || !metrics) return <Skeleton rows={4} />;

  const h = ov.hero;
  const q = ov.call_quality;
  const excludedTotal = ov.excluded.ghost + ov.excluded.unclosed + ov.excluded.in_progress + ov.excluded.internal;
  const base = { scope: 'real', days };
  const pitch = ov.stages[3]?.calls ?? 0;
  const DeltaIcon = h.delta_pts === null ? Minus : h.delta_pts > 0 ? ArrowUpRight : h.delta_pts < 0 ? ArrowDownRight : Minus;

  return (
    <>
      {ov.insights.length > 0 && (
        <section className="insights" aria-label="What the numbers say">
          <ul>
            {ov.insights.map((i) => (
              <li key={i.id} className={`insight insight--${i.kind}`}>
                {i.kind === 'data_quality' ? <TriangleAlert size={15} aria-hidden /> : <Info size={15} aria-hidden />}
                {i.stage ? (
                  <button type="button" className="link link--text" onClick={() => onDrill({ ...base, final_stage: i.stage, outcome: 'no_handoff' })}>
                    {i.text}
                  </button>
                ) : (
                  <span>{i.text}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="hero card" aria-label="Handoff conversion">
        <div>
          <span className="kpi__label">Handoff conversion</span>
          <strong className="hero__value">{h.reliable && h.pct !== null ? `${h.pct}%` : h.valid_calls ? `${h.handoffs} of ${h.valid_calls}` : '–'}</strong>
          <p className="hero__sub">
            {h.valid_calls === 0 && 'No valid calls from real users in this window yet.'}
            {h.valid_calls > 0 && !h.reliable && `Only ${h.valid_calls} valid ${h.valid_calls === 1 ? 'call' : 'calls'}: too few for a percentage (needs ${ov.min_calls_to_compare}+).`}
            {h.reliable && `${h.handoffs} of ${h.valid_calls} valid calls ended in a duet or solo handoff. 95% range ${h.ci_low}–${h.ci_high}%.`}
          </p>
        </div>
        <div className={`hero__delta ${h.comparable && h.delta_pts !== null ? (h.delta_pts > 0 ? 'is-up' : h.delta_pts < 0 ? 'is-down' : '') : ''}`}>
          <DeltaIcon size={18} aria-hidden />
          {h.comparable && h.delta_pts !== null ? (
            <span>
              {h.delta_pts === 0 ? 'No change' : `${h.delta_pts > 0 ? 'Up' : 'Down'} ${Math.abs(h.delta_pts)} points`} vs the previous {days} {days === 1 ? 'day' : 'days'} ({h.previous.pct}%, n={h.previous.valid_calls})
            </span>
          ) : (
            <span>No comparison: too few calls in one of the two periods.</span>
          )}
        </div>
        <button type="button" className="btn btn--small" onClick={() => onDrill({ ...base, outcome: 'handoff' })}>
          See the {h.handoffs} handoff {h.handoffs === 1 ? 'call' : 'calls'}
        </button>
      </section>

      <section className="kpis">
        <Kpi label="Valid calls (real users)" value={String(q.real_valid)} hint={`of ${q.total} calls in the last ${days} ${days === 1 ? 'day' : 'days'}`} onClick={() => onDrill(base)} title="Calls where the user actually spoke, from non-internal users" />
        <Kpi
          label="Reached the duet pitch"
          value={h.reliable ? `${Math.round((100 * pitch) / Math.max(1, h.valid_calls))}%` : String(pitch)}
          hint={`${pitch} of ${h.valid_calls} valid calls`}
          onClick={() => onDrill({ ...base, min_stage: 4 })}
        />
        <Kpi label="Average call length" value={fmtDuration(metrics.avg_duration_seconds)} hint="real valid calls" />
        <Kpi label="Excluded from conversion" value={String(excludedTotal)} hint="ghost, unclosed, live or internal" title="Shown on the Funnel tab, never counted in a percentage" />
      </section>

      <section className="card">
        <h3>Valid calls per day</h3>
        {ov.daily.length === 0 ? <Empty>No valid calls from real users in this window.</Empty> : <DailyBars daily={ov.daily} onPick={(date) => onDrill({ ...base, date_from: date, date_to: date })} />}
        <p className="muted small">n = {h.valid_calls} valid calls. Per-day percentages are left out on purpose: with a few calls a day they would swing between 0% and 100%.</p>
      </section>
    </>
  );
}
