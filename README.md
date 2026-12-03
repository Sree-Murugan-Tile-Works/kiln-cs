# kiln-cs - Kiln Control System

Control of the combustion-air fan on an industrial kiln (a control daemon and a web dashboard), plus a simulation of the
exhaust duct, chimney and the whole kiln for trying the control before anything is changed on site.

- `fan-ctrl/` - the control daemon (reads the PLC, computes flow, controls the fan speed, logs).
- `dashboard/` - the Flask dashboard for live readings and configuration.
- `sim/` - the simulation. Run it locally with `python -m sim.server` and open http://127.0.0.1:5002.
- `project/` - design documents. `project/publishing.md` explains the browser-only build of the simulation.

## Try the simulation in a browser, nothing to install

The simulation also runs entirely in the visitor's browser (Python compiled to WebAssembly), published with GitHub Pages
from the `host` branch. Once the one-time settings in `project/publishing.md` are done, the address is
https://sree-murugan-tile-works.github.io/kiln-cs/

## Branches

- `showcase` - where the work and development happen.
- `host` - production; changes only by a pull request from `showcase`. Merging it publishes the site.
- `main` - the project's main line.

See `.claude/CLAUDE.md` for the project overview and `TODO.md` for open tasks.
