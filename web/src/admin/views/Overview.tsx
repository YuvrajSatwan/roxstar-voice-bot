import { useCallback, useEffect, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import { adminApi, type AudienceData, type Metrics, type OverviewData, type QualityData } from '../api';
import { fmtDuration } from '../format';
import { DailyBars } from './charts';
import { Empty, ErrorBox, Kpi, Skeleton, type OnDrill } from './parts';

/** Only the three breakdowns that are useful at a glance; the rest live in the Users tab and the call drawer. */
const SEGMENTS: [keyof AudienceData['segments'], string, string | null][] = [
  ['role', 'Musical role', 'role_norm'],
  ['city', 'City', 'city_norm'],
  ['referral', 'How they found Roxstar', null],
];

export function Overview({ days, refreshKey, onDrill }: { days: number; refreshKey: number; onDrill: OnDrill }) {
  const [ov, setOv] = useState<OverviewData | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [aud, setAud] = useState<AudienceData | null>(null);
  const [quality, setQuality] = useState<QualityData | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    let alive = true;
    setError('');
    Promise.all([adminApi.overview(days), adminApi.metrics(days, 'real'), adminApi.audience(days), adminApi.quality(days).catch(() => null)])
      .then(([o, m, a, q]) => {
        if (alive) {
          setOv(o);
          setMetrics(m);
          setAud(a);
          setQuality(q);
        }
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [days, refreshKey]);
  useEffect(load, [load]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!ov || !metrics || !aud) return <Skeleton rows={4} />;

  const h = ov.hero;
  const n = h.valid_calls;
  const base = { scope: 'real', days };
  const pitch = ov.stages[3]?.calls ?? 0;
  const ex = ov.excluded;
  const excluded = ex.ghost + ex.unclosed + ex.in_progress + ex.internal;
  const qn = quality && quality.calls > 0 ? quality : null;
  const DeltaIcon = h.delta_pts === null ? Minus : h.delta_pts > 0 ? ArrowUpRight : h.delta_pts < 0 ? ArrowDownRight : Minus;

  return (
    <>
      <section className="hero card" aria-label="Handoff conversion">
        <div>
          <span className="kpi__label">Handoff conversion · last {days} {days === 1 ? 'day' : 'days'}</span>
          <strong className="hero__value">{h.reliable && h.pct !== null ? `${h.pct}%` : n ? `${h.handoffs} of ${n}` : '–'}</strong>
          <p className="hero__sub">
            {n === 0 && 'No valid calls from real users in this window yet.'}
            {n > 0 && !h.reliable && `Only ${n} valid ${n === 1 ? 'call' : 'calls'}: too few for a percentage (needs ${ov.min_calls_to_compare}+).`}
            {h.reliable && `${h.handoffs} of ${n} valid calls ended in a duet or solo handoff.`}
          </p>
        </div>
        <div className={`hero__delta ${h.comparable && h.delta_pts !== null ? (h.delta_pts > 0 ? 'is-up' : h.delta_pts < 0 ? 'is-down' : '') : ''}`}>
          <DeltaIcon size={18} aria-hidden />
          {h.comparable && h.delta_pts !== null ? (
            <span>
              {h.delta_pts === 0 ? 'No change' : `${h.delta_pts > 0 ? 'Up' : 'Down'} ${Math.abs(h.delta_pts)} points`} vs the previous {days} {days === 1 ? 'day' : 'days'}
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
        <Kpi label="Valid calls (real users)" value={String(ov.call_quality.real_valid)} hint={`of ${ov.call_quality.total} calls`} onClick={() => onDrill(base)} title="Calls where the user actually spoke, from non-internal users" />
        <Kpi label="Reached the duet pitch" value={h.reliable ? `${Math.round((100 * pitch) / Math.max(1, n))}%` : String(pitch)} hint={`${pitch} of ${n} valid calls`} onClick={() => onDrill({ ...base, min_stage: 4 })} />
        <Kpi label="Average call length" value={fmtDuration(metrics.avg_duration_seconds)} hint="valid calls" />
      </section>

      {qn && (
        <section className="card" aria-label="How Simran talks">
          <h3>How Simran talks</h3>
          <p className="muted small">Checked against her persona rules, over {qn.simran_turns} of her turns in {qn.calls} valid calls.</p>
          <div className="kpis kpis--flat">
            <Kpi label="Typical turn length" value={qn.length.words_p50 === null ? '–' : `${qn.length.words_p50} words`} hint="target 12–22 words" />
            <Kpi label={`Turns over ${qn.word_limit} words`} value={qn.length.over_limit_pct === null ? '–' : `${qn.length.over_limit_pct}%`} hint={`${qn.length.over_limit_turns} turns · should be rare`} />
            <Kpi label="Turns with a question" value={qn.questions.turns_with_question_pct === null ? '–' : `${qn.questions.turns_with_question_pct}%`} hint="target about half" />
            <Kpi label="Turns with 2+ questions" value={qn.questions.turns_with_2plus_pct === null ? '–' : `${qn.questions.turns_with_2plus_pct}%`} hint={`${qn.questions.turns_with_2plus} turns · max is 1`} />
          </div>
        </section>
      )}

      <div className="grid2 grid2--wide">
      <section className="card">
        <h3>How far calls get</h3>
        <p className="muted small">Each bar is the number of valid calls that reached that phase. Red means a big drop from the step before.</p>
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
                  {s.stage === 1 ? '' : s.drop_off_pct === null ? 'few calls' : s.drop_off_pct === 0 ? '0%' : `${s.drop_off_pct >= 30 ? '▼ ' : ''}-${s.drop_off_pct}%`}
                </span>
              </div>
            ))}
          </div>
        )}
        {excluded > 0 && (
          <p className="muted small">
            Not counted above: {ex.ghost > 0 && <button type="button" className="link link--text" onClick={() => onDrill({ days, call_kind: 'ghost' })}>{ex.ghost} ghost</button>}
            {ex.ghost > 0 && (ex.unclosed || ex.in_progress || ex.internal) ? ', ' : ''}
            {ex.unclosed > 0 && <button type="button" className="link link--text" onClick={() => onDrill({ days, call_kind: 'unclosed' })}>{ex.unclosed} unclosed</button>}
            {ex.unclosed > 0 && (ex.in_progress || ex.internal) ? ', ' : ''}
            {ex.in_progress > 0 && <button type="button" className="link link--text" onClick={() => onDrill({ days, call_kind: 'live' })}>{ex.in_progress} in progress</button>}
            {ex.in_progress > 0 && ex.internal ? ', ' : ''}
            {ex.internal > 0 && `${ex.internal} internal`}.
          </p>
        )}
      </section>

      <section className="card">
        <h3>Valid calls per day</h3>
        <p className="muted small">Click a bar to open that day's calls.</p>
        {ov.daily.length === 0 ? <Empty>No valid calls from real users in this window.</Empty> : <DailyBars daily={ov.daily} onPick={(date) => onDrill({ ...base, date_from: date, date_to: date })} />}
      </section>

      </div>

      {aud.calls > 0 && (
        <section className="card">
          <h3>Who is calling</h3>
          <div className="grid3">
            {SEGMENTS.map(([dim, title, filter]) => {
              const rows = aud.segments[dim].slice(0, 6);
              const max = Math.max(1, ...rows.map((r) => r.calls));
              return (
                <div className="seg" key={dim}>
                  <h4>{title}</h4>
                  <ul>
                    {rows.map((r) => (
                      <li key={r.value} className={r.too_few ? 'is-faint' : ''}>
                        <div className="seg__top">
                          {filter && r.value !== 'unknown' && r.value !== 'other or unverified' ? (
                            <button type="button" className="link link--text" onClick={() => onDrill({ ...base, [filter]: r.value })}>
                              {r.value}
                            </button>
                          ) : (
                            <span>{r.value === 'unknown' ? 'Unknown' : r.value === 'other or unverified' ? 'Other' : r.value}</span>
                          )}
                          <strong>{r.calls}</strong>
                        </div>
                        <div className="seg__bar" aria-hidden>
                          <i style={{ width: `${(100 * r.calls) / max}%` }} />
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </>
  );
}
