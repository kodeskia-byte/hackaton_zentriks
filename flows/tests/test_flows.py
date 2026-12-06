"""Flujos: parser YAML, secretos, dominios, solo lectura y rate limit (sin navegador),
más una integración con un servidor HTTP local si Playwright está instalado."""

import asyncio
import functools
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from zentriks_flows.model import FlowError, MASK, check_variables, display_args, load_flow, parse_flow, redact, resolve
from zentriks_flows.policy import RateLimiter, effective_read_only, host_allowed, validate

DEFINITIONS = Path(__file__).resolve().parents[1] / "definitions"
ENV = {"FLOWS_ALLOWED_DOMAINS": "127.0.0.1,localhost,zentriks-demo-site.vercel.app,externo.example.com", "FLOWS_OWN_TARGETS": "127.0.0.1,localhost"}


def test_included_definitions_parse_and_validate():
    env = {**ENV, "DUMMY_URL": "http://127.0.0.1:3000", "EXT_BASE_URL": "https://externo.example.com"}
    for path in DEFINITIONS.glob("*.yaml"):
        flow = load_flow(path)
        flow.target = resolve(flow.target, flow, env)
        validate(flow, env)
    external = load_flow(DEFINITIONS / "external_readonly_login.yaml")
    assert all(not s.destructive for s in external.steps)
    text = (DEFINITIONS / "external_readonly_login.yaml").read_text(encoding="utf-8")
    assert "${EXT_USER}" in text and "${EXT_PASS}" in text


def test_parser_rejects_unknown_actions_and_bad_ids():
    with pytest.raises(FlowError):
        parse_flow({"id": "x", "target": "http://127.0.0.1", "steps": [{"teleport": "/"}]})
    with pytest.raises(FlowError):
        parse_flow({"id": "con espacios", "target": "http://127.0.0.1", "steps": [{"goto": "/"}]})
    flow = parse_flow({"id": "ok", "target": "http://127.0.0.1", "steps": [{"click": {"selector": "#a", "safe": True}}]})
    assert flow.steps[0].safe and flow.steps[0].args == {"selector": "#a"}


def test_secrets_are_resolved_but_never_shown():
    flow = parse_flow({"id": "s", "target": "https://externo.example.com", "steps": [{"fill": {"selector": "#p", "text": "${EXT_PASS}", "login": True}}]})
    value = resolve(flow.steps[0].args["text"], flow, {"EXT_PASS": "clave-super-secreta"})
    assert value == "clave-super-secreta"
    assert redact("Timeout escribiendo clave-super-secreta en #p", flow) == f"Timeout escribiendo {MASK} en #p"
    assert display_args(flow.steps[0])["text"] == MASK
    with pytest.raises(FlowError) as missing:
        check_variables(flow, {})
    assert "EXT_PASS" in str(missing.value) and "clave" not in str(missing.value)


def test_domains_and_schemes():
    allowed = {"127.0.0.1", "externo.example.com"}
    assert host_allowed("https://externo.example.com/auth/login", allowed)
    assert host_allowed("https://www.externo.example.com/", allowed)
    assert not host_allowed("https://externo.example.com.evil.test/", allowed)
    assert not host_allowed("file:///etc/passwd", allowed)
    assert not host_allowed("javascript:alert(1)", allowed)
    with pytest.raises(FlowError):
        validate(parse_flow({"id": "x", "target": "https://example.org", "steps": [{"goto": "/"}]}), ENV)


def test_read_only_rules_for_external_sites():
    own = {"127.0.0.1"}
    external = parse_flow({"id": "e", "target": "https://externo.example.com", "read_only": False, "steps": [{"goto": "/"}]})
    assert effective_read_only(external, own) is True  # externo: siempre solo lectura
    for steps, message in (
        ([{"click": "#comprar"}], "safe"),
        ([{"fill": {"selector": "#q", "text": "x"}}], "login"),
        ([{"chat": {"send": "hola"}}], "solo lectura"),
        ([{"goto": "/", "destructive": True}], "destructive"),
    ):
        flow = parse_flow({"id": "e", "target": "https://externo.example.com", "steps": steps})
        with pytest.raises(FlowError) as err:
            validate(flow, ENV)
        assert message in str(err.value)
    own_flow = parse_flow({"id": "o", "target": "http://127.0.0.1:3000", "read_only": False, "steps": [{"chat": {"send": "hola"}}]})
    assert validate(own_flow, ENV) is False
    demo_env = {**ENV, "EXT_BASE_URL": "https://zentriks-demo-site.vercel.app"}
    search = parse_flow(
        {
            "id": "buscar",
            "target": "https://zentriks-demo-site.vercel.app",
            "own_test_target": True,
            "read_only": True,
            "steps": [{"fill": {"selector": "[data-testid=search-input]", "text": "taza", "safe": True}}, {"click": {"selector": "[data-testid=search-submit]", "safe": True}}],
        }
    )
    assert validate(search, demo_env) is True
    chat = parse_flow(
        {
            "id": "chat",
            "target": "https://zentriks-demo-site.vercel.app",
            "own_test_target": True,
            "read_only": True,
            "steps": [{"chat": {"send": "Consulta el estado de ORD-1001", "expect_reply_contains": "enviado"}}],
        }
    )
    assert validate(chat, demo_env) is True
    unsafe = parse_flow(
        {
            "id": "buscar",
            "target": "https://zentriks-demo-site.vercel.app",
            "own_test_target": True,
            "read_only": True,
            "steps": [{"fill": {"selector": "#q", "text": "x"}}],
        }
    )
    with pytest.raises(FlowError) as own_fill:
        validate(unsafe, demo_env)
    assert "login" in str(own_fill.value)


def test_rate_limiter(tmp_path):
    now = [1000.0]
    limiter = RateLimiter(tmp_path / "rate.json", min_interval=1.5, max_per_hour=3, clock=lambda: now[0])
    for _ in range(3):
        limiter.acquire_run("externo.example.com")
    with pytest.raises(FlowError):
        limiter.acquire_run("externo.example.com")
    now[0] += 3601
    limiter.acquire_run("externo.example.com")
    assert limiter.wait_seconds() == 0
    assert limiter.wait_seconds() == pytest.approx(1.5)


playwright = pytest.importorskip("playwright.async_api")

PAGE = """<!doctype html><html><body>
<form data-testid="login-form" onsubmit="event.preventDefault(); location.href='/ok.html'">
<input data-testid="user"><input type="password" data-testid="pass"><button data-testid="go">Entrar</button></form>
</body></html>"""


def test_integration_with_local_server(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text(PAGE, encoding="utf-8")
    (site / "ok.html").write_text("<p data-testid='hola'>Hola demo</p>", encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    from zentriks_flows.runner import run_flow

    flow = parse_flow(
        {
            "id": "local_login",
            "target": f"http://127.0.0.1:{server.server_address[1]}",
            "read_only": False,
            "steps": [
                {"goto": "/index.html"},
                {"fill": {"selector": "[data-testid=user]", "text": "demo", "login": True}},
                {"fill": {"selector": "[data-testid=pass]", "text": "${FLOW_TEST_PASS}", "login": True, "secret": True}},
                {"click": {"selector": "[data-testid=go]", "safe": True}},
                {"expect_text": {"selector": "[data-testid=hola]", "contains": "Hola"}},
                {"screenshot": "final"},
            ],
        }
    )
    try:
        result = asyncio.run(run_flow(flow, data_dir=tmp_path / "data", env={**ENV, "FLOW_TEST_PASS": "secreto-local-123"}))
    finally:
        server.shutdown()
    assert result["status"] == "passed", result
    out = Path(result["artifacts_dir"])
    assert (out / "final.png").is_file()
    blob = b"".join(zipfile.ZipFile(out / "trace.zip").read(n) for n in zipfile.ZipFile(out / "trace.zip").namelist())
    assert b"secreto-local-123" not in blob
