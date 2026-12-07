// Left-hand panels: part list, material legend and display options.
import { on } from './bus.js';
import { formatMm } from './dims.js';

const FILTERS = ['both', 'faces', 'edges'];   // what a click can pick (see select.js)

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

/** An area in square millimetres with digit grouping, e.g. `2 450 000 mm²`. */
export function formatMm2(value) {
  return `${Math.round(value).toLocaleString('en').replaceAll(',', ' ')} mm²`;
}

/** Right-hand selection panel: one card per selected face with its size, orientation and position. */
export function bindSelectionPanel(world, selector, { onFocus, onNote }) {
  const list = document.getElementById('sel-list');
  const empty = document.getElementById('sel-empty');
  empty.textContent = 'Click a face or an edge. Shift-click adds more, Alt-click picks the face behind.';
  const filter = document.createElement('div');
  filter.className = 'row';
  filter.id = 'sel-filter';
  filter.innerHTML = 'Pick: ' + FILTERS.map((f) => `<label><input type="radio" name="sel-filter" value="${f}"${f === selector.filter ? ' checked' : ''}> ${f}</label>`).join(' ');
  filter.addEventListener('change', (e) => { selector.filter = e.target.value; });
  empty.before(filter);
  on('selection', (items) => {
    empty.hidden = items.length > 0;
    list.replaceChildren();
    for (const { id, partId, kind, face, edge } of items) {
      const part = world.parts.get(partId).data;
      const material = world.model.materials[part.material].label;
      const li = document.createElement('li');
      li.className = 'sel-item';
      if (kind === 'edge') {
        li.dataset.edge = id;
        const size = edge.kind === 'circle' ? `circle, diameter ${formatMm(edge.diameter_mm)}` : edge.kind;
        li.innerHTML = `<b>${id}</b><table>
        <tr><td>Part</td><td>${part.label}</td></tr>
        <tr><td>Edge</td><td>${size}</td></tr>
        <tr><td>Length</td><td>${formatMm(edge.length_mm)}</td></tr>
        <tr><td>Between</td><td>${edge.faces.join(' and ')}</td></tr>
        <tr><td>From (mm)</td><td>${edge.p0.map((v) => fmt(v, 0)).join(', ')}</td></tr>
        <tr><td>To (mm)</td><td>${edge.p1.map((v) => fmt(v, 0)).join(', ')}</td></tr></table>`;
        if (edge.kind === 'line' && onNote) {
          const button = Object.assign(document.createElement('button'), { textContent: 'Note this length', className: 'note-edge' });
          button.addEventListener('click', () => onNote(edge));
          li.append(button);
        }
        list.append(li);
        continue;
      }
      li.dataset.face = id;
      const normal = face.plane ? face.plane.normal.map((v) => fmt(v, 3)).join(', ') : 'curved';
      li.innerHTML = `<b>${id}</b><table>
        <tr><td>Part</td><td>${part.label}</td></tr>
        <tr><td>Material</td><td>${material}</td></tr>
        <tr><td>Area</td><td>${formatMm2(face.area_mm2)}</td></tr>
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

/** Right-hand dimension panel: measure result, saved annotations and the key-dimension table. */
export function bindMeasurePanel(measure, sketch, getTable) {
  const $ = (id) => document.getElementById(id);
  const render = () => {
    const result = measure.result();
    $('measure-toggle').classList.toggle('on', measure.active);
    $('measure-toggle').textContent = measure.active ? 'Measuring…' : 'Measure';
    $('measure-save').disabled = !result;
    $('measure-result').textContent = result
      ? `${result.distance.toFixed(1)} mm  (dx ${result.dx.toFixed(1)}, dy ${result.dy.toFixed(1)}, dz ${result.dz.toFixed(1)})`
      : measure.points.length === 1 ? 'Pick the second point.' : 'Click two points on the model. Points snap to nearby corners.';
    const notes = $('note-list');
    notes.replaceChildren();
    for (const a of measure.annotations) {
      const li = document.createElement('li');
      li.dataset.note = a.id;
      li.innerHTML = `<span class="sk-name"></span> <span class="muted">${a.value_mm} mm</span><button class="del" title="Delete">×</button>`;
      li.querySelector('.sk-name').textContent = a.label;
      li.querySelector('.del').addEventListener('click', () => measure.remove(a.id));
      notes.append(li);
    }
    const table = $('dim-table');
    table.replaceChildren();
    let part = null;
    for (const row of getTable()) {
      if (row.part !== part) {
        part = row.part;
        table.append(Object.assign(document.createElement('tr'), { className: 'group', innerHTML: `<td colspan="2">${part}</td>` }));
      }
      table.append(Object.assign(document.createElement('tr'), { innerHTML: `<td>${row.name}</td><td>${row.value}</td>` }));
    }
  };
  $('measure-toggle').addEventListener('click', () => {
    if (!measure.setActive(!measure.active, sketch)) showToast('Finish the sketch first');
  });
  $('measure-clear').addEventListener('click', () => measure.clear());
  $('measure-save').addEventListener('click', async () => {
    if (await measure.save($('measure-label').value.trim())) $('measure-label').value = '';
  });
  $('dim-copy').addEventListener('click', () => {
    navigator.clipboard?.writeText(getTable().map((r) => `${r.part}\t${r.name}\t${r.value}`).join('\n'));
  });
  return render;
}
