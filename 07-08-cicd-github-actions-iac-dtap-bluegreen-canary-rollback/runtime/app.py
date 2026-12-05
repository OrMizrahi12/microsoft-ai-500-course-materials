"""OpsGrid runtime front door: the HTTP surface that every release revision serves.

Each response names its revision, so the canary gate can attribute errors and
latency to the stable or the candidate revision under a live traffic split.
"""

from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from urllib.parse import parse_qs, urlparse

REVISION = os.environ.get("CONTAINER_APP_REVISION", "local")
VERSION = os.environ.get("OPSGRID_VERSION", "dev")
FAULT = os.environ.get("OPSGRID_FAULT", "none")
ROUTES = {"1": "dispatch", "2": "dispatch", "3": "maintenance"}
REQUESTS = count(1)


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict[str, str]) -> None:
        data = json.dumps(body | {"revision": REVISION}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("x-opsgrid-revision", REVISION)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/healthz":
            # Probes stay green even with a fault on: only metrics catch it.
            return self._send(200, {"status": "ok", "version": VERSION})
        if url.path == "/api/triage":
            n = next(REQUESTS)
            if FAULT == "errors":  # chaos drill: slow, and 3 in 10 calls fail
                time.sleep(0.7)
                if n % 10 < 3:
                    return self._send(503, {"error": "triage backend timeout"})
            sev = parse_qs(url.query).get("severity", ["4"])[0]
            route = ROUTES.get(sev, "safe_readonly")
            return self._send(200, {"route": route, "version": VERSION})
        return self._send(404, {"error": "not found"})

    def log_message(self, *args: object) -> None:
        return


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
