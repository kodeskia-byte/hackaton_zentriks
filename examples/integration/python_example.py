#!/usr/bin/env python3
"""Ejemplo con el SDK: últimos runs, veredictos FAIL y export CSV.

    pip install -e ./sdk
    ZENTRIKS_API_KEY=zk_EJEMPLO python examples/integration/python_example.py
"""

import os

from zentriks_sdk.api import ZentriksAPI

api = ZentriksAPI(os.environ.get("ZENTRIKS_BASE_URL", "http://127.0.0.1:8000"), api_key=os.environ.get("ZENTRIKS_API_KEY"))

runs = api.list_runs(limit=5)
for run in runs["items"]:
    print(run["id"], run["status"], (run.get("metrics") or {}).get("functional_success"))

for verdict in api.gate_verdicts(result="FAIL", limit=5)["items"]:
    print("FAIL", verdict["run_id"], [rule["name"] for rule in verdict["failed_rules"]])

with open("zentral-agent-runs.csv", "w", encoding="utf-8") as handle:
    handle.write(api.export_csv())
print("CSV guardado en zentral-agent-runs.csv")
