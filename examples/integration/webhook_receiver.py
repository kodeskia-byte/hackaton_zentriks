#!/usr/bin/env python3
"""Receptor mínimo de webhooks de Zentriks que valida la firma HMAC (solo stdlib).

    ZENTRIKS_WEBHOOK_SECRET=whsec_EJEMPLO python examples/integration/webhook_receiver.py --port 9000
"""

import argparse
import hashlib
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = os.environ.get("ZENTRIKS_WEBHOOK_SECRET", "whsec_EJEMPLO_reemplazar")


def valid(body: bytes, header: str | None) -> bool:
    expected = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return bool(header) and hmac.compare_digest(expected, header)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        if not valid(body, self.headers.get("X-Zentriks-Signature")):
            self.send_response(401)
            self.end_headers()
            print("firma inválida: descartado")
            return
        event = json.loads(body)
        print(f"{event['event']}: run {event.get('run_id')} · gate {event.get('gate_result')} · éxito {event.get('metrics', {}).get('functional_success')}")
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()
    print(f"escuchando en http://127.0.0.1:{args.port}/hook")
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
