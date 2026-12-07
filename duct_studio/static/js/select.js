// Face and edge picking: hover and click in any view, shift-click for several, highlight overlays.
import * as THREE from 'three';
import { emit } from './bus.js';
import { formatMm } from './dims.js';
import { formatMm2 } from './panels.js';

const DRAG_PIXELS = 4;   // a press that moves more than this is a camera drag, not a click
const EDGE_PIXELS = 8;   // an edge is picked when the pointer is this close to it (screen pixels)
const EDGE_RADIUS_MM = 6;   // thickness of the drawn highlight line
const EDGE_SELECTED = new THREE.MeshBasicMaterial({ color: 0x4aa3ff, depthTest: false, transparent: true });
const EDGE_HOVER = new THREE.MeshBasicMaterial({ color: 0xffe066, depthTest: false, transparent: true });
const UP = new THREE.Vector3(0, 1, 0);

export const isEdgeId = (id) => id.includes('/edge:');

const SELECTED = new THREE.MeshBasicMaterial({ color: 0x4aa3ff, transparent: true, opacity: 0.55, side: THREE.DoubleSide,
  depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
const HOVER = new THREE.MeshBasicMaterial({ color: 0xffe066, transparent: true, opacity: 0.4, side: THREE.DoubleSide,
  depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });

export class Selector {
  constructor(world, viewport) {
    this.world = world;
    this.viewport = viewport;
    this.enabled = true;
    this.filter = 'both';        // what a click can pick: 'faces', 'edges' or 'both' (an edge wins when close)
    this.selected = [];          // [{ id, partId, kind: 'face'|'edge', face | edge }]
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
      const hit = this.pickTarget(view, e.clientX, e.clientY, e.altKey ? 1 : 0);
      this.click(hit, e.shiftKey || e.ctrlKey || e.metaKey);
    });
    el.addEventListener('pointermove', (e) => {
      if (!this.enabled || e.buttons) { this._setHover(null); return; }
      this._setHover(this.pickTarget(view, e.clientX, e.clientY, 0), e);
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
    return { id: face.id, partId, kind: 'face', face, point: hit.point, vertices };
  }

  /** What a click would select: a face, an edge or (filter 'both') the edge when one is close, else the face. */
  pickTarget(view, clientX, clientY, skip = 0) {
    const face = this.pick(view, clientX, clientY, skip);
    if (this.filter === 'faces') return face;
    const edge = this.pickEdge(view, clientX, clientY, face);
    return this.filter === 'edges' ? edge : (edge ?? face);
  }

  /**
   * The edge closest to the pointer within EDGE_PIXELS, ignoring edges behind the surface under the pointer
   * (`faceHit`) and edges cut away by a section plane.
   */
  pickEdge(view, clientX, clientY, faceHit) {
    const box = view.el.getBoundingClientRect(), camera = view.camera;
    camera.updateMatrixWorld();
    const px = clientX - box.left, py = clientY - box.top;
    const planes = this.viewport.renderer.clippingPlanes || [];
    const depthOf = (p) => -p.clone().applyMatrix4(camera.matrixWorldInverse).z;
    const pixel = (p) => { const n = p.clone().project(camera); return [(n.x * 0.5 + 0.5) * box.width, (-n.y * 0.5 + 0.5) * box.height]; };
    const hitDepth = faceHit ? depthOf(faceHit.point) : Infinity;
    const metresPerPixel = (depth) => camera.isOrthographicCamera
      ? (camera.top - camera.bottom) / camera.zoom / box.height
      : 2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * depth / box.height;
    let best = null;
    for (const [partId, part] of this.world.parts) {
      if (!part.root.visible) continue;
      for (const edge of part.data.edges ?? []) {
        const pts = edge.points.map((p) => this.world.group.localToWorld(new THREE.Vector3(...p)));
        for (let i = 0; i + 1 < pts.length; i++) {
          const [a, b] = [pts[i], pts[i + 1]];
          if (depthOf(a) <= 0 || depthOf(b) <= 0) continue;           // behind the camera
          const [pa, pb] = [pixel(a), pixel(b)];
          const dx = pb[0] - pa[0], dy = pb[1] - pa[1], len2 = dx * dx + dy * dy;
          const t = len2 ? Math.max(0, Math.min(1, ((px - pa[0]) * dx + (py - pa[1]) * dy) / len2)) : 0;
          const distance = Math.hypot(px - (pa[0] + t * dx), py - (pa[1] + t * dy));
          if (distance > EDGE_PIXELS) continue;
          const point = a.clone().lerp(b, t);
          if (planes.some((plane) => plane.distanceToPoint(point) < 0)) continue;
          if (depthOf(point) > hitDepth + 2 * EDGE_PIXELS * metresPerPixel(depthOf(point)) + 0.002) continue;   // behind a surface
          const depth = depthOf(point);
          // closest on screen wins; edges within a pixel of each other (seen end-on) go to the one nearest the camera
          if (best && (distance > best.distance + 1 || (distance > best.distance - 1 && depth >= best.depth))) continue;
          best = { distance, depth, id: edge.id, partId, kind: 'edge', edge, point };
        }
      }
    }
    return best;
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
    this.selected = items.map(({ id, partId, kind, face, edge }) => (kind === 'edge' ? { id, partId, kind, edge } : { id, partId, kind: 'face', face }));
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
      if (isEdgeId(id)) {
        const edge = part?.data.edges?.find((e) => e.id === id);
        if (edge) items.push({ id, partId, kind: 'edge', edge });
        continue;
      }
      const face = part?.data.faces.find((f) => f.id === id);
      if (face) items.push({ id, partId, kind: 'face', face });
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
      this.tooltip.textContent = hit.kind === 'edge' ? `${hit.id}  (${formatMm(hit.edge.length_mm)})` : `${hit.id}  (${formatMm2(hit.face.area_mm2)})`;
      this.tooltip.style.left = `${event.clientX + 14}px`;
      this.tooltip.style.top = `${event.clientY + 14}px`;
    }
  }

  /** A highlight for an edge: thin cylinders along its points, in the model group (spec mm). */
  _edgeOverlay(item, material) {
    const group = new THREE.Group();
    const pts = item.edge.points.map((p) => new THREE.Vector3(...p));
    for (let i = 0; i + 1 < pts.length; i++) {
      const direction = pts[i + 1].clone().sub(pts[i]);
      const mesh = new THREE.Mesh(new THREE.CylinderGeometry(EDGE_RADIUS_MM, EDGE_RADIUS_MM, direction.length(), 8), material);
      mesh.position.copy(pts[i]).addScaledVector(direction, 0.5);
      mesh.quaternion.setFromUnitVectors(UP, direction.normalize());
      mesh.raycast = () => {};
      group.add(mesh);
    }
    group.renderOrder = 6;
    group.traverse((o) => { o.renderOrder = 6; });
    group.userData.disposeGeometry = true;
    this.world.group.add(group);
    return group;
  }

  /** A highlight mesh that reuses the part's vertex data but only the triangles of one face. */
  _overlay(item, material) {
    if (item.kind === 'edge') return this._edgeOverlay(item, material === HOVER ? EDGE_HOVER : EDGE_SELECTED);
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
