"""A stand-in for the running server: a listener that proves itself as chassis does."""

from __future__ import annotations

import contextlib
import http.server
import threading
from collections.abc import Iterator
from urllib.parse import parse_qs, urlsplit

from chassis.core.auth import identity_proof

KEY = "test-key"


class IdentityHandler(http.server.BaseHTTPRequestHandler):
    """Answers the identity question with the proof of ``KEY``."""

    def do_GET(self) -> None:
        nonce = parse_qs(urlsplit(self.path).query).get("nonce", [""])[0]
        port = self.server.server_address[1]
        body = identity_proof(KEY, port, nonce).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        pass


@contextlib.contextmanager
def proving_server() -> Iterator[int]:
    """The port of a listener that holds ``KEY``."""
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), IdentityHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
