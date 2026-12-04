import { useCallback, useEffect, useState } from 'react';
import { adminApi, type QualityData } from '../api';
import { REASON_LABELS } from '../constants';
import { fmtDuration, fmtMs } from '../format';
import { Empty, ErrorBox, Kpi, Skeleton } from './parts';

export function Quality({ days, refreshKey, onOpenSession }: { days: number; refreshKey: number; onOpenSession: (id: string) => void }) {
  const [q, setQ] = useState<QualityData | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    let alive = true;
    setError('');
    adminApi.quality(days).then((d) => alive && setQ(d)).catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [days, refreshKey]);
  useEffect(load, [load]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!q) return <Skeleton rows={4} />;
  if (q.calls === 0) return <Empty>No valid calls from real users in this window yet.</Empty>;

  const maxFlag = Math.max(1, ...q.flags.by_reason.map((f) => f.count));
  const sp = q.speed;
  return (
    <>
      <p className="muted small">
        n = {q.calls} valid calls and {q.simran_turns} Simran turns from real users. Short samples are shown as counts, not trends.
      </p>
      <section className="kpis">
        <Kpi label="Typical Simran turn" value={q.length.words_p50 === null ? '–' : `${q.length.words_p50} words`} hint={`95% of turns under ${q.length.words_p95} words · target 12–22`} />
        <Kpi label={`Turns over ${q.word_limit} words`} value={q.length.over_limit_pct === null ? '–' : `${q.length.over_limit_pct}%`} hint={`${q.length.over_limit_turns} of ${q.simran_turns} turns (persona limit)`} />
        <Kpi label="Turns with a question" value={q.questions.turns_with_question_pct === null ? '–' : `${q.questions.turns_with_question_pct}%`} hint="persona aims for about half" />
        <Kpi label="Turns with 2+ questions" value={q.questions.turns_with_2plus_pct === null ? '–' : `${q.questions.turns_with_2plus_pct}%`} hint={`${q.questions.turns_with_2plus} turns (persona max is 1)`} />
      </section>

      <div className="grid2">
        <section className="card">
          <h3>Flags by reason</h3>
          {q.flags.total === 0 ? (
            <Empty>No flagged turns on these calls.</Empty>
          ) : (
            <ul className="bars">
              {q.flags.by_reason.map((f) => (
                <li key={f.reason}>
                  <span>{REASON_LABELS[f.reason] || f.reason}</span>
                  <div className="seg__bar" aria-hidden>
                    <i style={{ width: `${(100 * f.count) / maxFlag}%` }} />
                  </div>
                  <strong>{f.count}</strong>
                </li>
              ))}
            </ul>
          )}
          <p className="muted small">
            {q.flags.total} flagged turns across {q.flags.sessions} calls. Automatic flags (repeated line, interview-style phrase) and reviewer flags are counted together.
          </p>
        </section>

        <section className="card">
          <h3>Lines Simran repeats</h3>
          {q.repeated_lines.length === 0 ? (
            <Empty>No line was said twice.</Empty>
          ) : (
            <ul className="lines">
              {q.repeated_lines.map((l) => (
                <li key={l.text}>
                  <q>{l.text}</q>
                  <span className="muted">
                    said {l.turns}× in {l.calls} {l.calls === 1 ? 'call' : 'calls'}
                  </span>
                  <span className="lines__links">
                    {l.session_ids.map((id, i) => (
                      <button type="button" className="link" key={id} onClick={() => onOpenSession(id)}>
                        Open example {i + 1}
                      </button>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {q.interview_phrases.length > 0 && (
            <>
              <h4 className="subhead">Interview-style lead-ins ("ye bataiye")</h4>
              <ul className="lines">
                {q.interview_phrases.map((p) => (
                  <li key={p.text}>
                    <q>{p.text}</q> <span className="muted">×{p.count}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <section className="card">
        <h3>Speed and call shape</h3>
        <div className="kpis">
          <Kpi
            label="Response time p50 / p95"
            value={sp.response_p50_ms === null ? 'Not enough data' : `${fmtMs(sp.response_p50_ms)} / ${fmtMs(sp.response_p95_ms)}`}
            hint={`${sp.response_samples} measured responses (needs ${sp.response_min_samples}+)`}
          />
          <Kpi label="Speech speed" value={sp.tokens_per_second_p50 === null ? '–' : `${sp.tokens_per_second_p50} tok/s`} hint={`median over ${sp.tokens_per_second_samples} turns`} />
          <Kpi label="Simran turn length" value={sp.speech_seconds_p50 === null ? '–' : `${sp.speech_seconds_p50}s`} hint={`95% under ${sp.speech_seconds_p95}s of speech`} />
          <Kpi label="Typical call" value={fmtDuration(q.calls_shape.duration_p50_s)} hint={`${q.calls_shape.turns_p50 ?? '–'} turns, ${q.calls_shape.user_turns_p50 ?? '–'} from the user`} />
        </div>
        <p className="muted small">
          The provider's response-time field is mostly empty, so speech speed and length are shown as better-filled signals. Interruptions are not recorded yet.
        </p>
      </section>
    </>
  );
}
