// The scanned duct section: a ghost mesh, an optional point cloud, and cross-section cuts with their area.
// All geometry and all measuring is done by the server (/api/scan/...) in spec millimetres; this file only
// shows it. The scan lives in `world.group`, so it shares the spec's axes (Z up, millimetres).
import * as THREE from 'three';
import { GLTFLoader } from '/static/vendor/three/loaders/GLTFLoader.js';
import { PLYLoader } from '/static/vendor/three/loaders/PLYLoader.js';

const GLB_METRES_TO_MM = 1000;      // the server sends the GLB in metres
const AXES = ['x', 'y', 'z'];
const CLICK_MOVE_PX = 4;            // a pointer that moves further than this was a drag, not a pick
const OUTLINE_COLOR = 0xffd34d;
const HOLE_COLOR = 0xff8a4d;

export class ScanLayer {
  constructor(world, viewport, mainView, els) {
    this.world = world;
    this.viewport = viewport;
    this.mainView = mainView;
    this.els = els;
    this.info = null;
    this.mesh = null;          // THREE.Group holding the GLB (null until loaded)
    this.points = null;        // THREE.Points (null until loaded)
    this.outlines = new THREE.Group();
    this.world.group.add(this.outlines);
    this.picking = false;
    this.lastSection = null;
    this._sectionRequest = 0;  // ignores slow answers that arrive after a newer request
    this._bind();
  }

  /** Ask the server for the scan; show the controls when there is one. Returns true when a scan exists. */
  async load() {
    const response = await fetch('/api/scan');
    this.info = await response.json();
    const { status, controls } = this.els;
    status.textContent = this.info.available ? `${this.info.file}: ${this.info.triangles.toLocaleString()} triangles`
      : this.info.error ?? 'No scan: put a mesh file (GLB, OBJ, STL ...) in duct_studio/scan/';
    status.classList.toggle('error', Boolean(this.info.error));
    controls.hidden = !this.info.available;
    if (!this.info.available) return false;
    this._setRanges();
    this._updateDownload();
    await this._showMesh(this.els.showMesh.checked);
    return true;
  }

  _setRanges() {
    const axis = AXES.indexOf(this.els.axis.value);
    const [lo, hi] = [this.info.bounds_mm[0][axis], this.info.bounds_mm[1][axis]];
    this.els.slider.min = Math.floor(lo); this.els.slider.max = Math.ceil(hi);
    this.els.position.value = Math.round((lo + hi) / 2);
    this.els.slider.value = this.els.position.value;
  }

  _bind() {
    const e = this.els;
    e.showMesh.addEventListener('change', () => this._showMesh(e.showMesh.checked));
    e.opacity.addEventListener('input', () => this._applyOpacity());
    e.showPoints.addEventListener('change', () => this._showPoints(e.showPoints.checked));
    e.count.addEventListener('change', () => { this._updateDownload(); if (e.showPoints.checked) this._showPoints(true, true); });
    e.format.addEventListener('change', () => this._updateDownload());
    e.axis.addEventListener('change', () => { this._setRanges(); this.cut(); });
    e.slider.addEventListener('input', () => { e.position.value = e.slider.value; this.cut(); });
    e.position.addEventListener('change', () => { e.slider.value = e.position.value; this.cut(); });
    e.cut.addEventListener('click', () => this.cut());
    e.clear.addEventListener('click', () => this.clearCut());
    e.pick.addEventListener('click', () => this.setPicking(!this.picking));
    this._bindPicking();
  }

  async _showMesh(on) {
    if (on && !this.mesh) {
      const gltf = await new GLTFLoader().loadAsync(`/api/scan/mesh.glb?v=${this.info.version}`);
      this.mesh = new THREE.Group();
      this.mesh.add(gltf.scene);
      this.mesh.scale.setScalar(GLB_METRES_TO_MM);
      this.mesh.traverse((o) => {
        if (!o.isMesh) return;
        o.material.transparent = true;
        o.material.depthWrite = false;     // a see-through scan must not hide what is behind it
        o.material.side = THREE.DoubleSide;
      });
      this.world.group.add(this.mesh);
      this._applyOpacity();
    }
    if (this.mesh) this.mesh.visible = on;
  }

  _applyOpacity() {
    const opacity = Number(this.els.opacity.value);
    this.mesh?.traverse((o) => { if (o.isMesh) o.material.opacity = opacity; });
  }

  async _showPoints(on, reload = false) {
    if (reload && this.points) { this.world.group.remove(this.points); this.points.geometry.dispose(); this.points = null; }
    if (on && !this.points) {
      const geometry = await new PLYLoader().loadAsync(this._cloudUrl('ply'));
      const material = new THREE.PointsMaterial({ size: 2, sizeAttenuation: false, vertexColors: Boolean(geometry.getAttribute('color')) });
      this.points = new THREE.Points(geometry, material);
      this.points.frustumCulled = false;
      this.world.group.add(this.points);
    }
    if (this.points) this.points.visible = on;
  }

  _cloudUrl(format) {
    return `/api/scan/points.${format}?n=${this.els.count.value}`;
  }

  _updateDownload() {
    this.els.download.href = `${this._cloudUrl(this.els.format.value)}&download=1`;
  }

  /** Scene-space bounding box of whatever the scan shows (empty when nothing is loaded). */
  box() {
    this.world.scene.updateMatrixWorld(true);
    const box = new THREE.Box3();
    if (this.mesh) box.setFromObject(this.mesh);
    return box;
  }

  /** Cut the scan at the chosen axis and position, show the outline and the measured area. */
  async cut() {
    if (!this.info?.available) return;
    const axis = this.els.axis.value, at = Number(this.els.position.value);
    if (!Number.isFinite(at)) return;
    const ticket = ++this._sectionRequest;
    const response = await fetch(`/api/scan/section?axis=${axis}&at=${at}`);
    const result = await response.json();
    if (ticket !== this._sectionRequest) return;
    if (!response.ok) { this.els.result.textContent = result.error; return; }
    this.lastSection = result;
    this._drawOutlines(result);
    this._describe(result);
    document.body.dataset.scanCut = `${axis}:${at}:${result.area_mm2}`;   // lets the browser test see the answer
  }

  clearCut() {
    this._sectionRequest++;
    this.lastSection = null;
    this._drawOutlines({ shapes: [] });
    this.els.result.textContent = 'Pick a position and press Cut.';
  }

  _drawOutlines(result) {
    for (const line of [...this.outlines.children]) { this.outlines.remove(line); line.geometry.dispose(); }
    const addLoop = (ring, color) => {
      const geometry = new THREE.BufferGeometry().setFromPoints(ring.map((p) => new THREE.Vector3(...p)));
      this.outlines.add(new THREE.LineLoop(geometry, new THREE.LineBasicMaterial({ color, depthTest: false })));
    };
    for (const shape of result.shapes) {
      addLoop(shape.outline, OUTLINE_COLOR);
      shape.holes.forEach((hole) => addLoop(hole, HOLE_COLOR));
    }
  }

  _describe(result) {
    const { shapes, area_mm2: area, open_paths: open } = result;
    if (!shapes.length) {
      this.els.result.textContent = open ? `The cut crosses the scan but no closed outline forms (${open} open lines): a gap in the scan.`
        : 'The scan does not reach this position.';
      return;
    }
    const lines = [`Area ${(area / 1e6).toFixed(4)} m² (${Math.round(area).toLocaleString()} mm²)`];
    lines.push(`Equivalent round diameter ${result.equivalent_diameter_mm} mm (largest shape)`);
    if (shapes.length > 1) lines.push(`${shapes.length} shapes: ${shapes.map((s) => Math.round(s.area_mm2).toLocaleString()).join(', ')} mm²`);
    if (open) lines.push(`Warning: ${open} open line(s), a gap in the scan, so the area may read low.`);
    this.els.result.textContent = lines.join('\n');
  }

  // ---- click on the scan to put the cut there ----
  setPicking(on) {
    this.picking = on;
    this.els.pick.classList.toggle('on', on);
    this.mainView.el.style.cursor = on ? 'crosshair' : '';
  }

  _bindPicking() {
    let down = null;
    const el = this.mainView.el;
    el.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY }; });
    el.addEventListener('pointerup', (e) => {
      if (!this.picking || !down) return;
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      down = null;
      if (moved <= CLICK_MOVE_PX) this.pickAt(e.clientX, e.clientY);
    });
  }

  /** Cut where the pointer touches the scan (client pixel coordinates in the 3D view). */
  pickAt(clientX, clientY) {
    if (!this.mesh?.visible) return false;
    const box = this.mainView.el.getBoundingClientRect();
    const ndc = new THREE.Vector2((clientX - box.left) / box.width * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, this.mainView.camera);
    const hit = raycaster.intersectObject(this.mesh, true)[0];
    if (!hit) return false;
    const spec = this.world.group.worldToLocal(hit.point.clone());   // scene metres back to spec millimetres
    const at = Math.round(spec.getComponent(AXES.indexOf(this.els.axis.value)));
    this.els.position.value = at;
    this.els.slider.value = at;
    this.cut();
    return true;
  }
}

/** Collect the scan panel's elements from the page. */
export function scanElements() {
  const $ = (id) => document.getElementById(id);
  return {
    status: $('scan-status'), controls: $('scan-controls'), showMesh: $('scan-show'), opacity: $('scan-opacity'),
    showPoints: $('scan-points'), count: $('scan-count'), axis: $('scan-axis'), position: $('scan-pos'),
    slider: $('scan-slider'), cut: $('scan-cut'), pick: $('scan-pick'), clear: $('scan-clear'), result: $('scan-result'),
    format: $('scan-format'), download: $('scan-download'),
  };
}
