"""Deploy main.py to Amazon Bedrock AgentCore Runtime (direct code deploy, no Docker).

    export AWS_PROFILE=<your profile> AWS_REGION=us-west-2
    export ACTIONS_TABLE=<from `sam deploy` output>  MEMORY_ID=<optional, from create_memory.py>
    python infra/deploy_agentcore.py

Re-run after any code change: the same runtime gets a new version.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import boto3
import yaml
from bedrock_agentcore_starter_toolkit import Runtime

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
REGION = os.getenv("AWS_REGION", "us-west-2")
AGENT_NAME = "ecommerce_support_desk"
TABLE = os.environ.get("ACTIONS_TABLE")
if not TABLE:
    sys.exit("Set ACTIONS_TABLE to the DynamoDB table from `sam deploy` (see README).")

# The store database ships inside the code bundle (read-only at runtime).
subprocess.run([sys.executable, "data/generate_store.py"], check=True)

env = {"ACTIONS_TABLE": TABLE, "AWS_REGION": REGION}
for key in ("MEMORY_ID", "SUPERVISOR_MODEL_ID", "SPECIALIST_MODEL_ID"):
    if os.getenv(key):
        env[key] = os.environ[key]

runtime = Runtime()
cfg = runtime.configure(
    entrypoint="main.py",
    agent_name=AGENT_NAME,
    requirements_file="requirements.txt",
    region=REGION,
    auto_create_execution_role=True,
    auto_create_s3=True,
    deployment_type="direct_code_deploy",
    runtime_type="PYTHON_3_12",
)
launch = runtime.launch(auto_update_on_conflict=True, env_vars=env)

status = runtime.status().endpoint["status"]
while status not in {"READY", "CREATE_FAILED", "UPDATE_FAILED"}:
    time.sleep(10)
    status = runtime.status().endpoint["status"]
    print("status:", status)
if status != "READY":
    sys.exit(f"deployment failed: {status}")

# The auto-created role covers Bedrock models and logs. Add least-privilege access to
# the actions table and (if used) the memory.
config = yaml.safe_load(Path(cfg.config_path).read_text())
agent_cfg = config["agents"][config.get("default_agent", AGENT_NAME)]
role_arn = agent_cfg["aws"]["execution_role"]
account = boto3.client("sts").get_caller_identity()["Account"]
statements = [{
    "Effect": "Allow",
    "Action": ["dynamodb:PutItem", "dynamodb:Query"],
    "Resource": f"arn:aws:dynamodb:{REGION}:{account}:table/{TABLE}",
}]
if env.get("MEMORY_ID"):
    statements.append({
        "Effect": "Allow",
        "Action": ["bedrock-agentcore:CreateEvent", "bedrock-agentcore:RetrieveMemoryRecords",
                   "bedrock-agentcore:ListMemoryRecords"],
        "Resource": f"arn:aws:bedrock-agentcore:{REGION}:{account}:memory/{env['MEMORY_ID']}",
    })
boto3.client("iam").put_role_policy(
    RoleName=role_arn.split("/")[-1], PolicyName="support-desk-data",
    PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))

print(f"\nAGENT_RUNTIME_ARN={launch.agent_arn}")
