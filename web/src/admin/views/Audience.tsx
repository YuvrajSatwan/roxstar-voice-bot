import { useCallback, useEffect, useState } from 'react';
import { adminApi, type AudienceData } from '../api';
import { Empty, ErrorBox, Skeleton, type OnDrill } from './parts';

const SEGMENTS: [keyof AudienceData['segments'], string, string | null][] = [
  ['role', 'Musical role', 'role_norm'],
  ['city', 'City', 'city_norm'],
  ['referral', 'How they found Roxstar', null],
  ['taste', 'Music taste', null],
  ['occupation', 'What they do', null],
  ['expectation', 'What they want here', null],
  ['comfort', 'Singing comfort', null],
];

const FIELD_LABELS: Record<string, string> = {
  name: 'Name', location: 'City', musical_role: 'Musical role', singing_comfort: 'Singing comfort',
  referral_source: 'Found via', occupation: 'Work', expectations: 'Wants', music_taste: 'Music taste', hobbies: 'Free time',
};
const STATUS_LABELS: [string, string][] = [
  ['valid', 'Valid'], ['normalised', 'Cleaned up'], ['unverified', 'Unverified'], ['refused', 'Refused'],
  ['off_topic', 'Asked back'], ['garbage', 'Unusable'], ['empty', 'Not asked or empty'],
];

export function Audience({ days, refreshKey, onDrill }: { days: number; refreshKey: number; onDrill: OnDrill }) {
  const [data, setData] = useState<AudienceData | null>(null);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    let alive = true;
    setError('');
    adminApi.audience(days).then((d) => alive && setData(d)).catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [days, refreshKey]);
  useEffect(load, [load]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!data) return <Skeleton rows={4} />;
  if (data.calls === 0) return <Empty>No valid calls from real users in this window yet.</Empty>;

  return (
    <>
      <section className="card">
        <h3>Who is calling</h3>
        <p className="muted small">
          n = {data.calls} valid calls from {data.users} users. Values are cleaned when read (aliases, Devanagari and Roman spellings), and answers that
          are unusable show as "unknown". The text comes from approximate speech transcription, so treat small differences as noise. A conversion rate
          appears only for segments with {data.min_segment_calls}+ calls.
        </p>
        <div className="grid3">
          {SEGMENTS.map(([dim, title, filter]) => {
            const rows = data.segments[dim].slice(0, 8);
            const max = Math.max(1, ...rows.map((r) => r.calls));
            return (
              <div className="seg" key={dim}>
                <h4>{title}</h4>
                <ul>
                  {rows.map((r) => (
                    <li key={r.value} className={r.too_few ? 'is-faint' : ''}>
                      <div className="seg__top">
                        {filter && r.value !== 'unknown' && r.value !== 'other or unverified' ? (
                          <button type="button" className="link link--text" onClick={() => onDrill({ scope: 'real', days, [filter]: r.value })}>
                            {r.value}
                          </button>
                        ) : (
                          <span>{r.value === 'unknown' ? 'Unknown or unusable' : r.value === 'other or unverified' ? 'Other or unverified' : r.value}</span>
                        )}
                        <strong>{r.calls}</strong>
                      </div>
                      <div className="seg__bar" aria-hidden>
                        <i style={{ width: `${(100 * r.calls) / max}%` }} />
                      </div>
                      <div className="seg__meta muted">
                        {r.too_few ? `${r.handoffs} handed off · too few calls to compare` : `${r.handoffs} handed off · ${r.conversion_pct}% (range ${r.ci_low}–${r.ci_high}%)`}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      </section>

      <section className="card">
        <h3>How trustworthy are the saved answers?</h3>
        <p className="muted small">
          Across {data.users} users: profiles look {data.completeness.filled_pct}% complete if any text counts, but only {data.completeness.valid_pct}% complete
          when unusable answers (sentences, questions back, refusals, masked text) are excluded.
        </p>
        <div className="scroll">
          <table className="table quality">
            <thead>
              <tr>
                <th>Field</th>
                {STATUS_LABELS.map(([, l]) => (
                  <th key={l}>{l}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.field_quality).map(([field, counts]) => (
                <tr key={field}>
                  <th scope="row" data-label="Field">{FIELD_LABELS[field] || field}</th>
                  {STATUS_LABELS.map(([k, l]) => (
                    <td key={k} data-label={l} className={k === 'garbage' && counts[k] ? 'bad' : ''}>
                      {counts[k] || 0}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
