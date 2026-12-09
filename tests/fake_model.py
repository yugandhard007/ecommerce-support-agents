"""A scripted stand-in for BedrockModel so the full agent graph runs offline.

`ScriptedModel(decide)` calls decide(messages, tool_names) on every model turn.
decide returns ("tool", name, input_dict) or ("text", "answer"). Events follow the
Bedrock Converse stream format that Strands consumes.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Callable

from strands.models import Model


class ScriptedModel(Model):
    def __init__(self, decide: Callable[[list, list[str]], tuple]):
        self.decide = decide
        self.config = {"model_id": "scripted"}

    def update_config(self, **kw: Any) -> None:
        self.config.update(kw)

    def get_config(self) -> Any:
        return self.config

    async def structured_output(self, output_model, prompt, system_prompt=None, **kw):  # pragma: no cover
        raise NotImplementedError

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kw):
        names = [t["name"] for t in (tool_specs or [])]
        kind, *rest = self.decide(messages, names)
        yield {"messageStart": {"role": "assistant"}}
        if kind == "tool":
            name, args = rest
            yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": uuid.uuid4().hex, "name": name}}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(args)}}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "tool_use"}}
        else:
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": rest[0]}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
        yield {"metadata": {"usage": {"inputTokens": 100, "outputTokens": 20, "totalTokens": 120},
                            "metrics": {"latencyMs": 1}}}


def last_tool_result(messages) -> str | None:
    last = messages[-1]
    for block in last.get("content", []):
        if "toolResult" in block:
            return " ".join(c.get("text", "") for c in block["toolResult"]["content"])
    return None


def first_user_text(messages) -> str:
    for m in reversed(messages):
        if m["role"] == "user":
            for b in m["content"]:
                if "text" in b:
                    return b["text"]
    return ""
