"""Record the README's demo GIF from the built playground.

    python playground/build.py
    pip install playwright && playwright install chromium
    python playground/record_demo.py      # needs ffmpeg on PATH

Types an answer into the real page: one citation gets re-pointed, an invented
figure is stripped, and changing "30 days" to "90 days" gets the whole answer
refused. Writes docs/assets/playground-demo.gif. Re-run it when the page's
look changes, so the README never shows an interface that no longer exists.
"""

from __future__ import annotations

import functools
import http.server
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
OUT = HERE.parent / "docs" / "assets" / "playground-demo.gif"
WIDTH, HEIGHT = 1280, 720
TYPING_DELAY_MS = 38


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


def record(video_dir: Path) -> Path:
    handler = functools.partial(_QuietHandler, directory=str(DIST))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            size = {"width": WIDTH, "height": HEIGHT}
            context = browser.new_context(
                viewport=size, record_video_dir=str(video_dir), record_video_size=size
            )
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{server.server_address[1]}/")
            page.wait_for_function("() => window.__playground.lastVerdict() !== null")
            page.fill("#answer", "")
            page.wait_for_timeout(900)
            page.click("#answer")
            page.keyboard.type(
                "Customers can get a refund within 30 days [1]. "
                "Requests above 500 USD need manager approval [1].",
                delay=TYPING_DELAY_MS,
            )
            page.wait_for_timeout(2200)
            page.keyboard.type(
                " Refunds are processed in 2 business days [2].", delay=TYPING_DELAY_MS
            )
            page.wait_for_timeout(2400)
            page.evaluate(
                """() => { const t = document.querySelector('#answer');
                const i = t.value.indexOf('30'); t.focus(); t.setSelectionRange(i, i + 2); }"""
            )
            page.wait_for_timeout(500)
            page.keyboard.type("90", delay=160)
            page.wait_for_timeout(3200)
            verdict = page.evaluate("() => window.__playground.lastVerdict()")
            if verdict["ok"] or verdict["refusal"] != "UNVERIFIABLE_ANSWER":
                raise SystemExit(f"the demo no longer ends in a refusal: {verdict}")
            context.close()
            browser.close()
    finally:
        server.shutdown()
    videos = list(video_dir.glob("*.webm"))
    if len(videos) != 1:
        raise SystemExit(f"expected one recording, found {videos}")
    return videos[0]


def to_gif(video: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("ffmpeg not found on PATH")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    palette = (
        "fps=10,scale=960:-1:flags=lanczos,split[a][b];"
        "[a]palettegen=max_colors=96:stats_mode=diff[p];"
        "[b][p]paletteuse=dither=none:diff_mode=rectangle"
    )
    # -ss skips the first frames, recorded while the page was still loading.
    cmd = [ffmpeg, "-v", "error", "-y", "-ss", "0.8", "-i", str(video)]
    subprocess.run([*cmd, "-vf", palette, "-loop", "0", str(OUT)], check=True)


def main() -> int:
    if not (DIST / "manifest.json").exists():
        raise SystemExit("run `python playground/build.py` first")
    with tempfile.TemporaryDirectory() as tmp:
        to_gif(record(Path(tmp)))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
