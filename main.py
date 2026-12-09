"""Amazon Bedrock AgentCore Runtime entry point (main.py at the repo root).

AgentCore starts this web server in a microVM per session (POST /invocations, GET /ping).
Payload: {"prompt": "...", "customer_id": "C1001"}. The session id comes from the
runtime session header, so each conversation keeps its own agent and history.

customer_id is trusted here because only the API's Lambda (behind Cognito sign-in)
has IAM permission to invoke this runtime, and it takes the id from the verified token,
never from the request body.
"""

from __future__ import annotations

import logging

from bedrock_agentcore.runtime import BedrockAgentCoreApp, RequestContext

from app.service import SupportDesk, UnknownCustomer

logging.basicConfig(level=logging.INFO)
app = BedrockAgentCoreApp()
desk = SupportDesk()


@app.entrypoint
def invoke(payload: dict, context: RequestContext) -> dict:
    prompt = payload.get("prompt")
    customer_id = payload.get("customer_id")
    if not isinstance(prompt, str) or not prompt.strip() or not customer_id:
        return {"error": "prompt and customer_id are required"}
    session_id = getattr(context, "session_id", None) or "default"
    try:
        reply = desk.handle(customer_id, prompt.strip(), session_id)
    except UnknownCustomer:
        return {"error": "unknown customer"}
    return {"response": reply.text, "tools": reply.tools, "flags": reply.flags,
            "usage": {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens},
            "latency_s": reply.latency_s}


if __name__ == "__main__":
    app.run()
