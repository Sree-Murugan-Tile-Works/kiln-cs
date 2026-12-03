// Web worker for the browser-only build (GitHub Pages). It loads the bundled Pyodide runtime, unpacks the Python
// sources (pysrc.zip, made by tools/build_pages.py) and then answers the page's api() calls with the same code the
// Flask server uses (sim/web_api.py). A timer advances both simulations by the real time that has passed, which is
// what the server's background threads do on the dev machine.
//
// Messages in:  {id, method, url, body}            (body is JSON text, or "" for none)
// Messages out: {id, status, text}                 the reply to one call
//               {type: "status", text, ready}      progress while loading; ready=true when the engine is up

import { loadPyodide } from "./pyodide/pyodide.mjs";

const TICK_MS = 100;            // how often the simulations are advanced
const MAX_TICK_S = 2;           // after a stall (hidden tab, slow machine) do not try to catch up

let api = null;                 // the Python SimApi once loaded
let failure = null;             // message if loading failed
let waiting = [];               // calls that arrived while loading

const status = (text, ready = false) => self.postMessage({ type: "status", text, ready });

function reply(call) {
  if (failure) {
    self.postMessage({ id: call.id, status: 500, text: JSON.stringify({ error: failure }) });
    return;
  }
  const result = api.handle_json(call.method, call.url, call.body);       // a Python (status, json text) tuple
  const [code, text] = result.toJs();
  result.destroy();
  self.postMessage({ id: call.id, status: code, text });
}

self.onmessage = (event) => {
  if (api || failure) reply(event.data);
  else waiting.push(event.data);
};

async function start() {
  status("Loading the simulation engine. The first visit downloads about 13 MB…");
  const pyodide = await loadPyodide({ indexURL: new URL("./pyodide/", import.meta.url).href });
  status("Loading the simulation code…");
  const source = await fetch(new URL("./pysrc.zip", import.meta.url));
  if (!source.ok) throw new Error(`pysrc.zip: ${source.status}`);
  pyodide.unpackArchive(await source.arrayBuffer(), "zip", { extractDir: "/app" });
  pyodide.runPython("import sys\nsys.path.insert(0, '/app')");
  api = pyodide.runPython("from sim.browser_entry import create_api\ncreate_api()");
}

start().then(() => {
  status("", true);
  for (const call of waiting) reply(call);
  waiting = [];
  let last = performance.now();
  setInterval(() => {
    const now = performance.now();
    api.tick(Math.min((now - last) / 1000, MAX_TICK_S));
    last = now;
  }, TICK_MS);
}).catch((error) => {
  failure = `The simulation engine failed to load: ${error.message}`;
  status(failure);
  for (const call of waiting) reply(call);
  waiting = [];
});
