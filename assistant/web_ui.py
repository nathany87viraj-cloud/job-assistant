"""Bridge between `apply` and the local Apply page (./jobs app).

`apply` normally talks to you in the terminal. When the Apply page is running, the same messages and
questions go to the page's chat instead, and the page shows a live picture of the Chrome tab.

Everything that touches the browser happens on apply's own thread (Playwright requires that):
the web server only drops your clicks/answers into queues, and apply picks them up while it waits for you.
"""
from __future__ import annotations

import base64
import queue
import re
import threading
import time

from rich.text import Text

FRAME_EVERY = 0.7          # seconds between live-view pictures while waiting for you
SPECIAL_KEYS = {"Enter", "Backspace", "Tab", "Escape", "Delete", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
                "Home", "End", "PageUp", "PageDown"}


class Bridge:
    def __init__(self):
        self.lock = threading.Lock()
        self.events: list[dict] = []
        self.pending: dict | None = None          # the question waiting for you
        self.answers: "queue.Queue[tuple[int, str]]" = queue.Queue()
        self.inputs: "queue.Queue[dict]" = queue.Queue()
        self.frame: bytes | None = None
        self.frame_id = 0
        self.frame_size = (1280, 800)
        self.last_frame = 0.0
        self.ctx = None                            # Playwright browser context (set by apply)
        self.running = False
        self.quit_requested = False
        self._qid = 0
        self.live_view = False                     # pictures of Chrome in the page (off: Chrome sits beside the chat)
        self.screen = None                         # {w, h, x, y} of your screen, from the page

    # ---------------------------------------------------------------- messages
    def post(self, kind: str, text: str, **extra):
        with self.lock:
            self.events.append({"id": len(self.events) + 1, "kind": kind, "text": text, "t": time.time(), **extra})

    def since(self, n: int) -> list[dict]:
        with self.lock:
            return self.events[n:]

    # ---------------------------------------------------------------- browser
    def page(self):
        try:
            pages = [p for p in (self.ctx.pages if self.ctx else []) if not p.is_closed()]
            return pages[-1] if pages else None
        except Exception:
            return None

    def grab_frame(self, force: bool = False):
        """Take a picture of the current tab (apply's thread only)."""
        if not self.live_view:
            return
        if not force and time.time() - self.last_frame < FRAME_EVERY:
            return
        self.last_frame = time.time()
        p = self.page()
        if not p:
            return
        try:
            # Chrome's own screenshot call: ~0.1 s (Playwright's waits for fonts and can take seconds).
            if getattr(self, "_cdp_page", None) is not p:
                self._cdp = self.ctx.new_cdp_session(p)
                self._cdp_page = p
            img = base64.b64decode(self._cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 60})["data"])
            w, h = p.evaluate("() => [window.innerWidth, window.innerHeight]")
            with self.lock:
                self.frame, self.frame_size = img, (w, h)
                self.frame_id += 1
        except Exception:
            pass

    def _do_input(self, ev: dict):
        p = self.page()
        if not p:
            return
        w, h = self.frame_size
        try:
            if ev["type"] in ("click", "scroll", "move"):
                x, y = float(ev.get("x", 0)) * w, float(ev.get("y", 0)) * h
                p.mouse.move(x, y)
                if ev["type"] == "click":
                    p.mouse.click(x, y)
                elif ev["type"] == "scroll":
                    p.mouse.wheel(float(ev.get("dx", 0)), float(ev.get("dy", 0)))
            elif ev["type"] in ("text", "key"):
                # Passwords never go through this page — type those in the real Chrome window.
                if p.evaluate("() => (document.activeElement && document.activeElement.type) === 'password'"):
                    self.post("warn", "That's a password box — please type passwords in the real Chrome window, "
                                      "not here. (I never handle passwords.)")
                    return
                if ev["type"] == "text":
                    p.keyboard.type(str(ev.get("text", ""))[:500], delay=10)
                elif ev.get("key") in SPECIAL_KEYS:
                    p.keyboard.press(ev["key"])
            elif ev["type"] == "back":
                p.go_back(timeout=10000)
            self.last_frame = 0                    # show the result straight away
        except Exception:
            pass

    def pump(self, seconds: float = 0.12):
        """Handle your clicks/typing and refresh the live view. Called repeatedly while apply waits."""
        while True:
            try:
                ev = self.inputs.get_nowait()
            except queue.Empty:
                break
            self._do_input(ev)
        self.grab_frame()
        p = self.page()
        try:
            if p:
                p.wait_for_timeout(int(seconds * 1000))
            else:
                time.sleep(seconds)
        except Exception:
            time.sleep(seconds)

    def attach_panel(self, ctx, page):
        """Dock the chat inside every Chrome tab (right side). It talks to us through a Playwright binding,
        so it works on any job site (no network calls, nothing the site can block or read)."""
        from pathlib import Path

        def handler(source, msg):
            msg = msg or {}
            op = msg.get("op")
            if op == "state":
                with self.lock:
                    total = len(self.events)
                    since = int(msg.get("since", -1))
                    start = max(0, total - 60) if since < 0 else since
                    return {"start": start, "events": self.events[start:], "pending": self.pending,
                            "running": self.running}
            if op == "answer":
                self.answers.put((int(msg.get("qid", 0)), str(msg.get("value", ""))[:500]))
                return True
            return False

        js = (Path(__file__).with_name("panel.js")).read_text()
        ctx.expose_binding("__jaBridge", handler)
        ctx.add_init_script(script=js)
        try:
            page.evaluate(js)                      # the tab that's already open
        except Exception:
            pass

    def arrange_chrome(self, page):
        """Put the automated Chrome on the left two-thirds of the screen (the chat sits on the right third)."""
        if not self.screen:
            return
        try:
            sc = self.screen
            cdp = self.ctx.new_cdp_session(page)
            wid = cdp.send("Browser.getWindowForTarget")["windowId"]
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "normal"}})
            cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {
                "left": int(sc["x"]), "top": int(sc["y"]), "width": int(sc["w"] * 2 / 3), "height": int(sc["h"])}})
            cdp.detach()
        except Exception:
            pass

    # ---------------------------------------------------------------- questions
    def ask(self, text: str, choices: list[tuple[str, str]], free_text: bool = False) -> str:
        """Show a question with buttons in the chat and wait (keeping the live view going) for your answer."""
        if self.quit_requested and any(v == "q" for _, v in choices):
            self.quit_requested = False
            return "q"
        with self.lock:
            self._qid += 1
            qid = self._qid
            self.pending = {"id": qid, "text": text, "choices": [{"label": l, "value": v} for l, v in choices],
                            "free_text": free_text}
        self.post("ask", text, qid=qid, choices=self.pending["choices"])
        self.grab_frame(force=True)
        while True:
            try:
                got_qid, value = self.answers.get_nowait()
            except queue.Empty:
                self.pump()
                continue
            if got_qid == qid:
                label = next((c["label"] for c in self.pending["choices"] if c["value"] == value), value) or "Continue"
                with self.lock:
                    self.pending = None
                self.post("you", label)
                return value


class WebConsole:
    """Stands in for rich's Console inside apply: every print becomes a chat message."""
    width = 100

    def __init__(self, bridge: Bridge):
        self.b = bridge

    @staticmethod
    def _plain(obj) -> tuple[str, str]:
        s = str(obj)
        kind = "bot"
        if re.search(r"\[(bold )?red\]", s):
            kind = "error"
        elif re.search(r"\[(bold )?yellow\]", s):
            kind = "warn"
        elif re.search(r"\[(bold )?green\]", s):
            kind = "success"
        try:
            s = Text.from_markup(s).plain
        except Exception:
            s = re.sub(r"\[/?[a-z ]+\]", "", s)
        return s.strip("\n"), kind

    def print(self, *objs, **kw):
        if not objs:
            return
        text, kind = self._plain(" ".join(str(o) for o in objs))
        if text.strip():
            self.b.post(kind, re.sub(r"^ {1,6}", "", text, flags=re.M))
        self.b.grab_frame()

    def rule(self, title="", **kw):
        text, _ = self._plain(title)
        self.b.post("job", text)
        self.b.grab_frame()


def choices_for(prompt: str) -> tuple[str, list[tuple[str, str]]]:
    """Turn a terminal prompt into a chat question with buttons."""
    p = re.sub(r"\s+", " ", prompt).strip()
    if re.search(r"\[Y/n\]", p):
        return re.sub(r"\s*\[Y/n\]:?\s*$", "", p), [("Yes", "y"), ("No", "n")]
    if "confirmation message" in p:
        return ("Did you click Submit AND see the company's confirmation message?",
                [("Yes — I submitted it", "submitted"), ("No — keep it for later", "no")])
    if "close the Chrome window" in p:
        return "All done. Close the Chrome window? (Finish anything you're doing in it first.)", [("Close Chrome", "")]
    return p.lstrip("👉 ").strip(), [("Continue", ""), ("Skip this job", "s"), ("Quit for today", "q")]
