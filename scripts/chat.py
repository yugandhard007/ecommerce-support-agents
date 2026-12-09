"""Chat with the support desk in the terminal (local process, real Bedrock models).

    python scripts/chat.py --customer C1003
    python scripts/chat.py --customer C1003 --arch single
"""

import argparse
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.service import SupportDesk  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--customer", default="C1003")
ap.add_argument("--arch", choices=["multi", "single"], default="multi")
args = ap.parse_args()

desk = SupportDesk(architecture=args.arch)
session = uuid.uuid4().hex
print(f"Signed in as {args.customer}. Ctrl-C to quit.\n")
while True:
    try:
        prompt = input("you> ").strip()
    except (KeyboardInterrupt, EOFError):
        break
    if prompt:
        r = desk.handle(args.customer, prompt, session)
        print(f"\ndesk> {r.text}\n   [tools: {', '.join(r.tools) or 'none'} | {r.latency_s}s | "
              f"{r.input_tokens}+{r.output_tokens} tokens]\n")
