// Section cuts: up to three clipping planes (one per axis) and an x-ray switch per material.
import { clipPlane } from './coords.js';

const AXES = ['x', 'y', 'z'];
const XRAY_OPACITY = 0.22;

export class SectionTool {
  constructor(world, viewport, holder) {
    this.world = world;
    this.viewport = viewport;
    this.cuts = AXES.map(() => ({ on: false, position: 0, keepAbove: false }));
    this.rows = [];
    this._build(holder);
  }

  _build(holder) {
    holder.replaceChildren();
    AXES.forEach((name, i) => {
      const row = document.createElement('div');
      row.className = 'cut';
      row.dataset.axis = name;
      row.innerHTML = `<label><input type="checkbox" class="cut-on"> ${name.toUpperCase()}</label>
        <input type="range" class="cut-slider" step="10">
        <input type="number" class="cut-number" step="10">
        <button class="cut-flip" title="Keep the other side">flip</button>`;
      const $ = (sel) => row.querySelector(sel);
      $('.cut-on').addEventListener('change', (e) => this.update(i, { on: e.target.checked }));
      $('.cut-slider').addEventListener('input', (e) => this.update(i, { position: Number(e.target.value) }));
      $('.cut-number').addEventListener('change', (e) => this.update(i, { position: Number(e.target.value) }));
      $('.cut-flip').addEventListener('click', () => this.update(i, { keepAbove: !this.cuts[i].keepAbove }));
      holder.append(row);
      this.rows.push(row);
    });
  }

  /** Set slider ranges from the model bounds (spec mm). */
  setBounds(bounds, keepPositions = false) {
    AXES.forEach((_, i) => {
      const lo = Math.floor(bounds.min[i] / 10) * 10 - 500, hi = Math.ceil(bounds.max[i] / 10) * 10 + 500;
      const slider = this.rows[i].querySelector('.cut-slider');
      slider.min = lo; slider.max = hi;
      if (!keepPositions) this.cuts[i].position = Math.round((bounds.min[i] + bounds.max[i]) / 20) * 10;
      this._sync(i);
    });
    this.apply();
  }

  update(i, changes) {
    Object.assign(this.cuts[i], changes);
    this._sync(i);
    this.apply();
  }

  _sync(i) {
    const c = this.cuts[i], row = this.rows[i];
    row.querySelector('.cut-on').checked = c.on;
    row.querySelector('.cut-slider').value = c.position;
    row.querySelector('.cut-number').value = c.position;
    row.querySelector('.cut-flip').classList.toggle('on', c.keepAbove);
  }

  apply() {
    this.viewport.renderer.clippingPlanes = this.cuts
      .map((c, i) => (c.on ? clipPlane(i, c.position, c.keepAbove) : null)).filter(Boolean);
  }

  clear() {
    this.cuts.forEach((c, i) => { c.on = false; c.keepAbove = false; this._sync(i); });
    this.apply();
  }

  /** Cut lengthwise through the middle of the duct (Y = 0), keeping the far half so the front view looks inside. */
  halfSection() {
    this.clear();
    this.update(1, { on: true, position: 0, keepAbove: true });
  }

  /** Make one material see-through (or solid again). */
  setXray(materialKey, on) {
    const material = this.world.materials.get(materialKey);
    material.transparent = on;
    material.opacity = on ? XRAY_OPACITY : 1;
    material.depthWrite = !on;
    material.needsUpdate = true;
  }
}
