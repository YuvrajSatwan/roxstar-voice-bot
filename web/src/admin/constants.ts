/** Labels shared by every admin screen. Define once here; never copy into a component. */

export const EXIT_LABELS: Record<string, string> = {
  duet_handoff: 'Duet handoff',
  solo_handoff: 'Solo handoff',
  two_decline_exit: '2-decline exit',
  user_disconnected: 'User disconnected',
  abandoned: 'Abandoned',
  time_limit_exit: 'Time limit',
};

export const REASON_LABELS: Record<string, string> = {
  latency_spike: 'Latency spike',
  hallucination: 'Hallucination',
  persona_break: 'Persona break',
  missed_turn: 'Missed turn',
  too_long: 'Simran spoke too long',
  interrupted: 'User interrupted',
  repeated_turn: 'Repeated line',
  interview_phrase: 'Interview-style phrase',
  other: 'Other',
};
