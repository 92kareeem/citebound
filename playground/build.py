"""Assemble the playground into ``playground/dist``.

The playground is static files plus the citebound TypeScript package
(packages/citebound-js) built from this checkout, so what the page runs is
exactly the code in the repository. Its verdicts are identical to the Python
package's: CI replays every Python verdict against it, and
test_playground.py compares the two again in a real browser. Run:

    python playground/build.py            # writes playground/dist
    python -m http.server -d playground/dist 8000

Requires Node.js 18 or later and npm.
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
JS_PACKAGE = ROOT / "packages" / "citebound-js"
# The command line is Node-only; the page needs the library modules alone.
NODE_ONLY = {"cli.js", "bin.js"}
HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
STATIC = ("index.html", "style.css", "app.js", "worker.js", "icon.svg", "og.png")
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


def js_package_version() -> str:
    return json.loads((JS_PACKAGE / "package.json").read_text(encoding="utf-8"))["version"]


def build_js(out: Path) -> None:
    """Build citebound-js and copy its ES modules (no CLI) into ``out``."""
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm not found: the playground needs Node.js 18 or later")
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=JS_PACKAGE, check=True)
    subprocess.run([npm, "run", "build"], cwd=JS_PACKAGE, check=True)
    esm = JS_PACKAGE / "dist" / "esm"
    modules = sorted(esm.glob("*.js"))
    if not any(m.name == "index.js" for m in modules):
        raise SystemExit(f"citebound-js build produced no index.js in {esm}")
    out.mkdir(parents=True, exist_ok=True)
    for module in modules:
        if module.name not in NODE_ONLY:
            shutil.copyfile(module, out / module.name)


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
    # matters, and stale modules are cleared explicitly below.
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir(parents=True, exist_ok=True)
    for stale in (DIST / "lib").glob("*.js"):
        stale.unlink()

    for name in STATIC:
        shutil.copyfile(HERE / name, DIST / name)

    build_js(DIST / "lib")
    manifest = {
        "module": "lib/index.js",
        "version": js_package_version(),
        "python_version": package_version(),
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }
    (DIST / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_discovery_files(manifest["built"])
    # GitHub Pages would otherwise run Jekyll over the output.
    (DIST / ".nojekyll").write_text("", encoding="utf-8")

    print(
        f"playground built: {DIST} (citebound-js {manifest['version']}, "
        f"verdicts checked against citebound {manifest['python_version']})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
