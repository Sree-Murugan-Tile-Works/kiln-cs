// Dimension lines (from the spec) drawn in 3D, plus text labels placed over every view.
import * as THREE from 'three';
import { toScene } from './coords.js';

const COLORS = { spec: 0xffc857, note: 0x4dd0e1 };
const MIN_PIXELS = 36;   // hide a label when its line is shorter than this on screen

/** A length in millimetres, always with its unit: `1475 mm`, `6324.6 mm`. */
export function formatMm(value) {
  return `${Number.isInteger(value) ? value : Number(value).toFixed(1)} mm`;
}

export class DimensionLayer {
  constructor(world, viewport) {
    this.world = world;
    this.viewport = viewport;
    this.dims = [];          // { id, label, value, p0, p1 } in spec mm
    this.enabled = true;
    this.lines = new THREE.Group();
    this.lines.renderOrder = 10;
    world.group.add(this.lines);
    this.labelSets = new Map();   // view id -> { holder, elements: Map(dim id -> div) }
    viewport.beforeRender.push((view, rect) => this.updateLabels(view, rect));
  }

  setDimensions(dims) {
    this.dims = dims;
    for (const child of [...this.lines.children]) { this.lines.remove(child); child.geometry.dispose(); }
    for (const d of dims) {
      const geometry = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...d.p0), new THREE.Vector3(...d.p1)]);
      const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: COLORS[d.kind ?? 'spec'], depthTest: false, transparent: true }));
      line.renderOrder = 10;
      this.lines.add(line);
    }
    for (const set of this.labelSets.values()) { set.holder.replaceChildren(); set.elements.clear(); }
  }

  setEnabled(on) {
    this.enabled = on;
    this.lines.visible = on;
    if (!on) {
      for (const set of this.labelSets.values()) { set.holder.replaceChildren(); set.elements.clear(); }
    }
  }

  _labels(view) {
    if (!this.labelSets.has(view.id)) {
      const holder = Object.assign(document.createElement('div'), { className: 'labels' });
      view.el.append(holder);
      this.labelSets.set(view.id, { holder, elements: new Map() });
    }
    return this.labelSets.get(view.id);
  }

  updateLabels(view, rect) {
    const set = this._labels(view);
    if (!this.enabled) return;
    const a = new THREE.Vector3(), b = new THREE.Vector3();
    for (const d of this.dims) {
      let el = set.elements.get(d.id);
      if (!el) {
        el = Object.assign(document.createElement('div'), { className: `dim-label ${d.kind ?? 'spec'}`, textContent: `${d.label} ${formatMm(d.value)}` });
        el.dataset.dim = d.id;
        set.holder.append(el);
        set.elements.set(d.id, el);
      }
      const partVisible = this.world.parts.get(d.id.split('/')[0])?.root.visible !== false;
      a.copy(toScene(d.p0)).project(view.camera);
      b.copy(toScene(d.p1)).project(view.camera);
      const px = (n) => [(n.x + 1) / 2 * rect.w, (1 - n.y) / 2 * rect.h];
      const [ax, ay] = px(a), [bx, by] = px(b);
      const length = Math.hypot(ax - bx, ay - by);
      const mx = (ax + bx) / 2, my = (ay + by) / 2;
      const onScreen = a.z < 1 && b.z < 1 && mx > 0 && mx < rect.w && my > 0 && my < rect.h;
      const show = partVisible && onScreen && length >= MIN_PIXELS;
      el.style.display = show ? 'block' : 'none';
      if (show) el.style.transform = `translate(${mx}px, ${my}px) translate(-50%, -50%)`;
    }
  }
}
