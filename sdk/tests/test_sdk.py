from zentriks_sdk import ZentriksClient


def test_failed_ingest_does_not_raise(monkeypatch):
    client = ZentriksClient("http://127.0.0.1:9/missing", "secret", "trace")
    with client.span("lookup", "tool", api_key="hidden", sku="SKU-200"):
        pass
    assert client.flush() is False
    assert client.incomplete is True
    assert client.pending[0]["attributes"]["api_key"] == "[redacted]"
    assert client.pending[0]["attributes"]["sku"] == "SKU-200"
