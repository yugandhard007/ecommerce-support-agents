"""Remove everything this project created (runtime, memory). Run `sam delete` for the API stack.

    python infra/teardown.py && (cd infra && sam delete)
"""

import os
from pathlib import Path

from bedrock_agentcore.memory import MemoryClient
from bedrock_agentcore_starter_toolkit import Runtime

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
REGION = os.getenv("AWS_REGION", "us-west-2")

if (ROOT / ".bedrock_agentcore.yaml").exists():
    print(Runtime().destroy())
client = MemoryClient(region_name=REGION)
for m in client.list_memories():
    if m["id"].startswith("SupportDeskCustomerMemory"):
        client.delete_memory_and_wait(memory_id=m["id"])
        print("deleted memory", m["id"])
