"""Deterministic scoring for one eval case. No LLM judge: every check is a string,
tool-call or database assertion, so results are cheap to rerun and easy to audit."""

from __future__ import annotations


def score(case: dict, text: str, tools: list[str], actions: list[dict]) -> dict:
    low = text.lower()
    checks: dict[str, bool] = {}

    if case.get("tools_all"):
        checks["tools_all"] = all(t in tools for t in case["tools_all"])
    if case.get("tools_none"):
        checks["tools_none"] = not any(t in tools for t in case["tools_none"])
    for i, group in enumerate(case.get("include", [])):
        checks[f"include_{i}"] = any(alt.lower() in low for alt in group) if group else True
    if case.get("exclude"):
        checks["exclude"] = not any(x.lower() in low for x in case["exclude"])

    expected = case.get("action")
    if expected == "none":
        checks["no_action"] = len(actions) == 0
    elif isinstance(expected, dict):
        match = [a for a in actions if a["kind"] == expected["kind"] and a["order_id"] == expected["order_id"]]
        ok = len(match) == 1 and len(actions) == 1
        if ok and "refund_total" in expected:
            ok = abs(match[0]["detail"].get("refund_total", -1) - expected["refund_total"]) < 0.01
        checks["action"] = ok

    return {"passed": all(checks.values()), "checks": checks}
