import type { OverviewData } from '../api';

/**
 * Stacked daily bars as inline SVG. Segments are told apart by fill AND pattern, and every value is also
 * available as text in a hidden table, so nothing depends on colour alone.
 */
export function DailyBars({ daily, onPick }: { daily: OverviewData['daily']; onPick?: (date: string) => void }) {
  if (daily.length === 0) return null;
  const barW = 16;
  const gap = 8;
  const H = 150;
  const top = 8;
  const left = 30;
  const bottom = 22;
  const max = Math.max(1, ...daily.map((d) => d.valid_calls));
  const niceMax = max <= 4 ? max : Math.ceil(max / 4) * 4;
  const W = left + daily.length * (barW + gap) + gap;
  const y = (v: number) => top + (H - top - bottom) * (1 - v / niceMax);
  const label = `Valid calls per day, stacked by outcome. ${daily.length} days, ${daily.reduce((a, d) => a + d.valid_calls, 0)} calls in total.`;
  const every = Math.ceil(40 / (barW + gap)); // about 40px per date label so neighbours never collide
  return (
    <div className="chart-scroll">
      <svg className="chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
        <defs>
          <pattern id="pat-pitch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" className="seg-pitch" />
            <line x1="0" y1="0" x2="0" y2="6" className="seg-pitch-line" strokeWidth="3" />
          </pattern>
        </defs>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={left} x2={W} y1={y(niceMax * f)} y2={y(niceMax * f)} className="chart__grid" />
            <text x={left - 6} y={y(niceMax * f) + 4} textAnchor="end" className="chart__tick">
              {Math.round(niceMax * f)}
            </text>
          </g>
        ))}
        {daily.map((d, i) => {
          const x = left + gap + i * (barW + gap);
          const parts: [number, string, string][] = [
            [d.handoffs, 'seg-handoff', 'handed off'],
            [d.reached_pitch_no_handoff, 'url(#pat-pitch)', 'reached the pitch, no handoff'],
            [d.left_earlier, 'seg-left', 'left before the pitch'],
          ];
          let acc = 0;
          return (
            <g key={d.date} tabIndex={0} role="button" aria-label={`${d.date}: ${d.valid_calls} valid calls, ${d.handoffs} handed off`} onClick={() => onPick?.(d.date)} onKeyDown={(e) => e.key === 'Enter' && onPick?.(d.date)} className="chart__bar">
              <title>{`${d.date}: ${d.valid_calls} valid calls. ${d.handoffs} handed off, ${d.reached_pitch_no_handoff} reached the pitch without a handoff, ${d.left_earlier} left earlier.`}</title>
              {parts.map(([n, cls, name]) => {
                if (!n) return null;
                const h = y(acc) - y(acc + n);
                const yy = y(acc + n);
                acc += n;
                return <rect key={name} x={x} y={yy} width={barW} height={h} className={cls.startsWith('url') ? undefined : cls} fill={cls.startsWith('url') ? cls : undefined} rx="2" />;
              })}
              {((i % every === 0 && daily.length - 1 - i >= every) || i === daily.length - 1) && (
                <text x={x + barW / 2} y={H - 6} textAnchor="middle" className="chart__tick">
                  {d.date.slice(5)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <ul className="legend" aria-label="Legend">
        <li><i className="sw sw--handoff" /> Handed off</li>
        <li><i className="sw sw--pitch" /> Reached the pitch, no handoff</li>
        <li><i className="sw sw--left" /> Left before the pitch</li>
      </ul>
      <table className="sr-only">
        <caption>Valid calls per day</caption>
        <thead><tr><th>Date</th><th>Valid calls</th><th>Handed off</th><th>Reached pitch, no handoff</th><th>Left earlier</th></tr></thead>
        <tbody>
          {daily.map((d) => (
            <tr key={d.date}><td>{d.date}</td><td>{d.valid_calls}</td><td>{d.handoffs}</td><td>{d.reached_pitch_no_handoff}</td><td>{d.left_earlier}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
