// Bootstrap: load the model, build the scene, wire the views and panels together.
import * as THREE from 'three';
import { dirToScene } from './coords.js';
import { bindDisplayOptions, buildPanels, showBanner } from './panels.js';
import { frameBox, Viewport } from './viewport.js';
import { World } from './world.js';

const PRESETS = {   // camera direction in SPEC axes (Z up); converted to scene space when used
  Iso: [1, -1, 0.7], Front: [0, -1, 0], Back: [0, 1, 0], Left: [-1, 0, 0], Right: [1, 0, 0],
  Top: [0, 0, 1], Bottom: [0, 0, -1],
};

window.addEventListener('error', (e) => { document.body.dataset.error = `${e.message} (${e.filename}:${e.lineno})`; });
window.addEventListener('unhandledrejection', (e) => { document.body.dataset.error = String(e.reason); });

const world = new World();
const viewport = new Viewport(document.getElementById('gl'), world);
const mainView = viewport.addView({
  id: 'main', el: document.getElementById('view-main'),
  camera: new THREE.PerspectiveCamera(40, 1, 0.05, 500),
});

function setPreset(name) {
  const dir = dirToScene(PRESETS[name]);
  if (name === 'Top') dir.z += 1e-4;        // keep OrbitControls away from its pole
  if (name === 'Bottom') dir.z += 1e-4;
  const up = name === 'Top' ? new THREE.Vector3(0, 0, -1) : name === 'Bottom' ? new THREE.Vector3(0, 0, 1) : undefined;
  frameBox(mainView, world.box(), dir, up);
}

function focusPart(id) {
  const dir = mainView.camera.position.clone().sub(mainView.controls.target);
  frameBox(mainView, world.box(id), dir.lengthSq() ? dir : dirToScene(PRESETS.Iso));
}

async function loadModel() {
  const response = await fetch('/api/model');
  const model = await response.json();
  if (!response.ok) { showBanner(`Spec error: ${model.error}`); return false; }
  showBanner('');
  world.setModel(model);
  document.getElementById('model-name').textContent = model.name;
  buildPanels(world, { onFocus: focusPart });
  bindDisplayOptions(world);
  return true;
}

function buildToolbar() {
  const holder = document.getElementById('view-buttons');
  for (const name of Object.keys(PRESETS)) {
    const button = Object.assign(document.createElement('button'), { textContent: name });
    button.addEventListener('click', () => setPreset(name));
    holder.append(button);
  }
  document.getElementById('btn-fit').addEventListener('click', () => setPreset('Iso'));
}

buildToolbar();
if (await loadModel()) setPreset('Iso');
window.duct = { world, viewport, mainView, setPreset, focusPart };  // handy in the browser console
document.body.dataset.ready = 'yes';  // lets the browser smoke test know the page loaded
