"""Assemble the playground into ``playground/dist``.

The playground is static files plus the citebound wheel built from this
checkout, so what the page runs is exactly the code in the repository. Run:

    python playground/build.py            # writes playground/dist
    python -m http.server -d playground/dist 8000

Requires the ``build`` package (``pip install build``).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "packages" / "citebound"
HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
STATIC = ("index.html", "style.css", "app.js", "worker.js", "og.png")
SITE = "https://92kareeem.github.io/citebound/"
# No robots.txt: crawlers only read it at the domain root, which a project
# site under /citebound/ does not own. The sitemap is submitted directly.
SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{site}</loc><lastmod>{built}</lastmod></url>
</urlset>
"""


def package_version() -> str:
    text = (PACKAGE / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        raise SystemExit("could not read the package version from pyproject.toml")
    return m.group(1)


def build_wheel(out: Path) -> Path:
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(out), str(PACKAGE)],
        check=True,
    )
    # setuptools leaves a build/ tree inside the package; it is not source.
    shutil.rmtree(PACKAGE / "build", ignore_errors=True)
    wheels = sorted(out.glob("citebound-*.whl"))
    if len(wheels) != 1:
        raise SystemExit(f"expected exactly one wheel in {out}, found {wheels}")
    return wheels[0]


def check_structured_data(page: str) -> None:
    """Fail the build if the JSON-LD is invalid or claims a FAQ the page does
    not show. Search engines drop a broken block silently, and penalise FAQ
    markup that does not match visible text, so nothing else would notice."""
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', page, flags=re.DOTALL
    )
    if not blocks:
        raise SystemExit("index.html has no JSON-LD block")
    visible = {html.unescape(q) for q in re.findall(r"<summary>(.*?)</summary>", page)}
    for block in blocks:
        data = json.loads(block)
        for item in data if isinstance(data, list) else [data]:
            if item.get("@type") != "FAQPage":
                continue
            for question in item["mainEntity"]:
                if question["name"] not in visible:
                    raise SystemExit(f"FAQ markup not shown on the page: {question['name']}")


def write_discovery_files(built: str) -> None:
    """sitemap.xml and llms.txt: what search engines and AI assistants read.
    llms.txt is the repository's own, so the two copies never drift."""
    check_structured_data((DIST / "index.html").read_text(encoding="utf-8"))
    (DIST / "sitemap.xml").write_text(SITEMAP.format(site=SITE, built=built), encoding="utf-8")
    shutil.copyfile(ROOT / "llms.txt", DIST / "llms.txt")


def main() -> int:
    # ignore_errors: a sync client (OneDrive) can hold the directory itself
    # open on Windows; the files inside are still removed, which is what
    # matters, and stale wheels are cleared explicitly below.
    shutil.rmtree(DIST, ignore_errors=True)
    (DIST / "wheels").mkdir(parents=True, exist_ok=True)
    for stale in (DIST / "wheels").glob("*.whl"):
        stale.unlink()

    for name in STATIC:
        shutil.copyfile(HERE / name, DIST / name)

    wheel = build_wheel(DIST / "wheels")
    version = package_version()
    if version not in wheel.name:
        raise SystemExit(f"wheel {wheel.name} does not match pyproject version {version}")

    manifest = {
        "wheel": f"wheels/{wheel.name}",
        "version": version,
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    (DIST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_discovery_files(manifest["built"])
    # GitHub Pages would otherwise run Jekyll over the output.
    (DIST / ".nojekyll").write_text("", encoding="utf-8")

    print(f"playground built: {DIST} (citebound {version}, {wheel.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
