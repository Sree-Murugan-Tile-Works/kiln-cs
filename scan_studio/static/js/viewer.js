// The 3D view of Scan Studio: the scan (moved by the placement matrix the server owns), the P1 / P2 markers,
// cut outlines, the point cloud and the extracted model. Geometry and measuring live on the server; this draws.
// The scene is the model's own space: millimetres, Z up.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { GLTFLoader } from '/static/vendor/three/loaders/GLTFLoader.js';
import { PLYLoader } from '/static/vendor/three/loaders/PLYLoader.js';
import { buildScanModel } from './scan_model.js';
import { buildTunnelModel, overlayOnScan } from './tunnel_model.js';

const GLB_METRES_TO_MM = 1000;      // the server sends the GLB in metres
const CLICK_MOVE_PX = 4;            // a pointer that moves further than this was a drag, not a click
const MARKER_RADIUS_MM = 30;
const MARKER_COLORS = { p1: 0xff5d5d, p2: 0x4dd17a };
const OUTLINE_COLORS = { cut: 0xffd34d, hole: 0xff8a4d, p1: 0xff5d5d, p2: 0x4dd17a };
const VIEWS = { top: [0, 0, 1], front: [0, -1, 0.0001], side: [1, 0, 0.0001], iso: [1, -1, 0.8] };

function labelSprite(text, color) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d');
  ctx.font = 'bold 84px system-ui, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillStyle = `#${color.toString(16).padStart(6, '0')}`;
  ctx.fillText(text, 64, 70);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), depthTest: false }));
  sprite.scale.setScalar(160);
  sprite.renderOrder = 10;
  return sprite;
}

export class ScanViewer {
  constructor(container, hint) {
    THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
    this.container = container;
    this.hint = hint;
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    container.prepend(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x0e1216);
    this.camera = new THREE.PerspectiveCamera(45, 1, 10, 200000);
    this.camera.up.set(0, 0, 1);
    this.camera.position.set(4000, -4000, 3000);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.scene.add(new THREE.AmbientLight(0xffffff, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(1, -1, 2);
    this.scene.add(sun);
    const grid = new THREE.GridHelper(20000, 40, 0x3a4652, 0x232b33);
    grid.rotation.x = Math.PI / 2;   // GridHelper lies in XZ; the model's floor is XY
    this.scene.add(grid, new THREE.AxesHelper(500));

    this.mover = new THREE.Group();        // the scan: its matrix is the placement
    this.mover.matrixAutoUpdate = false;
    this.scene.add(this.mover);
    this.placement = new THREE.Matrix4();
    this.centre = new THREE.Vector3();
    this.bounds = new THREE.Box3(new THREE.Vector3(-1000, -1000, -1000), new THREE.Vector3(1000, 1000, 1000));
    this.mesh = this.points = this.model = null;
    this.outlines = new THREE.Group();
    this.markers = new THREE.Group();
    this.scene.add(this.outlines, this.markers);

    this.moveMode = false;
    this.pickMode = null;                  // 'p1' / 'p2' while the next click marks that tap
    this.onPick = () => {};                // (name, point Vector3)
    this.onMoveEnd = () => {};             // (shift Vector3)
    this._bindPointer();
    new ResizeObserver(() => this._resize()).observe(container);
    this._resize();
    const loop = () => { this.controls.update(); this.renderer.render(this.scene, this.camera); requestAnimationFrame(loop); };
    loop();
  }

  _resize() {
    const { clientWidth: w, clientHeight: h } = this.container;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
  }

  // ---- the scan ----
  async loadMesh(url) {
    const gltf = await new GLTFLoader().loadAsync(url);
    this.mesh?.removeFromParent();
    this.mesh = new THREE.Group();
    this.mesh.add(gltf.scene);
    this.mesh.scale.setScalar(GLB_METRES_TO_MM);
    this.mesh.traverse((o) => {
      if (!o.isMesh) return;
      o.material.transparent = true;
      o.material.depthWrite = false;     // a see-through scan must not hide what is behind it
      o.material.side = THREE.DoubleSide;
    });
    this.mover.add(this.mesh);
  }

  setOpacity(opacity) {
    this.mesh?.traverse((o) => { if (o.isMesh) o.material.opacity = opacity; });
  }

  setMeshVisible(on) { if (this.mesh) this.mesh.visible = on; }

  /** Apply the server's placement (16 numbers, row-major) and remember the scan's centre and bounds (mm). */
  setPlacement(rowMajor, centre, bounds) {
    this.placement.set(...rowMajor);
    this.centre.set(...centre);
    this.bounds.set(new THREE.Vector3(...bounds[0]), new THREE.Vector3(...bounds[1]));
    this._setMoverMatrix(this.placement);
  }

  _setMoverMatrix(matrix) {
    this.mover.matrix.copy(matrix);
    this.mover.matrixWorldNeedsUpdate = true;
  }

  /** Show the scan moved by `shift` and turned `turnDeg` about the vertical through its centre (not saved). */
  previewMove(shift, turnDeg = 0) {
    const turn = new THREE.Matrix4().makeRotationZ(THREE.MathUtils.degToRad(turnDeg));
    const centre = new THREE.Vector3(this.centre.x, this.centre.y, 0);
    const offset = shift.clone().add(centre).sub(centre.clone().applyMatrix4(turn));
    const move = new THREE.Matrix4().makeTranslation(offset.x, offset.y, offset.z).multiply(turn);
    this._setMoverMatrix(move.multiply(this.placement));
  }

  async showPoints(url) {
    this.hidePoints();
    const geometry = await new PLYLoader().loadAsync(url);
    const material = new THREE.PointsMaterial({ size: 2, sizeAttenuation: false, vertexColors: Boolean(geometry.getAttribute('color')) });
    this.points = new THREE.Points(geometry, material);   // already placed by the server
    this.points.frustumCulled = false;
    this.scene.add(this.points);
  }

  hidePoints() {
    if (!this.points) return;
    this.points.removeFromParent();
    this.points.geometry.dispose();
    this.points = null;
  }

  // ---- overlays ----
  clearOutlines() {
    for (const line of [...this.outlines.children]) { this.outlines.remove(line); line.geometry.dispose(); }
  }

  /** Draw closed outlines (arrays of [x, y, z] mm) in a named colour: cut, hole, p1 or p2. */
  drawOutline(ring, kind = 'cut') {
    const geometry = new THREE.BufferGeometry().setFromPoints(ring.map((p) => new THREE.Vector3(...p)));
    this.outlines.add(new THREE.LineLoop(geometry, new THREE.LineBasicMaterial({ color: OUTLINE_COLORS[kind], depthTest: false })));
  }

  setMarkers(taps) {
    for (const child of [...this.markers.children]) this.markers.remove(child);
    for (const [name, point] of Object.entries(taps)) {
      if (!point) continue;
      const color = MARKER_COLORS[name];
      const sphere = new THREE.Mesh(new THREE.SphereGeometry(MARKER_RADIUS_MM, 16, 12),
        new THREE.MeshBasicMaterial({ color, depthTest: false }));
      sphere.renderOrder = 9;
      sphere.position.set(...point);
      const label = labelSprite(name.toUpperCase(), color);
      label.position.set(point[0], point[1], point[2] + 120);
      this.markers.add(sphere, label);
    }
  }

  showModel(model) {
    this.model?.removeFromParent();
    this.model = buildScanModel(model);
    this.scene.add(this.model);
  }

  setModelVisible(on) { if (this.model) this.model.visible = on; }

  /** The clean tunnel (tunnel_model.js), laid over the scan in the scan's own frame. */
  showTunnel(model) {
    this.tunnel?.removeFromParent();
    this.tunnel = overlayOnScan(buildTunnelModel(model));
    this.scene.add(this.tunnel);
  }

  setTunnelVisible(on) { if (this.tunnel) this.tunnel.visible = on; }

  // ---- camera ----
  frame() {
    const size = this.bounds.getSize(new THREE.Vector3()).length() || 2000;
    this.controls.target.copy(this.bounds.getCenter(new THREE.Vector3()));
    this._lookFrom(VIEWS.iso, size);
  }

  setView(name) {
    this.controls.target.copy(this.bounds.getCenter(new THREE.Vector3()));
    this._lookFrom(VIEWS[name], this.bounds.getSize(new THREE.Vector3()).length() || 2000);
  }

  _lookFrom(direction, size) {
    const distance = (size / 2) / Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 1.1;
    this.camera.position.copy(this.controls.target).addScaledVector(new THREE.Vector3(...direction).normalize(), distance);
    this.controls.update();
  }

  // ---- picking and moving ----
  /** Where a screen position touches the scan: { point (mm, model frame) } or null. */
  pickMesh(clientX, clientY) {
    if (!this.mesh?.visible) return null;
    const box = this.renderer.domElement.getBoundingClientRect();
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(new THREE.Vector2((clientX - box.left) / box.width * 2 - 1,
      -((clientY - box.top) / box.height) * 2 + 1), this.camera);
    this.scene.updateMatrixWorld(true);
    const hit = raycaster.intersectObject(this.mesh, true)[0];
    return hit ? { point: hit.point.clone(), ray: raycaster } : null;
  }

  _bindPointer() {
    const el = this.container;
    let click = null, drag = null;
    // capture phase: in "drag to move" mode this runs before OrbitControls, which then never sees the press
    el.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      click = { x: e.clientX, y: e.clientY };
      if (!this.moveMode) return;
      const hit = this.pickMesh(e.clientX, e.clientY);
      if (!hit) return;
      e.stopPropagation(); e.preventDefault();
      const vertical = e.shiftKey;
      const normal = vertical ? this.camera.getWorldDirection(new THREE.Vector3()).setZ(0) : new THREE.Vector3(0, 0, 1);
      if (normal.lengthSq() < 1e-9) normal.set(1, 0, 0);
      drag = { start: hit.point, vertical, shift: new THREE.Vector3(),
               plane: new THREE.Plane().setFromNormalAndCoplanarPoint(normal.normalize(), hit.point) };
      el.setPointerCapture(e.pointerId);
      click = null;
    }, true);
    el.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const box = this.renderer.domElement.getBoundingClientRect();
      const raycaster = new THREE.Raycaster();
      raycaster.setFromCamera(new THREE.Vector2((e.clientX - box.left) / box.width * 2 - 1,
        -((e.clientY - box.top) / box.height) * 2 + 1), this.camera);
      const target = new THREE.Vector3();
      if (!raycaster.ray.intersectPlane(drag.plane, target)) return;
      drag.shift.copy(target).sub(drag.start);
      if (drag.vertical) drag.shift.set(0, 0, drag.shift.z); else drag.shift.z = 0;
      this.previewMove(drag.shift);
    });
    el.addEventListener('pointerup', (e) => {
      if (drag) {
        const shift = drag.shift.clone();
        drag = null;
        if (shift.length() > 0.5) this.onMoveEnd(shift); else this._setMoverMatrix(this.placement);
        return;
      }
      if (!this.pickMode || !click) return;
      const moved = Math.hypot(e.clientX - click.x, e.clientY - click.y);
      click = null;
      if (moved > CLICK_MOVE_PX) return;
      const hit = this.pickMesh(e.clientX, e.clientY);
      if (hit) this.onPick(this.pickMode, hit.point);
    });
  }
}
