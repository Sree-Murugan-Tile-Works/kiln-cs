"use strict";
// The one way the pages talk to the simulation: api(path, body) returns the parsed JSON, or throws an Error
// carrying the server's message.
//
//   normal use (python -m sim.server)  -> an HTTP request to the Flask server
//   static build (GitHub Pages)        -> a message to a web worker that runs the same Python (sim/web_api.py)
//                                         in the browser; the build marks the page with data-build="static"
//                                         and data-worker="<worker file>"
//
// A call with a body is a POST, a call without one is a GET, as everywhere else in the GUI.

function makeApi({ fetchFn, createWorker, onEngineStatus }) {
  let worker = null;
  let nextId = 1;
  const waiting = new Map();                 // call id -> {resolve, reject}

  function failAll(message) {
    for (const entry of waiting.values()) entry.reject(new Error(message));
    waiting.clear();
  }

  function engine() {
    if (worker) return worker;
    worker = createWorker();
    worker.onmessage = (event) => {
      const message = event.data;
      if (message.type === "status") {       // progress text while the engine loads
        if (onEngineStatus) onEngineStatus(message.text, message.ready === true);
        return;
      }
      const entry = waiting.get(message.id);
      if (!entry) return;
      waiting.delete(message.id);
      entry.resolve(message);
    };
    worker.onerror = () => failAll("The simulation engine could not be started in this browser.");
    return worker;
  }

  function viaWorker(method, path, body) {
    return new Promise((resolve, reject) => {
      const id = nextId++;
      waiting.set(id, { resolve, reject });
      engine().postMessage({ id, method, url: path, body: body === undefined ? "" : JSON.stringify(body) });
    });
  }

  async function viaFetch(path, body) {
    const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const response = await fetchFn(path, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  }

  return async function api(path, body) {
    if (!createWorker) return viaFetch(path, body);
    const reply = await viaWorker(body === undefined ? "GET" : "POST", path, body);
    const data = JSON.parse(reply.text);
    if (reply.status >= 400) throw new Error(data.error || `HTTP ${reply.status}`);
    return data;
  };
}

// A banner shown while the engine loads (the first visit downloads the Python runtime).
function showEngineStatus(text, ready) {
  let banner = document.getElementById("engine-status");
  if (ready) {
    if (banner) banner.remove();
    return;
  }
  if (!banner) {
    banner = document.createElement("div");
    banner.id = "engine-status";
    banner.setAttribute("role", "status");
    document.body.appendChild(banner);
  }
  banner.textContent = text;
}

function browserOptions() {
  const page = document.documentElement.dataset;
  if (page.build === "static") {
    return { createWorker: () => new Worker(page.worker, { type: "module" }), onEngineStatus: showEngineStatus };
  }
  return { fetchFn: (path, options) => fetch(path, options) };
}

const api = typeof document === "undefined" ? null : makeApi(browserOptions());

if (typeof module !== "undefined") module.exports = { makeApi };      // lets the tests run it under node
