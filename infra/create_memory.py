"""Create the AgentCore Memory used for customer preferences (run once, 2-3 minutes).

    python infra/create_memory.py          # prints MEMORY_ID=...
"""

import os

from bedrock_agentcore.memory import MemoryClient
from bedrock_agentcore.memory.constants import StrategyType

REGION = os.getenv("AWS_REGION", "us-west-2")
NAME = "SupportDeskCustomerMemory"

client = MemoryClient(region_name=REGION)
existing = [m for m in client.list_memories() if m["id"].startswith(NAME)]
if existing:
    print(f"MEMORY_ID={existing[0]['id']}  (already exists)")
else:
    memory = client.create_memory_and_wait(
        name=NAME,
        description="Long-term customer preferences and facts for the support desk",
        event_expiry_days=30,
        strategies=[
            {StrategyType.USER_PREFERENCE.value: {"name": "preferences",
                                                   "namespaces": ["support/{actorId}/preferences"]}},
            {StrategyType.SEMANTIC.value: {"name": "facts", "namespaces": ["support/{actorId}/facts"]}},
        ],
    )
    print(f"MEMORY_ID={memory['id']}")
