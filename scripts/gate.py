#!/usr/bin/env python3
"""Evaluate a local run. Exit 0 PASS, 1 FAIL, 2 INCONCLUSIVE or error."""

import argparse
import json
import sys
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser(description="Zentral Agent local gate. Not a certification.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    policy = json.loads(open(args.policy, encoding="utf-8").read())
    request = urllib.request.Request(
        f"{args.base_url.rstrip('/')}/api/v1/runs/{args.run_id}/evaluate",
        data=json.dumps({"policy": policy}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            report = json.loads(response.read().decode())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    result = report.get("result")
    if result == "PASS":
        return 0
    if result == "FAIL":
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
