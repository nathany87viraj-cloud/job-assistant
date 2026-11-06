"""Render demo.html frame by frame (deterministic) — or just a few check frames."""
import base64, sys, os
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).parent
FPS = 30
# --short: a ~40 s cut — the same scenes, trimmed and sped up. Each part: (start, end, speed) on the full timeline.
SHORT = [(0, 3.2, 1), (4.7, 11.6, 1.55), (12.4, 24.8, 1.5), (26.8, 52.4, 1.75), (57.9, 63.6, 1.4), (63.9, 69, 1)]
short = "--short" in sys.argv
args = [a for a in sys.argv[1:] if a != "--short"]
times = [float(x) for x in args] if args else None
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    p = ctx.new_page(); p.goto((HERE / "demo.html").as_uri()); p.wait_for_timeout(2500)   # fonts
    cdp = ctx.new_cdp_session(p)
    shot = lambda: base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "png"})["data"])
    if times:
        for t in times:
            p.evaluate(f"render({t})"); (HERE / f"check_{t:05.1f}.png").write_bytes(shot())
    else:
        out = HERE / "frames"; out.mkdir(exist_ok=True)
        if short:
            plan = []
            for a, b_end, sp in SHORT:
                k = int(round((b_end - a) / sp * FPS))
                plan += [a + j / FPS * sp for j in range(k)]
        else:
            plan = [i / FPS for i in range(int(p.evaluate("DURATION") * FPS))]
        n = len(plan)
        print(f"{n} frames = {n / FPS:.1f}s", flush=True)
        for i, tl in enumerate(plan):
            p.evaluate(f"render({tl})")
            (out / f"f{i:05d}.png").write_bytes(shot())
            if i % 300 == 0: print(f"{i}/{n}", flush=True)
    b.close()
