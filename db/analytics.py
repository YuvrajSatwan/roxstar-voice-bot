"""Read-side queries for the admin dashboard: KPIs, funnel, sessions, users, export.

Aggregation that needs percentiles is done in Python so the same code runs on
SQLite and PostgreSQL. That is fine for lab and early-production volumes; move
heavy rollups into a materialised view if daily sessions reach the hundreds of
thousands.
"""

from __future__ import annotations

import csv
import io
import math
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, NamedTuple

from sqlalchemy import and_, case, false, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import conversation_rules as rules
from . import normalize as norm
from .models import EXIT_REASONS, ConversationSession, Message, User, iso

FLAG_REASONS = ("latency_spike", "hallucination", "persona_break", "missed_turn", "too_long", "interrupted",
                "repeated_turn", "interview_phrase", "other")
# Core fields every user is asked. favorite_song (listener path) and singing_comfort (singer path) are only
# asked on one branch of the conversation, so they never count against a user's completeness.
PROFILE_FIELDS = ("name", "location", "occupation", "hobbies", "referral_source", "musical_role", "music_taste",
                  "expectations")


def completeness(user: User) -> int:
    """Percent of the eight core profile fields that are filled for this user."""
    filled = sum(1 for f in PROFILE_FIELDS if getattr(user, f))
    return round(100 * filled / len(PROFILE_FIELDS))


def extraction(turns: list[tuple[str, str, Any]]) -> dict[str, Any]:
    """How well answers were captured in one conversation: fields captured out of fields Simran asked about.

    ``turns`` is a list of (speaker, transcript, profile_fields_captured). A field counts as asked when one of
    Simran's questions was about it, and as captured when any user turn carries it. ``auto`` means it was
    inferred from the answer rather than saved by the model's save_profile tool.
    """
    asked: list[str] = []
    tool: set[str] = set()
    auto: set[str] = set()
    for speaker, text, fields in turns:
        if speaker == "Simran":
            topic = rules.detect_question_topic(text or "")
            if topic and topic not in asked:
                asked.append(topic)
        elif isinstance(fields, dict):
            auto_keys = set(fields.get(rules.AUTO_KEY, []) or [])
            for k in fields:
                if k == rules.AUTO_KEY:
                    continue
                (auto if k in auto_keys else tool).add(k)
    captured = [t for t in asked if t in tool or t in auto]
    return {
        "asked": asked,
        "captured": captured,
        "missed": [t for t in asked if t not in captured],
        "tool": [t for t in captured if t in tool],
        "auto": [t for t in captured if t not in tool],
        "rate": round(100 * len(captured) / len(asked)) if asked else None,
    }
HANDOFF_REASONS = ("duet_handoff", "solo_handoff")

# "ye bataiye" is normal for Simran. Older rows still carry the automatic "interview_phrase" flag, so it is hidden when
# read (rows are not edited). A reviewer who flags a turn with that reason by hand is still counted: only the
# automatic note starts with "Auto:".
_AUTO_NOTE = "Auto:"


def is_active_flag(flagged: bool | None, tag: str | None, note: str | None) -> bool:
    """True for a flag that should be shown and counted."""
    if not flagged:
        return False
    return not (tag == "interview_phrase" and (note or "").startswith(_AUTO_NOTE))


def _active_flag_sql():
    """SQL form of :func:`is_active_flag` on the messages table."""
    return and_(
        Message.flagged_issue.is_(True),
        or_(Message.admin_tag.is_(None), Message.admin_tag != "interview_phrase", Message.flag_note.is_(None),
            not_(Message.flag_note.like(f"{_AUTO_NOTE}%"))))


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    data = sorted(values)
    if len(data) == 1:
        return round(data[0], 1)
    k = (len(data) - 1) * pct / 100.0
    lo, hi = int(k), min(int(k) + 1, len(data) - 1)
    return round(data[lo] + (data[hi] - data[lo]) * (k - lo), 1)


def _pct(n: int, total: int) -> float:
    return round(100.0 * n / total, 1) if total else 0.0


# ------------------------------------------------- call quality and who counts
GHOST_MAX_SECONDS = 15.0                    # a call this short, or with no user turn, is a ghost
STALE_AFTER = timedelta(minutes=30)         # an unclosed call older than this never finished cleanly
INTERNAL_MIN_SESSIONS = 5                   # fallback rule: this many calls from one user means tester or dev


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes in n trials, as percentages. None when n is 0."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return round(100 * max(0.0, centre - half), 1), round(100 * min(1.0, centre + half), 1)


def internal_identities(raw: str | None = None) -> tuple[set[str], set[str]]:
    """(internal, forced_real) keys from ADMIN_INTERNAL_IDENTITIES (comma, semicolon or newline separated).

    An entry matches a user id, a full identity, the typed-name part or the visitor-id part of an identity,
    case-insensitively. A leading ``!`` marks the entry as a real user, exempt from the session-count fallback.
    """
    text = os.getenv("ADMIN_INTERNAL_IDENTITIES", "") if raw is None else raw
    internal: set[str] = set()
    real: set[str] = set()
    for item in re.split(r"[,;\n]", text):
        item = item.strip().lower()
        if item.startswith("!"):
            real.add(item[1:].strip())
        elif item:
            internal.add(item)
    return internal, real


def _identity_keys(user_id: str | None, identity: str | None) -> set[str]:
    keys = {user_id.lower()} if user_id else set()
    if identity:
        low = identity.lower()
        keys.add(low)
        keys.update(part for part in low.split("~") if part)
    return keys


def classify_internal(user_id: str | None, identity: str | None, session_count: int,
                      internal: set[str], real: set[str]) -> str | None:
    """Why a user is treated as internal ("listed" or "many_sessions"), or None for a real user.

    The explicit list wins in both directions: a listed key is internal, a ``!`` key is real. Only users on
    neither list fall back to the session-count rule.
    """
    keys = _identity_keys(user_id, identity)
    if keys & internal:
        return "listed"
    if keys & real:
        return None
    return "many_sessions" if session_count >= INTERNAL_MIN_SESSIONS else None


def classify_call(exit_reason: str | None, duration_seconds: float | None, user_turns: int,
                  started_at: datetime | None, now: datetime) -> str:
    """"valid", "ghost" (nobody really spoke), "unclosed" (stale, never ended cleanly) or "live" (recent, open).

    A handoff is always valid: the user got to the end of the flow whatever the clock says.
    """
    if exit_reason in HANDOFF_REASONS:
        return "valid"
    if exit_reason is None:
        if started_at is not None:
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
            if now - started_at > STALE_AFTER:
                return "unclosed"
        return "live"
    if user_turns <= 0 or (duration_seconds is not None and duration_seconds < GHOST_MAX_SECONDS):
        return "ghost"
    return "valid"


class CallFact(NamedTuple):
    id: str
    user_id: str | None
    exit_reason: str | None
    final_stage: int | None
    duration_seconds: float | None
    started_at: datetime | None
    user_turns: int
    kind: str                    # valid | ghost | unclosed | live
    internal: str | None         # None for a real user, else why we think it is internal

    @property
    def is_real_valid(self) -> bool:
        return self.kind == "valid" and self.internal is None


async def _call_facts(s: AsyncSession, start: datetime, end: datetime | None, now: datetime) -> list[CallFact]:
    """One row per call in [start, end) with its quality class and whether its user looks internal."""
    user_turns = (select(Message.session_id.label("sid"), func.count(Message.id).label("n"))
                  .where(Message.speaker == "User").group_by(Message.session_id).subquery())
    stmt = (select(ConversationSession.id, ConversationSession.user_id, ConversationSession.exit_reason,
                   ConversationSession.final_stage, ConversationSession.duration_seconds,
                   ConversationSession.started_at, func.coalesce(user_turns.c.n, 0), User.identity)
            .select_from(ConversationSession)
            .outerjoin(user_turns, user_turns.c.sid == ConversationSession.id)
            .outerjoin(User, User.id == ConversationSession.user_id)
            .where(ConversationSession.started_at >= start))
    if end is not None:
        stmt = stmt.where(ConversationSession.started_at < end)
    rows = (await s.execute(stmt)).all()
    per_user = dict((await s.execute(
        select(ConversationSession.user_id, func.count(ConversationSession.id))
        .where(ConversationSession.user_id.is_not(None)).group_by(ConversationSession.user_id))).all())
    internal, real = internal_identities()
    return [CallFact(sid, uid, reason, stage, dur, started, int(turns),
                     classify_call(reason, dur, int(turns), started, now),
                     classify_internal(uid, ident, per_user.get(uid, 0), internal, real) if uid else None)
            for sid, uid, reason, stage, dur, started, turns, ident in rows]


def conversion_summary(facts: list[CallFact]) -> dict[str, Any]:
    """Handoff conversion over real, valid calls, with n and a 95% interval so small samples are not over-read."""
    base = [f for f in facts if f.is_real_valid]
    k = sum(1 for f in base if f.exit_reason in HANDOFF_REASONS)
    ci = wilson_interval(k, len(base))
    return {"handoffs": k, "valid_calls": len(base), "pct": _pct(k, len(base)),
            "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None}


def call_quality_counts(facts: list[CallFact]) -> dict[str, int]:
    return {"total": len(facts), "valid": sum(1 for f in facts if f.kind == "valid"),
            "ghost": sum(1 for f in facts if f.kind == "ghost"),
            "unclosed": sum(1 for f in facts if f.kind == "unclosed"),
            "in_progress": sum(1 for f in facts if f.kind == "live"),
            "internal": sum(1 for f in facts if f.internal is not None),
            "real_valid": sum(1 for f in facts if f.is_real_valid)}


def parse_day(value: str | None, end: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        return None
    dt = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return dt + timedelta(days=1) if end else dt


def _like(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _to_int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def canonical_role(raw: Any) -> str:
    """listener / singer / both, or "unknown" when nothing usable was stored."""
    r = norm.normalize_role(raw)
    return r.value if r.usable and r.value else "unknown"


def canonical_city(raw: Any) -> str:
    """Canonical city name (listed or plausible-but-unlisted), or "unknown" for garbage, states and refusals."""
    r = norm.normalize_city(raw)
    return r.value if r.status in (norm.VALID, norm.NORMALISED, norm.UNVERIFIED) and r.value else "unknown"


async def _resolve_filters(s: AsyncSession, f: dict[str, Any]) -> dict[str, Any]:
    """Turn the filters that need Python (normalised role/city, call class, real-user scope) into id sets.

    The id sets are plain lists of ids, which is fine at lab volume; move them into SQL if sessions reach the
    tens of thousands.
    """
    f = dict(f)
    if f.get("role_norm") or f.get("city_norm"):
        want_role = str(f.get("role_norm") or "").lower()
        want_city = str(f.get("city_norm") or "").lower()
        ids = set()
        for uid, role, loc in (await s.execute(select(User.id, User.musical_role, User.location))).all():
            if want_role and canonical_role(role) != want_role:
                continue
            if want_city and canonical_city(loc).lower() != want_city:
                continue
            ids.add(uid)
        f["_user_ids"] = ids
    if f.get("scope") == "real" or f.get("call_kind"):
        now = datetime.now(timezone.utc)
        facts = await _call_facts(s, datetime(1970, 1, 1, tzinfo=timezone.utc), None, now)
        f["_session_ids"] = {x.id for x in facts if (f.get("scope") != "real" or x.is_real_valid)
                             and (not f.get("call_kind") or x.kind == f["call_kind"])}
    return f


def _apply_session_filters(stmt, f: dict[str, Any]):
    if f.get("exit_reason"):
        stmt = stmt.where(ConversationSession.exit_reason == f["exit_reason"])
    start, end = parse_day(f.get("date_from")), parse_day(f.get("date_to"), end=True)
    if start:
        stmt = stmt.where(ConversationSession.started_at >= start)
    if end:
        stmt = stmt.where(ConversationSession.started_at < end)
    days = _to_int(f.get("days"))
    if days:
        stmt = stmt.where(ConversationSession.started_at >= datetime.now(timezone.utc) - timedelta(days=days))
    stage, min_stage = _to_int(f.get("final_stage")), _to_int(f.get("min_stage"))
    if stage:
        stmt = stmt.where(ConversationSession.final_stage == stage)
    if min_stage:
        stmt = stmt.where(ConversationSession.final_stage >= min_stage)
    if f.get("outcome") == "handoff":
        stmt = stmt.where(ConversationSession.exit_reason.in_(HANDOFF_REASONS))
    elif f.get("outcome") == "no_handoff":
        stmt = stmt.where(or_(ConversationSession.exit_reason.is_(None),
                              ConversationSession.exit_reason.not_in(HANDOFF_REASONS)))
    if f.get("_user_ids") is not None:
        stmt = stmt.where(ConversationSession.user_id.in_(f["_user_ids"]) if f["_user_ids"] else false())
    if f.get("_session_ids") is not None:
        stmt = stmt.where(ConversationSession.id.in_(f["_session_ids"]) if f["_session_ids"] else false())
    if f.get("role"):
        stmt = stmt.where(User.musical_role.ilike(_like(f["role"]), escape="\\"))
    if f.get("q"):
        like = _like(f["q"])
        stmt = stmt.where(or_(User.name.ilike(like, escape="\\"), User.identity.ilike(like, escape="\\"),
                              ConversationSession.room_name.ilike(like, escape="\\")))
    if f.get("flagged"):
        flagged = select(Message.session_id).where(_active_flag_sql()).distinct()
        stmt = stmt.where(ConversationSession.id.in_(flagged))
    return stmt


# ----------------------------------------------------------------- KPIs
async def metrics(s: AsyncSession, days: int = 30, scope: str = "all") -> dict[str, Any]:
    """KPIs for the last ``days``. ``scope="real"`` keeps only valid calls from real users in every figure;
    the default ``"all"`` keeps every call, so existing numbers do not move. The new ``call_quality`` and
    ``handoff_conversion`` blocks are always computed on real, valid calls.
    """
    now = datetime.now(timezone.utc)
    window = timedelta(days=max(1, days))
    since = now - window
    all_facts = await _call_facts(s, since, None, now)
    prev_facts = await _call_facts(s, since - window, since, now)
    facts = [f for f in all_facts if scope != "real" or f.is_real_valid]
    keep = {f.id for f in facts}
    rows = facts
    total = len(rows)
    reasons = Counter((r.exit_reason or "in_progress") for r in rows)
    reached_pitch = sum(1 for r in rows if (r.final_stage or 1) >= 4)
    durations = [r.duration_seconds for r in rows if r.duration_seconds is not None]
    ttfts = [t for sid, t in (await s.execute(
        select(Message.session_id, Message.ttft_ms)
        .join(ConversationSession, Message.session_id == ConversationSession.id)
        .where(ConversationSession.started_at >= since, Message.speaker == "Simran", Message.ttft_ms.is_not(None))
    )).all() if sid in keep]
    flagged = sum(1 for (sid,) in (await s.execute(
        select(Message.session_id).join(ConversationSession, Message.session_id == ConversationSession.id)
        .where(ConversationSession.started_at >= since, _active_flag_sql()))).all() if sid in keep)
    user_ids = {r.user_id for r in rows if r.user_id}
    users = (await s.execute(select(User).where(User.id.in_(user_ids)))).scalars().all() if user_ids else []
    avg_complete = round(sum(completeness(u) for u in users) / len(users)) if users else None
    msg_rows = (await s.execute(
        select(Message.session_id, Message.speaker,
               case((Message.speaker == "Simran", Message.transcript), else_=None),  # user text is not needed here
               Message.profile_fields_captured)
        .join(ConversationSession, Message.session_id == ConversationSession.id)
        .where(ConversationSession.started_at >= since).order_by(Message.session_id, Message.turn_index))).all()
    per_session: dict[str, list[tuple[str, str, Any]]] = {}
    for sid, speaker, text, fields in msg_rows:
        if sid in keep:
            per_session.setdefault(sid, []).append((speaker, text, fields))
    asked_total = captured_total = auto_total = 0
    for turns in per_session.values():
        ex = extraction(turns)
        asked_total += len(ex["asked"])
        captured_total += len(ex["captured"])
        auto_total += len(ex["auto"])
    current_conv, previous_conv = conversion_summary(all_facts), conversion_summary(prev_facts)
    delta = (round(current_conv["pct"] - previous_conv["pct"], 1)
             if current_conv["valid_calls"] and previous_conv["valid_calls"] else None)
    return {
        "scope": scope,
        "call_quality": call_quality_counts(all_facts),
        "handoff_conversion": {**current_conv, "previous": previous_conv, "delta_pts": delta},
        "unique_users": len(user_ids),
        "profile_completeness_pct": avg_complete,
        "answers_asked": asked_total,
        "answers_captured": captured_total,
        "answers_captured_pct": round(100 * captured_total / asked_total) if asked_total else None,
        "answers_auto_pct": round(100 * auto_total / captured_total) if captured_total else None,
        "window_days": days,
        "total_conversations": total,
        "onboarding_completion_rate": _pct(reached_pitch, total),
        "duet_conversion_rate": _pct(reasons["duet_handoff"], total),
        "solo_conversion_rate": _pct(reasons["solo_handoff"], total),
        "two_decline_exit_rate": _pct(reasons["two_decline_exit"], total),
        "abandoned_rate": _pct(reasons["abandoned"], total),
        "avg_duration_seconds": round(sum(durations) / len(durations), 1) if durations else None,
        "ttft_p50_ms": percentile(ttfts, 50),
        "ttft_p95_ms": percentile(ttfts, 95),
        "ttft_samples": len(ttfts),
        "flagged_turns": flagged,
        "exit_reasons": {r: reasons.get(r, 0) for r in EXIT_REASONS},
    }


async def funnel(s: AsyncSession, days: int = 30) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    rows = (await s.execute(
        select(ConversationSession.id, ConversationSession.started_at, ConversationSession.final_stage,
               ConversationSession.exit_reason).where(ConversationSession.started_at >= since)
    )).all()
    total = len(rows)
    labels = ["Phase 1: Name and city", "Phase 2: Music", "Phase 3: Roxstar and coins", "Phase 4: Duet pitch"]
    stages = []
    prev = total
    for i, label in enumerate(labels, start=1):
        reached = sum(1 for r in rows if (r.final_stage or 1) >= i)
        stages.append({"stage": i, "label": label, "sessions": reached,
                       "pct_of_total": _pct(reached, total),
                       "drop_off_pct": _pct(prev - reached, prev) if i > 1 else 0.0})
        prev = reached
    handed = sum(1 for r in rows if r.exit_reason in HANDOFF_REASONS)
    stages.append({"stage": 5, "label": "Handoff to duet or solo", "sessions": handed,
                   "pct_of_total": _pct(handed, total), "drop_off_pct": _pct(prev - handed, prev)})

    ttft_rows = (await s.execute(
        select(ConversationSession.id, Message.ttft_ms)
        .join(Message, Message.session_id == ConversationSession.id)
        .where(ConversationSession.started_at >= since, Message.speaker == "Simran", Message.ttft_ms.is_not(None))
    )).all()
    day_of = {r.id: (r.started_at.date().isoformat() if r.started_at else "") for r in rows}
    daily: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = day_of[r.id]
        bucket = daily.setdefault(d, {"date": d, "sessions": 0, "reached_pitch": 0, "handoffs": 0, "ttfts": []})
        bucket["sessions"] += 1
        bucket["reached_pitch"] += 1 if (r.final_stage or 1) >= 4 else 0
        bucket["handoffs"] += 1 if r.exit_reason in HANDOFF_REASONS else 0
    for sid, ttft in ttft_rows:
        daily[day_of[sid]]["ttfts"].append(ttft)
    series = []
    for d in sorted(daily):
        b = daily[d]
        series.append({"date": d, "sessions": b["sessions"], "reached_pitch": b["reached_pitch"],
                       "handoffs": b["handoffs"], "conversion_pct": _pct(b["handoffs"], b["sessions"]),
                       "ttft_p50_ms": percentile(b["ttfts"], 50), "ttft_p95_ms": percentile(b["ttfts"], 95)})
    return {"window_days": days, "total": total, "stages": stages, "daily": series}


# ------------------------------------------------------------- overview
MIN_CALLS_TO_COMPARE = 10   # below this many valid calls a percentage or a period delta is noise, so we say so
STAGE_LABELS = {1: "Phase 1: Name and city", 2: "Phase 2: Music", 3: "Phase 3: Roxstar and coins",
                4: "Phase 4: Duet pitch"}


def _enough(n: int) -> bool:
    return n >= MIN_CALLS_TO_COMPARE


def build_insights(*, hero: dict[str, Any], quality: dict[str, int], stage_exit: list[dict[str, Any]],
                   pitch: dict[str, int]) -> list[dict[str, Any]]:
    """Plain-language findings computed from the numbers only. Never shows a percentage on a tiny sample."""
    out: list[dict[str, Any]] = []
    n = hero["valid_calls"]
    cur, prev = hero, hero["previous"]
    if quality["total"]:
        dead = quality["ghost"] + quality["unclosed"]
        if dead:
            out.append({"id": "ghost_calls", "kind": "data_quality", "n": quality["total"],
                        "text": f"{dead} of {quality['total']} calls were ghost or unclosed (nobody spoke, or the call "
                                "never ended cleanly). They are excluded from conversion."})
        if quality["internal"]:
            out.append({"id": "internal_calls", "kind": "data_quality", "n": quality["total"],
                        "text": f"{quality['internal']} calls from internal or test users are excluded."})
    if n == 0:
        out.append({"id": "no_valid_calls", "kind": "funnel", "n": 0, "text": "No valid calls from real users in this window yet."})
        return out
    if not _enough(n):
        out.append({"id": "too_few", "kind": "funnel", "n": n,
                    "text": f"Only {n} valid {'call' if n == 1 else 'calls'} from real users: too few to say where people leave."})
    else:
        leak = max(stage_exit, key=lambda r: r["not_handed_off"])
        if leak["not_handed_off"]:
            out.append({"id": "biggest_leak", "kind": "funnel", "n": n, "stage": leak["stage"],
                        "text": f"The biggest leak: {leak['not_handed_off']} of {n} valid calls "
                                f"({_pct(leak['not_handed_off'], n)}%) ended in {STAGE_LABELS[leak['stage']]}."})
    if _enough(pitch["reached"]):
        out.append({"id": "pitch_conversion", "kind": "funnel", "n": pitch["reached"],
                    "text": f"{pitch['handoffs']} of {pitch['reached']} calls that reached the duet pitch "
                            f"({_pct(pitch['handoffs'], pitch['reached'])}%) went on to a handoff."})
    elif pitch["reached"]:
        out.append({"id": "pitch_conversion", "kind": "funnel", "n": pitch["reached"],
                    "text": f"Only {pitch['reached']} calls reached the duet pitch: too few to rate the pitch."})
    if _enough(cur["valid_calls"]) and _enough(prev["valid_calls"]):
        d = round(cur["pct"] - prev["pct"], 1)
        word = "up" if d > 0 else "down" if d < 0 else "flat"
        out.append({"id": "period_change", "kind": "trend", "n": n,
                    "text": f"Handoff conversion is {cur['pct']}% ({cur['handoffs']} of {n}), {word}"
                            f"{'' if d == 0 else f' {abs(d)} points'} from {prev['pct']}% in the previous period."})
    else:
        out.append({"id": "period_change", "kind": "trend", "n": n,
                    "text": "Too few calls in one of the two periods to compare them."})
    return out


async def overview(s: AsyncSession, days: int = 30) -> dict[str, Any]:
    """One payload for the Health and Funnel views. Additive: ``metrics`` and ``funnel`` are unchanged.

    Everything about conversion uses real, valid calls only. Ghost, unclosed, live and internal calls are
    reported in ``excluded`` so they are visible but never sit in a denominator.
    """
    days = max(1, days)
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    facts = await _call_facts(s, since, None, now)
    prev_facts = await _call_facts(s, since - timedelta(days=days), since, now)
    base = [f for f in facts if f.is_real_valid]
    quality = call_quality_counts(facts)

    hero = conversion_summary(facts)
    hero["previous"] = conversion_summary(prev_facts)
    hero["reliable"] = _enough(hero["valid_calls"])
    hero["comparable"] = _enough(hero["valid_calls"]) and _enough(hero["previous"]["valid_calls"])
    hero["delta_pts"] = round(hero["pct"] - hero["previous"]["pct"], 1) if hero["comparable"] else None
    if not hero["valid_calls"]:
        hero["pct"] = None

    reasons = list(EXIT_REASONS) + sorted({f.exit_reason for f in base if f.exit_reason and f.exit_reason not in EXIT_REASONS})
    stage_exit = []
    for stage in (1, 2, 3, 4):
        at = [f for f in base if min(max(f.final_stage or 1, 1), 4) == stage]
        counts = Counter(f.exit_reason for f in at)
        stage_exit.append({"stage": stage, "label": STAGE_LABELS[stage], "calls": len(at),
                           "by_exit": {r: counts.get(r, 0) for r in reasons},
                           "not_handed_off": sum(1 for f in at if f.exit_reason not in HANDOFF_REASONS)})

    stages, prev_n = [], len(base)
    for i in (1, 2, 3, 4):
        reached = sum(1 for f in base if (f.final_stage or 1) >= i)
        stages.append({"stage": i, "label": STAGE_LABELS[i], "calls": reached,
                       "drop_off_pct": _pct(prev_n - reached, prev_n) if i > 1 and _enough(len(base)) else None})
        prev_n = reached
    reached_pitch = stages[3]["calls"]
    handoffs = hero["handoffs"]
    stages.append({"stage": 5, "label": "Handoff to duet or solo", "calls": handoffs,
                   "drop_off_pct": _pct(reached_pitch - handoffs, reached_pitch) if _enough(reached_pitch) else None})

    excluded = {"ghost": quality["ghost"], "unclosed": quality["unclosed"], "in_progress": quality["in_progress"],
                "internal": sum(1 for f in facts if f.kind == "valid" and f.internal is not None)}
    daily: dict[str, dict[str, Any]] = {}
    for f in base:
        day = f.started_at.date().isoformat() if f.started_at else ""
        b = daily.setdefault(day, {"date": day, "valid_calls": 0, "handoffs": 0, "reached_pitch_no_handoff": 0,
                                   "left_earlier": 0})
        b["valid_calls"] += 1
        if f.exit_reason in HANDOFF_REASONS:
            b["handoffs"] += 1
        elif (f.final_stage or 1) >= 4:
            b["reached_pitch_no_handoff"] += 1
        else:
            b["left_earlier"] += 1

    pitch = {"reached": reached_pitch, "handoffs": handoffs}
    return {
        "window_days": days, "min_calls_to_compare": MIN_CALLS_TO_COMPARE,
        "hero": hero, "call_quality": quality, "excluded": excluded,
        "stages": stages, "stage_exit": stage_exit, "exit_columns": reasons,
        "daily": [daily[d] for d in sorted(daily)],
        "insights": build_insights(hero=hero, quality=quality, stage_exit=stage_exit, pitch=pitch),
    }


# ------------------------------------------------------------- audience
MIN_SEGMENT_CALLS = 5   # a segment with fewer calls than this is listed but never given a conversion rate
_SEGMENT_FIELDS = {
    "role": "musical_role", "city": "location", "referral": "referral_source", "occupation": "occupation",
    "expectation": "expectations", "comfort": "singing_comfort",
}
_QUALITY_FIELDS = ("name", "location", "musical_role", "singing_comfort", "referral_source", "occupation",
                   "expectations", "music_taste", "hobbies")


def _segment_values(verdicts: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """Canonical segment values for one user, one list per dimension ("unknown" when nothing usable)."""
    out: dict[str, list[str]] = {}
    for dim, field in _SEGMENT_FIELDS.items():
        v = verdicts[field]
        if v["status"] in (norm.VALID, norm.NORMALISED) and v["value"]:
            out[dim] = [v["value"]]
        elif dim == "city" and v["status"] == norm.UNVERIFIED:
            out[dim] = ["other or unverified"]   # plausible but not a city we recognise: never its own segment
        else:
            out[dim] = ["unknown"]
    taste = verdicts["music_taste"]
    out["taste"] = list(taste["value"]) if taste["value"] else ["unknown"]
    return out


async def audience(s: AsyncSession, days: int = 30) -> dict[str, Any]:
    """Who the real, valid callers are, and how each segment converts. Read-time normalised, never stored.

    A segment shows a conversion rate only from MIN_SEGMENT_CALLS calls; below that it is listed with counts
    so a 1-of-1 or 0-of-2 segment is not mistaken for a trend.
    """
    days = max(1, days)
    now = datetime.now(timezone.utc)
    facts = [f for f in await _call_facts(s, now - timedelta(days=days), None, now) if f.is_real_valid]
    user_ids = {f.user_id for f in facts if f.user_id}
    users = {u.id: u for u in (await s.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()} if user_ids else {}
    verdicts = {uid: norm.normalize_user(u.to_dict()) for uid, u in users.items()}
    segs = {dim: {} for dim in (*_SEGMENT_FIELDS, "taste")}
    for f in facts:
        v = verdicts.get(f.user_id)
        values = _segment_values(v) if v else {dim: ["unknown"] for dim in segs}
        for dim, vals in values.items():
            for val in vals:
                b = segs[dim].setdefault(val, {"value": val, "calls": 0, "handoffs": 0, "users": set()})
                b["calls"] += 1
                b["handoffs"] += 1 if f.exit_reason in HANDOFF_REASONS else 0
                if f.user_id:
                    b["users"].add(f.user_id)
    segments = {}
    for dim, table in segs.items():
        rows = []
        for b in sorted(table.values(), key=lambda x: (x["value"] in ("unknown", "other or unverified"), -x["calls"], x["value"])):
            enough = b["calls"] >= MIN_SEGMENT_CALLS
            ci = wilson_interval(b["handoffs"], b["calls"]) if enough else None
            rows.append({"value": b["value"], "calls": b["calls"], "users": len(b["users"]), "handoffs": b["handoffs"],
                         "conversion_pct": _pct(b["handoffs"], b["calls"]) if enough else None,
                         "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None, "too_few": not enough})
        segments[dim] = rows
    quality: dict[str, dict[str, int]] = {}
    for field in _QUALITY_FIELDS:
        counts = Counter(v[field]["status"] for v in verdicts.values())
        quality[field] = {st: counts.get(st, 0) for st in (norm.VALID, norm.NORMALISED, norm.UNVERIFIED, norm.REFUSED,
                                                           norm.OFF_TOPIC, norm.GARBAGE, norm.EMPTY)}
    filled = valid = 0
    for uid, u in users.items():
        filled += completeness(u)
        valid += norm.valid_completeness(u.to_dict(), PROFILE_FIELDS)
    return {
        "window_days": days, "calls": len(facts), "users": len(users), "min_segment_calls": MIN_SEGMENT_CALLS,
        "segments": segments, "field_quality": quality,
        "completeness": {"filled_pct": round(filled / len(users)) if users else None,
                         "valid_pct": round(valid / len(users)) if users else None},
    }


# -------------------------------------------------------------- quality
MIN_LATENCY_SAMPLES = 30    # below this many measured responses, p50/p95 are withheld
WORD_LIMIT = 26             # persona limit: 12-22 words is the sweet spot, up to 26 for a handoff or story


def _words(text: str) -> int:
    return len((text or "").split())


def _phrase_key(text: str) -> str:
    return re.sub(r"[\s.,!?;:।\"'-]+", " ", (text or "").lower()).strip()


async def quality(s: AsyncSession, days: int = 30) -> dict[str, Any]:
    """How Simran is behaving on real, valid calls: flags, repeated lines, length, questions, speed.

    Everything is computed from stored turns. ``ttft_ms`` is mostly empty in practice, so speed is also shown
    through tokens per second and speech seconds, and response percentiles appear only with enough samples.
    """
    days = max(1, days)
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    facts = [f for f in await _call_facts(s, since, None, now) if f.is_real_valid]
    keep = {f.id: f for f in facts}
    rows = [r for r in (await s.execute(
        select(Message.session_id, Message.id, Message.turn_index, Message.speaker, Message.transcript,
               Message.ttft_ms, Message.tokens_per_second, Message.audio_duration_seconds, Message.flagged_issue,
               Message.admin_tag, Message.flag_note)
        .join(ConversationSession, Message.session_id == ConversationSession.id)
        .where(ConversationSession.started_at >= since).order_by(Message.session_id, Message.turn_index))).all()
        if r.session_id in keep]
    simran = [r for r in rows if r.speaker == "Simran"]

    active = [r for r in rows if is_active_flag(r.flagged_issue, r.admin_tag, r.flag_note)]
    flags = Counter(r.admin_tag or "other" for r in active)
    flagged_sessions = {r.session_id for r in active}
    phrases: dict[str, dict[str, Any]] = {}
    for r in simran:
        key = _phrase_key(r.transcript)
        if len(key.split()) < 3:
            continue
        b = phrases.setdefault(key, {"text": (r.transcript or "").strip(), "turns": 0, "sessions": []})
        b["turns"] += 1
        if r.session_id not in b["sessions"]:
            b["sessions"].append(r.session_id)
    repeated = sorted((b for b in phrases.values() if b["turns"] >= 2), key=lambda b: -b["turns"])[:10]

    counts = [_words(r.transcript) for r in simran]
    over = sum(1 for c in counts if c > WORD_LIMIT)
    q_counts = [(r.transcript or "").count("?") for r in simran]
    ttfts = [r.ttft_ms for r in simran if r.ttft_ms is not None]
    tps = [r.tokens_per_second for r in simran if r.tokens_per_second]
    speech = [r.audio_duration_seconds for r in simran if r.audio_duration_seconds]
    turns_per_call = Counter(r.session_id for r in rows)
    user_turns = [f.user_turns for f in facts]
    durations = [f.duration_seconds for f in facts if f.duration_seconds is not None]

    def pct_of(n: int) -> float | None:
        return _pct(n, len(simran)) if simran else None

    return {
        "window_days": days, "calls": len(facts), "simran_turns": len(simran), "word_limit": WORD_LIMIT,
        "flags": {"total": sum(flags.values()), "sessions": len(flagged_sessions),
                  "by_reason": [{"reason": k, "count": v} for k, v in flags.most_common()]},
        "repeated_lines": [{"text": b["text"][:240], "turns": b["turns"], "calls": len(b["sessions"]),
                            "session_ids": b["sessions"][:3]} for b in repeated],
        "length": {"words_p50": percentile(counts, 50), "words_p95": percentile(counts, 95),
                   "over_limit_turns": over, "over_limit_pct": pct_of(over)},
        "questions": {"turns_with_question": sum(1 for c in q_counts if c >= 1),
                      "turns_with_question_pct": pct_of(sum(1 for c in q_counts if c >= 1)),
                      "turns_with_2plus": sum(1 for c in q_counts if c >= 2),
                      "turns_with_2plus_pct": pct_of(sum(1 for c in q_counts if c >= 2))},
        "speed": {"response_samples": len(ttfts), "response_min_samples": MIN_LATENCY_SAMPLES,
                  "response_p50_ms": percentile(ttfts, 50) if len(ttfts) >= MIN_LATENCY_SAMPLES else None,
                  "response_p95_ms": percentile(ttfts, 95) if len(ttfts) >= MIN_LATENCY_SAMPLES else None,
                  "tokens_per_second_p50": percentile(tps, 50), "tokens_per_second_samples": len(tps),
                  "speech_seconds_p50": percentile(speech, 50), "speech_seconds_p95": percentile(speech, 95)},
        "calls_shape": {"turns_p50": percentile([float(v) for v in turns_per_call.values()], 50),
                        "user_turns_p50": percentile([float(v) for v in user_turns], 50),
                        "duration_p50_s": percentile(durations, 50), "duration_p95_s": percentile(durations, 95)},
    }


# ------------------------------------------------------------- sessions
async def list_sessions(s: AsyncSession, *, page: int = 1, page_size: int = 25, **filters: Any) -> dict[str, Any]:
    page, page_size = max(1, page), min(max(1, page_size), 200)
    filters = await _resolve_filters(s, filters)
    base = select(ConversationSession, User).outerjoin(User, ConversationSession.user_id == User.id)
    base = _apply_session_filters(base, filters)
    count_stmt = _apply_session_filters(
        select(func.count(ConversationSession.id)).select_from(ConversationSession)
        .outerjoin(User, ConversationSession.user_id == User.id), filters)
    total = (await s.execute(count_stmt)).scalar_one()
    rows = (await s.execute(
        base.order_by(ConversationSession.started_at.desc()).limit(page_size).offset((page - 1) * page_size)
    )).all()
    ids = [sess.id for sess, _ in rows]
    flagged_ids: set[str] = set()
    if ids:
        flagged_ids = {sid for (sid,) in (await s.execute(
            select(Message.session_id).where(Message.session_id.in_(ids), _active_flag_sql()).distinct()
        )).all()}
    turns_by_session: dict[str, list[tuple[str, str, Any]]] = {}
    if ids:
        for sid, speaker, text, fields in (await s.execute(
                select(Message.session_id, Message.speaker, Message.transcript, Message.profile_fields_captured)
                .where(Message.session_id.in_(ids)).order_by(Message.session_id, Message.turn_index))).all():
            turns_by_session.setdefault(sid, []).append((speaker, text, fields))
    now = datetime.now(timezone.utc)
    user_ids = {u.id for _, u in rows if u}
    per_user = dict((await s.execute(
        select(ConversationSession.user_id, func.count(ConversationSession.id))
        .where(ConversationSession.user_id.in_(user_ids)).group_by(ConversationSession.user_id))).all()) if user_ids else {}
    listed, forced_real = internal_identities()
    items = []
    for sess, user in rows:
        d = sess.to_dict()
        turns = turns_by_session.get(sess.id, [])
        d["extraction"] = extraction(turns)
        d.update(user_name=user.display_name if user else None,
                 user_location=user.location if user else None,
                 musical_role=user.musical_role if user else None,
                 role_norm=canonical_role(user.musical_role) if user else "unknown",
                 city_norm=canonical_city(user.location) if user else "unknown",
                 call_kind=classify_call(sess.exit_reason, sess.duration_seconds,
                                         sum(1 for sp, _, _ in turns if sp == "User"), sess.started_at, now),
                 internal=classify_internal(user.id, user.identity, per_user.get(user.id, 0), listed, forced_real)
                 if user else None,
                 has_flagged_turns=sess.id in flagged_ids)
        items.append(d)
    return {"page": page, "page_size": page_size, "total": total, "items": items}


def _visible_message(m: Message) -> dict[str, Any]:
    """Message dict as shown to reviewers: a hidden automatic flag is presented as unflagged."""
    d = m.to_dict()
    if d["flagged_issue"] and not is_active_flag(True, m.admin_tag, m.flag_note):
        d.update(flagged_issue=False, admin_tag=None, flag_note=None)
    return d


def _call_story(kind: str, exit_reason: str | None, stage: int, duration: float | None, user_turns: int,
                missed: list[str]) -> str:
    """One plain sentence on how a call went, built only from stored facts."""
    if kind == "ghost":
        return ("Ghost call: the user never spoke." if user_turns == 0
                else "Ghost call: it lasted under 15 seconds.")
    where = f"Phase {stage} of 4"
    length = f" after {int(duration // 60)}m {int(duration % 60)}s" if duration and duration >= 60 else (
        f" after {int(duration)}s" if duration else "")
    if exit_reason in HANDOFF_REASONS:
        text = f"Reached {where} and was handed off to {'a duet' if exit_reason == 'duet_handoff' else 'solo recording'}{length}."
    elif exit_reason == "two_decline_exit":
        text = f"Reached {where}; Simran wrapped up warmly after two declines{length}."
    elif exit_reason is None:
        text = f"Reached {where}. The call never ended cleanly" + (" (stale)." if kind == "unclosed" else " (still open).")
    else:
        text = f"Reached {where}, then the call ended ({exit_reason.replace('_', ' ')}){length}."
    text += f" The user spoke {user_turns} {'time' if user_turns == 1 else 'times'}."
    if missed:
        text += f" Not captured: {', '.join(missed)}."
    return text


async def get_session(s: AsyncSession, session_id: str) -> dict[str, Any] | None:
    sess = await s.get(ConversationSession, session_id)
    if sess is None:
        return None
    user = await s.get(User, sess.user_id) if sess.user_id else None
    msgs = (await s.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.turn_index)
    )).scalars().all()
    ex = extraction([(m.speaker, m.transcript, m.profile_fields_captured) for m in msgs])
    user_turns = sum(1 for m in msgs if m.speaker == "User")
    kind = classify_call(sess.exit_reason, sess.duration_seconds, user_turns, sess.started_at, datetime.now(timezone.utc))
    internal_reason = None
    if user:
        listed, forced_real = internal_identities()
        count = (await s.execute(select(func.count(ConversationSession.id))
                                 .where(ConversationSession.user_id == user.id))).scalar_one()
        internal_reason = classify_internal(user.id, user.identity, count, listed, forced_real)
    older = newer = None
    if sess.started_at is not None:
        older = (await s.execute(select(ConversationSession.id).where(ConversationSession.started_at < sess.started_at)
                                 .order_by(ConversationSession.started_at.desc()).limit(1))).scalar_one_or_none()
        newer = (await s.execute(select(ConversationSession.id).where(ConversationSession.started_at > sess.started_at)
                                 .order_by(ConversationSession.started_at).limit(1))).scalar_one_or_none()
    last = lambda who: next(((m.transcript or "")[:200] for m in reversed(msgs) if m.speaker == who), None)  # noqa: E731
    summary = {
        "call_kind": kind, "internal": internal_reason, "final_stage": sess.final_stage, "user_turns": user_turns,
        "simran_turns": len(msgs) - user_turns, "missed": ex["missed"],
        "flagged_turns": [{"id": m.id, "turn_index": m.turn_index, "reason": m.admin_tag} for m in msgs
                          if is_active_flag(m.flagged_issue, m.admin_tag, m.flag_note)],
        "last_simran_line": last("Simran"), "last_user_line": last("User"),
        "story": _call_story(kind, sess.exit_reason, sess.final_stage or 1, sess.duration_seconds, user_turns, ex["missed"]),
    }
    return {"session": sess.to_dict(), "user": await _user_row(s, user) if user else None,
            "messages": [_visible_message(m) for m in msgs], "extraction": ex, "summary": summary,
            "neighbors": {"older": older, "newer": newer}}


async def update_session_review(s: AsyncSession, session_id: str, *, notes: str | None, rating: int | None) -> bool:
    sess = await s.get(ConversationSession, session_id)
    if sess is None:
        return False
    if notes is not None:
        sess.admin_notes = notes[:4000]
    if rating is not None:
        sess.feedback_rating = max(1, min(5, int(rating)))
    await s.commit()
    return True


async def flag_message(s: AsyncSession, message_id: str, *, flagged: bool = True,
                       tag: str | None = None, note: str | None = None) -> dict[str, Any] | None:
    msg = await s.get(Message, message_id)
    if msg is None:
        return None
    msg.flagged_issue = bool(flagged)
    msg.admin_tag = (tag or None) if flagged else None
    msg.flag_note = (note[:2000] if note else None) if flagged else None
    await s.commit()
    return msg.to_dict()


# ---------------------------------------------------------------- users
async def list_users(s: AsyncSession, *, page: int = 1, page_size: int = 25, city: str | None = None,
                     role: str | None = None, song: str | None = None, q: str | None = None,
                     role_norm: str | None = None, city_norm: str | None = None) -> dict[str, Any]:
    page, page_size = max(1, page), min(max(1, page_size), 200)
    stmt = select(User)
    if role_norm or city_norm:
        resolved = await _resolve_filters(s, {"role_norm": role_norm, "city_norm": city_norm})
        ids = resolved["_user_ids"]
        stmt = stmt.where(User.id.in_(ids) if ids else false())
    if city:
        stmt = stmt.where(User.location.ilike(_like(city), escape="\\"))
    if role:
        stmt = stmt.where(User.musical_role.ilike(_like(role), escape="\\"))
    if song:
        stmt = stmt.where(User.favorite_song.ilike(_like(song), escape="\\"))
    if q:
        stmt = stmt.where(or_(User.name.ilike(_like(q), escape="\\"), User.identity.ilike(_like(q), escape="\\")))
    total = (await s.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    users = (await s.execute(
        stmt.order_by(User.updated_at.desc()).limit(page_size).offset((page - 1) * page_size)
    )).scalars().all()

    everyone = (await s.execute(select(User.location, User.musical_role, User.favorite_song))).all()
    cities = Counter(canonical_city(c) for c, _, _ in everyone if c and c.strip())
    roles = Counter(canonical_role(r) for _, r, _ in everyone if r and r.strip())
    songs = Counter((sg or "").strip().title() for _, _, sg in everyone if sg and sg.strip())
    return {
        "page": page, "page_size": page_size, "total": total,
        "items": await _user_rows(s, list(users)),
        "breakdown": {
            "roles": [{"name": k, "count": v} for k, v in roles.most_common(10)],
            "top_cities": [{"name": k, "count": v} for k, v in cities.most_common(10)],
            "top_songs": [{"name": k, "count": v} for k, v in songs.most_common(10)],
        },
    }


def _user_dict(u: User, count: int, last: datetime | None) -> dict[str, Any]:
    d = u.to_dict()
    d.update(session_count=count, last_session_at=iso(last), completeness=completeness(u),
             visitor=u.identity.split("~", 1)[1] if "~" in u.identity else None)
    # Read-only display aid: cleaned view of the stored answers; the stored values above are left as they are.
    verdicts = norm.normalize_user(d)
    d["clean"] = {f: {"value": v["value"], "status": v["status"]} for f, v in verdicts.items()
                  if f in ("name", "location", "occupation", "musical_role", "music_taste", "referral_source")}
    d["valid_completeness"] = norm.valid_completeness(d, PROFILE_FIELDS)
    return d


async def _user_rows(s: AsyncSession, users: list[User]) -> list[dict[str, Any]]:
    """Dicts for many users using ONE grouped query for call counts, instead of one query per user."""
    if not users:
        return []
    stats: dict[str, tuple[int, datetime | None]] = {}
    for i in range(0, len(users), 500):   # chunked: keeps bound parameters far below database limits
        for uid, n, last in (await s.execute(
                select(ConversationSession.user_id, func.count(ConversationSession.id),
                       func.max(ConversationSession.started_at))
                .where(ConversationSession.user_id.in_([u.id for u in users[i:i + 500]]))
                .group_by(ConversationSession.user_id))).all():
            stats[uid] = (n, last)
    return [_user_dict(u, *stats.get(u.id, (0, None))) for u in users]


async def _user_row(s: AsyncSession, u: User) -> dict[str, Any]:
    return (await _user_rows(s, [u]))[0]


async def get_user(s: AsyncSession, user_id: str) -> dict[str, Any] | None:
    user = await s.get(User, user_id)
    if user is None:
        return None
    sessions = (await s.execute(
        select(ConversationSession).where(ConversationSession.user_id == user_id)
        .order_by(ConversationSession.started_at.desc()))).scalars().all()
    flagged = {sid for (sid,) in (await s.execute(
        select(Message.session_id).where(Message.session_id.in_([x.id for x in sessions] or [""]),
                                         _active_flag_sql()).distinct())).all()}
    rows = []
    for x in sessions:
        d = x.to_dict()
        d["has_flagged_turns"] = x.id in flagged
        rows.append(d)
    return {"user": await _user_row(s, user), "sessions": rows}


async def delete_session(s: AsyncSession, session_id: str) -> bool:
    sess = await s.get(ConversationSession, session_id)
    if sess is None:
        return False
    await s.delete(sess)
    await s.commit()
    return True


# --------------------------------------------------------------- export
_EXPORT_COLUMNS = ["session_id", "room_name", "started_at", "exit_reason", "final_stage", "user_name", "user_location",
                   "musical_role", "turn_index", "speaker", "transcript", "timestamp", "ttft_ms",
                   "tokens_per_second", "audio_duration_seconds", "profile_fields_captured", "flagged_issue",
                   "admin_tag", "flag_note"]


async def export_rows(s: AsyncSession, *, limit: int = 20000, **filters: Any) -> list[dict[str, Any]]:
    filters = await _resolve_filters(s, filters)
    stmt = (select(Message, ConversationSession, User)
            .join(ConversationSession, Message.session_id == ConversationSession.id)
            .outerjoin(User, ConversationSession.user_id == User.id))
    stmt = _apply_session_filters(stmt, filters)
    if filters.get("flagged_only"):
        stmt = stmt.where(_active_flag_sql())
    stmt = stmt.order_by(ConversationSession.started_at, Message.turn_index).limit(max(1, min(limit, 100000)))
    out = []
    for m, sess, user in (await s.execute(stmt)).all():
        out.append({
            "session_id": sess.id, "room_name": sess.room_name, "started_at": iso(sess.started_at),
            "exit_reason": sess.exit_reason, "final_stage": sess.final_stage,
            "user_name": user.display_name if user else None,
            "user_location": user.location if user else None, "musical_role": user.musical_role if user else None,
            "turn_index": m.turn_index, "speaker": m.speaker, "transcript": m.transcript, "timestamp": iso(m.timestamp),
            "ttft_ms": m.ttft_ms, "tokens_per_second": m.tokens_per_second,
            "audio_duration_seconds": m.audio_duration_seconds,
            "profile_fields_captured": m.profile_fields_captured or {},
            **{k: v for k, v in _visible_message(m).items() if k in ("flagged_issue", "admin_tag", "flag_note")},
        })
    return out


def _csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in user-controlled transcripts."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


USER_EXPORT_COLUMNS = ["user_id", "name", "identity", "location", "occupation", "hobbies", "music_taste", "favorite_song",
                       "musical_role", "singing_comfort", "referral_source", "expectations", "coin_balance",
                       "is_onboarded", "session_count", "last_session_at", "completeness", "created_at"]


async def export_users(s: AsyncSession, *, limit: int = 20000) -> list[dict[str, Any]]:
    users = (await s.execute(select(User).order_by(User.created_at).limit(max(1, min(limit, 100000))))).scalars().all()
    return await _user_rows(s, list(users))


def _flat(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value)
    if isinstance(value, dict):
        return ";".join(f"{k}={v}" for k, v in value.items())
    return value


def rows_to_csv(rows: list[dict[str, Any]], columns: list[str] | None = None) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns or _EXPORT_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: _csv_safe(_flat(v)) for k, v in r.items()})
    return buf.getvalue()
