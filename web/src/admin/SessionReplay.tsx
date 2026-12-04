import { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Copy, Flag, SkipForward, Trash2, X, Zap } from 'lucide-react';
import { adminApi, type MessageRow, type SessionDetail } from './api';
import { EXIT_LABELS, REASON_LABELS } from './constants';
import { ProfileGrid } from './UserDrawer';


function latencyClass(ms: number | null): string {
  if (ms === null) return '';
  if (ms > 2500) return 'badge--bad';
  if (ms > 1500) return 'badge--warn';
  return 'badge--ok';
}

function Bubble({ m, reasons, onChange }: { m: MessageRow; reasons: string[]; onChange: (m: MessageRow) => void }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState(reasons[0] || 'other');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const captured = m.profile_fields_captured || {};
  const auto = new Set<string>(Array.isArray((captured as Record<string, unknown>)._auto) ? ((captured as Record<string, unknown>)._auto as string[]) : []);
  const fields = Object.entries(captured).filter(([k]) => k !== '_auto') as [string, string][];

  const submit = async (flagged: boolean) => {
    setBusy(true);
    try {
      onChange(await adminApi.flag(m.id, reason, flagged, note));
      setOpen(false);
      setNote('');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div id={`turn-${m.id}`} className={`bubble-row bubble-row--${m.speaker === 'Simran' ? 'bot' : 'user'}`}>
      <div className={`bubble ${m.flagged_issue ? 'bubble--flagged' : ''}`}>
        <div className="bubble__meta">
          <strong>{m.speaker}</strong>
          <span>turn {m.turn_index + 1}</span>
          {m.timestamp && <span>{new Date(m.timestamp).toLocaleTimeString([], { timeStyle: 'medium' })}</span>}
          {m.ttft_ms !== null && (
            <span className={`badge ${latencyClass(m.ttft_ms)}`} title="Time from the user finishing to Simran starting to speak">
              <Zap size={11} /> {Math.round(m.ttft_ms)}ms response
            </span>
          )}
          {m.tokens_per_second !== null && <span className="badge">{m.tokens_per_second} tok/s</span>}
          {m.audio_duration_seconds !== null && <span className="badge">{m.audio_duration_seconds}s speech</span>}
        </div>
        <p>{m.transcript}</p>
        {fields.length > 0 && (
          <div className="pills">
            {fields.map(([k, v]) => (
              <span
                className={`pill ${auto.has(k) ? 'pill--auto' : ''}`}
                key={k}
                title={auto.has(k) ? 'Inferred automatically from the answer (the model did not call save_profile)' : 'Saved by Simran with save_profile'}
              >
                {k}: {v}
                {auto.has(k) ? ' (auto)' : ''}
              </span>
            ))}
          </div>
        )}
        {m.flagged_issue && (
          <div className="flag-note">
            <Flag size={12} /> {REASON_LABELS[m.admin_tag || 'other'] || m.admin_tag}
            {m.flag_note ? `: ${m.flag_note}` : ''}
            <button type="button" className="link" disabled={busy} onClick={() => submit(false)}>
              Clear
            </button>
          </div>
        )}
        {!m.flagged_issue && !open && (
          <button type="button" className="link link--flag" onClick={() => setOpen(true)}>
            <Flag size={12} /> Flag
          </button>
        )}
        {open && (
          <div className="flag-form">
            <select value={reason} onChange={(e) => setReason(e.target.value)}>
              {reasons.map((r) => (
                <option key={r} value={r}>
                  {REASON_LABELS[r] || r}
                </option>
              ))}
            </select>
            <input placeholder="Optional note" value={note} onChange={(e) => setNote(e.target.value)} />
            <button type="button" className="btn btn--small" disabled={busy} onClick={() => submit(true)}>
              Save flag
            </button>
            <button type="button" className="link" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export function SessionReplay({ sessionId, onClose, onDeleted, onNavigate }: { sessionId: string; onClose: () => void; onDeleted: () => void; onNavigate: (id: string) => void }) {
  const [detail, setDetail] = useState<SessionDetail | null>(null);
  const [reasons, setReasons] = useState<string[]>(['other']);
  const [error, setError] = useState('');
  const [notes, setNotes] = useState('');
  const [rating, setRating] = useState<number | null>(null);
  const [saved, setSaved] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [copied, setCopied] = useState(false);
  const flagCursor = useRef(-1);

  useEffect(() => {
    let alive = true;
    setDetail(null);
    setError('');
    setConfirmDelete(false);
    flagCursor.current = -1;
    adminApi
      .session(sessionId)
      .then((d) => {
        if (!alive) return;
        setDetail(d);
        setNotes(d.session.admin_notes || '');
        setRating(d.session.feedback_rating);
      })
      .catch((e: Error) => alive && setError(e.message));
    adminApi.flagReasons().then((r) => alive && setReasons(r.reasons)).catch(() => {});
    return () => {
      alive = false;
    };
  }, [sessionId]);

  const updateMessage = (m: MessageRow) =>
    setDetail((d) => (d ? { ...d, messages: d.messages.map((x) => (x.id === m.id ? m : x)) } : d));

  const saveReview = async () => {
    await adminApi.review(sessionId, notes, rating);
    setSaved(true);
    setTimeout(() => setSaved(false), 1500);
  };

  const remove = async () => {
    await adminApi.deleteSession(sessionId);
    onDeleted();
  };

  const jumpToFlag = () => {
    const flagged = detail?.messages.filter((m) => m.flagged_issue) ?? [];
    if (!flagged.length) return;
    flagCursor.current = (flagCursor.current + 1) % flagged.length;
    document.getElementById(`turn-${flagged[flagCursor.current].id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard can be blocked; the address bar already holds the link */
    }
  };

  // Keyboard: Esc closes, [ and ] go to the older or newer call, n jumps to the next flagged turn.
  const older = detail?.neighbors.older ?? null;
  const newer = detail?.neighbors.newer ?? null;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT')) return;
      if (e.key === 'Escape') onClose();
      else if (e.key === '[' && older) onNavigate(older);
      else if (e.key === ']' && newer) onNavigate(newer);
      else if (e.key === 'n') jumpToFlag();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [older, newer, detail, onClose, onNavigate]);

  const flaggedCount = detail?.messages.filter((m) => m.flagged_issue).length ?? 0;

  return (
    <aside className="drawer" aria-label="Conversation replay">
      <header className="drawer__head">
        <div>
          <h3>Conversation replay</h3>
          {detail && (
            <p className="muted">
              {detail.user?.display_name || 'Unknown user'}
              {detail.user?.location ? ` · ${detail.user.location}` : ''} · {detail.session.exit_reason || 'in progress'} · reached Phase{' '}
              {detail.session.final_stage} · {detail.messages.length} turns
              {flaggedCount ? ` · ${flaggedCount} flagged` : ''}
            </p>
          )}
        </div>
        <div className="head-actions">
          <button type="button" className="icon-btn" disabled={!older} onClick={() => older && onNavigate(older)} aria-label="Older call" title="Older call ([)">
            <ChevronLeft size={18} />
          </button>
          <button type="button" className="icon-btn" disabled={!newer} onClick={() => newer && onNavigate(newer)} aria-label="Newer call" title="Newer call (])">
            <ChevronRight size={18} />
          </button>
          <button type="button" className="icon-btn" onClick={copyLink} aria-label="Copy link to this call" title={copied ? 'Copied' : 'Copy link'}>
            <Copy size={16} />
          </button>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close replay" title="Close (Esc)">
            <X size={18} />
          </button>
        </div>
      </header>
      {error && <p className="error pad">{error}</p>}
      {!detail && !error && <p className="muted pad">Loading conversation…</p>}
      {detail && (
        <>
          <section className="summary" aria-label="Call summary">
            <p>
              <span className={`tag tag--${detail.session.exit_reason || 'live'}`}>
                {detail.session.exit_reason ? EXIT_LABELS[detail.session.exit_reason] || detail.session.exit_reason : detail.summary.call_kind === 'unclosed' ? 'Unclosed' : 'In progress'}
              </span>
              {detail.summary.call_kind === 'ghost' && <span className="tag tag--ghost">ghost</span>}
              {detail.summary.internal && <span className="tag tag--internal">internal user</span>}
            </p>
            <p>{detail.summary.story}</p>
            {detail.summary.last_user_line && (
              <p className="muted small">
                Last user line: “{detail.summary.last_user_line}”
              </p>
            )}
            {flaggedCount > 0 && (
              <button type="button" className="btn btn--small" onClick={jumpToFlag}>
                <SkipForward size={13} /> Jump to next flagged turn ({flaggedCount})
              </button>
            )}
          </section>
          {detail.user && (
            <div className="pad pad--tight">
              <button type="button" className="link" onClick={() => setShowProfile((v) => !v)}>
                {showProfile ? 'Hide' : 'Show'} user profile ({detail.user.completeness}% complete)
              </button>
              {showProfile && <ProfileGrid user={detail.user} />}
            </div>
          )}
          <div className="pad pad--tight">
            <strong>Answers captured: </strong>
            {detail.extraction.asked.length === 0
              ? 'Simran asked no profile questions in this call.'
              : `${detail.extraction.captured.length} of ${detail.extraction.asked.length} (${detail.extraction.rate}%)`}
            {detail.extraction.missed.length > 0 && <span className="muted"> · missed: {detail.extraction.missed.join(', ')}</span>}
            {detail.extraction.auto.length > 0 && <span className="muted"> · inferred: {detail.extraction.auto.join(', ')}</span>}
          </div>
          <p className="muted note">
            User lines are Gemini's automatic transcription of the call audio. It can differ from what was actually said (especially
            Hinglish). Simran hears the audio directly, so her replies can be right even when a user line looks wrong.
          </p>
          <div className="timeline">
            {detail.messages.length === 0 && <p className="muted">No turns were recorded for this session.</p>}
            {detail.messages.map((m) => (
              <Bubble key={m.id} m={m} reasons={reasons} onChange={updateMessage} />
            ))}
          </div>
          <footer className="drawer__foot">
            <label>
              Reviewer notes
              <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} placeholder="What should change in the prompt?" />
            </label>
            <div className="row">
              <label>
                Quality rating
                <select value={rating ?? ''} onChange={(e) => setRating(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">Not rated</option>
                  {[1, 2, 3, 4, 5].map((n) => (
                    <option key={n} value={n}>
                      {n} / 5
                    </option>
                  ))}
                </select>
              </label>
              <div className="row row--gap">
                {confirmDelete ? (
                  <>
                    <button type="button" className="btn btn--ghost" onClick={remove}>
                      Yes, delete for good
                    </button>
                    <button type="button" className="btn btn--ghost btn--plain" onClick={() => setConfirmDelete(false)}>
                      Keep it
                    </button>
                  </>
                ) : (
                  <button type="button" className="btn btn--ghost" onClick={() => setConfirmDelete(true)} title="Delete this conversation">
                    <Trash2 size={14} /> Delete
                  </button>
                )}
                <button type="button" className="btn" onClick={saveReview}>
                  {saved ? 'Saved' : 'Save review'}
                </button>
              </div>
            </div>
          </footer>
        </>
      )}
    </aside>
  );
}
