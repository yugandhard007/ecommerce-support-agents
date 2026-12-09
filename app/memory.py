"""Optional long-term memory with Amazon Bedrock AgentCore Memory.

When MEMORY_ID is set, the supervisor:
  * on start-up, loads what it knows about this customer from past sessions
    (preferences such as "prefers express shipping", facts such as "has a dog");
  * after each turn, stores the user/assistant messages so AgentCore's
    USER_PREFERENCE and SEMANTIC strategies can extract new long-term records.
Create the memory once with `python infra/create_memory.py`.
"""

from __future__ import annotations

import logging

from strands.hooks import AgentInitializedEvent, HookProvider, HookRegistry, MessageAddedEvent

log = logging.getLogger(__name__)


def namespaces(customer_id: str) -> list[str]:
    return [f"support/{customer_id}/preferences", f"support/{customer_id}/facts"]


class CustomerMemory(HookProvider):
    def __init__(self, memory_id: str, region: str, customer_id: str, session_id: str):
        from bedrock_agentcore.memory import MemoryClient
        self.client = MemoryClient(region_name=region)
        self.memory_id, self.customer_id, self.session_id = memory_id, customer_id, session_id

    def _load(self, event: AgentInitializedEvent) -> None:
        notes = []
        for ns in namespaces(self.customer_id):
            try:
                for r in self.client.retrieve_memories(memory_id=self.memory_id, namespace=ns,
                                                       query="customer preferences and context", top_k=5):
                    notes.append(r["content"]["text"])
            except Exception as exc:  # memory must never break support
                log.warning("memory retrieve failed: %s", exc)
        if notes:
            event.agent.system_prompt += ("\n\nWhat you remember about this customer from earlier "
                                          "conversations (use only if relevant):\n- " + "\n- ".join(notes))

    def _save(self, event: MessageAddedEvent) -> None:
        msg = event.message
        text = " ".join(c.get("text", "") for c in msg.get("content", []) if "text" in c).strip()
        if not text or msg["role"] not in ("user", "assistant"):
            return
        try:
            self.client.create_event(memory_id=self.memory_id, actor_id=self.customer_id,
                                     session_id=self.session_id, messages=[(text, msg["role"].upper())])
        except Exception as exc:
            log.warning("memory save failed: %s", exc)

    def register_hooks(self, registry: HookRegistry, **kwargs) -> None:
        registry.add_callback(AgentInitializedEvent, self._load)
        registry.add_callback(MessageAddedEvent, self._save)
