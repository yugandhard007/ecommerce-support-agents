"""Runs the real supervisor -> specialist -> tool graph with a scripted model (no AWS)."""

import json

from app.service import SupportDesk
from fake_model import ScriptedModel, first_user_text, last_tool_result


def scripted(_model_id):
    def decide(messages, tools):
        result = last_tool_result(messages)
        if result is not None:
            return ("text", "ANSWER: " + result[:300])
        text = first_user_text(messages).lower()
        if "returns_agent" in tools:          # supervisor
            return ("tool", "returns_agent", {"input": text})
        if "check_return_eligibility" in tools:  # returns specialist
            oid = next(w for w in text.replace("?", " ").split() if w.startswith("nw-"))
            return ("tool", "check_return_eligibility", {"order_id": oid.upper(), "reason": "changed_mind"})
        return ("text", "no tool")
    return ScriptedModel(decide)


def test_end_to_end_routing_with_scripted_model(settings, db):
    cid = "C1001"
    oid = db.orders_for(cid)[0]["order_id"]
    desk = SupportDesk(settings, model_factory=scripted)
    reply = desk.handle(cid, f"Can I return {oid}?")
    assert reply.tools == ["returns_agent", "check_return_eligibility"]
    assert oid in reply.text
    assert reply.input_tokens >= 200  # supervisor + specialist calls are both counted


def test_sessions_keep_history(settings):
    desk = SupportDesk(settings, model_factory=scripted)
    desk.handle("C1001", "Can I return NW-50001?", session_id="s1")
    agent, _ = desk._sessions[("C1001", "s1")]
    n = len(agent.messages)
    desk.handle("C1001", "Can I return NW-50001?", session_id="s1")
    assert len(agent.messages) > n
