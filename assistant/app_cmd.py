"""`app` — the Apply page: live view of the Chrome tab on the left, chat on the right.

Runs ONLY on your Mac (http://127.0.0.1:8787). It is not on the internet: the server listens on
127.0.0.1 only, every request needs the secret link it prints/opens, and requests that don't come from
this Mac's own address are refused. The same rules as the terminal version apply: it never clicks
Submit, never types passwords, never solves CAPTCHAs.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from rich.console import Console

from . import apply_cmd, paths
from .web_ui import Bridge, WebConsole

console = Console()
PAGE = Path(__file__).with_name("app_page.html")
HOST, PORT = "127.0.0.1", 8787
DASHBOARD_ORIGIN = "https://job-dashboard-one-lemon.vercel.app"


BROWSERS = {"Google Chrome", "Safari", "Microsoft Edge", "Brave Browser"}


def move_chat_window(app: str, sc: dict, bridge: Bridge):
    """Move this chat page's browser window to the right third of the screen (done before Chrome opens,
    so it can't grab the automated Chrome by mistake)."""
    if app not in BROWSERS:
        bridge.post("system", "Tip: drag this window to the right side of your screen — Chrome will open on the left.")
        return
    left = int(sc["x"] + sc["w"] * 2 / 3)
    bounds = f'{{{left}, {int(sc["y"])}, {int(sc["x"] + sc["w"])}, {int(sc["y"] + sc["h"])}}}'
    r = subprocess.run(["osascript", "-e", f'tell application "{app}" to set bounds of front window to {bounds}'],
                       capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        bridge.post("system", "I couldn't move this window (macOS may ask you to allow it). "
                              "Drag it to the right side — Chrome will open on the left.")


def serve(open_browser: bool = True):
    token = secrets.token_urlsafe(24)
    bridge = Bridge()
    state = {"thread": None}

    def run_apply(only: str | None):
        apply_cmd.UI = bridge
        apply_cmd.console = WebConsole(bridge)
        bridge.running, bridge.quit_requested = True, False
        bridge.post("system", "Starting… opening Chrome.")
        try:
            apply_cmd.apply(only=only or None)
        except Exception as e:
            bridge.post("error", f"Apply stopped: {type(e).__name__}: {str(e)[:200]}")
        finally:
            bridge.running = False
            bridge.ctx = None
            with bridge.lock:                      # Chrome is closed — don't leave its last picture on screen
                bridge.frame = None
                bridge.frame_id += 1
            bridge.post("system", "Session ended. Press Start to apply again.")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _ok_origin(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return self.client_address[0] == "127.0.0.1" and host in ("127.0.0.1", "localhost")

        def _authed(self, q) -> bool:
            t = self.headers.get("X-Token") or (q.get("t") or [""])[0]
            return self._ok_origin() and secrets.compare_digest(t, token)

        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, default=str).encode())

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/" and self._ok_origin():
                # Same-origin only: other websites can open this page but can't read the secret inside it.
                ref = self.headers.get("Referer") or ""
                only = (q.get("only") or [""])[0][:60]
                # One-click start only when the click came from YOUR dashboard (other sites can't fake this).
                auto = (q.get("go") or [""])[0] == "1" and ref.startswith(DASHBOARD_ORIGIN + "/")
                html = (PAGE.read_text().replace("__TOKEN__", token)
                        .replace("__AUTOSTART__", "true" if auto else "false")
                        .replace("__ONLY__", json.dumps(only))
                        .replace("__DASHBOARD__", json.dumps(DASHBOARD_ORIGIN + "/")))
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if not self._authed(q):
                return self._send(403, b"Open http://127.0.0.1:8787 on this Mac.", "text/plain")
            if u.path == "/api/state":
                n = int((q.get("since") or ["0"])[0])
                return self._json({"events": bridge.since(n), "pending": bridge.pending, "running": bridge.running,
                                   "frame": bridge.frame_id, "has_frame": bridge.frame is not None,
                                   "size": bridge.frame_size})
            if u.path == "/api/frame":
                if not bridge.frame:
                    return self._send(204, b"", "image/jpeg")
                return self._send(200, bridge.frame, "image/jpeg")
            return self._send(404, b"not found", "text/plain")

        def do_POST(self):
            u = urlparse(self.path)
            if not self._authed(parse_qs(u.query)) or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._send(403, b"forbidden", "text/plain")
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20000)) or b"{}")
            except ValueError:
                return self._json({"error": "bad json"}, 400)
            if u.path == "/api/answer":
                bridge.answers.put((int(body.get("qid", 0)), str(body.get("value", ""))[:500]))
                return self._json({"ok": True})
            if u.path == "/api/input":
                if body.get("type") in ("click", "scroll", "move", "text", "key", "back"):
                    bridge.inputs.put(body)
                return self._json({"ok": True})
            if u.path == "/api/start":
                if bridge.running:
                    return self._json({"ok": False, "error": "already running"})
                th = threading.Thread(target=run_apply, args=(str(body.get("only") or "").strip(),), daemon=True)
                state["thread"] = th
                th.start()
                return self._json({"ok": True})
            if u.path == "/api/quit":
                bridge.quit_requested = True
                if bridge.pending and any(c["value"] == "q" for c in bridge.pending["choices"]):
                    bridge.answers.put((bridge.pending["id"], "q"))
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)

    srv = ThreadingHTTPServer((HOST, PORT), H)
    url = f"http://{HOST}:{PORT}/"
    console.print(f"[bold]Apply page is running[/] (only on this Mac): {url}" +
                  ("\nKeep this terminal open. Press Ctrl+C here to stop it." if open_browser else ""))
    if open_browser:
        subprocess.run(["open", url], check=False)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        console.print("\nStopped the Apply page.")
    finally:
        srv.server_close()
