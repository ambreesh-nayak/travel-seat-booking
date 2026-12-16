"""Local browser tier; forwards only documented API paths to a fixed upstream."""
import http.client
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/react.js": ("vendor/react.production.min.js", "text/javascript; charset=utf-8"),
          "/react-dom.js": ("vendor/react-dom.production.min.js", "text/javascript; charset=utf-8")}
BASE = Path(__file__).with_name("web")
READ = re.compile(r"/api/(?:schema|health|records|records/[1-9][0-9]{0,8}/history)")
WRITE = re.compile(r"/api/records(?:/[1-9][0-9]{0,8}/action)?")


class Web(BaseHTTPRequestHandler):
    server_version = "PlatformLabWeb"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(6)

    def log_message(self, fmt, *args):
        pass

    def reply(self, status, data, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def approved_host(self):
        return re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?", self.headers.get("Host", ""))

    def process(self):
        if self.command == "GET" and self.path == "/healthz":
            self.reply(200, b'{"status":"ok"}', "application/json")
            return
        if not self.approved_host():
            self.reply(403, b'{"error":"Loopback host required"}', "application/json")
            return
        if self.command == "GET" and self.path in STATIC:
            name, kind = STATIC[self.path]
            self.reply(200, (BASE / name).read_bytes(), kind)
            return
        route = READ if self.command == "GET" else WRITE
        if not route.fullmatch(self.path):
            self.reply(404, b'{"error":"Resource not found"}', "application/json")
            return
        req_headers = {}
        data = None
        if self.command == "POST":
            origin = self.headers.get("Origin")
            secure_origin = "https://" + self.headers.get("Host", "")
            loopback_origin = "http://" + self.headers.get("Host", "")
            allowed = {secure_origin}
            if self.headers.get("Host", "").startswith(("127.0.0.1:", "localhost:")):
                allowed.add(loopback_origin)
            if origin and origin not in allowed:
                self.reply(403, b'{"error":"Cross-origin write refused"}', "application/json")
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415, b'{"error":"JSON body required"}', "application/json")
                return
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or len(length) > 4 or not 1 <= int(length) <= 4096:
                self.reply(413, b'{"error":"Invalid body length"}', "application/json")
                return
            try:
                data = self.rfile.read(int(length))
            except TimeoutError:
                self.reply(408, b'{"error":"Incomplete body"}', "application/json")
                return
            req_headers["Content-Type"] = "application/json"
        link = http.client.HTTPConnection(os.getenv("UPSTREAM_HOST", "127.0.0.1"),
                                          int(os.getenv("UPSTREAM_PORT", "8090")), timeout=5)
        try:
            link.request(self.command, self.path, data, req_headers)
            resp = link.getresponse()
            result = resp.read(1_048_577)
            if len(result) > 1_048_576:
                raise http.client.HTTPException("Upstream response too large")
        except (OSError, http.client.HTTPException):
            self.reply(503, b'{"error":"Internal API unavailable"}', "application/json")
        else:
            self.reply(resp.status, result, "application/json")
        finally:
            link.close()

    do_GET = process
    do_POST = process


if __name__ == "__main__":
    with ThreadingHTTPServer((os.getenv("WEB_HOST", "127.0.0.1"),
                              int(os.getenv("WEB_PORT", "8080"))), Web) as app:
        app.serve_forever()
