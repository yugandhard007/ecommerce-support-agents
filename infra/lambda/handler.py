"""POST /chat  ->  AgentCore runtime.

The customer id comes from the verified Cognito token (custom:customer_id claim),
never from the request body, so a caller can only ever act as themselves.
Body: {"prompt": "...", "sessionId": "<optional, 33+ chars to continue a chat>"}
"""

import json
import os
import uuid

import boto3

ARN = os.environ["AGENT_RUNTIME_ARN"]
client = boto3.client("bedrock-agentcore", region_name=ARN.split(":")[3])


def _resp(code, body):
    return {"statusCode": code, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def lambda_handler(event, context):
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    customer_id = claims.get("custom:customer_id")
    if not customer_id:
        return _resp(403, {"error": "account is not linked to a customer"})
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _resp(400, {"error": "body must be JSON"})
    prompt = (body.get("prompt") or "").strip()
    if not prompt or len(prompt) > 4000:
        return _resp(400, {"error": "prompt is required (max 4000 characters)"})
    # Session ids are namespaced by customer so one customer can't join another's session.
    session = body.get("sessionId") or str(uuid.uuid4())
    runtime_session = f"{customer_id}-{session}"[:100]
    res = client.invoke_agent_runtime(agentRuntimeArn=ARN, runtimeSessionId=runtime_session, qualifier="DEFAULT",
                                      payload=json.dumps({"prompt": prompt, "customer_id": customer_id}))
    result = json.loads(res["response"].read())
    return _resp(200, {"response": result.get("response") or result.get("error"), "sessionId": session})
