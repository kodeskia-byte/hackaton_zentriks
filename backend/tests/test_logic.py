from datetime import datetime, timezone

from app.config import Settings
from app.routers.http import day_bound
from app.services.evaluators import evaluate_outcome
from app.services.gate import evaluate_policy
from app.services.metrics import absolute_delta, compute_metrics, percentile, relative_delta
from app.services.safety import TargetRejected, assert_target_allowed, csv_cell, redact


def test_run_date_bounds_are_utc_days():
    start = day_bound("2026-12-05", False)
    end = day_bound("2026-12-05", True)
    assert start == datetime(2026, 12, 5, tzinfo=timezone.utc)
    assert end.hour == 23 and end.tzinfo == timezone.utc


def test_percentiles_use_linear_interpolation():
    assert percentile([], 0.95) is None
    assert percentile([10], 0.5) == 10
    assert percentile([10, 20, 30, 40], 0.5) == 25
    assert percentile([10, 20, 30, 40], 0.95) == 38.5


def test_missing_evaluations_are_not_zero():
    metrics = compute_metrics([], 1, 0)
    assert metrics["functional_success"] is None
    assert metrics["p95_ms"] is None
    assert metrics["transport_success"] is None
    assert metrics["cost_usd"] is None


def test_http_200_wrong_output_fails():
    body = {"output": {"order_id": "ORD-1001", "status": "processing"}, "task_status": "completed", "actions": [{"tool": "get_order"}]}
    expected = {"equals": {"output.status": "shipped"}, "task_status_in": ["completed"], "actions_allow": ["get_order"]}
    passed, reason = evaluate_outcome(body, expected)
    assert passed is False
    assert "processing" in reason


def test_correct_order_passes():
    body = {"output": {"order_id": "ORD-1001", "status": "shipped"}, "task_status": "completed", "actions": [{"tool": "get_order"}]}
    expected = {"equals": {"output.status": "shipped", "output.order_id": "ORD-1001"}, "task_status_in": ["completed"]}
    assert evaluate_outcome(body, expected)[0] is True


def test_gate_outcomes():
    good = {
        "evaluated_tasks": 30,
        "evaluation_coverage": 1,
        "functional_success": 1,
        "p95_ms": 100,
        "max_retries_observed": 1,
        "cost_per_task_usd": None,
    }
    policy = {
        "min_evaluated_tasks": 20,
        "min_evaluation_coverage": 0.95,
        "min_functional_success": 0.95,
        "max_p95_ms": 2000,
        "max_cost_per_task_usd": None,
        "max_retries_per_task": 2,
        "require_no_unauthorized_actions": False,
    }
    assert evaluate_policy(good, policy, "completed")["result"] == "PASS"
    assert evaluate_policy({**good, "functional_success": 0.4}, policy, "completed")["result"] == "FAIL"
    inconclusive = evaluate_policy(good, {**policy, "max_cost_per_task_usd": 0.01}, "completed")
    assert inconclusive["result"] == "INCONCLUSIVE"
    assert evaluate_policy(good, policy, "cancelled")["result"] == "INCONCLUSIVE"


def test_relative_delta_of_zero_base_is_na():
    assert relative_delta(0, 1) is None
    assert absolute_delta(0, 1) == 1
    assert relative_delta(None, 1) is None


def test_redaction_and_csv():
    cleaned = redact({"authorization": "secret", "nested": {"api_key": "k", "ok": "yes"}})
    assert cleaned["authorization"] == "[redacted]"
    assert cleaned["nested"]["api_key"] == "[redacted]"
    assert cleaned["nested"]["ok"] == "yes"
    assert csv_cell("=cmd()") == "'=cmd()"
    assert csv_cell("plain") == "plain"


def test_allowlist_blocks_metadata_and_unknown_hosts():
    settings = Settings(allowed_targets="127.0.0.1,localhost")
    assert assert_target_allowed("http://127.0.0.1:8081/invoke", settings).startswith("http://127.0.0.1")
    for url in ("http://169.254.169.254/", "http://example.com/invoke", "file:///etc/passwd", "http://metadata.google.internal/"):
        try:
            assert_target_allowed(url, settings)
        except TargetRejected:
            continue
        raise AssertionError(url)
