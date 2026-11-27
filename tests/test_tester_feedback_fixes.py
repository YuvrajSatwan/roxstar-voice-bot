"""Tester feedback, 2026-11-25: repeated / extra voice turns, and friend chat after the room visit."""

import json
from types import SimpleNamespace

from livekit.agents import llm
from livekit.agents.llm.utils import make_function_call_output
from livekit.plugins.google.utils import get_tool_results_for_realtime

from sts_lab.text_chat import (
    FRIEND_FALLBACK_REPLIES,
    SIMRAN_FRIEND_SYSTEM_INSTRUCTION,
    SIMRAN_TEXT_SYSTEM_INSTRUCTION,
    SimranTextChatEngine,
)
from sts_lab.worker import tool_reply


def _wire_response(result):
    """What LiveKit would send to Gemini for a tool that returned ``result``."""
    call = llm.FunctionCall(call_id="c1", name="save_profile", arguments="{}")
    out = make_function_call_output(fnc_call=call, output=result, exception=None).fnc_call_out
    ctx = llm.ChatContext.empty()
    ctx.items.append(out)
    return out, get_tool_results_for_realtime(ctx, supports_silent_scheduling=True).function_responses[0]


def test_tool_result_is_silent_when_she_already_spoke():
    out, sent = _wire_response(tool_reply("Saved name='Yuvi'.", True))
    assert out.reply_required is False
    assert str(sent.scheduling).endswith("SILENT")


def test_tool_result_still_asks_for_a_reply_when_she_has_said_nothing():
    out, sent = _wire_response(tool_reply("Saved name='Yuvi'.", False))
    assert out.reply_required is True
    assert sent.scheduling is None


class _Engine(SimranTextChatEngine):
    def __init__(self, answers):  # no Gemini client
        self.model, self.fallback_model = "m", ""
        self.answers, self.calls = list(answers), []

    def _call_gemini(self, model, prompt, wait_sec, instruction=SIMRAN_TEXT_SYSTEM_INSTRUCTION):
        self.calls.append((prompt, instruction))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=json.dumps(answer))


HISTORY = [{"sender": "simran", "text": "Main live hoon abhi, aap aa jaaiye.", "card": True}]


def test_before_the_visit_the_prompt_is_unchanged():
    engine = _Engine([{"reply_text": "Haan, main yahin hoon.", "send_room_card": False}])
    engine.generate_reply("hi", recent_history=HISTORY, timeout_sec=0)
    prompt, instruction = engine.calls[0]
    assert instruction is SIMRAN_TEXT_SYSTEM_INSTRUCTION
    assert "[invited them to the room]" in prompt


def test_after_the_visit_she_is_a_new_friend_and_never_sends_the_card():
    engine = _Engine([{"reply_text": "Arre hi! Din kaisa gaya aapka?", "send_room_card": True}])
    reply = engine.generate_reply("hi", recent_history=HISTORY, timeout_sec=0, room_visited=True)
    prompt, instruction = engine.calls[0]
    assert instruction is SIMRAN_FRIEND_SYSTEM_INSTRUCTION
    assert "already met" in prompt and "[invited them to the room]" not in prompt
    assert reply["send_room_card"] is False and reply["fallback"] is False


def test_after_the_visit_an_invite_is_thrown_away_and_asked_again():
    engine = _Engine([
        {"reply_text": "Aap bhi aa jaaiye, join kar lijiye.", "send_room_card": True},
        {"reply_text": "Achha, aaj ka din kaisa raha?", "send_room_card": False},
    ])
    reply = engine.generate_reply("kya kar rahi ho", timeout_sec=0, room_visited=True)
    assert reply["reply_text"] == "Achha, aaj ka din kaisa raha?"
    assert reply["attempts"] == 2


def test_after_the_visit_the_canned_lines_do_not_invite_either():
    engine = _Engine([RuntimeError("down"), RuntimeError("down")])
    reply = engine.generate_reply("hi", timeout_sec=0, room_visited=True)
    assert reply["fallback"] is True and reply["send_room_card"] is False
    assert reply["reply_text"] in {r["reply_text"] for r in FRIEND_FALLBACK_REPLIES}
