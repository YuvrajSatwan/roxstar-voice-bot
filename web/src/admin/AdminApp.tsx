import { useCallback, useEffect, useState } from 'react';
import { Download, Moon, RefreshCw, Sun } from 'lucide-react';
import {
  AdminError,
  adminApi,
  adminKey,
  type Filters,
  type Paged,
  type SessionRow,
  type UsersData,
} from './api';
import { EXIT_LABELS } from './constants';
import { fmtDate, fmtDuration, fmtMs } from './format';
import { SessionReplay } from './SessionReplay';
import { UserDrawer } from './UserDrawer';
import { useUrlState, type UrlParams } from './useUrlState';
import { Audience } from './views/Audience';
import { Funnel } from './views/Funnel';
import { Quality } from './views/Quality';
import { Health } from './views/Health';
import type { Drill } from './views/parts';
import './admin.css';

function KeyGate({ onSubmit, error }: { onSubmit: (key: string) => void; error: string }) {
  const [value, setValue] = useState('');
  return (
    <form
      className="gate"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) onSubmit(value.trim());
      }}
    >
      <h2>Simran admin</h2>
      <p className="muted">Enter the admin key (ADMIN_API_KEY). It is kept for this browser tab only.</p>
      <input type="password" autoFocus value={value} onChange={(e) => setValue(e.target.value)} placeholder="Admin key" />
      {error && <p className="error">{error}</p>}
      <button className="btn" type="submit">
        Open dashboard
      </button>
    </form>
  );
}

function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="pager">
      <button type="button" className="btn btn--small" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <span>
        Page {page} of {pages} · {total} total
      </span>
      <button type="button" className="btn btn--small" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </button>
    </div>
  );
}

const SESSION_FILTER_KEYS = [
  'q', 'exit_reason', 'role_norm', 'city_norm', 'final_stage', 'min_stage', 'outcome', 'call_kind', 'scope',
  'days', 'date_from', 'date_to', 'flagged',
] as const;

function Sessions({ params, patch, onOpen, refreshKey }: { params: UrlParams; patch: (p: Record<string, string | number | boolean | null | undefined>) => void; onOpen: (id: string) => void; refreshKey: number }) {
  const page = Math.max(1, Number(params.page) || 1);
  const filters: Filters = Object.fromEntries(SESSION_FILTER_KEYS.map((k) => [k, k === 'flagged' ? params.flagged === '1' : params[k] || '']));
  const [data, setData] = useState<Paged<SessionRow> | null>(null);
  const [error, setError] = useState('');
  const key = JSON.stringify([filters, page]);

  const load = useCallback(() => {
    setError('');
    adminApi.sessions({ ...filters, page, page_size: 20 }).then(setData).catch((e: Error) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, refreshKey]);

  useEffect(load, [load]);

  const set = (k: string, v: string | boolean) => patch({ [k]: v === true ? '1' : v, page: '' });
  const active = SESSION_FILTER_KEYS.filter((k) => (k === 'flagged' ? params.flagged === '1' : Boolean(params[k])));
  const clear = () => patch(Object.fromEntries([...SESSION_FILTER_KEYS, 'page'].map((k) => [k, ''])));

  return (
    <section className="card">
      <div className="filters">
        <input placeholder="Search name or room" aria-label="Search" value={String(filters.q)} onChange={(e) => set('q', e.target.value)} />
        <select aria-label="Which calls" value={String(filters.scope || '') + '|' + String(filters.call_kind || '')} onChange={(e) => { const [sc, ck] = e.target.value.split('|'); patch({ scope: sc, call_kind: ck, page: '' }); }}>
          <option value="|">All calls</option>
          <option value="real|">Valid calls, real users</option>
          <option value="|ghost">Ghost calls only</option>
          <option value="|unclosed">Unclosed calls only</option>
        </select>
        <select aria-label="Exit reason" value={String(filters.exit_reason)} onChange={(e) => set('exit_reason', e.target.value)}>
          <option value="">All exit reasons</option>
          {Object.entries(EXIT_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select aria-label="Furthest phase" value={String(filters.final_stage)} onChange={(e) => set('final_stage', e.target.value)}>
          <option value="">Any phase</option>
          {[1, 2, 3, 4].map((n) => (
            <option key={n} value={n}>
              Ended in phase {n}
            </option>
          ))}
        </select>
        <select aria-label="Outcome" value={String(filters.outcome)} onChange={(e) => set('outcome', e.target.value)}>
          <option value="">Any outcome</option>
          <option value="handoff">Handed off</option>
          <option value="no_handoff">No handoff</option>
        </select>
        <select aria-label="Musical role" value={String(filters.role_norm)} onChange={(e) => set('role_norm', e.target.value)}>
          <option value="">Any role</option>
          {['listener', 'singer', 'both', 'unknown'].map((r) => (
            <option key={r} value={r}>
              {r[0].toUpperCase() + r.slice(1)}
            </option>
          ))}
        </select>
        <input placeholder="City (e.g. Mumbai)" aria-label="City" value={String(filters.city_norm)} onChange={(e) => set('city_norm', e.target.value)} />
        <input type="date" value={String(filters.date_from)} onChange={(e) => set('date_from', e.target.value)} aria-label="From date" />
        <input type="date" value={String(filters.date_to)} onChange={(e) => set('date_to', e.target.value)} aria-label="To date" />
        <label className="check">
          <input type="checkbox" checked={Boolean(filters.flagged)} onChange={(e) => set('flagged', e.target.checked)} /> Flagged only
        </label>
        {active.length > 0 && (
          <button type="button" className="btn btn--small btn--ghost" onClick={clear}>
            Clear {active.length} {active.length === 1 ? 'filter' : 'filters'}
          </button>
        )}
        <button type="button" className="btn btn--small" onClick={() => adminApi.exportData('csv', filters, false)}>
          <Download size={13} /> CSV
        </button>
        <button type="button" className="btn btn--small" onClick={() => adminApi.exportData('json', filters, false)}>
          <Download size={13} /> JSON
        </button>
      </div>
      {params.days && <p className="muted small">Showing calls from the last {params.days} {params.days === '1' ? 'day' : 'days'}.</p>}
      {error && <p className="error">{error}</p>}
      {!data && !error && <div className="skeleton-wrap"><div className="skeleton" /><div className="skeleton" /></div>}
      {data && (
        <>
          <div className="scroll">
            <table className="table table--click">
              <thead>
                <tr>
                  <th>Started</th>
                  <th>User</th>
                  <th>Role</th>
                  <th>Exit</th>
                  <th>Phase</th>
                  <th>Turns</th>
                  <th>Length</th>
                  <th>Avg response</th>
                  <th>Captured</th>
                  <th>Flag</th>
                </tr>
              </thead>
              <tbody>
                {data.items.length === 0 && (
                  <tr>
                    <td colSpan={10} className="muted">
                      No sessions match these filters.
                    </td>
                  </tr>
                )}
                {data.items.map((s) => (
                  <tr key={s.session_id} onClick={() => onOpen(s.session_id)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && onOpen(s.session_id)}>
                    <td data-label="Started">{fmtDate(s.started_at)}</td>
                    <td data-label="User">
                      {s.user_name || '–'}
                      {s.user_location ? (
                        s.city_norm && s.city_norm !== 'unknown' ? <span className="muted"> · {s.city_norm}</span> : <span className="muted" title={`Stored as: ${s.user_location}`}> · city unclear</span>
                      ) : null}
                      {s.internal ? <span className="tag tag--internal"> internal</span> : null}
                    </td>
                    <td data-label="Role">{s.role_norm && s.role_norm !== 'unknown' ? s.role_norm : s.musical_role ? <span className="muted" title={`Stored as: ${s.musical_role}`}>unclear</span> : '–'}</td>
                    <td data-label="Exit">
                      <span className={`tag tag--${s.exit_reason || 'live'}`}>{s.exit_reason ? EXIT_LABELS[s.exit_reason] || s.exit_reason : s.call_kind === 'unclosed' ? 'Unclosed' : 'In progress'}</span>
                      {s.call_kind === 'ghost' && <span className="tag tag--ghost">ghost</span>}
                    </td>
                    <td data-label="Phase">{s.final_stage} / 4</td>
                    <td data-label="Turns">{s.total_turns}</td>
                    <td data-label="Length">{fmtDuration(s.duration_seconds)}</td>
                    <td data-label="Avg response">{fmtMs(s.avg_ttft_ms)}</td>
                    <td data-label="Captured" title={s.extraction?.missed.length ? `Missed: ${s.extraction.missed.join(', ')}` : 'Everything asked was captured'}>
                      {s.extraction && s.extraction.asked.length ? `${s.extraction.captured.length}/${s.extraction.asked.length}` : '–'}
                    </td>
                    <td data-label="Flag">{s.has_flagged_turns ? <span className="tag tag--flag">flagged</span> : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(p) => patch({ page: p === 1 ? '' : p })} />
        </>
      )}
    </section>
  );
}

function Users({ onOpenUser, refreshKey }: { onOpenUser: (id: string) => void; refreshKey: number }) {
  const [filters, setFilters] = useState({ city_norm: '', role_norm: '', song: '', q: '' });
  const [page, setPage] = useState(1);
  const [data, setData] = useState<UsersData | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    setError('');
    adminApi.users({ ...filters, page, page_size: 20 }).then(setData).catch((e: Error) => setError(e.message));
  }, [filters, page, refreshKey]);

  const set = (k: string, v: string) => {
    setPage(1);
    setFilters((f) => ({ ...f, [k]: v }));
  };

  const breakdown = data?.breakdown;
  return (
    <>
      {breakdown && (
        <section className="grid3">
          {(
            [
              ['Musical role', breakdown.roles, 'role_norm'],
              ['Top cities', breakdown.top_cities, 'city_norm'],
              ['Top songs', breakdown.top_songs, 'song'],
            ] as const
          ).map(([title, items, key]) => (
            <div className="card" key={title}>
              <h3>{title}</h3>
              {items.length === 0 && <p className="muted">No data yet.</p>}
              {items.map((i) => (
                <button type="button" className="count-row" key={i.name} onClick={() => set(key, i.name)}>
                  <span>{i.name}</span>
                  <strong>{i.count}</strong>
                </button>
              ))}
            </div>
          ))}
        </section>
      )}
      <section className="card">
        <div className="filters">
          <input placeholder="Search name" value={filters.q} onChange={(e) => set('q', e.target.value)} />
          <input placeholder="City (e.g. Mumbai)" value={filters.city_norm} onChange={(e) => set('city_norm', e.target.value)} />
          <select aria-label="Musical role" value={filters.role_norm} onChange={(e) => set('role_norm', e.target.value)}>
            <option value="">Any role</option>
            {['listener', 'singer', 'both', 'unknown'].map((r) => (
              <option key={r} value={r}>{r[0].toUpperCase() + r.slice(1)}</option>
            ))}
          </select>
          <input placeholder="Favourite song" value={filters.song} onChange={(e) => set('song', e.target.value)} />
          <button type="button" className="btn btn--small" onClick={() => setFilters({ city_norm: '', role_norm: '', song: '', q: '' })}>
            Clear filters
          </button>
          <button type="button" className="btn btn--small" onClick={() => adminApi.exportData('csv', {}, false, 'users')}>
            <Download size={13} /> Users CSV
          </button>
        </div>
        {error && <p className="error">{error}</p>}
        {!data && !error && <p className="muted">Loading users…</p>}
        {data && (
          <>
            <div className="scroll">
              <table className="table table--click">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>City</th>
                    <th>Work</th>
                    <th>Role</th>
                    <th>Taste</th>
                    <th>Loop song</th>
                    <th>Found via</th>
                    <th>Calls</th>
                    <th>Last call</th>
                    <th>Profile</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.length === 0 && (
                    <tr>
                      <td colSpan={10} className="muted">
                        No users match these filters.
                      </td>
                    </tr>
                  )}
                  {data.items.map((u) => (
                    <tr key={u.user_id} onClick={() => onOpenUser(u.user_id)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && onOpenUser(u.user_id)}>
                      <td data-label="Name">
                        {u.display_name}
                        {u.visitor ? <span className="muted"> · {u.visitor.slice(0, 6)}</span> : null}
                      </td>
                      <td data-label="City">{u.location || '–'}</td>
                      <td data-label="Work">{u.occupation || '–'}</td>
                      <td data-label="Role">{u.musical_role || '–'}</td>
                      <td data-label="Taste">{u.music_taste.join(', ') || '–'}</td>
                      <td data-label="Loop song">{u.favorite_song || '–'}</td>
                      <td data-label="Found via">{u.referral_source || '–'}</td>
                      <td data-label="Calls">{u.session_count}</td>
                      <td data-label="Last call">{fmtDate(u.last_session_at)}</td>
                      <td data-label="Profile">
                        <span className="meter" title={`${u.completeness}% of fields filled`}>
                          <span style={{ width: `${u.completeness}%` }} />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </section>
    </>
  );
}

type Tab = 'health' | 'funnel' | 'audience' | 'quality' | 'sessions' | 'users';
const TABS: [Tab, string][] = [
  ['health', 'Health'],
  ['funnel', 'Funnel'],
  ['audience', 'Audience'],
  ['quality', 'Quality'],
  ['sessions', 'Conversations'],
  ['users', 'Users'],
];
const isTab = (v: string | undefined): v is Tab => TABS.some(([t]) => t === v);

export function AdminApp() {
  const [authed, setAuthed] = useState(Boolean(adminKey.get()));
  const [gateError, setGateError] = useState('');
  const [params, patch] = useUrlState();
  const tab: Tab = isTab(params.tab) ? params.tab : 'health';
  const days = [1, 7, 30, 90].includes(Number(params.win)) ? Number(params.win) : 30;
  const openId = params.session || null;
  const openUserId = params.user || null;
  const [refreshKey, setRefreshKey] = useState(0);
  useEffect(() => {
    // On a narrow screen the tab bar scrolls; keep the active tab visible.
    document.querySelector('.tab--on')?.scrollIntoView?.({ inline: 'center', block: 'nearest' });
  }, [tab, authed]);
  const [dark, setDark] = useState<boolean>(() => {
    try {
      return localStorage.getItem('roxstar_admin_theme') === 'dark';
    } catch {
      return false;
    }
  });

  // Development mode: when the server has no ADMIN_API_KEY it is open to this machine, so skip the key screen.
  useEffect(() => {
    adminApi
      .authMode()
      .then((m) => {
        if (!m.auth_required) setAuthed(true);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem('roxstar_admin_theme', dark ? 'dark' : 'light');
    } catch {}
  }, [dark]);

  const unlock = async (key: string) => {
    adminKey.set(key);
    try {
      await adminApi.metrics(1);
      setGateError('');
      setAuthed(true);
    } catch (e) {
      adminKey.clear();
      setGateError(e instanceof AdminError && e.status === 401 ? 'That key is not valid.' : (e as Error).message);
    }
  };

  // A click-through from a chart or KPI: open the Conversations list with exactly those filters.
  const drill = (filters: Drill) => {
    const reset = Object.fromEntries([...SESSION_FILTER_KEYS, 'page'].map((k) => [k, '']));
    patch({ ...reset, ...filters, tab: 'sessions' });
  };
  const setTab = (t: Tab) => patch({ tab: t === 'health' ? '' : t, page: '' });
  const openSession = (id: string | null) => patch({ session: id || '' });
  const openUser = (id: string | null) => patch({ user: id || '' });

  return (
    <div className="admin-shell" data-theme={dark ? 'dark' : 'light'}>
      <header className="admin-top">
        <div className="admin-brand">
          <span className="dot" /> Roxstar <span className="muted">· Simran review</span>
        </div>
        {authed && (
          <nav className="tabs" aria-label="Sections">
            {TABS.map(([t, label]) => (
              <button key={t} type="button" className={`tab ${tab === t ? 'tab--on' : ''}`} aria-current={tab === t ? 'page' : undefined} onClick={() => setTab(t)}>
                {label}
              </button>
            ))}
          </nav>
        )}
        <div className="admin-actions">
          {authed && (tab === 'health' || tab === 'funnel' || tab === 'audience' || tab === 'quality') && (
            <select value={days} onChange={(e) => patch({ win: Number(e.target.value) === 30 ? '' : e.target.value })} aria-label="Time window">
              {[1, 7, 30, 90].map((d) => (
                <option key={d} value={d}>
                  Last {d} {d === 1 ? 'day' : 'days'}
                </option>
              ))}
            </select>
          )}
          {authed && (
            <button type="button" className="btn btn--small" onClick={() => setRefreshKey((k) => k + 1)}>
              <RefreshCw size={13} /> Refresh
            </button>
          )}
          <button type="button" className="icon-btn" onClick={() => setDark((d) => !d)} aria-label="Toggle theme">
            {dark ? <Sun size={16} /> : <Moon size={16} />}
          </button>
          {authed && adminKey.get() && (
            <button
              type="button"
              className="btn btn--small"
              onClick={() => {
                adminKey.clear();
                setAuthed(false);
              }}
            >
              Lock
            </button>
          )}
        </div>
      </header>
      <main className="admin-main">
        {!authed && <KeyGate onSubmit={unlock} error={gateError} />}
        {authed && tab === 'health' && <Health days={days} refreshKey={refreshKey} onDrill={drill} />}
        {authed && tab === 'funnel' && <Funnel days={days} refreshKey={refreshKey} onDrill={drill} />}
        {authed && tab === 'audience' && <Audience days={days} refreshKey={refreshKey} onDrill={drill} />}
        {authed && tab === 'quality' && <Quality days={days} refreshKey={refreshKey} onOpenSession={openSession} />}
        {authed && tab === 'sessions' && <Sessions params={params} patch={patch} onOpen={openSession} refreshKey={refreshKey} />}
        {authed && tab === 'users' && <Users onOpenUser={openUser} refreshKey={refreshKey} />}
      </main>
      {authed && openUserId && <UserDrawer userId={openUserId} onClose={() => openUser(null)} onOpenSession={openSession} />}
      {authed && openId && (
        <SessionReplay
          sessionId={openId}
          onClose={() => openSession(null)}
          onNavigate={openSession}
          onDeleted={() => {
            openSession(null);
            setRefreshKey((k) => k + 1);
          }}
        />
      )}
    </div>
  );
}
