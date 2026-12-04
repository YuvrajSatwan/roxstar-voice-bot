/** Typed client for the /api/admin/* endpoints (auth via X-Admin-Key). */
import { API_BASE } from '../services/tokenService';

const KEY_STORAGE = 'roxstar_admin_key';

export const adminKey = {
  get(): string {
    try {
      return sessionStorage.getItem(KEY_STORAGE) || '';
    } catch {
      return '';
    }
  },
  set(value: string) {
    try {
      sessionStorage.setItem(KEY_STORAGE, value);
    } catch {}
  },
  clear() {
    try {
      sessionStorage.removeItem(KEY_STORAGE);
    } catch {}
  },
};

export class AdminError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface Extraction {
  asked: string[];
  captured: string[];
  missed: string[];
  tool: string[];
  auto: string[];
  rate: number | null;
}

export interface Metrics {
  window_days: number;
  answers_asked: number;
  answers_captured: number;
  answers_captured_pct: number | null;
  answers_auto_pct: number | null;
  unique_users: number;
  profile_completeness_pct: number | null;
  total_conversations: number;
  onboarding_completion_rate: number;
  duet_conversion_rate: number;
  solo_conversion_rate: number;
  two_decline_exit_rate: number;
  abandoned_rate: number;
  avg_duration_seconds: number | null;
  ttft_p50_ms: number | null;
  ttft_p95_ms: number | null;
  ttft_samples: number;
  flagged_turns: number;
  exit_reasons: Record<string, number>;
}

export interface FunnelStage {
  stage: number;
  label: string;
  sessions: number;
  pct_of_total: number;
  drop_off_pct: number;
}

export interface FunnelDay {
  date: string;
  sessions: number;
  reached_pitch: number;
  handoffs: number;
  conversion_pct: number;
  ttft_p50_ms: number | null;
  ttft_p95_ms: number | null;
}

export interface FunnelData {
  window_days: number;
  total: number;
  stages: FunnelStage[];
  daily: FunnelDay[];
}

export interface SessionRow {
  session_id: string;
  room_name: string;
  user_id: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  exit_reason: string | null;
  final_stage: number;
  avg_ttft_ms: number | null;
  total_turns: number;
  model: string | null;
  voice: string | null;
  feedback_rating: number | null;
  admin_notes: string | null;
  user_name?: string | null;
  user_location?: string | null;
  musical_role?: string | null;
  has_flagged_turns?: boolean;
  extraction?: Extraction;
  role_norm?: string;
  city_norm?: string;
  call_kind?: 'valid' | 'ghost' | 'unclosed' | 'live';
  internal?: string | null;
}

export interface Paged<T> {
  page: number;
  page_size: number;
  total: number;
  items: T[];
}

export interface MessageRow {
  id: string;
  session_id: string;
  turn_index: number;
  speaker: 'Simran' | 'User';
  transcript: string;
  timestamp: string | null;
  ttft_ms: number | null;
  tokens_per_second: number | null;
  audio_duration_seconds: number | null;
  profile_fields_captured: Record<string, string>;
  flagged_issue: boolean;
  admin_tag: string | null;
  flag_note: string | null;
}

export interface UserRow {
  user_id: string;
  display_name: string;
  identity: string;
  name: string | null;
  location: string | null;
  occupation: string | null;
  hobbies: string[];
  music_taste: string[];
  favorite_song: string | null;
  musical_role: string | null;
  singing_comfort: string | null;
  referral_source: string | null;
  expectations: string | null;
  coin_balance: number;
  is_onboarded: boolean;
  created_at: string | null;
  updated_at: string | null;
  session_count: number;
  last_session_at: string | null;
  completeness: number;
  visitor: string | null;
}

export interface UserDetail {
  user: UserRow;
  sessions: SessionRow[];
}

export interface CallSummary {
  call_kind: 'valid' | 'ghost' | 'unclosed' | 'live';
  internal: string | null;
  final_stage: number;
  user_turns: number;
  simran_turns: number;
  missed: string[];
  flagged_turns: { id: string; turn_index: number; reason: string | null }[];
  last_simran_line: string | null;
  last_user_line: string | null;
  story: string;
}

export interface SessionDetail {
  summary: CallSummary;
  neighbors: { older: string | null; newer: string | null };
  extraction: Extraction;
  session: SessionRow;
  user: UserRow | null;
  messages: MessageRow[];
}

export interface CountItem {
  name: string;
  count: number;
}

export interface UsersData extends Paged<UserRow> {
  breakdown: { roles: CountItem[]; top_cities: CountItem[]; top_songs: CountItem[] };
}

export type Filters = Record<string, string | number | boolean | undefined>;

function qs(params: Filters): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== '' && v !== false) sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : '';
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', 'X-Admin-Key': adminKey.get(), ...(init?.headers || {}) },
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new AdminError(res.status, data.error || `Request failed (HTTP ${res.status})`);
  }
  return res;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json() as Promise<T>;
}

export const adminApi = {
  authMode: () => json<{ auth_required: boolean }>('/api/admin/auth-mode'),
  metrics: (days: number, scope?: 'real' | 'all') => json<Metrics>(`/api/admin/metrics${qs({ days, scope: scope === 'real' ? 'real' : '' })}`),
  audience: (days: number) => json<AudienceData>(`/api/admin/audience${qs({ days })}`),
  quality: (days: number) => json<QualityData>(`/api/admin/quality${qs({ days })}`),
  overview: (days: number) => json<OverviewData>(`/api/admin/overview${qs({ days })}`),
  funnel: (days: number) => json<FunnelData>(`/api/admin/funnel${qs({ days })}`),
  sessions: (params: Filters) => json<Paged<SessionRow>>(`/api/admin/sessions${qs(params)}`),
  session: (id: string) => json<SessionDetail>(`/api/admin/sessions/${id}`),
  users: (params: Filters) => json<UsersData>(`/api/admin/users${qs(params)}`),
  user: (id: string) => json<UserDetail>(`/api/admin/users/${id}`),
  deleteSession: (id: string) => json<{ ok: boolean }>(`/api/admin/sessions/${id}/delete`, { method: 'POST', body: '{}' }),
  flagReasons: () => json<{ reasons: string[] }>('/api/admin/flag-reasons'),
  flag: (id: string, reason: string, flagged: boolean, note?: string) =>
    json<MessageRow>(`/api/admin/messages/${id}/flag`, {
      method: 'POST',
      body: JSON.stringify({ reason, flagged, note }),
    }),
  review: (id: string, notes: string, rating: number | null) =>
    json<{ ok: boolean }>(`/api/admin/sessions/${id}/review`, {
      method: 'POST',
      body: JSON.stringify({ notes, rating }),
    }),
  async exportData(format: 'csv' | 'json', filters: Filters, flaggedOnly: boolean, kind: 'conversations' | 'users' = 'conversations') {
    const res = await request('/api/admin/export', {
      method: 'POST',
      body: JSON.stringify({ format, kind, flagged_only: flaggedOnly, ...filters }),
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `simran_${kind}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  },
};

/* ---- overview (Health and Funnel views) ---- */
export interface Conversion {
  handoffs: number;
  valid_calls: number;
  pct: number | null;
  ci_low: number | null;
  ci_high: number | null;
}

export interface Hero extends Conversion {
  previous: Conversion;
  reliable: boolean;
  comparable: boolean;
  delta_pts: number | null;
}

export interface CallQuality {
  total: number;
  valid: number;
  ghost: number;
  unclosed: number;
  in_progress: number;
  internal: number;
  real_valid: number;
}

export interface OverviewData {
  window_days: number;
  min_calls_to_compare: number;
  hero: Hero;
  call_quality: CallQuality;
  excluded: { ghost: number; unclosed: number; in_progress: number; internal: number };
  stages: { stage: number; label: string; calls: number; drop_off_pct: number | null }[];
  stage_exit: { stage: number; label: string; calls: number; by_exit: Record<string, number>; not_handed_off: number }[];
  exit_columns: string[];
  daily: { date: string; valid_calls: number; handoffs: number; reached_pitch_no_handoff: number; left_earlier: number }[];
  insights: { id: string; kind: string; n: number; text: string; stage?: number }[];
}

/* ---- audience ---- */
export interface SegmentRow {
  value: string;
  calls: number;
  users: number;
  handoffs: number;
  conversion_pct: number | null;
  ci_low: number | null;
  ci_high: number | null;
  too_few: boolean;
}

export interface AudienceData {
  window_days: number;
  calls: number;
  users: number;
  min_segment_calls: number;
  segments: Record<'role' | 'city' | 'referral' | 'taste' | 'occupation' | 'expectation' | 'comfort', SegmentRow[]>;
  field_quality: Record<string, Record<string, number>>;
  completeness: { filled_pct: number | null; valid_pct: number | null };
}

/* ---- quality ---- */
export interface QualityData {
  window_days: number;
  calls: number;
  simran_turns: number;
  word_limit: number;
  flags: { total: number; sessions: number; by_reason: { reason: string; count: number }[] };
  repeated_lines: { text: string; turns: number; calls: number; session_ids: string[] }[];
  interview_phrases: { text: string; count: number }[];
  length: { words_p50: number | null; words_p95: number | null; over_limit_turns: number; over_limit_pct: number | null };
  questions: { turns_with_question: number; turns_with_question_pct: number | null; turns_with_2plus: number; turns_with_2plus_pct: number | null };
  speed: {
    response_samples: number;
    response_min_samples: number;
    response_p50_ms: number | null;
    response_p95_ms: number | null;
    tokens_per_second_p50: number | null;
    tokens_per_second_samples: number;
    speech_seconds_p50: number | null;
    speech_seconds_p95: number | null;
  };
  calls_shape: { turns_p50: number | null; user_turns_p50: number | null; duration_p50_s: number | null; duration_p95_s: number | null };
}
