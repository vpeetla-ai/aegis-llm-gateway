"""Locust load-test profile for aegis-llm-gateway (stub mode).

Run against a LOCALLY-RUN instance only:

    GATEWAY_MODE=stub CONTROL_PLANE_MODE=demo \
        uvicorn aegis_llm_gateway.api.main:app --host 127.0.0.1 --port 8100

    locust -f loadtest/locustfile.py --host http://127.0.0.1:8100 \
        --headless -u <concurrency> -r <spawn-rate> -t <duration> \
        --csv loadtest/results/run

Never point --host at the live Render deployment
(aegis-llm-gateway-api.onrender.com) — this generates real concurrent
traffic and must only ever hit a disposable local instance.
"""

from __future__ import annotations

import random

from locust import HttpUser, task, between

_MODELS = ["gpt-4o-mini", "claude-3-haiku", "llama-3.1-8b"]
_PROMPTS = [
    "Summarize the quarterly risk posture in two sentences.",
    "What is the capital of France?",
    "Draft a one-line status update for the routing audit.",
    "Explain enforce-and-record in one sentence.",
]


class GatewayUser(HttpUser):
    """Simulates an app calling the gateway's chat completions + read endpoints."""

    # No think-time floor needed for a throughput-oriented stub-mode test,
    # but a small jitter avoids perfectly lockstep request issuance.
    wait_time = between(0, 0.05)

    @task(6)
    def chat_completions(self) -> None:
        payload = {
            "model": random.choice(_MODELS),
            "messages": [{"role": "user", "content": random.choice(_PROMPTS)}],
        }
        headers = {
            "X-Tenant-Id": "demo",
            "Content-Type": "application/json",
        }
        with self.client.post(
            "/v1/chat/completions",
            json=payload,
            headers=headers,
            name="/v1/chat/completions",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"status={resp.status_code} body={resp.text[:200]}")

    @task(2)
    def health(self) -> None:
        with self.client.get("/health", name="/health", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"status={resp.status_code} body={resp.text[:200]}")

    @task(1)
    def observability_status(self) -> None:
        with self.client.get(
            "/v1/observability/status",
            name="/v1/observability/status",
            catch_response=True,
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"status={resp.status_code} body={resp.text[:200]}")
