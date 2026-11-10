"""A local stand-in for the Gemini API, used by tests that exercise the real SDK.

Nothing here reaches Google, so these tests cost no quota. They prove what the SDK
sends and how each failure surfaces. They do not prove the live API accepts it:
that is what scripts/gemini_smoke_test.py is for.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def interaction_body(text: str) -> dict:
    return {
        "id": "mock-interaction",
        "status": "completed",
        "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
    }


class MockGemini:
    """responses is a queue of (status, body or None, delay seconds)."""

    def __init__(self):
        self.requests: list[dict] = []
        self.responses: list[tuple[int, dict | str | None, float]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                outer.requests.append({"path": self.path, "method": "GET", "headers": {}, "body": None})
                body = json.dumps({"name": "models/gemini-3.6-flash", "displayName": "Gemini 3.6 Flash"}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("content-length", 0))
                raw = self.rfile.read(length)
                outer.requests.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(raw) if raw else None,
                })
                status, body, delay = outer.responses.pop(0) if outer.responses else (500, None, 0)
                if delay:
                    threading.Event().wait(delay)
                payload = body if isinstance(body, str) else json.dumps(body or {})
                encoded = payload.encode()
                try:
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(encoded)))
                    self.end_headers()
                    self.wfile.write(encoded)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
