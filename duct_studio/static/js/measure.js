// Measure tool: click two points on the model (they snap to nearby corners), read the distance,
// and save it as a dimension annotation that is drawn in every view.
import * as THREE from 'three';
import { toScene } from './coords.js';

const DRAG_PIXELS = 4;
const SNAP_PIXELS = 14;

export class MeasureTool {
  constructor(world, viewport, selector, { onChange }) {
    this.world = world;
    this.viewport = viewport;
    this.selector = selector;
    this.onChange = onChange;
    this.active = false;
    this.points = [];            // spec mm
    this.annotations = [];
    this.markers = new THREE.Group();
    world.group.add(this.markers);
    this._load();
  }

  async _load() {
    try {
      const response = await fetch('/api/annotations');
      this.annotations = response.ok ? (await response.json()).annotations : [];
    } catch { this.annotations = []; }
    this.onChange();
  }

  reloadFromServer() { return this._load(); }

  async _save() {
    const response = await fetch('/api/annotations', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ annotations: this.annotations }) });
    if (response.ok) this.annotations = (await response.json()).annotations;   // the server adds the distances
    document.body.dataset.annotationsSaved = String(Date.now());
    this.onChange();
  }

  setActive(on, sketch) {
    if (on && sketch?.mode) return false;      // finish the sketch first
    this.active = on;
    this.selector.enabled = !on;
    if (!on) this.points = [];
    this._renderMarkers();
    this.onChange();
    return true;
  }

  attach(view) {
    let down = null;
    view.el.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button, input')) return;
      down = { x: e.clientX, y: e.clientY, button: e.button };
    });
    view.el.addEventListener('pointerup', (e) => {
      if (!this.active || !down || down.button !== 0) { down = null; return; }
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      down = null;
      if (moved > DRAG_PIXELS) return;
      const point = this.pickPoint(view, e.clientX, e.clientY);
      if (point) this.addPoint(point);
    });
  }

  /** The model point under the pointer in spec mm, snapped to a corner of the hit triangle when one is close. */
  pickPoint(view, clientX, clientY) {
    const hit = this.selector.pick(view, clientX, clientY, 0);
    if (!hit) return null;
    const exact = this.world.group.worldToLocal(hit.point.clone());
    const box = view.el.getBoundingClientRect();
    const toPixels = (specPoint) => {
      const p = toScene(specPoint).project(view.camera);
      return [box.left + (p.x + 1) / 2 * box.width, box.top + (1 - p.y) / 2 * box.height];
    };
    let best = null, bestDistance = SNAP_PIXELS;
    for (const vertex of hit.vertices) {
      const [x, y] = toPixels(vertex);
      const distance = Math.hypot(x - clientX, y - clientY);
      if (distance < bestDistance) { best = vertex; bestDistance = distance; }
    }
    return (best ?? [exact.x, exact.y, exact.z]).map((v) => Math.round(v * 100) / 100);
  }

  addPoint(point) {
    if (this.points.length >= 2) this.points = [];
    this.points.push(point);
    this._renderMarkers();
    this.onChange();
  }

  /** Distance and components of the two picked points, or null. */
  result() {
    if (this.points.length < 2) return null;
    const [a, b] = this.points;
    const [dx, dy, dz] = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    return { distance: Math.hypot(dx, dy, dz), dx, dy, dz };
  }

  async save(label) {
    if (!this.result()) return false;
    let n = this.annotations.length + 1;
    while (this.annotations.some((a) => a.id === `m${n}`)) n++;
    this.annotations.push({ id: `m${n}`, label: label || `M${n}`, p0: this.points[0], p1: this.points[1], note: '' });
    this.points = [];
    this._renderMarkers();
    await this._save();
    return true;
  }

  /** Save the length of a straight edge as a measurement; returns false for arcs and circles. */
  async noteEdge(edge) {
    if (edge.kind !== 'line') return false;
    let n = this.annotations.length + 1;
    while (this.annotations.some((a) => a.id === `m${n}`)) n++;
    this.annotations.push({ id: `m${n}`, label: `Edge ${n}`, p0: edge.p0, p1: edge.p1, note: '' });
    await this._save();
    return true;
  }

  async remove(id) {
    this.annotations = this.annotations.filter((a) => a.id !== id);
    await this._save();
  }

  clear() {
    this.points = [];
    this._renderMarkers();
    this.onChange();
  }

  _renderMarkers() {
    this.markers.traverse((o) => o.geometry?.dispose());
    this.markers.clear();
    if (!this.points.length) return;
    const geometry = new THREE.BufferGeometry().setFromPoints(this.points.map((p) => new THREE.Vector3(...p)));
    const dots = new THREE.Points(geometry, new THREE.PointsMaterial({ color: 0x4dd0e1, size: 11, sizeAttenuation: false, depthTest: false }));
    dots.renderOrder = 20;
    dots.raycast = () => {};
    this.markers.add(dots);
    if (this.points.length === 2) {
      const line = new THREE.Line(geometry.clone(), new THREE.LineDashedMaterial({ color: 0x4dd0e1, depthTest: false, dashSize: 1, gapSize: 0 }));
      line.renderOrder = 20;
      line.raycast = () => {};
      this.markers.add(line);
    }
  }

  /** Annotations as dimension lines for the DimensionLayer. */
  dimensionLines() {
    return this.annotations.map((a) => ({ id: `note:${a.id}`, label: a.label, value: a.value_mm, p0: a.p0, p1: a.p1, kind: 'note' }));
  }
}
