// Sketching on a planar face. Shapes are stored in face-local millimetres (a along the face's u axis,
// b along its v axis, from the face centre) and drawn as lines in the 3D scene, so they show in every view.
import * as THREE from 'three';
import { emit, on } from './bus.js';

const DRAG_PIXELS = 4;
const LIFT_MM = 3;            // draw sketch lines slightly above the face to avoid z-fighting
const CIRCLE_SEGMENTS = 64;
const COLORS = { active: 0xff8a3d, saved: 0xd070ff, preview: 0xffffff };
const FIELDS = {              // editable numbers per shape type
  line: ['a1', 'b1', 'a2', 'b2'], rect: ['a', 'b', 'w', 'h'], circle: ['a', 'b', 'r'],
};
const TOOLS = ['line', 'polyline', 'rect', 'circle'];

/** Polylines (arrays of [a, b]) that draw a shape. Pure, so it is also what the Fusion export mirrors. */
export function shapeToPolylines(shape) {
  switch (shape.type) {
    case 'line': return [[[shape.a1, shape.b1], [shape.a2, shape.b2]]];
    case 'polyline': return [shape.points];
    case 'rect': return [[[shape.a, shape.b], [shape.a + shape.w, shape.b], [shape.a + shape.w, shape.b + shape.h],
      [shape.a, shape.b + shape.h], [shape.a, shape.b]]];
    case 'circle': {
      const pts = [];
      for (let i = 0; i <= CIRCLE_SEGMENTS; i++) {
        const t = (i / CIRCLE_SEGMENTS) * 2 * Math.PI;
        pts.push([shape.a + shape.r * Math.cos(t), shape.b + shape.r * Math.sin(t)]);
      }
      return [pts];
    }
    default: return [];
  }
}

/** Finish a shape from the points clicked so far; null when it would be empty (zero size). */
export function buildShape(tool, pts) {
  const [p, q] = pts;
  if (tool === 'line') return p && q && (p[0] !== q[0] || p[1] !== q[1]) ? { type: 'line', a1: p[0], b1: p[1], a2: q[0], b2: q[1] } : null;
  if (tool === 'rect') {
    if (!p || !q || p[0] === q[0] || p[1] === q[1]) return null;
    return { type: 'rect', a: Math.min(p[0], q[0]), b: Math.min(p[1], q[1]), w: Math.abs(q[0] - p[0]), h: Math.abs(q[1] - p[1]) };
  }
  if (tool === 'circle') {
    const r = p && q ? Math.hypot(q[0] - p[0], q[1] - p[1]) : 0;
    return r > 0 ? { type: 'circle', a: p[0], b: p[1], r } : null;
  }
  if (tool === 'polyline') return pts.length >= 2 ? { type: 'polyline', points: pts.map((x) => [...x]) } : null;
  return null;
}

/** Remove everything from a group and free the GPU buffers of its lines. */
function clearGroup(group) {
  group.traverse((o) => o.geometry?.dispose());
  group.clear();
}

const NEEDED_POINTS = { line: 2, rect: 2, circle: 2 };   // polyline is open-ended

export class SketchTool {
  constructor(world, viewport, selector) {
    this.world = world;
    this.viewport = viewport;
    this.selector = selector;
    this.sketches = [];
    this.activeId = null;
    this.tool = null;
    this.points = [];         // points clicked so far for the shape being drawn
    this.cursor = null;       // last pointer position on the plane, [a, b]
    this.snap = { on: true, step: 10 };
    this.showAll = true;
    this.mode = false;        // true while a sketch is being edited
    this.group = new THREE.Group();
    world.group.add(this.group);
    this._saveTimer = null;
    this.ready = this.load();
    window.addEventListener('keydown', (e) => this._key(e));
    on('selection', () => this._updatePanel());
  }

  // ------------------------------------------------------------------ storage
  async load() {
    try {
      const response = await fetch('/api/sketches');
      const data = await response.json();
      this.sketches = response.ok ? data.sketches : [];
    } catch (error) {
      console.warn('could not load sketches', error);   // keep going with an empty list
      this.sketches = [];
    }
    this.render();
    this._updatePanel();
  }

  /** The sketches file changed on disk (for example Claude edited it); skip while the owner is mid-edit. */
  async reloadFromServer() {
    if (this.mode || this._saveTimer) return;
    await this.load();
  }

  _scheduleSave() {
    clearTimeout(this._saveTimer);
    this._saveTimer = setTimeout(() => this.saveNow(), 300);
  }

  async saveNow() {
    clearTimeout(this._saveTimer);
    const response = await fetch('/api/sketches', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sketches: this.sketches }) });
    if (!response.ok) console.error('sketch save failed', await response.text());
    document.body.dataset.sketchSaved = String(Date.now());
    return response.ok;
  }

  get active() { return this.sketches.find((s) => s.id === this.activeId) ?? null; }

  // ------------------------------------------------------------------ face plane
  /** Origin, axes and plane of a face in spec millimetres, or null if the face is missing or curved. */
  frame(faceId) {
    const part = this.world.parts.get(faceId.split('/')[0]);
    const plane = part?.data.faces.find((f) => f.id === faceId)?.plane;
    if (!plane) return null;
    const origin = new THREE.Vector3(...plane.origin), u = new THREE.Vector3(...plane.u);
    const v = new THREE.Vector3(...plane.v), n = new THREE.Vector3(...plane.normal);
    return { origin, u, v, n, plane: new THREE.Plane().setFromNormalAndCoplanarPoint(n, origin) };
  }

  _toWorld(frame, [a, b], lift = LIFT_MM) {
    return frame.origin.clone().addScaledVector(frame.u, a).addScaledVector(frame.v, b).addScaledVector(frame.n, lift);
  }

  /** Where the pointer ray meets the active face plane, as [a, b], or null. */
  pointOnPlane(view, clientX, clientY) {
    const sketch = this.active, frame = sketch && this.frame(sketch.face);
    if (!frame) return null;
    const box = view.el.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - box.left) / box.width) * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, view.camera);
    this.world.scene.updateMatrixWorld(true);
    raycaster.ray.applyMatrix4(this.world.group.matrixWorld.clone().invert());   // into spec mm
    const hit = raycaster.ray.intersectPlane(frame.plane, new THREE.Vector3());
    if (!hit) return null;
    const rel = hit.sub(frame.origin);
    let a = rel.dot(frame.u), b = rel.dot(frame.v);
    if (this.snap.on && this.snap.step > 0) {
      a = Math.round(a / this.snap.step) * this.snap.step;
      b = Math.round(b / this.snap.step) * this.snap.step;
    }
    return [Math.round(a * 100) / 100, Math.round(b * 100) / 100];
  }

  // ------------------------------------------------------------------ modes
  /** Start a new sketch on the single selected planar face. Returns the sketch, or null if not possible. */
  begin(faceId = null) {
    if (!this.selector.enabled) return null;      // measuring: selection is switched off
    const id = faceId ?? (this.selector.selected.length === 1 ? this.selector.selected[0].id : null);
    if (!id || !this.frame(id)) return null;
    const n = this.sketches.length + 1;
    let number = n;
    while (this.sketches.some((s) => s.id === `s${number}`)) number++;
    const sketch = { id: `s${number}`, name: `Sketch ${number}`, face: id, note: '', shapes: [] };
    this.sketches.push(sketch);
    this.edit(sketch.id);
    this._scheduleSave();
    return sketch;
  }

  edit(sketchId) {
    this.activeId = sketchId;
    this.mode = true;
    this.selector.enabled = false;
    this.setTool(this.tool ?? 'rect');
    this.render();
    this._updatePanel();
  }

  done() {
    this.mode = false;
    this.tool = null;
    this.points = [];
    this.cursor = null;
    this.selector.enabled = true;
    this.render();
    this._updatePanel();
    this._scheduleSave();
  }

  setTool(tool) {
    this.tool = tool;
    this.points = [];
    this.render();
    this._updatePanel();
  }

  // ------------------------------------------------------------------ input
  attach(view) {
    let down = null;
    const el = view.el;
    el.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button, input')) return;
      down = { x: e.clientX, y: e.clientY, button: e.button };
    });
    el.addEventListener('pointerup', (e) => {
      if (!this.mode || !down) { down = null; return; }
      const wasClick = Math.hypot(e.clientX - down.x, e.clientY - down.y) <= DRAG_PIXELS;
      const button = down.button;
      down = null;
      if (!wasClick) return;
      if (button === 2) { this.finishPolyline(); return; }
      if (button !== 0) return;
      const p = this.pointOnPlane(view, e.clientX, e.clientY);
      if (p) this.addPoint(p);
    });
    el.addEventListener('dblclick', () => { if (this.mode) this.finishPolyline(); });   // the two clicks already added the last point
    el.addEventListener('pointermove', (e) => {
      if (!this.mode || e.buttons) return;
      this.cursor = this.pointOnPlane(view, e.clientX, e.clientY);
      this.renderPreview();
      const label = document.getElementById('sketch-cursor');
      if (label) label.textContent = this.cursor ? `a = ${this.cursor[0]}   b = ${this.cursor[1]} mm` : '';
    });
  }

  /** One click on the plane. */
  addPoint(p) {
    const tool = this.tool;
    if (!tool) return;
    if (tool === 'polyline') {
      const last = this.points.at(-1);
      if (!last || last[0] !== p[0] || last[1] !== p[1]) this.points.push(p);
      this.renderPreview();
      return;
    }
    this.points.push(p);
    if (this.points.length >= NEEDED_POINTS[tool]) this._commit();
    else this.renderPreview();
  }

  finishPolyline() {
    if (this.tool === 'polyline' && this.points.length >= 2) this._commit();
    else { this.points = []; this.renderPreview(); }
  }

  _commit() {
    const shape = buildShape(this.tool, this.points);
    this.points = [];
    if (shape && this.active) {
      this.active.shapes.push(shape);
      this._changed();
    }
    this.renderPreview();
  }

  _changed() {
    this.render();
    this._updatePanel();
    this._scheduleSave();
    emit('sketches', this.sketches);
  }

  _key(event) {
    if (!this.mode) return;
    const focused = document.activeElement;
    const typing = focused && (focused.tagName === 'TEXTAREA' || (focused.tagName === 'INPUT' && ['text', 'number'].includes(focused.type)));
    if (event.key === 'Escape') {
      if (this.points.length) { this.points = []; this.renderPreview(); } else this.done();
    } else if (event.key === 'Enter' && !typing) this.finishPolyline();
    else if (event.key === 'Delete' && !typing && this.active?.shapes.length) {
      this.active.shapes.pop();
      this._changed();
    }
  }

  // ------------------------------------------------------------------ rendering
  _line(frame, polyline, color, closedLift = LIFT_MM) {
    const points = polyline.map((p) => this._toWorld(frame, p, closedLift));
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color, depthTest: false, transparent: true }));
    line.renderOrder = 15;
    line.raycast = () => {};
    return line;
  }

  render() {
    clearGroup(this.group);
    this.previewGroup = new THREE.Group();
    this.group.add(this.previewGroup);
    for (const sketch of this.sketches) {
      const isActive = sketch.id === this.activeId && this.mode;
      if (!this.showAll && !isActive) continue;
      const frame = this.frame(sketch.face);
      if (!frame) continue;
      for (const shape of sketch.shapes) {
        for (const polyline of shapeToPolylines(shape)) {
          this.group.add(this._line(frame, polyline, isActive ? COLORS.active : COLORS.saved));
        }
      }
      if (isActive) this._axisMarker(frame);
    }
    this.renderPreview();
  }

  /** Small a/b arrows at the face centre so the sketch coordinates are readable. */
  _axisMarker(frame) {
    const length = 200;
    for (const [dir, color] of [[frame.u, 0xff5555], [frame.v, 0x55dd66]]) {
      const end = frame.origin.clone().addScaledVector(dir, length).addScaledVector(frame.n, LIFT_MM);
      const start = frame.origin.clone().addScaledVector(frame.n, LIFT_MM);
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([start, end]),
        new THREE.LineBasicMaterial({ color, depthTest: false }));
      line.renderOrder = 15; line.raycast = () => {};
      this.group.add(line);
    }
  }

  renderPreview() {
    if (!this.previewGroup) return;
    clearGroup(this.previewGroup);
    const sketch = this.active, frame = sketch && this.frame(sketch.face);
    if (!this.mode || !frame || !this.tool || !this.points.length) return;
    const pts = this.cursor ? [...this.points, this.cursor] : [...this.points];
    const shape = buildShape(this.tool, pts) ?? (pts.length >= 2 ? { type: 'polyline', points: pts } : null);
    if (!shape) return;
    for (const polyline of shapeToPolylines(shape)) this.previewGroup.add(this._line(frame, polyline, COLORS.preview));
  }

  // ------------------------------------------------------------------ panel
  _updatePanel() {
    const root = document.getElementById('sketch-panel');
    if (!root) return;
    const sel = this.selector.selected;
    const canStart = !this.mode && sel.length === 1 && !!this.frame(sel[0].id);
    const begin = root.querySelector('#sketch-begin');
    begin.disabled = !canStart;
    begin.title = canStart ? `Sketch on ${sel[0].id}` : 'Select one flat face first';
    root.querySelector('#sketch-editor').hidden = !this.mode;
    root.querySelector('#sketch-hint').hidden = this.mode;
    for (const button of root.querySelectorAll('.tool')) button.classList.toggle('on', button.dataset.tool === this.tool);
    const sketch = this.active;
    if (this.mode && sketch) {
      root.querySelector('#sketch-title').textContent = `${sketch.name} on ${sketch.face}`;
      root.querySelector('#sketch-name').value = sketch.name;
      root.querySelector('#sketch-note').value = sketch.note;
      this._renderShapeRows(root.querySelector('#shape-list'), sketch);
    }
    this._renderSketchList(root.querySelector('#sketch-list'));
  }

  _renderShapeRows(list, sketch) {
    if (list.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return;   // do not steal focus while typing
    list.replaceChildren();
    sketch.shapes.forEach((shape, index) => {
      const row = document.createElement('li');
      row.dataset.index = index;
      const fields = FIELDS[shape.type];
      row.innerHTML = `<b>${shape.type}</b> ` + (fields
        ? fields.map((f) => `<label>${f}<input type="number" step="any" data-field="${f}" value="${shape[f]}"></label>`).join('')
        : `<span class="muted">${shape.points.length} points</span>`) + '<button class="del" title="Delete shape">×</button>';
      row.querySelectorAll('input').forEach((input) => input.addEventListener('change', () => {
        const value = Number(input.value);
        const positive = ['w', 'h', 'r'].includes(input.dataset.field);
        if (!Number.isFinite(value) || (positive && value <= 0)) { input.value = shape[input.dataset.field]; return; }
        shape[input.dataset.field] = value;
        this._changed();
      }));
      row.querySelector('.del').addEventListener('click', () => { sketch.shapes.splice(index, 1); this._changed(); });
      list.append(row);
    });
  }

  _renderSketchList(list) {
    list.replaceChildren();
    for (const sketch of this.sketches) {
      const row = document.createElement('li');
      row.dataset.sketch = sketch.id;
      const stale = this.frame(sketch.face) ? '' : ' <span class="stale" title="This face no longer exists or is not flat">(face missing)</span>';
      row.innerHTML = `<span class="sk-name">${sketch.name}</span> <span class="muted">${sketch.face}, ${sketch.shapes.length} shapes</span>${stale}
        <button class="sk-edit">edit</button><button class="del" title="Delete sketch">×</button>`;
      row.querySelector('.sk-edit').addEventListener('click', () => this.edit(sketch.id));
      row.querySelector('.del').addEventListener('click', () => this.remove(sketch.id));
      list.append(row);
    }
  }

  remove(sketchId) {
    this.sketches = this.sketches.filter((s) => s.id !== sketchId);
    if (this.activeId === sketchId) { this.activeId = null; if (this.mode) this.done(); }
    this._changed();
  }

  bindPanel() {
    const root = document.getElementById('sketch-panel');
    root.querySelector('#sketch-begin').addEventListener('click', () => this.begin());
    root.querySelector('#sketch-done').addEventListener('click', () => this.done());
    for (const tool of TOOLS) {
      const button = Object.assign(document.createElement('button'), { className: 'tool', textContent: tool });
      button.dataset.tool = tool;
      button.addEventListener('click', () => this.setTool(tool));
      root.querySelector('#sketch-tools').append(button);
    }
    const snap = root.querySelector('#sketch-snap'), step = root.querySelector('#sketch-step');
    snap.addEventListener('change', () => { this.snap.on = snap.checked; });
    step.addEventListener('change', () => { const v = Number(step.value); if (v > 0) this.snap.step = v; else step.value = this.snap.step; });
    root.querySelector('#sketch-name').addEventListener('change', (e) => { if (this.active) { this.active.name = e.target.value || this.active.name; this._changed(); } });
    root.querySelector('#sketch-note').addEventListener('change', (e) => { if (this.active) { this.active.note = e.target.value; this._changed(); } });
    const show = root.querySelector('#sketch-show');
    show.addEventListener('change', () => { this.showAll = show.checked; this.render(); });
    this._updatePanel();
  }

  /** What the chat sends along: the sketch being edited, or all of them. */
  snapshot() {
    return { active: this.active, all: this.sketches };
  }

  /** Re-draw after the model reloaded (faces may have moved). */
  refresh() { this.render(); this._updatePanel(); }
}
