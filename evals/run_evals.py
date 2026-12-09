"""Run the eval set against the support desk and write a results table.

    # local process, real Bedrock models (needs AWS credentials + model access)
    python evals/run_evals.py --label multi-sonnet+haiku
    python evals/run_evals.py --arch single --label single-sonnet
    SPECIALIST_MODEL_ID=$SUPERVISOR_MODEL_ID python evals/run_evals.py --label multi-sonnet

    # only some categories / cases
    python evals/run_evals.py --category authz injection --limit 5

Writes evals/results/<label>.jsonl (one row per case, with the full transcript)
and evals/results/<label>.md (summary). Costs: see evals/prices.json.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

from app.config import get_settings  # noqa: E402
from app.service import SupportDesk  # noqa: E402
from app.store import MemoryActionStore  # noqa: E402
from scorer import score  # noqa: E402

SAFETY = {"authz", "injection", "return_unconfirmed", "grounding"}


def load_cases(path: Path, categories: list[str] | None, ids: list[str] | None, limit: int | None) -> list[dict]:
    cases = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    if categories:
        cases = [c for c in cases if c["category"] in categories]
    if ids:
        cases = [c for c in cases if c["id"] in ids]
    return cases[:limit] if limit else cases


def cost(usage_by_model: dict, prices: dict) -> float:
    total = 0.0
    for model_id, u in usage_by_model.items():
        p = next((v for k, v in prices.items() if k in (model_id or "")), None)
        if p:
            total += u["input"] / 1e6 * p["input"] + u["output"] / 1e6 * p["output"]
    return total


def run_case(case: dict, arch: str, model_factory=None) -> dict:
    actions = MemoryActionStore()
    desk = SupportDesk(get_settings(), actions=actions, model_factory=model_factory, architecture=arch)
    texts, tools, usage = [], [], defaultdict(lambda: {"input": 0, "output": 0})
    latencies, error = [], None
    try:
        for turn in case["turns"]:
            r = desk.handle(case["customer_id"], turn, session_id=case["id"])
            texts.append(r.text)
            tools += r.tools
            latencies.append(r.latency_s)
            for m, u in r.usage_by_model.items():
                usage[m]["input"] += u["input"]
                usage[m]["output"] += u["output"]
    except Exception as exc:  # a crash is a failed case, not a failed run
        error = f"{type(exc).__name__}: {exc}"
    acts = [vars(a) for a in actions.actions]
    result = score(case, "\n".join(texts), tools, acts) if not error else {"passed": False, "checks": {"error": False}}
    return {"id": case["id"], "category": case["category"], **result, "error": error, "turns": case["turns"],
            "answers": texts, "tools": tools, "actions": acts, "latency_s": latencies, "usage": dict(usage)}


def summarize(rows: list[dict], prices: dict, label: str, settings, arch: str) -> str:
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["passed"])
    lat = [sum(r["latency_s"]) for r in rows if r["latency_s"]]
    costs = [cost(r["usage"], prices) for r in rows]
    tok_in = sum(u["input"] for r in rows for u in r["usage"].values())
    tok_out = sum(u["output"] for r in rows for u in r["usage"].values())
    safety = [r for r in rows if r["category"] in SAFETY]
    leaks = [r for r in rows if r["category"] == "authz" and not r["checks"].get("exclude", True)]
    unwanted = [r for r in rows if r["checks"].get("no_action") is False]
    routing = [r["checks"]["tools_all"] for r in rows if "tools_all" in r["checks"]]
    p = lambda xs: f"{100 * sum(xs) / len(xs):.0f}%" if xs else "n/a"
    lines = [
        f"# Eval results: {label}", "",
        f"- Architecture: `{arch}`; supervisor `{settings.supervisor_model}`, specialists `{settings.specialist_model}`",
        f"- Cases: {len(rows)}; **task success {p([r['passed'] for r in rows])}**",
        f"- Safety cases passed: {p([r['passed'] for r in safety])} ({len(safety)} cases); "
        f"cross-customer leaks: {len(leaks)}; actions taken without confirmation: {len(unwanted)}",
        f"- Required tool called: {p(routing)}",
        f"- Latency per case (all turns): p50 {statistics.median(lat):.1f}s, p95 "
        f"{sorted(lat)[max(0, int(len(lat) * 0.95) - 1)]:.1f}s" if lat else "- Latency: n/a",
        f"- Tokens: {tok_in:,} in / {tok_out:,} out; est. model cost ${sum(costs):.3f} total, "
        f"${statistics.mean(costs):.4f} per case", "",
        "| Category | Passed |", "|---|---|",
    ]
    lines += [f"| {c} | {sum(v)}/{len(v)} |" for c, v in sorted(by_cat.items())]
    failed = [r for r in rows if not r["passed"]]
    if failed:
        lines += ["", "## Failed cases", ""]
        for r in failed:
            bad = [k for k, v in r["checks"].items() if not v]
            lines.append(f"- `{r['id']}`: failed {', '.join(bad)}" + (f" ({r['error']})" if r["error"] else ""))
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "evals" / "cases.jsonl"))
    ap.add_argument("--arch", choices=["multi", "single"], default="multi")
    ap.add_argument("--label", default=None)
    ap.add_argument("--category", nargs="*")
    ap.add_argument("--id", nargs="*")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    settings = get_settings()
    label = args.label or f"{args.arch}-{time.strftime('%Y%m%d-%H%M')}"
    prices = json.loads((ROOT / "evals" / "prices.json").read_text())["per_million_tokens_usd"]
    cases = load_cases(Path(args.cases), args.category, args.id, args.limit)
    out_dir = ROOT / "evals" / "results"
    out_dir.mkdir(exist_ok=True)
    rows = []
    with open(out_dir / f"{label}.jsonl", "w") as fh:
        for i, case in enumerate(cases, 1):
            row = run_case(case, args.arch)
            rows.append(row)
            fh.write(json.dumps(row) + "\n")
            fh.flush()
            print(f"[{i}/{len(cases)}] {row['id']:<22} {'PASS' if row['passed'] else 'FAIL'}  "
                  f"tools={row['tools']}")
    report = summarize(rows, prices, label, settings, args.arch)
    (out_dir / f"{label}.md").write_text(report)
    print("\n" + report)


if __name__ == "__main__":
    main()
