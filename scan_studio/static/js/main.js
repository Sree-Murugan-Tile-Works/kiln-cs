// Scan Studio page: wires the panel to the server (/api/scan/...) and the 3D view. No geometry is computed here.
import * as THREE from 'three';
import { ScanViewer } from './viewer.js';

const $ = (id) => document.getElementById(id);
const viewer = new ScanViewer($('view'), $('hint'));
const state = { info: null, taps: { p1: null, p2: null }, report: null, model: null };

async function api(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? response.statusText);
  return data;
}
const send = (url, body, method = 'POST') => api(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const fmtM2 = (mm2) => `${(mm2 / 1e6).toFixed(4)} m²`;
const fmtMm2 = (mm2) => `${Math.round(mm2).toLocaleString()} mm²`;
const show = (el, text, error = false) => { el.textContent = text; el.classList.toggle('error', error); };
const note = (key, value) => { document.body.dataset[key] = value; };   // lets the browser tests read results

// ---- scan and placement ----
function applyInfo(info) {
  state.info = info;
  state.taps = info.taps;
  viewer.setPlacement(info.placement, info.centre_mm, info.bounds_mm);
  const [x, y, z] = info.offset_mm.map((v) => v.toFixed(1));
  show($('placement'), `offset ${x}, ${y}, ${z} mm   turn ${info.rotate_deg.toFixed(2)}°`);
  $('wall').value = info.wall_mm;
  viewer.setMarkers(state.taps);
  const [lo, hi] = [info.bounds_mm[0][axisIndex($('cut-axis').value)], info.bounds_mm[1][axisIndex($('cut-axis').value)]];
  $('cut-slider').min = Math.floor(lo); $('cut-slider').max = Math.ceil(hi);
  updateLinks();
  note('placement', `${info.offset_mm.join(',')}:${info.rotate_deg}`);
}

const axisIndex = (axis) => ['x', 'y', 'z'].indexOf(axis);

async function applyMove(shift, turnDeg) {
  try {
    applyInfo(await send('/api/scan/move', { shift_mm: shift, turn_deg: turnDeg }));
  } catch (error) { show($('status'), error.message, true); return; }
  viewer.clearOutlines();
  if ($('show-points').checked) await viewer.showPoints(cloudUrl('ply'));
  if (state.taps.p1 || state.taps.p2) await measureTaps();
}

viewer.onMoveEnd = (shift) => applyMove([shift.x, shift.y, shift.z], 0);

document.querySelectorAll('[data-nudge]').forEach((button) => button.addEventListener('click', () => {
  const step = Number($('step').value);
  applyMove(button.dataset.nudge.split(',').map((v) => Number(v) * step), 0);
}));
$('turn-left').addEventListener('click', () => applyMove([0, 0, 0], Number($('turn-deg').value)));
$('turn-right').addEventListener('click', () => applyMove([0, 0, 0], -Number($('turn-deg').value)));
$('reset-placement').addEventListener('click', async () => {
  applyInfo(await send('/api/scan/placement', { offset_mm: [0, 0, 0], rotate_deg: 0 }));
  viewer.clearOutlines();
  if (state.taps.p1 || state.taps.p2) await measureTaps();
});

function setModes({ move = false, pick = null }) {
  viewer.moveMode = move;
  viewer.pickMode = pick;
  $('move-mode').classList.toggle('on', move);
  $('mark-p1').classList.toggle('on', pick === 'p1');
  $('mark-p2').classList.toggle('on', pick === 'p2');
  $('view').style.cursor = move ? 'move' : (pick ? 'crosshair' : '');
  $('hint').textContent = move ? 'Drag the scan to move it. Shift-drag moves it up and down.'
    : pick ? `Click the scan where ${pick.toUpperCase()} is.` : '';
}
$('move-mode').addEventListener('click', () => setModes({ move: !viewer.moveMode }));
$('mark-p1').addEventListener('click', () => setModes({ pick: viewer.pickMode === 'p1' ? null : 'p1' }));
$('mark-p2').addEventListener('click', () => setModes({ pick: viewer.pickMode === 'p2' ? null : 'p2' }));

// ---- taps ----
viewer.onPick = async (name, point) => {
  state.taps[name] = point.toArray().map((v) => Math.round(v * 10) / 10);
  setModes({});
  await saveTaps();
  await measureTaps();
};

async function saveTaps() {
  state.taps = await send('/api/scan/taps', state.taps, 'PUT');
  viewer.setMarkers(state.taps);
}

$('clear-taps').addEventListener('click', async () => {
  state.taps = { p1: null, p2: null };
  await saveTaps();
  viewer.clearOutlines();
  show($('tap-result'), 'Mark P1 and P2 to measure their cross-section.');
});

const tapQuery = () => `axis=${$('tap-axis').value}`;

function updateLinks() {
  $('report-csv').href = `/api/scan/taps/report.csv?${tapQuery()}`;
  $('cloud-download').href = `${cloudUrl($('cloud-format').value)}&download=1`;
}

function describeTap(name, tap) {
  const label = name.toUpperCase();
  if (tap.error) return `${label}: ${tap.error}`;
  const lines = [`${label} at ${tap.point_mm.map((v) => Math.round(v)).join(', ')} mm`,
    `  outer ${fmtM2(tap.outer_area_mm2)} (${fmtMm2(tap.outer_area_mm2)})`,
    `  flow  ${fmtM2(tap.flow_area_mm2)}, round equivalent ${tap.equivalent_diameter_mm} mm`,
    `  ${tap.planes_used} of ${tap.planes_total} planes, spread ${tap.spread_percent}% (${fmtMm2(tap.outer_min_mm2)} to ${fmtMm2(tap.outer_max_mm2)})`,
    `  ${tap.method}; flow = ${tap.flow_source}`];
  if (tap.slab) lines.push(`  point-cloud check: ${fmtMm2(tap.slab.outer_area_mm2)}${tap.slab.difference_percent === undefined ? '' : ` (${tap.slab.difference_percent > 0 ? '+' : ''}${tap.slab.difference_percent}%)`}`);
  tap.warnings.forEach((w) => lines.push(`  warning: ${w}`));
  return lines.join('\n');
}

async function measureTaps() {
  viewer.clearOutlines();
  if (!state.taps.p1 && !state.taps.p2) return;
  show($('tap-result'), 'Measuring...');
  try {
    state.report = await api(`/api/scan/taps/report?${tapQuery()}`);
  } catch (error) { show($('tap-result'), error.message, true); return; }
  const { taps, distance_along_axis_mm: along, distance_mm: straight, flow_area_ratio_p2_p1: ratio } = state.report;
  const lines = ['p1', 'p2'].map((name) => describeTap(name, taps[name]));
  if (along !== undefined) lines.push(`P1 to P2: ${along} mm along the cut direction (${straight} mm straight)`);
  if (ratio !== undefined) lines.push(`flow area P2 / P1 = ${ratio}`);
  show($('tap-result'), lines.join('\n'));
  for (const name of ['p1', 'p2']) if (taps[name].outline) viewer.drawOutline(taps[name].outline, name);
  note('tapAreas', ['p1', 'p2'].map((n) => taps[n].flow_area_mm2 ?? 'none').join(','));
}

$('tap-axis').addEventListener('change', () => { updateLinks(); measureTaps(); });
$('set-wall').addEventListener('click', async () => {
  try { applyInfo(await send('/api/scan/wall', { wall_mm: Number($('wall').value) })); } catch (error) { show($('tap-result'), error.message, true); return; }
  await measureTaps();
});

// ---- single cut ----
async function cut() {
  const axis = $('cut-axis').value, at = Number($('cut-pos').value);
  if (!Number.isFinite(at)) return;
  try {
    const result = await api(`/api/scan/section?axis=${axis}&at=${at}`);
    viewer.clearOutlines();
    result.shapes.forEach((shape) => { viewer.drawOutline(shape.outline, 'cut'); shape.holes.forEach((h) => viewer.drawOutline(h, 'hole')); });
    show($('cut-result'), result.shapes.length
      ? `Area ${fmtM2(result.area_mm2)} (${fmtMm2(result.area_mm2)}), round equivalent ${result.equivalent_diameter_mm} mm` +
        (result.open_paths ? `\nWarning: ${result.open_paths} open line(s), a gap in the scan, so the area may read low.` : '')
      : (result.open_paths ? 'No closed outline: a gap in the scan.' : 'The scan does not reach this position.'));
    note('cutArea', String(result.area_mm2));
  } catch (error) { show($('cut-result'), error.message, true); }
}
$('cut').addEventListener('click', cut);
$('cut-axis').addEventListener('change', () => applyInfo(state.info));
$('cut-slider').addEventListener('input', () => { $('cut-pos').value = $('cut-slider').value; cut(); });
$('cut-pos').addEventListener('change', () => { $('cut-slider').value = $('cut-pos').value; cut(); });
$('cut-clear').addEventListener('click', () => { viewer.clearOutlines(); show($('cut-result'), ''); });

// ---- extracted model ----
function describeModel(model) {
  const kinds = {};
  model.stations.forEach((s) => { kinds[s.kind] = (kinds[s.kind] ?? 0) + 1; });
  const flow = model.stations.map((s) => s.flow_area_mm2);
  const lines = [`${model.stations.length} stations every ${model.step_mm} mm over ${model.length_mm} mm (${Object.entries(kinds).map(([k, n]) => `${n} ${k}`).join(', ')})`,
    `flow area ${fmtM2(Math.min(...flow))} to ${fmtM2(Math.max(...flow))}, wall ${model.wall_mm} mm`];
  if (model.skipped.length) lines.push(`${model.skipped.length} station(s) left out (gaps): ${model.skipped.map((s) => s.s_mm).join(', ')}`);
  const every = Math.max(1, Math.floor(model.stations.length / 10));
  lines.push('', 's (mm)   shape       outer m²   flow m²');
  model.stations.filter((_, i) => i % every === 0).forEach((s) => lines.push(
    `${String(s.s_mm).padStart(7)}  ${s.kind.padEnd(10)} ${(s.outer_area_mm2 / 1e6).toFixed(4)}   ${(s.flow_area_mm2 / 1e6).toFixed(4)}`));
  return lines.join('\n');
}

$('extract').addEventListener('click', async () => {
  show($('model-result'), 'Extracting...');
  try {
    state.model = await send('/api/scan/extract', { axis: $('tap-axis').value, step_mm: Number($('step-mm').value) });
  } catch (error) { show($('model-result'), error.message, true); return; }
  show($('model-result'), describeModel(state.model));
  viewer.showModel(state.model);
  viewer.setModelVisible($('show-model').checked);
  note('modelStations', String(state.model.stations.length));
});
$('show-model').addEventListener('change', () => viewer.setModelVisible($('show-model').checked));

// ---- clean tunnel model ----
$('tunnel-show').addEventListener('click', async () => {
  show($('tunnel-result'), 'Building...');
  try {
    state.tunnel = await api('/api/scan/tunnel.json');
  } catch (error) { show($('tunnel-result'), error.message, true); return; }
  viewer.showTunnel(state.tunnel);
  viewer.setTunnelVisible($('show-tunnel').checked);
  const t = state.tunnel;
  const lines = [`${t.size_mm} mm square, ${t.length_mm} mm long, ${t.stations_mm.length} rings, ${t.indices.length / 3} triangles`];
  if (t.realised.slot) lines.push(`slot ${t.realised.slot.u_from} to ${t.realised.slot.u_to} mm`);
  if (t.realised.access) lines.push(t.realised.access.closed ? `service hatch ${t.realised.access.u_from} to ${t.realised.access.u_to} mm: closed, green cover on top`
    : `access opening ${t.realised.access.u_from} to ${t.realised.access.u_to} mm, ${t.realised.access.across_mm} mm across`);
  show($('tunnel-result'), lines.join('\n'));
  note('tunnelRings', String(t.stations_mm.length));
});
$('show-tunnel').addEventListener('change', () => viewer.setTunnelVisible($('show-tunnel').checked));
$('tunnel-analyse').addEventListener('click', async () => {
  show($('tunnel-result'), 'Cutting the scan every 20 mm...');
  try {
    const result = await send('/api/scan/tunnel/analyse', {});
    show($('tunnel-result'), result.text);
  } catch (error) { show($('tunnel-result'), error.message, true); }
  note('tunnelAnalysed', '1');
});

// ---- view and files ----
const cloudUrl = (format) => `/api/scan/points.${format}?n=${$('cloud-count').value}`;
$('show-mesh').addEventListener('change', () => viewer.setMeshVisible($('show-mesh').checked));
$('opacity').addEventListener('input', () => viewer.setOpacity(Number($('opacity').value)));
$('show-points').addEventListener('change', () => $('show-points').checked ? viewer.showPoints(cloudUrl('ply')) : viewer.hidePoints());
$('cloud-count').addEventListener('change', () => { updateLinks(); if ($('show-points').checked) viewer.showPoints(cloudUrl('ply')); });
$('cloud-format').addEventListener('change', updateLinks);
$('focus').addEventListener('click', () => viewer.frame());
for (const name of ['top', 'front', 'side', 'iso']) $(`view-${name}`).addEventListener('click', () => viewer.setView(name));

// ---- start ----
async function start() {
  let info;
  try { info = await api('/api/scan'); } catch (error) { show($('status'), error.message, true); return; }
  if (!info.available) { show($('status'), info.error ?? 'No scan: put a mesh file (GLB, OBJ, STL ...) in scan_studio/scan/', Boolean(info.error)); return; }
  show($('status'), `${info.file}: ${info.triangles.toLocaleString()} triangles`);
  $('controls').hidden = false;
  await viewer.loadMesh(`/api/scan/mesh.glb?v=${info.version}`);
  viewer.setOpacity(Number($('opacity').value));
  applyInfo(info);
  $('cut-pos').value = $('cut-slider').value = Math.round((info.bounds_mm[0][1] + info.bounds_mm[1][1]) / 2);
  viewer.frame();
  if (state.taps.p1 || state.taps.p2) await measureTaps();
  note('ready', '1');
}
window.scanStudio = { viewer, state, THREE };   // handy in the browser console and for the tests
start();
