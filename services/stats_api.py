"""A read-only HTTP endpoint that gives the statistics to the owner's HUB.

GET /stats with "Authorization: Bearer <STATS_API_TOKEN>" returns JSON. The
server starts only when STATS_API_TOKEN is set. The HUB's own server should
make the request, so that the token never reaches a browser.
"""
import hmac
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from services.stats import collect_stats


class _StatsHandler(BaseHTTPRequestHandler):
    timeout = 10  # seconds; drops clients that connect and send nothing
    token = ""

    def do_GET(self):
        if self.path != "/stats":
            self._send(404, {"error": "not found"})
            return
        expected = f"Bearer {self.token}".encode()
        given = self.headers.get("Authorization", "").encode("utf-8", "replace")
        if not hmac.compare_digest(given, expected):
            self._send(401, {"error": "unauthorized"})
            return
        try:
            self._send(200, collect_stats())
        except Exception as e:
            print(f"STATS_ERROR: {e}")
            self._send(500, {"error": "statistics are unavailable"})

    def _send(self, status: int, body: dict) -> None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass  # no log line per request


def start_stats_api() -> ThreadingHTTPServer | None:
    """Serve in a background thread, next to the bot. None if it is not configured."""
    token = os.getenv("STATS_API_TOKEN", "").strip()
    if not token:
        return None
    handler = type("StatsHandler", (_StatsHandler,), {"token": token})
    try:
        server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT") or 8080)), handler)
    except (OSError, ValueError) as e:
        print(f"STATS_ERROR: the statistics endpoint did not start: {e}")
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Statistics endpoint is listening on port {server.server_port}")
    return server
