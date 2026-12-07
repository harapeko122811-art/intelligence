"""Serve webapp/ locally for development and UI tests.

Static files come from webapp/. POST /api {name, args} runs pcbi.webapi in this CPython process,
so the UI can be exercised without Pyodide: open the page with
``window.PCBI_TEST_API = "/api"`` set before app.js runs (the UI tests do this with an init script).

    python scripts/serve_webapp.py [port]
"""
from __future__ import annotations

import json
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pcbi import webapi  # noqa: E402

WEB = ROOT / "webapp"
_lock = threading.Lock()
_ready = False


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def do_POST(self):
        global _ready
        if self.path != "/api":
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        name, args = body.get("name"), body.get("args") or []
        try:
            with _lock:  # the engine is single-threaded, like the browser worker
                if name == "init":  # same path as the browser: rebuild SQLite from the JSON export
                    import tempfile
                    name, args = "init_json", [str(WEB / "pcbi_db.json"), tempfile.mktemp(suffix=".sqlite")]
                    _ready = True
                out = {"result": json.loads(webapi.call(name, json.dumps(args)))}
        except Exception as e:  # reported to the UI, which shows it
            out = {"error": f"{type(e).__name__}: {e}"}
        data = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(port: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(WEB)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    s = serve(p)
    print(f"http://127.0.0.1:{p}/  (set window.PCBI_TEST_API='/api' to use the local engine)")
    threading.Event().wait()
