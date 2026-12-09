# Architecture

```mermaid
flowchart LR
    U[Customer app / Streamlit demo] -->|HTTPS + Cognito ID token| API[API Gateway HTTP API<br/>JWT authorizer]
    API --> L[Lambda: chat proxy<br/>customer_id from token claim]
    L -->|InvokeAgentRuntime<br/>session = customer + chat id| RT

    subgraph RT[Bedrock AgentCore Runtime: microVM per session]
        G1[Input guardrails<br/>card redaction, injection flag] --> S[support_supervisor<br/>Claude Sonnet]
        S --> OA[orders_agent]
        S --> CA[catalog_agent]
        S --> PA[policy_agent]
        S --> RA[returns_agent]
        OA & CA & PA & RA -. Claude Haiku .- M((specialist model))
        S --> G2[Output guardrails]
    end

    OA --> DB[(store.db<br/>read-only SQLite)]
    CA --> DB
    RA --> DB
    RA --> R{{rules.py<br/>refund + window rules}}
    RA --> DDB[(DynamoDB<br/>returns & cancellations)]
    PA --> BM[BM25 over policy pages]
    S <--> MEM[(AgentCore Memory<br/>preferences + facts)]
    RT --> CW[CloudWatch traces<br/>OpenTelemetry]
```

## Request path
1. The customer signs in with Cognito. Their `custom:customer_id` attribute is set by an admin and is not writable by the user.
2. API Gateway verifies the JWT; the Lambda reads `customer_id` from the verified claims (never from the body) and calls the AgentCore runtime with a session id prefixed by the customer id.
3. In the runtime, `SupportDesk` screens the input, then runs the supervisor. The supervisor has no data tools of its own; it calls specialists, each of which is a Strands `Agent` used as a tool.
4. Tools are built per customer: `customer_id` is captured in a closure and is not a tool parameter, so prompt injection cannot point a tool at another customer's data. SQL filters on it in every order query.
5. Refunds and eligibility are computed by `rules.py`. Write tools (`create_return`, `cancel_order`) re-check the rules, require `customer_confirmed=true`, and are idempotent.
6. Output is screened (card numbers) and returned with the tool trace, token usage and latency.

## Design choices
| Choice | Why | Trade-off |
|---|---|---|
| Supervisor + 4 specialists | Each specialist sees 1-4 tools and a short prompt; routing is visible in traces; specialists can use a cheaper model | More model calls per request than a single agent: measured in the evals |
| Deterministic rules for money | Refund amounts are auditable and unit-tested; the model cannot "negotiate" a refund | Policy changes need a code change |
| `customer_id` in closures, not tool args | Authorisation does not depend on the model behaving | Agents are built per session (cheap: no I/O) |
| BM25 policy search | 25 sections: keyword search is exact, free and testable | Swap to a Bedrock Knowledge Base if the corpus grows |
| Two-step confirmation for writes | No action without an explicit "yes" from the customer | One extra turn |
| SQLite in the code bundle | Zero infra for read-only demo data | A real store would use its order API or a database |
