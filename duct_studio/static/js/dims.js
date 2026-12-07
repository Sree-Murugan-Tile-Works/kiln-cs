// Dimension lines (from the spec) drawn in 3D, plus text labels placed over every view.
import * as THREE from 'three';
import { toScene } from './coords.js';

const COLORS = { spec: 0xffc857, note: 0x4dd0e1 };
const MIN_PIXELS = 36;   // hide a label when its line is shorter than this on screen
const SMALL_VIEW_PIXELS = 360;   // views narrower than this get smaller labels
const NUDGE_STEPS = [0, 1, -1, 2, -2, 3, -3];   // a label that overlaps another is moved up or down by this many label heights
const GAP = 2;           // px kept between labels

/** Label groups the user can switch on and off (Display panel). */
export const GROUPS = { sizes: 'Part sizes', openings: 'Openings', notes: 'Measurements' };

/** Which group a dimension belongs to: saved or measured lengths are `notes`, opening lines are `openings`. */
export function groupOf(d) {
  if (d.kind === 'note') return 'notes';
  return /\/[^/]*opening/.test(d.id) || d.label.startsWith('opening') ? 'openings' : 'sizes';
}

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
    this.groups = { sizes: true, openings: true, notes: true };
    this.lines = new THREE.Group();
    this.lines.renderOrder = 10;
    world.group.add(this.lines);
    this.labelSets = new Map();   // view id -> { holder, elements: Map(dim id -> div) }
    viewport.beforeRender.push((view, rect) => this.updateLabels(view, rect));
    this._buildGroupControls();
  }

  /** Check boxes for the label groups, under the "Dimensions" option of the Display panel. */
  _buildGroupControls() {
    const anchor = document.getElementById('opt-dims')?.closest('label');
    if (!anchor) return;
    const box = Object.assign(document.createElement('div'), { id: 'dim-groups', className: 'dim-groups' });
    for (const [key, text] of Object.entries(GROUPS)) {
      const label = document.createElement('label');
      const input = Object.assign(document.createElement('input'), { type: 'checkbox', checked: true });
      input.dataset.group = key;
      input.addEventListener('change', () => this.setGroup(key, input.checked));
      label.append(input, ` ${text}`);
      box.append(label);
    }
    anchor.after(box);
  }

  setGroup(group, on) {
    this.groups[group] = on;
    this._applyLineVisibility();
  }

  _applyLineVisibility() {
    this.dims.forEach((d, i) => { if (this.lines.children[i]) this.lines.children[i].visible = this.groups[groupOf(d)]; });
  }

  /** Short-lived lengths, e.g. the selected edge; they are drawn with the others and replaced on every call. */
  setTransient(dims) {
    this.transient = dims;
    this.setDimensions(this.base ?? []);
  }

  setDimensions(base) {
    this.base = base;
    const dims = [...base, ...(this.transient ?? [])];
    this.dims = dims;
    for (const child of [...this.lines.children]) { this.lines.remove(child); child.geometry.dispose(); }
    for (const d of dims) {
      const geometry = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(...d.p0), new THREE.Vector3(...d.p1)]);
      const line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: COLORS[d.kind ?? 'spec'], depthTest: false, transparent: true }));
      line.renderOrder = 10;
      this.lines.add(line);
    }
    this._applyLineVisibility();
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
    set.holder.classList.toggle('small', rect.w < SMALL_VIEW_PIXELS);
    if (!this.enabled) return;
    const a = new THREE.Vector3(), b = new THREE.Vector3();
    const candidates = [];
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
      const show = partVisible && this.groups[groupOf(d)] && onScreen && length >= MIN_PIXELS;
      el.style.display = show ? 'block' : 'none';
      if (show) candidates.push({ el, x: mx, y: my, length, note: d.kind === 'note' });
    }
    this._declutter(candidates, rect);
  }

  /**
   * Place the labels so that none covers another: the longest lines (and your own measurements) keep their
   * spot; a label that would overlap is moved up or down by whole label heights, and hidden if no free spot
   * is found within a few steps.
   */
  _declutter(candidates, rect) {
    candidates.sort((p, q) => (q.note - p.note) || (q.length - p.length));
    const placed = [];
    for (const item of candidates) {
      const w = item.el.offsetWidth, h = item.el.offsetHeight;
      let spot = null;
      for (const step of NUDGE_STEPS) {
        const y = item.y + step * (h + GAP);
        const box = { l: item.x - w / 2, r: item.x + w / 2, t: y - h / 2, b: y + h / 2 };
        if (box.t < 0 || box.b > rect.h) continue;
        if (!placed.some((o) => box.l < o.r + GAP && box.r > o.l - GAP && box.t < o.b + GAP && box.b > o.t - GAP)) { spot = { box, y }; break; }
      }
      if (!spot) { item.el.style.display = 'none'; continue; }
      placed.push(spot.box);
      item.el.style.transform = `translate(${item.x}px, ${spot.y}px) translate(-50%, -50%)`;
    }
  }
}
