"""Sube el resultado de un flujo a Zentriks (BlackBox). Si el backend no está, deja data/flows-last.json."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

MAX_ARTIFACT_BYTES = 10 * 1024 * 1024


def _post(url: str, data: bytes, secret: str, content_type: str) -> dict:
    request = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": content_type, "X-Ingest-Secret": secret})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode() or "{}")


def upload(result: dict, base_url: str | None = None, secret: str | None = None, data_dir: Path | None = None) -> dict:
    base = (base_url or os.environ.get("ZENTRIKS_URL") or "http://127.0.0.1:8000").rstrip("/")
    secret = secret if secret is not None else os.environ.get("INGEST_SECRET", "")
    data_dir = Path(data_dir or os.environ.get("ZENTRIKS_DATA_DIR") or "data")
    body = {k: v for k, v in result.items() if k != "artifacts_dir"}
    try:
        if not secret:
            raise RuntimeError("falta INGEST_SECRET en el entorno")
        created = _post(f"{base}/api/v1/ingest/flow-run", json.dumps(body).encode(), secret, "application/json")
        run_id = created["run_id"]
        uploaded = []
        for name in result.get("artifacts") or []:
            path = Path(result["artifacts_dir"]) / name
            if not path.is_file() or path.stat().st_size > MAX_ARTIFACT_BYTES:
                continue
            ctype = "image/png" if name.endswith(".png") else "application/zip" if name.endswith(".zip") else "application/json"
            _post(f"{base}/api/v1/ingest/flow-run/{run_id}/artifacts/{name}", path.read_bytes(), secret, ctype)
            uploaded.append(name)
        return {"uploaded": True, "run_id": run_id, "artifacts": uploaded, "url": f"{base}/api/v1/runs/{run_id}", "gate": created.get("gate")}
    except (urllib.error.URLError, OSError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
        data_dir.mkdir(parents=True, exist_ok=True)
        fallback = data_dir / "flows-last.json"
        fallback.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
        reason = exc.reason if isinstance(exc, urllib.error.URLError) and not isinstance(exc, urllib.error.HTTPError) else exc
        return {"uploaded": False, "error": str(reason)[:200], "saved": str(fallback)}
