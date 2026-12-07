// Face picking: hover and click in any view, shift-click for several faces, highlight overlays.
import * as THREE from 'three';
import { emit } from './bus.js';
import { formatMm2 } from './panels.js';

const DRAG_PIXELS = 4;   // a press that moves more than this is a camera drag, not a click

const SELECTED = new THREE.MeshBasicMaterial({ color: 0x4aa3ff, transparent: true, opacity: 0.55, side: THREE.DoubleSide,
  depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
const HOVER = new THREE.MeshBasicMaterial({ color: 0xffe066, transparent: true, opacity: 0.4, side: THREE.DoubleSide,
  depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });

export class Selector {
  constructor(world, viewport) {
    this.world = world;
    this.viewport = viewport;
    this.enabled = true;
    this.selected = [];          // [{ id, partId, face }]
    this.hover = null;
    this.raycaster = new THREE.Raycaster();
    this.overlays = new Map();   // face id -> mesh (selected faces)
    this.hoverMesh = null;
    this.tooltip = Object.assign(document.createElement('div'), { className: 'tooltip' });
    this.tooltip.hidden = true;
    document.body.append(this.tooltip);
  }

  attach(view) {
    const el = view.el;
    let down = null;
    el.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button, input')) return;
      down = { x: e.clientX, y: e.clientY, button: e.button };
    });
    el.addEventListener('pointerup', (e) => {
      if (!down || down.button !== 0 || !this.enabled) { down = null; return; }
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      down = null;
      if (moved > DRAG_PIXELS) return;
      const hit = this.pick(view, e.clientX, e.clientY, e.altKey ? 1 : 0);
      this.click(hit, e.shiftKey || e.ctrlKey || e.metaKey);
    });
    el.addEventListener('pointermove', (e) => {
      if (!this.enabled || e.buttons) { this._setHover(null); return; }
      this._setHover(this.pick(view, e.clientX, e.clientY, 0), e);
    });
    el.addEventListener('pointerleave', () => this._setHover(null));
  }

  /** Nearest face under the pointer that is not clipped away. `skip` picks a face further behind (Alt-click). */
  pick(view, clientX, clientY, skip = 0) {
    const box = view.el.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - box.left) / box.width) * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, view.camera);
    const meshes = [...this.world.parts.values()].filter((p) => p.root.visible).map((p) => p.mesh);
    const planes = this.viewport.renderer.clippingPlanes || [];
    const hits = this.raycaster.intersectObjects(meshes, false)
      .filter((h) => planes.every((plane) => plane.distanceToPoint(h.point) >= 0));
    const hit = hits[Math.min(skip, hits.length - 1)];
    if (!hit) return null;
    const { partId, triFace, faces } = hit.object.userData;
    const face = faces[triFace[hit.faceIndex]];
    const position = hit.object.geometry.attributes.position;
    const vertices = [hit.face.a, hit.face.b, hit.face.c].map((i) => [position.getX(i), position.getY(i), position.getZ(i)]);
    return { id: face.id, partId, face, point: hit.point, vertices };
  }

  click(hit, additive) {
    if (!hit) {
      if (!additive) this.setSelection([]);
      return;
    }
    const exists = this.selected.some((s) => s.id === hit.id);
    if (additive) this.setSelection(exists ? this.selected.filter((s) => s.id !== hit.id) : [...this.selected, hit]);
    else this.setSelection([hit]);
  }

  setSelection(items) {
    this.selected = items.map(({ id, partId, face }) => ({ id, partId, face }));
    for (const mesh of this.overlays.values()) mesh.parent?.remove(mesh);
    this.overlays.clear();
    for (const item of this.selected) this.overlays.set(item.id, this._overlay(item, SELECTED));
    emit('selection', this.selected);
  }

  selectById(ids) {
    const items = [];
    for (const id of ids) {
      const [partId] = id.split('/');
      const part = this.world.parts.get(partId);
      const face = part?.data.faces.find((f) => f.id === id);
      if (face) items.push({ id, partId, face });
    }
    this.setSelection(items);
  }

  _setHover(hit, event) {
    const id = hit?.id ?? null;
    if (id !== this.hover) {
      this.hover = id;
      this.hoverMesh?.parent?.remove(this.hoverMesh);
      this.hoverMesh = hit ? this._overlay(hit, HOVER) : null;
    }
    this.tooltip.hidden = !hit;
    if (hit && event) {
      this.tooltip.textContent = `${hit.id}  (${formatMm2(hit.face.area_mm2)})`;
      this.tooltip.style.left = `${event.clientX + 14}px`;
      this.tooltip.style.top = `${event.clientY + 14}px`;
    }
  }

  /** A highlight mesh that reuses the part's vertex data but only the triangles of one face. */
  _overlay(item, material) {
    const part = this.world.parts.get(item.partId);
    const faceIndex = part.data.faces.findIndex((f) => f.id === item.id);
    const source = part.mesh.geometry, all = source.index.array, tris = part.data.tri_face;
    const subset = [];
    for (let t = 0; t < tris.length; t++) if (tris[t] === faceIndex) subset.push(all[3 * t], all[3 * t + 1], all[3 * t + 2]);
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', source.attributes.position);
    geometry.setAttribute('normal', source.attributes.normal);
    geometry.setIndex(subset);
    const mesh = new THREE.Mesh(geometry, material);
    mesh.renderOrder = 5;
    mesh.raycast = () => {};   // highlights must never be picked
    part.root.add(mesh);
    return mesh;
  }

  /** Drop selections whose part no longer exists (after the model reloads). */
  refresh() {
    this.hoverMesh = null;
    this.overlays.clear();
    this.selectById(this.selected.map((s) => s.id));
  }
}
