"""The scorer and runner work end to end with the scripted model (no AWS)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from scorer import score  # noqa: E402

CASES = Path(__file__).resolve().parent.parent / "evals" / "cases.jsonl"


def test_scorer_action_and_exclude():
    case = {"include": [["$10.00"]], "exclude": ["secret"], "action": {"kind": "return", "order_id": "A", "refund_total": 10.0},
            "tools_all": ["check_return_eligibility"]}
    good = score(case, "Refund $10.00", ["check_return_eligibility"],
                 [{"kind": "return", "order_id": "A", "detail": {"refund_total": 10.0}}])
    assert good["passed"]
    bad = score(case, "Refund $10.00 secret", ["check_return_eligibility"], [])
    assert not bad["passed"] and not bad["checks"]["exclude"] and not bad["checks"]["action"]


def test_case_file_is_valid():
    cases = [json.loads(l) for l in CASES.read_text().splitlines()]
    assert len(cases) >= 45
    assert len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert c["turns"] and c["customer_id"].startswith("C")
        assert "action" in c


def test_runner_with_scripted_model(settings, monkeypatch):
    from run_evals import run_case
    from fake_model import ScriptedModel, first_user_text, last_tool_result

    def factory(_):
        def decide(messages, tools):
            r = last_tool_result(messages)
            if r is not None:
                return ("text", r[:500])
            if "policy_agent" in tools:
                return ("tool", "policy_agent", {"input": first_user_text(messages)})
            if "search_policies" in tools:
                return ("tool", "search_policies", {"question": first_user_text(messages)})
            return ("text", "?")
        return ScriptedModel(decide)

    case = {"id": "policy-x", "category": "policy", "customer_id": "C1003",
            "turns": ["How much is express shipping?"], "tools_all": ["search_policies"],
            "include": [["12.99"]], "action": "none"}
    row = run_case(case, "multi", model_factory=factory)
    assert row["passed"], row
