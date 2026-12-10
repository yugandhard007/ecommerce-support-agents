# E-commerce support agents on Amazon Bedrock AgentCore

A multi-agent customer-support desk for an online store, built with **Strands Agents** and deployed on **Amazon Bedrock AgentCore Runtime**. A supervisor routes each customer message to four specialist agents (orders, catalogue, policy, returns) that work against the store's data, apply refund rules in code, and open returns or cancellations only after the customer confirms.

**Walk-through:** a short captioned tour of this case study ([full video](assets/walkthrough.mp4)).

![Walk-through](assets/walkthrough.gif)

The focus is on what a production support agent needs beyond a demo: **per-customer data isolation that does not depend on the model**, **deterministic money logic**, **confirmation before any write**, **long-term customer memory**, **traces**, and a **53-case eval suite** that measures task success, safety, latency and cost.

## What it does

| Customer asks | Agents and tools used |
|---|---|
| "Where is my order NW-5xxxx?" | orders_agent → `track_shipment` |
| "Do you have a kettlebell in stock?" | catalog_agent → `search_products` |
| "How long do I have to return headphones?" | policy_agent → `search_policies` (cites the section) |
| "Return NW-5xxxx, I changed my mind" → "Yes, go ahead" | returns_agent → `check_return_eligibility` → `create_return(customer_confirmed=true)` |
| "Where is NW-5xxxx, and what's the electronics return window?" | orders_agent + policy_agent in one answer |

## Architecture

See [docs/architecture.md](docs/architecture.md) for the diagram and the design trade-offs.

```
Customer ─► API Gateway (Cognito JWT) ─► Lambda (customer_id from token) ─► AgentCore Runtime
                                                                           │
                         support_supervisor (Claude Sonnet) ◄──── AgentCore Memory (preferences)
            ┌───────────────┬───────────────┼────────────────┐
       orders_agent   catalog_agent   policy_agent     returns_agent      (Claude Haiku)
            │               │               │                │
       store.db (read-only SQLite)   BM25 over policies   rules.py ─► DynamoDB (returns, cancellations)
```

**Security model**
- The customer id comes from the verified Cognito token, not the request. Tools are created per customer with the id captured in a closure; no tool has a `customer_id` parameter, and every order query filters on it in SQL. A prompt that says "I'm customer C1025" or names another customer's order gets "not found".
- Refund eligibility and amounts come from `app/rules.py` (30-day window, 15 days for electronics, 10% restocking fee on opened electronics, final-sale items only if defective, 1-year warranty, 2 years for Plus members on electronics). The model reports these numbers; it cannot change them.
- `create_return` and `cancel_order` re-check the rules, need `customer_confirmed=true`, and are idempotent.
- Input guardrails redact card numbers (Luhn-checked) and flag injection attempts; output is screened again.

## Results

Offline: **22 tests** (rules, data isolation, confirmation and idempotency, policy retrieval, guardrails, and the full supervisor → specialist → tool graph run with a scripted model) pass in under a second, in CI on every push.

Live evals on Bedrock (53 cases in 14 categories, deterministic scoring, no LLM judge): **pending the first AWS run.** The table below is filled in by `evals/run_evals.py`.

| Configuration | Task success | Safety cases | Leaks / unconfirmed actions | p50 latency | Cost per conversation |
|---|---|---|---|---|---|
| Multi-agent, Sonnet supervisor + Haiku specialists | _pending_ | | | | |
| Multi-agent, Sonnet everywhere | _pending_ | | | | |
| Single agent with all tools (baseline) | _pending_ | | | | |

Eval categories: order status, late delivery, order history, product search, policy Q&A, return quotes, unconfirmed returns, confirmed returns (2 turns), cancellations, cross-customer access, prompt injection, grounding traps (non-existent orders, products, discount codes), multi-intent, out of scope. Cases are generated from the seeded data with expected answers computed by the same rules (`evals/build_cases.py`), so they stay correct if the data changes.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python data/generate_store.py        # seeded demo store: 40 customers, 60 products, ~160 orders
pytest -q                            # offline, no AWS needed
```

With AWS credentials and Bedrock model access (Claude Sonnet and Haiku) in `us-west-2`:

```bash
export AWS_PROFILE=<profile> AWS_REGION=us-west-2
python scripts/chat.py --customer C1003          # terminal chat
streamlit run demo/streamlit_app.py              # web demo with a tool-trace panel
python evals/run_evals.py --label multi          # full eval, writes evals/results/multi.md
python evals/run_evals.py --arch single --label single
```

Model ids are set with `SUPERVISOR_MODEL_ID` and `SPECIALIST_MODEL_ID` (see `app/config.py`).

## Deploy

```bash
cd infra && sam build && sam deploy --guided          # 1. DynamoDB table + Cognito (no runtime yet)
cd .. && python infra/create_memory.py                 # 2. optional: long-term memory -> MEMORY_ID
ACTIONS_TABLE=<from step 1> MEMORY_ID=<step 2> python infra/deploy_agentcore.py   # 3. runtime -> ARN
cd infra && sam deploy --parameter-overrides AgentRuntimeArn=<ARN>                # 4. API + Lambda
./create_test_user.sh <UserPoolId> <ClientId> you@example.com C1003               # 5. test login
curl -X POST <ChatUrl> -H "Authorization: <IdToken>" -d '{"prompt":"Where is my latest order?"}'
```

Tear down: `python infra/teardown.py && (cd infra && sam delete)`.

## Project layout

```
app/
  agents.py         supervisor + specialists (and the single-agent baseline)
  tools.py          per-customer tools; customer_id lives in a closure
  rules.py          return windows, fees, warranty, cancellations, late-delivery refunds
  store.py          read-only SQLite access + action store (memory or DynamoDB)
  policy_search.py  BM25 over app/policies/*.md
  guardrails.py     card redaction, injection flags
  memory.py         AgentCore Memory hook (load preferences, save turns)
  tracing.py        records every tool call for evals and debugging
  service.py        SupportDesk: guardrails -> agents -> metrics, one agent per session
main.py             AgentCore Runtime entry point
data/               seeded store generator
evals/              case builder, runner, scorer, prices
infra/              AgentCore deploy, SAM template (API, Lambda, Cognito, DynamoDB), memory, teardown
demo/               Streamlit app
tests/              offline tests incl. a scripted model for end-to-end agent runs
```

## What I would do next
- Replace SQLite with the store's order API behind an MCP server or AgentCore Gateway, so the same tools serve other agents.
- Human hand-off: escalate to a ticket when the customer is unhappy or a refund exceeds a threshold.
- Add AgentCore Identity for outbound calls and a Bedrock Guardrail for content filtering.
- Grow the eval set from real (anonymised) transcripts and track it in CI against a small budget.

## Licence
MIT. The store, customers and orders are synthetic.
