# Architecture — aegis-llm-gateway

OpenAI-shaped LLM proxy for the federated control plane. **Apps select** models; this plane **enforces + records** (ADR-029).

```text
Client → POST /v1/chat/completions
       → optional API key
       → parse RoutingHeaders (tenant, thesis/agent role, data class, optional geo)
       → tenant allowlist check (warn | enforce)
       → enforce_routing_policy (confidential→private, verifier≠generator, optional X-Allowed-Regions)
       → FinOps budget pre-check (optional)
       → semantic-cache lookup (verifiers bypass)
       → stub | BYOK provider
       → cache store on miss
       → FinOps meter (optional)
       → record RoutingDecisionV2 → GET /v1/ops/routing-decisions
```

```mermaid
flowchart LR
  App[Consumer app selects model] --> GW[aegis-llm-gateway]
  RC[aegis-routing-contract] -.->|enforce helpers| GW
  GW --> Cache[aegis-semantic-cache]
  GW --> Fin[agent-finops]
  GW --> Prov[stub or BYOK providers]
```

## Modes

| Mode | Behavior |
|------|----------|
| stub (default) | Deterministic completion; no paid keys |
| byok | Live providers when keys present (`GATEWAY_MODE=byok`) |
| control_plane_mode=strict | Fail-closed: FinOps down → 503; budget breached → 402 |
| control_plane_mode=demo | Fail-open with warnings in `gateway.finops` (explicit toggle) |
| TENANT_ENFORCEMENT=warn | Unknown tenants logged; allowed through (Render default) |
| TENANT_ENFORCEMENT=enforce | Unknown tenants → HTTP 403 |

## FinOps flow

1. Optional pre-check `GET {AGENTFINOPS_URL}/v1/budget/tenant/{tenant}`
2. Cache lookup → stub/BYOK completion on miss
3. Meter `POST /v1/usage` with `X-API-Key` when configured
4. Annotate response `gateway.finops` (precheck + meter)

See `GET /v1/posture` for machine-readable honesty and [DEPLOY_WIRING.md](DEPLOY_WIRING.md) for live URLs.

`GET /v1/observability/status` is the compose-plane sibling: stub vs BYOK, FinOps plane, cache plane — without pretending the live default is production.

## Load evidence (real, measured)

The request-handling path above (`enforce → cache → stub/BYOK → record`) has been
load-tested, not just described. A [Locust](https://locust.io/) run against a
**locally-run** `uvicorn` instance (stub mode, `CONTROL_PLANE_MODE=demo`, the
same defaults Render ships) sustained **1022.75 req/s** aggregate across
`/v1/chat/completions`, `/health`, and `/v1/observability/status` at 30
concurrent users for 60s — **61,168 requests, 0 failures**, p50 2 ms / p95 6 ms
/ p99 35 ms. Landed in commit `25913cb`. Full methodology, raw Locust CSVs, and
the honest caveats (single uvicorn process, stub mode only — BYOK mode makes
real outbound provider calls with different latency, not covered by this run)
are in [docs/receipts/load_test.md](receipts/load_test.md); the reproducible
profile is [`loadtest/locustfile.py`](../loadtest/locustfile.py).

## Non-goals

- Model **selection** system of record (apps / Multi-LLM brains)
- Tool HITL / OPA (AegisAI)
- In-process semantic cache (aegis-semantic-cache)
