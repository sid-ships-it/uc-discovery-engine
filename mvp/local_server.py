"""Local test server on 127.0.0.1 only:  MOCK_LLM=1 python3 mvp/local_server.py"""
import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "api"))
import _core
PAGE = open(os.path.join(HERE, "index.html"), "rb").read()

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, b, ct):
        self.send_response(code); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"): return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/api/agent": return self._send(200, b'{"ok":true}', "application/json")
        self._send(404, b"not found", "text/plain")
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        code, obj = _core.handle(self.rfile.read(n), self.client_address[0])
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

ThreadingHTTPServer(("127.0.0.1", 8787), H).serve_forever()
