from app.routers.chaos_proxy import chaos_triggers, router, unit_interval


def test_chaos_decision_is_stable_and_matches_tools_demo_key():
    config = {"type": "http_500", "probability": 0.3, "seed": 42, "first_attempt_only": True}
    first = [chaos_triggers(config, "order_status", index, "tools/get_order", 0) for index in range(50)]
    second = [chaos_triggers(config, "order_status", index, "tools/get_order", 0) for index in range(50)]
    assert first == second
    assert any(first) and not all(first)
    assert unit_interval("42|order_status|0|tools/get_order|0") == unit_interval("42|order_status|0|tools/get_order|0")


def test_chaos_respects_none_and_retries():
    assert chaos_triggers({"type": "none", "probability": 1}, "s", 0, "t", 0) is False
    assert chaos_triggers({"type": "http_500", "probability": 1, "first_attempt_only": True}, "s", 0, "t", 1) is False
    assert chaos_triggers({"type": "http_500", "probability": 1}, "s", 0, "t", 0) is True


def test_route_is_registered():
    paths = {route.path for route in router.routes}
    assert "/api/v1/chaos-proxy/{run_id}/{upstream_path:path}" in paths
