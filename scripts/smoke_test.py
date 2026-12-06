#!/usr/bin/env python3
"""Bring-up check against a running local API. Prints measured results."""

import json
import os
import sys
import time
import urllib.request


BASE = os.environ.get("ZENTRIKS_URL", "http://127.0.0.1:8000").rstrip("/")


def call(method: str, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read()
        content_type = response.headers.get("Content-Type", "")
        if "json" in content_type:
            return response.status, json.loads(raw.decode())
        return response.status, raw.decode()


def wait(run_id: str) -> dict:
    deadline = time.time() + 90
    last = {}
    while time.time() < deadline:
        _status, last = call("GET", f"/api/v1/runs/{run_id}")
        if last["status"] in {"completed", "failed", "cancelled"}:
            return last
        time.sleep(0.4)
    raise TimeoutError(last)


def main() -> int:
    _status, health = call("GET", "/api/v1/health")
    print("health", json.dumps(health))
    if health["status"] == "degraded":
        print("stack degraded", file=sys.stderr)
        return 1
    body = {
        "name": "smoke",
        "agent_id": "demo-resilient",
        "scenario_ids": ["order_status", "inventory", "order_missing"],
        "mode": "fixed_count",
        "virtual_users": 3,
        "ramp_up_seconds": 0,
        "duration_seconds": 30,
        "max_tasks": 22,
        "timeout_seconds": 5,
        "seed": 42,
        "chaos": {"type": "http_500", "probability": 1, "delay_ms": 0, "first_attempt_only": True, "seed": 42},
        "policy_id": "demo-policy",
    }
    _status, run = call("POST", "/api/v1/runs", body)
    finished = wait(run["id"])
    print("run", finished["id"], finished["status"])
    print("metrics", json.dumps(finished.get("metrics"), indent=2))
    _status, samples = call("GET", f"/api/v1/runs/{run['id']}/samples?limit=5")
    print("samples", samples["total"])
    _status, exported = call("GET", f"/api/v1/runs/{run['id']}/export?format=json")
    print("export_samples", len(exported["samples"]))
    _status, gate = call("GET", f"/api/v1/runs/{run['id']}/gate")
    print("gate", gate["result"])
    if finished["status"] != "completed" or samples["total"] < 1:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
