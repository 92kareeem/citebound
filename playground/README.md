# Browser playground

The static site at <https://92kareeem.github.io/citebound/>. It runs the
`citebound` TypeScript package ([`packages/citebound-js`](../packages/citebound-js))
built from this checkout. Its verdicts are identical to the Python package's:
CI replays every Python verdict against it, and the browser test below
compares the two again. The page makes no request to another origin, and
nothing a visitor types leaves their tab.

```bash
pip install playwright && playwright install chromium
python playground/build.py              # -> playground/dist (needs Node.js 18+)
python playground/test_playground.py    # end-to-end check in headless Chromium
python -m http.server -d playground/dist 8000
```

- `index.html`, `style.css`, `app.js`: the page. No framework, no bundler.
- `worker.js`: a module Web Worker that imports the library and runs `verify()`.
- `build.py`: copies the static files, builds `citebound-js` and copies its ES
  modules into `dist/lib/`, writes `manifest.json`.
- `record_demo.py`: records the README's demo GIF from the built page
  (`docs/assets/playground-demo.gif`; needs ffmpeg). Re-run it when the page's
  look changes.
- `test_playground.py`: what CI runs on every pull request that touches the
  playground or either package (`.github/workflows/pages.yml`). It loads every
  example, edits the inputs, round-trips a share link, asserts that the page's
  JSON equals the Python package's `Verdict.to_dict()` for the same input, and
  that no request leaves the page's origin.

`dist/` is a build output and is not committed.
