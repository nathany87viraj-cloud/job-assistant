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
            self.pending = {"id": qid, "text": humanize_ask(text), "choices": [{"label": l, "value": v} for l, v in choices],
                            "free_text": free_text}
        self.post("ask", humanize_ask(text), qid=qid, choices=self.pending["choices"])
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


# ---------------------------------------------------------------- plain-English chat
# The terminal shows everything; the chat shows only what you need, in plain words.
DROP = [r"^Files:", r"^Answers I'll use", r"^Drafted answers", r"^Optional fields left blank", r"^Remembered your choice",
        r"I fill each form", r"job\(s\) on hold", r"Dashboard ticks not read", r"^→ (Answer the demographic|Fill the required)",
        r"^[✓+] .+ — .+: (already correct|fixed)", r"^\+ Added ", r"^📄 Updated", r"^🌐 Dashboard", r"Workday step: Sign In",
        r"^\d+ job\(s\) left out", r"from your dashboard —", r"I couldn't see any questions on this page"]
FLAGS = {"USA": "🇺🇸 USA", "UK": "🇬🇧 UK", "Singapore": "🇸🇬 Singapore", "India": "🇮🇳 India", "Dubai": "🇦🇪 UAE"}


def _nice_date(s: str) -> str:
    from datetime import datetime
    try:
        return datetime.strptime(s.strip(), "%m/%d/%y").strftime("%b %-d")
    except ValueError:
        return s


def humanize(text: str, kind: str) -> tuple[str, str] | None:
    t = text.strip()
    if not t or any(re.search(d, t) for d in DROP):
        return None
    m = re.match(r"\[(\d+)/(\d+)\]\s*(.+?)\s+—\s+(.+)", t)                      # job header
    if m:
        return f"Job {m[1]} of {m[2]}\n{re.sub(r'\s*\(.*?\)', '', m[3])} — {m[4]}", "job"
    m = re.match(r"Country: (\w+).*?Deadline: ([^·]+)", t)
    if m:
        dl = m[2].strip()
        return f"{FLAGS.get(m[1], m[1])} · " + ("no deadline listed" if "not listed" in dl else f"closes {_nice_date(dl)}"), "bot"
    if t.startswith("This portal needs an account"):
        return "New site for you — you'll create an account at the sign-in page.", "bot"
    if "Sign-in page for" in t:
        return "Sign in here (or create an account with vnathany@iu.edu). I never type passwords.", "warn"
    if t.startswith("Sign in — or click Create Account"):
        return None
    m = re.match(r"Workday step: (?:current )?step (\d+) of (\d+)\s*(.*)", t, re.S)
    if m:
        return f"Step {m[1]} of {m[2]}" + (f" · {m[3].strip()}" if m[3].strip() else ""), "system"
    if t.startswith("Workday step:"):
        return t.replace("Workday step:", "Step:").strip(), "system"
    m = re.match(r"✓ Filled (\d+) field", t)
    if m:
        return f"✓ Filled in {m[1]} fields", "success"
    m = re.match(r"✓ Uploaded (.+?) \(", t)
    if m:
        return f"✓ Attached your {m[1]}", "success"
    if t.startswith("✓ Skills"):
        return "✓ Added your skills", "success"
    if t.startswith("! Skills not found"):
        return None
    if "Required fields I couldn't confidently fill" in t:
        return "Please fill these in:", "warn"
    if t.startswith("– "):
        return "• " + re.sub(r"\*$", "", t[2:].strip()), "warn"
    if t.startswith("• Consent/terms boxes"):
        return "Tick the terms / consent boxes yourself.", "warn"
    if t.startswith("• Demographic questions"):
        return "Answer the personal questions (like pronouns) yourself.", "warn"
    if t.startswith("• There's a human-check") or "CAPTCHA" in t:
        return "There's a \"are you human?\" check — please complete it.", "warn"
    if t.startswith("→ Review Work Experience"):
        return "Check your work history and education look right.", "bot"
    m = re.search(r"Field of Study NOT set", t)
    if m:
        return "Please set Field of Study to Finance.", "warn"
    if t.startswith("!") or t.startswith("⚠"):
        return re.sub(r"^[!⚠]\s*", "", t), "warn"
    m = re.match(r"Workday didn't move to the next page\.?\s*(?:It says:)?\s*(.*)", t, re.S)
    if m:
        errs = re.sub(r"Error-", "", m[1]).strip()
        return "Workday wants something fixed" + (f":\n{errs[:300]}" if errs else "."), "warn"
    if "Stopped before the final Submit" in t:
        return "All filled in. Review the page, then click Submit yourself.", "success"
    if "It looks like you've already submitted" in t:
        return "Looks like this one's already submitted.", "bot"
    m = re.match(r"✓ Marked Submitted", t)
    if m:
        return "🎉 Submitted — I've updated your tracker.", "success"
    if t.startswith("Left as Prepared"):
        return "No problem — it stays in your queue.", "bot"
    if t.startswith("Skipped for now"):
        return "Skipped — it stays in your queue.", "system"
    if t.startswith("Stopping for today"):
        return "Stopping for today.", "system"
    m = re.match(r"(\d+) application\(s\) marked Submitted", t)
    if m:
        return f"Done — {m[1]} submitted this session.", "success"
    if t == "Done":
        return None
    if t.startswith("Something went wrong on this job"):
        return "Something went wrong on this job. It stays in your queue — you can finish it by hand in Chrome.", "error"
    if t.startswith("This looks like Workday's page after submitting"):
        return "Looks submitted ✓", "success"
    return t, kind


ASK = [(r"Chrome is showing this job's posting", "Here's the job posting. Ready to start?"),
       (r"^Do that in the browser", "Do those in Chrome, then tap Continue — I'll go to the next page."),
       (r"Fix what's highlighted", "Fix the highlighted fields, click Save and Continue yourself, then tap Continue."),
       (r"Move to the next page yourself", "I can't find the next-page button — move on yourself, then tap Continue."),
       (r"After you've clicked Submit", "Tap below once you've submitted (or decided not to)."),
       (r"Complete it in the browser", "Complete the check in Chrome, then tap Continue."),
       (r"once you're signed in", "Tap Continue once you're signed in and see the application."),
       (r"go to the next job", "Tap Continue for the next job."),
       (r"^Take it off your list", "This posting looks closed. Take it off your list?")]


def humanize_ask(text: str) -> str:
    for rx, nice in ASK:
        if re.search(rx, text):
            return nice
    return text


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
        text = re.sub(r"^ {1,6}", "", text, flags=re.M)
        nice = humanize(re.sub(r"\n\s*", "\n", text), kind)
        if nice:
            self.b.post(nice[1], nice[0])
        self.b.grab_frame()

    def rule(self, title="", **kw):
        text, _ = self._plain(title)
        nice = humanize(text, "job")
        if nice:
            self.b.post(nice[1], nice[0])
        self.b.grab_frame()


def choices_for(prompt: str) -> tuple[str, list[tuple[str, str]]]:
    """Turn a terminal prompt into a chat question with buttons."""
    p = re.sub(r"\s+", " ", prompt).strip()
    if "Take it off your list" in p:
        return "This posting looks closed. Take it off your list?", [("Yes — remove it", "y"), ("Keep it", "n")]
    if "as created on the Accounts tab" in p:
        return "Did you just make an account on this site? (So I remember next time.)", [("Yes", "y"), ("No", "n")]
    if re.search(r"\[Y/n\]", p):
        return re.sub(r"\s*\[Y/n\]:?\s*$", "", p), [("Yes", "y"), ("No", "n")]
    if "confirmation message" in p:
        return ("Did you click Submit AND see the company's confirmation message?",
                [("Yes — I submitted it", "submitted"), ("No — keep it for later", "no")])
    if "close the Chrome window" in p:
        return "All done. Close the Chrome window? (Finish anything you're doing in it first.)", [("Close Chrome", "")]
    return p.lstrip("👉 ").strip(), [("Continue", ""), ("Skip this job", "s"), ("Quit for today", "q")]
