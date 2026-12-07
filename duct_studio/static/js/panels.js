// Left-hand panels: part list, material legend and display options.
import { on } from './bus.js';

export function buildPanels(world, { onFocus, onXray }) {
  const list = document.getElementById('parts-list');
  const legend = document.getElementById('legend');
  list.replaceChildren();
  legend.replaceChildren();
  for (const [key, info] of Object.entries(world.model.materials)) {
    const li = document.createElement('li');
    li.dataset.material = key;
    li.innerHTML = `<span class="swatch" style="background:${info.color}"></span>${info.label}
      <label class="legend-xray"><input type="checkbox" class="xray"> x-ray</label>`;
    li.querySelector('.xray').addEventListener('change', (e) => onXray(key, e.target.checked));
    legend.append(li);
  }
  for (const part of world.model.parts) {
    const color = world.model.materials[part.material].color;
    const li = document.createElement('li');
    li.dataset.part = part.id;
    const box = Object.assign(document.createElement('input'), { type: 'checkbox', checked: true });
    box.addEventListener('change', () => world.setPartVisible(part.id, box.checked));
    const name = Object.assign(document.createElement('span'), { className: 'part-name', textContent: part.label,
      title: `${part.id}: click to focus` });
    name.addEventListener('click', () => onFocus(part.id));
    li.append(box, Object.assign(document.createElement('span'), { className: 'swatch' }), name);
    li.children[1].style.background = color;
    list.append(li);
  }
}

/** Wire the display checkboxes once. Returns `apply()`, which re-applies them (after the model reloads). */
export function bindDisplayOptions(world, dimensions) {
  const options = [
    ['opt-edges', (v) => world.setEdges(v)], ['opt-wire', (v) => world.setWireframe(v)],
    ['opt-grid', (v) => world.setGrid(v)], ['opt-axes', (v) => world.setAxes(v)],
    ['opt-dims', (v) => dimensions.setEnabled(v)],
  ];
  const apply = () => options.forEach(([id, fn]) => fn(document.getElementById(id).checked));
  for (const [id, fn] of options) {
    const el = document.getElementById(id);
    el.addEventListener('change', () => fn(el.checked));
  }
  return apply;
}

let toastTimer = null;
/** A short message at the bottom of the stage; `lines` is a title followed by detail lines. */
export function showToast(title, lines = []) {
  const toast = document.getElementById('toast');
  toast.replaceChildren(Object.assign(document.createElement('b'), { textContent: title }),
    ...lines.slice(0, 6).map((line) => Object.assign(document.createElement('div'), { textContent: line })));
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 7000);
}

/** History list: newest first, each with the change summary and a restore button. */
export async function refreshHistory(onRestore) {
  const list = document.getElementById('history-list');
  let snapshots = [];
  try { snapshots = (await (await fetch('/api/history')).json()).snapshots; } catch { return; }
  list.replaceChildren();
  for (const snap of snapshots) {
    const li = document.createElement('li');
    li.dataset.snapshot = snap.name;
    li.innerHTML = `<div><b>${snap.ts}</b> <button class="restore" title="Put this version back (the current one is kept)">restore</button></div>`;
    for (const line of snap.summary.slice(0, 3)) {
      li.append(Object.assign(document.createElement('div'), { className: 'muted small', textContent: line }));
    }
    li.querySelector('.restore').addEventListener('click', () => onRestore(snap.name));
    list.append(li);
  }
}

export function showBanner(text) {
  const banner = document.getElementById('banner');
  banner.hidden = !text;
  banner.textContent = text || '';
}

function fmt(n, digits = 2) { return Number(n).toFixed(digits); }

/** Right-hand selection panel: one card per selected face with its size, orientation and position. */
export function bindSelectionPanel(world, selector, { onFocus }) {
  const list = document.getElementById('sel-list');
  const empty = document.getElementById('sel-empty');
  on('selection', (items) => {
    empty.hidden = items.length > 0;
    list.replaceChildren();
    for (const { id, partId, face } of items) {
      const part = world.parts.get(partId).data;
      const material = world.model.materials[part.material].label;
      const li = document.createElement('li');
      li.className = 'sel-item';
      li.dataset.face = id;
      const normal = face.plane ? face.plane.normal.map((v) => fmt(v, 3)).join(', ') : 'curved';
      li.innerHTML = `<b>${id}</b><table>
        <tr><td>Part</td><td>${part.label}</td></tr>
        <tr><td>Material</td><td>${material}</td></tr>
        <tr><td>Area</td><td>${fmt(face.area_mm2 / 1e6, 3)} m²</td></tr>
        <tr><td>Centre (mm)</td><td>${face.centroid.map((v) => fmt(v, 0)).join(', ')}</td></tr>
        <tr><td>Normal</td><td>${normal}</td></tr></table>`;
      list.append(li);
    }
  });
  document.getElementById('sel-clear').addEventListener('click', () => selector.setSelection([]));
  document.getElementById('sel-focus').addEventListener('click', () => {
    if (selector.selected.length) onFocus(selector.selected[0].partId);
  });
  document.getElementById('sel-copy').addEventListener('click', () => {
    navigator.clipboard?.writeText(selector.selected.map((s) => s.id).join('\n'));
  });
}
