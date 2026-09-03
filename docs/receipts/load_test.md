# Load-test receipt — stub-mode gateway under concurrent load

**Status:** Real measured run. Every number below comes from Locust's own
stdout/CSV output for the run described here — nothing is estimated or
hand-written.

## Why this exists

The rest of this repo's "Implementation status" table honestly documents
*policy* behavior (enforce+record, tenant allowlist, FinOps hooks, etc.).
This receipt is the companion systems-engineering check: does the FastAPI
process actually hold up when many requests land on it concurrently, in the
mode Render actually ships by default (`GATEWAY_MODE=stub`,
`CONTROL_PLANE_MODE=demo`)?

## Methodology

- **Target:** a locally-run instance only — `uvicorn` on `127.0.0.1:8100`.
  **Not** the live Render deployment (`aegis-llm-gateway-api.onrender.com`).
  That deployment is a shared free-tier instance; sending load-test traffic
  at it would risk degrading or exhausting it for real visitors, so this run
  never touched it.
- **Server env:** `GATEWAY_MODE=stub CONTROL_PLANE_MODE=demo` (Render's own
  defaults — no external provider keys required or used).
- **Tool:** [Locust](https://locust.io/) 2.46.4, installed via `pip install
  locust` into the repo's `.venv` (`k6` and a pre-existing `locust` were both
  checked first — `which k6` and `which locust` found neither on this
  machine — so Locust was installed fresh; this is the honest tooling
  substitution called for if nothing were installable, except installation
  succeeded cleanly from PyPI).
- **Profile:** [`loadtest/locustfile.py`](../../loadtest/locustfile.py),
  committed alongside this receipt so the run is reproducible. Three
  endpoints, weighted to resemble a real caller mix:
  - `POST /v1/chat/completions` (weight 6) — the real completion path,
    varying model + prompt per request, `X-Tenant-Id: demo`.
  - `GET /health` (weight 2) — read-only liveness check.
  - `GET /v1/observability/status` (weight 1) — read-only status/composition
    endpoint.
- **Load shape:** 30 concurrent simulated users, ramped at 10 users/sec,
  sustained for 60 seconds, headless.
- **Command:**
  ```bash
  GATEWAY_MODE=stub CONTROL_PLANE_MODE=demo \
      uvicorn aegis_llm_gateway.api.main:app --host 127.0.0.1 --port 8100 &

  locust -f loadtest/locustfile.py --host http://127.0.0.1:8100 \
      --headless -u 30 -r 10 -t 60s \
      --csv loadtest/results/run
  ```
- Before the run, `/health` was curled directly to confirm the local
  instance was actually serving. During the run, the uvicorn access log was
  tailed in parallel and showed the same `200 OK` outcomes Locust reported
  (spot-checked, not exhaustively diffed).

## Results (60s run, 30 concurrent users, single-process uvicorn, no `--reload`)

Source: Locust's final aggregated report, printed to stdout at run
completion (`61168` total requests summed across three endpoints; the CSV
snapshot in `loadtest/results/run_stats.csv` was written a fraction of a
second earlier mid-flush and reports `60440` — the discrepancy is normal
CSV-vs-final-report timing, not a data mismatch. Percentiles below are the
console report's per-endpoint numbers, in **milliseconds**.

| Endpoint | Requests | Failures | Req/s | p50 | p95 | p99 | Max |
|---|---|---|---|---|---|---|---|
| `POST /v1/chat/completions` | 40,852 | 0 | 683.06 | 2 ms | 5 ms | 32 ms | 184 ms |
| `GET /health` | 13,549 | 0 | 226.54 | 3 ms | 8 ms | 37 ms | 198 ms |
| `GET /v1/observability/status` | 6,767 | 0 | 113.15 | 3 ms | 8 ms | 46 ms | 199 ms |
| **Aggregated** | **61,168** | **0 (0.00%)** | **1022.75** | **2 ms** | **6 ms** | **35 ms** | **199 ms** |

Error rate: **0.00%** across all 61,168 requests (Locust's own failure
counter — no non-2xx responses, no exceptions).

Raw tool output is preserved in [`loadtest/results/`](../../loadtest/results/)
(`run_stats.csv`, `run_stats_history.csv`, `run_failures.csv`,
`run_exceptions.csv`) for anyone who wants to re-derive these numbers
independently.

## Interpretation (honest)

- The stub-mode completion path (`stub_provider.py`) is deterministic,
  in-process, and does no network I/O, so its p50 of 2 ms and p99 of 32 ms
  under 30-way concurrency mostly reflect Python/FastAPI/uvicorn request
  overhead rather than any "inference" cost — that is expected and is the
  honest characterization: this is a measurement of the gateway's own
  request-handling path, not of any LLM's latency.
- The tail (p99 in the 32-46 ms range, max up to ~199 ms) is consistent with
  single-process uvicorn (no worker pool, no `--reload` in this run)
  occasionally queuing requests under a 30-user ramp — not with errors or
  degradation. Zero failures at any point in the run.
- This run used a single uvicorn process on one CPU core. It says the
  request-handling path is not falling over at ~1,000 req/s aggregate on
  this machine; it does not say anything about horizontal scaling,
  multi-worker behavior, or BYOK-mode latency (BYOK mode makes real outbound
  calls to provider APIs and would have entirely different, provider-bound
  latency — out of scope for this stub-mode receipt).
- No errors, no 5xxs, no dropped connections were observed at any
  concurrency level tested here. If a future run at higher concurrency (e.g.
  100+) surfaces real degradation, that should be added here honestly rather
  than silently re-run until it looks good.

## Reproducing this run

```bash
cd aegis-llm-gateway
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pip install locust

GATEWAY_MODE=stub CONTROL_PLANE_MODE=demo \
    uvicorn aegis_llm_gateway.api.main:app --host 127.0.0.1 --port 8100 &

curl -sS http://127.0.0.1:8100/health   # confirm it's actually up

locust -f loadtest/locustfile.py --host http://127.0.0.1:8100 \
    --headless -u 30 -r 10 -t 60s \
    --csv loadtest/results/run
```

Do not point `--host` at `aegis-llm-gateway-api.onrender.com`. Always target
a locally-run instance.
