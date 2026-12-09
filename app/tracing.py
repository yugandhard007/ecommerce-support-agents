"""Hook that records every tool call made by any agent in a request.
The eval harness uses it to score routing; in AgentCore the same calls also
show up as OpenTelemetry spans in CloudWatch."""

from __future__ import annotations

from strands.hooks import AfterToolCallEvent, BeforeToolCallEvent, HookProvider, HookRegistry


class ToolTrace(HookProvider):
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def _before(self, event: BeforeToolCallEvent) -> None:
        self.calls.append({"agent": getattr(event.agent, "name", "?"), "tool": event.tool_use["name"],
                           "input": event.tool_use.get("input", {})})

    def _after(self, event: AfterToolCallEvent) -> None:
        for call in reversed(self.calls):
            if call["tool"] == event.tool_use["name"] and "status" not in call:
                call["status"] = event.result.get("status")
                content = event.result.get("content") or [{}]
                call["output"] = str(content[0].get("text", ""))[:2000]
                break

    def register_hooks(self, registry: HookRegistry, **kwargs) -> None:
        registry.add_callback(BeforeToolCallEvent, self._before)
        registry.add_callback(AfterToolCallEvent, self._after)

    @property
    def tools(self) -> list[str]:
        return [c["tool"] for c in self.calls]
