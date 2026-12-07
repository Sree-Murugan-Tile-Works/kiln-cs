// Bootstrap: load the model, build the scene, wire the views and panels together.
import * as THREE from 'three';
import { dirToScene } from './coords.js';
import { on } from './bus.js';
import { connectEvents } from './events.js';
import { bindDisplayOptions, bindMeasurePanel, bindSelectionPanel, buildPanels, refreshHistory, showBanner, showToast } from './panels.js';
import { ChatPanel, describeView } from './chat.js';
import { DimensionLayer } from './dims.js';
import { InsideMode } from './inside.js';
import { initLayout } from './layout.js';
import { MeasureTool } from './measure.js';
import { ScanLayer, scanElements } from './scan.js';
import { SectionTool } from './section.js';
import { Selector } from './select.js';
import { SketchTool } from './sketch.js';
import { toScene } from './coords.js';
import { frameBox, frameOrtho, Viewport } from './viewport.js';
import { AutoOrbit, bindFocusOnDoubleClick, bindOrbitUi } from './orbit.js';
import { ViewCube } from './viewcube.js';
import { World } from './world.js';

const PRESETS = {   // camera direction in SPEC axes (Z up); converted to scene space when used
  Iso: [1, -1, 0.7], Front: [0, -1, 0], Back: [0, 1, 0], Left: [-1, 0, 0], Right: [1, 0, 0],
  Top: [0, 0, 1], Bottom: [0, 0, -1],
};

window.addEventListener('error', (e) => { document.body.dataset.error = `${e.message} (${e.filename}:${e.lineno})`; });
window.addEventListener('unhandledrejection', (e) => { document.body.dataset.error = String(e.reason); });

initLayout();   // fold handles and panel toggles; must run before the views are measured
const world = new World();
const viewport = new Viewport(document.getElementById('gl'), world);
const mainView = viewport.addView({
  id: 'main', el: document.getElementById('view-main'),
  camera: new THREE.PerspectiveCamera(40, 1, 0.05, 500),
});

const ORTHO = {   // orthographic views: camera direction and screen-up, in spec axes
  top: { dir: [0, 0, 1], up: [0, 1, 0] },
  side: { dir: [0, -1, 0], up: [0, 0, 1] },
};
const orthoViews = Object.keys(ORTHO).map((id) => viewport.addView({
  id, el: document.getElementById(`view-${id}`), rotate: false, background: 0x10151a,
  camera: new THREE.OrthographicCamera(-5, 5, 5, -5, 0.01, 500),
}));
window.addEventListener('layout-changed', () => orthoViews.forEach((v) => frameOrthoView(v)));   // panels or views were resized: re-fit the top and side views
const dimensions = new DimensionLayer(world, viewport);
const section = new SectionTool(world, viewport, document.getElementById('cuts'));
const selector = new Selector(world, viewport);
const sketch = new SketchTool(world, viewport, selector);
let renderMeasurePanel = () => {};
let modelTable = [];
const measure = new MeasureTool(world, viewport, selector, {
  onChange: () => {
    renderMeasurePanel();
    dimensions.setDimensions([...(world.model?.parts.flatMap((p) => p.dimensions) ?? []), ...measure.dimensionLines()]);
  },
});
[mainView, ...orthoViews].forEach((v) => { selector.attach(v); sketch.attach(v); measure.attach(v); });
mainView.viewCube = new ViewCube({ viewport, view: mainView, home: () => setPreset('Iso') });   // corner cube: click to look from a side
mainView.orbit = new AutoOrbit(mainView);
bindOrbitUi(mainView.orbit);
bindFocusOnDoubleClick(mainView, (v, x, y) => selector.pick(v, x, y, 0), { enabled: () => selector.enabled && !sketch.mode });
document.addEventListener('contextmenu', (e) => { if (sketch.mode) e.preventDefault(); });
const insideInfo = document.getElementById('inside-info');
const insideSlider = document.getElementById('inside-pos');
const inside = new InsideMode(world, mainView, {
  onChange: () => {
    insideInfo.textContent = inside.active
      ? `${Math.round(inside.distance * 1000)} mm of ${Math.round(inside.total * 1000)} mm along the flow path`
      : 'Drag to look, W/S or arrows to move';
    insideSlider.value = inside.total ? inside.distance / inside.total : 0;
    document.getElementById('btn-inside').textContent = inside.active ? 'Leave duct' : 'Enter duct';
    insideSlider.disabled = !inside.active;
  },
});

function frameOrthoView(view, box = world.box()) {
  const { dir, up } = ORTHO[view.id];
  frameOrtho(viewport, view, box, dirToScene(dir), dirToScene(up));
}

function fitAll() {
  setPreset('Iso');
  orthoViews.forEach((v) => frameOrthoView(v));
}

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
  orthoViews.forEach((v) => frameOrthoView(v, world.box(id)));
}

let applyDisplayOptions = () => {};

/** Fetch the model and rebuild the scene. Keeps hidden parts and x-ray choices that still exist. */
async function loadModel({ keepView = false } = {}) {
  const response = await fetch('/api/model');
  const model = await response.json();
  if (!response.ok) { showBanner(`Spec error: ${model.error}`); return false; }
  showBanner('');
  const wasEmpty = !world.model || world.model.parts.length === 0;
  const hidden = new Set([...world.parts].filter(([, p]) => !p.root.visible).map(([id]) => id));
  const xray = new Set([...document.querySelectorAll('#legend .xray:checked')].map((el) => el.closest('li').dataset.material));
  world.setModel(model);
  document.getElementById('model-name').textContent = model.name;
  buildPanels(world, { onFocus: focusPart, onXray: (key, on) => section.setXray(key, on) });
  for (const id of hidden) {
    if (!world.parts.has(id)) continue;
    world.setPartVisible(id, false);
    document.querySelector(`#parts-list li[data-part="${id}"] input`).checked = false;
  }
  for (const key of xray) {
    const box = document.querySelector(`#legend li[data-material="${key}"] .xray`);
    if (box) { box.checked = true; section.setXray(key, true); }
  }
  applyDisplayOptions();
  modelTable = model.dimension_table;
  measure.onChange();
  section.setBounds(model.bounds, keepView);
  inside.setPath(model.centerline);
  selector.refresh();
  sketch.refresh();
  refreshHistory(restoreSnapshot);
  document.getElementById('empty-hint').hidden = model.parts.length > 0;
  document.getElementById('btn-inside').disabled = !inside.available && !inside.active;
  if (wasEmpty && model.parts.length > 0 && keepView) {   // the first part just arrived: show it
    await new Promise(requestAnimationFrame);
    fitAll();
  }
  return true;
}

async function restoreSnapshot(name) {
  const response = await fetch('/api/history/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }) });
  if (!response.ok) showToast('Restore failed', [(await response.json()).error]);
}

function buildToolbar() {
  const holder = document.getElementById('view-buttons');
  for (const name of Object.keys(PRESETS)) {
    const button = Object.assign(document.createElement('button'), { textContent: name });
    button.addEventListener('click', () => setPreset(name));
    holder.append(button);
  }
  document.getElementById('btn-fit').addEventListener('click', fitAll);
  // OrbitControls captures the pointer on pointer-down, which would swallow clicks on buttons inside a view.
  document.querySelectorAll('.view button').forEach((b) => b.addEventListener('pointerdown', (e) => e.stopPropagation()));
  for (const view of orthoViews) {
    view.el.querySelector('.view-fit').addEventListener('click', () => frameOrthoView(view));
  }
  document.getElementById('btn-halfsection').addEventListener('click', () => section.halfSection());
  document.getElementById('btn-clearcuts').addEventListener('click', () => section.clear());
  document.getElementById('btn-inside').addEventListener('click', () => (inside.active ? inside.exit() : inside.enter()));
  insideSlider.addEventListener('input', () => inside.moveTo(Number(insideSlider.value) * inside.total));
  const stage = document.getElementById('stage');
  const layoutButton = document.getElementById('btn-layout');
  layoutButton.addEventListener('click', () => {
    const single = stage.classList.toggle('single');
    layoutButton.textContent = single ? 'All views' : '3D only';
  });
}

/** Client (page) coordinates of a spec-space point in a view; used by tests and by sketch tools. */
function screenPoint(viewId, specPoint) {
  const view = viewport.view(viewId);
  const box = view.el.getBoundingClientRect();
  const p = toScene(specPoint).project(view.camera);
  return { x: box.left + (p.x + 1) / 2 * box.width, y: box.top + (1 - p.y) / 2 * box.height };
}

buildToolbar();
const chat = new ChatPanel(document.getElementById('chat-panel'), (use) => {
  const context = {};
  if (use.selection) context.selection = selector.selected.map((s) => s.id);
  if (use.sketch && sketch.active) context.sketch = sketch.active;
  if (use.view) context.view = describeView({ mainView, section, inside, world });
  if (use.screenshot) context.screenshot = viewport.screenshot();
  return context;
});
bindSelectionPanel(world, selector, { onFocus: focusPart, onNote: (edge) => measure.noteEdge(edge) });
on('selection', (items) => dimensions.setTransient(items.filter((s) => s.kind === 'edge' && s.edge.kind === 'line')
  .map((s) => ({ id: `edge:${s.id}`, label: 'edge', value: s.edge.length_mm, p0: s.edge.p0, p1: s.edge.p1, kind: 'note' }))));
sketch.bindPanel();
renderMeasurePanel = bindMeasurePanel(measure, sketch, () => [...modelTable, ...measure.annotations.map((a) => ({ part: 'annotations', name: a.label, value: a.value_mm }))]);
renderMeasurePanel();
applyDisplayOptions = bindDisplayOptions(world, dimensions);
if (await loadModel()) { await new Promise(requestAnimationFrame); fitAll(); }
const scan = new ScanLayer(world, viewport, mainView, scanElements());
function focusScan() {
  const box = scan.box();
  const dir = dirToScene(PRESETS.Iso);
  frameBox(mainView, box, dir);
  orthoViews.forEach((v) => frameOrthoView(v, box));
}
document.getElementById('scan-focus').addEventListener('click', focusScan);
scan.els.controls.querySelectorAll('button').forEach((b) => b.addEventListener('pointerdown', (e) => e.stopPropagation()));
if (await scan.load() && world.model.parts.length === 0) { await new Promise(requestAnimationFrame); focusScan(); }
connectEvents({
  onModel: async (info) => {
    if (await loadModel({ keepView: true })) showToast('Model updated', info.summary?.length ? info.summary : ['(no visible change)']);
    document.body.dataset.modelVersion = info.version;
  },
  onSketches: () => sketch.reloadFromServer(),
  onAnnotations: () => measure.reloadFromServer(),
});
window.duct = { world, viewport, mainView, orthoViews, dimensions, section, inside, selector, sketch, measure, chat, scan, screenPoint, setPreset, focusPart, fitAll };  // handy in the browser console
document.body.dataset.ready = 'yes';  // lets the browser smoke test know the page loaded
