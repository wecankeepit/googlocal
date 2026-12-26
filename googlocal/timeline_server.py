"""The timeline's web page, served to this computer only.

    /                    the page
    /timeline/data       every timestamp, gzipped (202 while it is first being built)
    /timeline/records    ?from=&to=&kinds= : the records in a span of milliseconds
"""

from __future__ import annotations

import json
import math
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import db, timeline


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        # A web page elsewhere can point its own host name at 127.0.0.1; only a request
        # addressed to this computer is answered. Nor may another site's page ask for
        # the records, even though it could not read them.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        url = urlsplit(self.path)
        route = {"/": self._page, "/timeline": self._page, "/timeline/data": self._data,
                 "/timeline/records": self._records}.get(url.path)
        if host not in ("127.0.0.1", "localhost") or route is None:
            self.send_error(404)
            return
        if (url.path.startswith("/timeline/")
                and self.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
            self.send_error(403)
            return
        try:
            route(parse_qs(url.query))
        except (BrokenPipeError, ConnectionResetError):
            pass                                  # the page was closed or moved on
        except Exception as exc:  # the page must say so, not hang
            self._send(f"The database could not be read: {type(exc).__name__}", "text/plain", 500)

    def _page(self, _):
        nonce = secrets.token_urlsafe(16)
        html = timeline.PAGE.read_text(encoding="utf-8").replace("__NONCE__", nonce, 2)
        self._send(html, headers={
            "Content-Security-Policy":
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'none'"})

    def _data(self, _):
        body = timeline.data(db.connect)
        if body is None:
            self._send("", code=202)
        else:
            self._send(body, "application/octet-stream", headers={"Content-Encoding": "gzip"})

    def _records(self, q):
        try:
            lo, hi = float(q["from"][0]), float(q["to"][0])
            ids = set(q["kinds"][0].split(","))
            if math.isnan(lo) or math.isnan(hi):
                raise ValueError
        except (KeyError, ValueError):
            self._send("", code=400)
            return
        with db.connect() as conn:
            rows = timeline.records(conn, lo, hi, ids)
        self._send(json.dumps(rows), "application/json")

    def _send(self, body, kind="text/html; charset=utf-8", code=200, headers=None):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)),
                     "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Cross-Origin-Resource-Policy": "same-origin",
                     "Referrer-Policy": "no-referrer", **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def serve(port: int) -> int:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"timeline: http://127.0.0.1:{httpd.server_port}/  (Ctrl-C stops it)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
