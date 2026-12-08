# Publishing the simulation (GitHub Pages)

Written 2026-12-03. The simulation runs entirely in the visitor's browser, so a static host is enough: there is no
server, nothing to keep running, and every visitor has their own private simulation.

## How it works

```
 browser                                                   GitHub Pages serves plain files
 +--------------------------------------------------+      site/
 | page (index.html, kiln.html, about.html)         |        index.html  kiln.html  about.html
 |   api.js  --message-->  worker.js                |        static/  app.js api.js nav.js ... worker.js
 |                          Pyodide (Python in WASM) |                 pysrc.zip   (the Python sources)
 |                          sim/web_api.py  <- the   |                 pyodide/    (the Python runtime, 13.5 MB)
 |                          same code Flask uses     |
 |                          timer: tick() every 0.1 s|
 +--------------------------------------------------+
```

- `sim/web_api.py` holds every `/api/...` route. Flask (dev machine) and the browser worker both call it.
- `sim/static/api.js` sends a request over HTTP on the dev machine, or as a message to the worker in the static build
  (the build marks the pages `data-build="static"`).
- `sim/browser_entry.py` builds both simulations without threads; the worker advances them from a timer.
- `tools/build_pages.py` assembles `site/`. `python tools/build_pages.py` then
  `python -m http.server 5003 --directory site` previews it at http://127.0.0.1:5003.
- The Pyodide runtime (official npm package 314.0.8, MPL-2.0) is bundled in `sim/static/pyodide/`; see the note there.

## Branches

| Branch | Purpose |
|---|---|
| `main` | The project's main line; work reaches it through feature branches. |
| `host` | Production. Changes only by a pull request from `main`. A push to `host` publishes the site. |

The separate `showcase` work branch was removed on 2026-12-09 (owner).

Every pull request to `host` runs the whole test suite and a build (`.github/workflows/pages.yml`) but does not publish.
Merging the pull request is the publish step. To roll back, revert the merge on `host`.

## One-time settings (repository Settings, needs an admin)

These cannot be done from the code; GitHub only lets repository admins change them.

1. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
2. **Settings → Environments → github-pages → Deployment branches and tags:** allow the `host` branch. GitHub limits this
   environment to the default branch at first, so without this step the deploy job is refused.
3. **Settings → Branches → add a rule for `host`:** require a pull request before merging, and require the
   "Publish simulation / build" check to pass. This is what makes `host` "production after the PR is handled".
4. Optional: the address will be `https://<organisation>.github.io/kiln-cs/` (for this repository,
   `https://sree-murugan-tile-works.github.io/kiln-cs/`), shown on the workflow run once it has published.

## Updating the live site

1. Get the work into `main`; run `python -m pytest` and preview with the build script.
2. Open a pull request `main` → `host`. Wait for the check to pass.
3. Merge it. The workflow publishes; the run shows the address.

## Things to know

- **First load** downloads the Python runtime (about 13.5 MB), then it is cached by the browser. The page shows a banner
  while it loads. After that, every visitor's simulation runs on their own computer; the whole-kiln page is the heavy one
  and will be slower on a weak machine.
- **Nothing is shared between visitors**, and nothing is stored: reloading the page restarts the simulation.
- The repository is public, so everything in it is visible, including the `project/` documents. The About page was written
  without network addresses or logins on purpose; the documents themselves contain them. Device logins live only in the
  git-ignored `secrets.yaml`.
- The published pages are a snapshot of the code on `host`. The About page is a copy of the design documents and must be
  refreshed when they change.
- The workflow runs the full test suite on Linux. The tests were written and run on Windows, so a first run on Linux may
  show failures that never appeared here; fix them on `main` rather than skipping them.
- Browsers needed: any recent Chrome, Edge, Firefox or Safari with WebAssembly and module workers. Checked so far only in
  headless Chrome on the dev machine, not on the real host and not on the other browsers.
