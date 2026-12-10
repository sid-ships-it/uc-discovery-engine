"""Vercel serverless function: POST /api/agent. Logic lives in _core.py."""
import json, os, sys
from http.server import BaseHTTPRequestHandler
sys.path.insert(0, os.path.dirname(__file__))
import _core


class handler(BaseHTTPRequestHandler):
    def log_message(self, *a):   # never log user text
        pass

    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        try:
            m = _core.pick_model() if _core.KEY else None
        except Exception as e:
            m = f"error: {type(e).__name__}"
        self._send(200, {"ok": True, "ai_configured": bool(_core.KEY or _core.GROQ_KEY), "groq": bool(_core.GROQ_KEY), "groq_model": _core._groq.get("name") or None, "groq_last_error": _core._last.get("groq_error") or None, "gemini_model": m, "scenario_today": _core._slots.scenario_label(_core._slots.busy_today())})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        ip = (self.headers.get("x-real-ip") or self.headers.get("x-forwarded-for") or "?").split(",")[0].strip()
        code, obj = _core.handle(self.rfile.read(min(n, 20001)), ip)
        self._send(code, obj)
