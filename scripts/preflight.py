"""Check AWS access and pick the newest Claude Sonnet / Haiku inference profiles you can call.

    python scripts/preflight.py      # prints `export SUPERVISOR_MODEL_ID=... SPECIALIST_MODEL_ID=...`
"""

import os
import sys

import boto3

REGION = os.getenv("AWS_REGION", "us-west-2")
PREFERENCE = {
    "SUPERVISOR_MODEL_ID": ["claude-sonnet-5-5", "claude-sonnet-5", "claude-sonnet-4-6"],
    "SPECIALIST_MODEL_ID": ["claude-haiku-5-5", "claude-haiku-4-5"],
}

ident = boto3.client("sts").get_caller_identity()
print(f"# AWS account {ident['Account']} as {ident['Arn'].split('/')[-1]}, region {REGION}", file=sys.stderr)
bedrock = boto3.client("bedrock", region_name=REGION)
runtime = boto3.client("bedrock-runtime", region_name=REGION)
profiles = [p["inferenceProfileId"] for p in
            bedrock.list_inference_profiles(typeEquals="SYSTEM_DEFINED", maxResults=1000)["inferenceProfileSummaries"]]
geo = REGION.split("-")[0] + "."

chosen = {}
for var, names in PREFERENCE.items():
    for name in names:
        cands = sorted([p for p in profiles if name in p and p.startswith(geo)], reverse=True)
        for pid in cands:
            try:
                runtime.converse(modelId=pid, messages=[{"role": "user", "content": [{"text": "Say OK"}]}],
                                 inferenceConfig={"maxTokens": 5})
                chosen[var] = pid
                break
            except Exception as exc:
                print(f"# {pid}: {type(exc).__name__}: {str(exc)[:120]}", file=sys.stderr)
        if var in chosen:
            break
    if var not in chosen:
        sys.exit(f"No usable model for {var}. Enable Claude Sonnet and Haiku under Bedrock > Model access.")

print(" ".join(f"{k}={v}" for k, v in chosen.items()))
