from zentriks_sdk import ZentriksClient


def test_failed_ingest_does_not_raise(monkeypatch):
    client = ZentriksClient("http://127.0.0.1:9/missing", "secret", "trace")
    with client.span("lookup", "tool", api_key="hidden", sku="SKU-200"):
        pass
    assert client.flush() is False
    assert client.incomplete is True
    assert client.pending[0]["attributes"]["api_key"] == "[redacted]"
    assert client.pending[0]["attributes"]["sku"] == "SKU-200"


def test_api_verify_signature():
    import hashlib
    import hmac

    from zentriks_sdk.api import verify_signature

    body = b'{"event":"gate.failed"}'
    header = "sha256=" + hmac.new(b"whsec_x", body, hashlib.sha256).hexdigest()
    assert verify_signature(body, header, "whsec_x")
    assert not verify_signature(body, header, "otro")
    assert not verify_signature(body, None, "whsec_x")


def test_cli_parses_new_commands():
    from zentriks_sdk.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["runs", "list", "--limit", "5"]).limit == 5
    assert parser.parse_args(["runs", "export", "abc", "--format", "json"]).format == "json"
    assert parser.parse_args(["keys", "create", "--name", "ci", "--scopes", "read,write"]).scopes == "read,write"
