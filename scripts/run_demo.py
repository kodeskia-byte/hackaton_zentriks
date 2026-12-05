#!/usr/bin/env python3
"""Run the three deterministic demo steps and print measured metrics."""

import json
import time
import urllib.request

BASE = "http://127.0.0.1:8000"


def call(method: str, path: str, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def wait(run_id: str) -> dict:
    deadline = time.time() + 120
    while time.time() < deadline:
        run = call("GET", f"/api/v1/runs/{run_id}")
        if run["status"] in {"completed", "failed", "cancelled"}:
            return run
        time.sleep(0.4)
    raise TimeoutError(run_id)


def main() -> int:
    results = []
    for step in ("baseline", "chaos", "recovery"):
        created = call("POST", f"/api/v1/demo/steps/{step}")
        finished = wait(created["id"])
        metrics = finished.get("metrics") or {}
        row = {
            "step": step,
            "id": finished["id"],
            "status": finished["status"],
            "functional_success": metrics.get("functional_success"),
            "p95_ms": metrics.get("p95_ms"),
            "tasks_completed": metrics.get("tasks_completed"),
        }
        results.append(row)
        print(json.dumps(row))
    # La historia: misma config de chaos, distinto agente (demo-fragile -> demo-resilient).
    _baseline, chaos, recovery = results
    compared = call("GET", f"/api/v1/compare?baseline={chaos['id']}&candidate={recovery['id']}")
    print("compare_warnings", compared["warnings"])
    print("success_delta", compared["deltas"]["functional_success"])
    return 0 if all(item["status"] == "completed" for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
