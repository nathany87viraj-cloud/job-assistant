"""Render demo.html frame by frame (deterministic) — or just a few check frames."""
import base64, sys, os
from pathlib import Path
from playwright.sync_api import sync_playwright
HERE = Path(__file__).parent
FPS = 30
times = [float(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else None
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
        n = int(p.evaluate("DURATION") * FPS)
        for i in range(n):
            p.evaluate(f"render({i / FPS})")
            (out / f"f{i:05d}.png").write_bytes(shot())
            if i % 300 == 0: print(f"{i}/{n}", flush=True)
    b.close()
