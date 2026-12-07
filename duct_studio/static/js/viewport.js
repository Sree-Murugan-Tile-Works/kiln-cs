// One WebGL canvas shared by several views (3D, top, side ...). Each view is a transparent <div> over
// the canvas; every frame we render the scene into that div's rectangle with its own camera.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';

export class Viewport {
  constructor(canvas, world) {
    this.canvas = canvas;
    this.world = world;
    this.views = [];
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
    this.renderer.setScissorTest(true);
    this.renderer.localClippingEnabled = true;
    this.beforeRender = [];   // callbacks (view) => void, e.g. to update dimension labels
    this._loop = this._loop.bind(this);
    requestAnimationFrame(this._loop);
  }

  /** Register a view. `rotate: false` gives a pan/zoom-only (orthographic) view. */
  addView({ id, el, camera, rotate = true, background = 0x14181d }) {
    const controls = new OrbitControls(camera, el);
    controls.enableDamping = true;
    controls.dampingFactor = 0.12;
    controls.enableRotate = rotate;
    controls.screenSpacePanning = true;
    if (!rotate) controls.mouseButtons = { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
    const view = { id, el, camera, controls, background: new THREE.Color(background) };
    this.views.push(view);
    return view;
  }

  view(id) { return this.views.find((v) => v.id === id); }

  _resize() {
    const ratio = window.devicePixelRatio || 1;
    const w = this.canvas.clientWidth, h = this.canvas.clientHeight;
    if (this.canvas.width !== Math.round(w * ratio) || this.canvas.height !== Math.round(h * ratio)) {
      this.renderer.setPixelRatio(ratio);
      this.renderer.setSize(w, h, false);
    }
  }

  /** Pixel rectangle of a view inside the canvas (CSS pixels, origin top-left). */
  rect(view) {
    const c = this.canvas.getBoundingClientRect(), r = view.el.getBoundingClientRect();
    return { x: r.left - c.left, y: r.top - c.top, w: r.width, h: r.height };
  }

  _loop() {
    this._resize();
    const bg = new THREE.Color();
    for (const view of this.views) {
      if (view.el.offsetParent === null) continue; // hidden view
      const r = this.rect(view);
      if (r.w < 2 || r.h < 2) continue;
      view.controls.update();
      const aspect = r.w / r.h;
      if (view.camera.isPerspectiveCamera) view.camera.aspect = aspect;
      else this._fitOrtho(view, aspect);
      view.camera.updateProjectionMatrix();
      const glY = this.canvas.clientHeight - r.y - r.h;
      this.renderer.setViewport(r.x, glY, r.w, r.h);
      this.renderer.setScissor(r.x, glY, r.w, r.h);
      this.world.scene.background = bg.copy(view.background);
      this.renderer.render(this.world.scene, view.camera);
      for (const cb of this.beforeRender) cb(view, r);
    }
    requestAnimationFrame(this._loop);
  }

  _fitOrtho(view, aspect) {
    const cam = view.camera, half = view.halfHeight ?? 5;
    cam.top = half; cam.bottom = -half; cam.left = -half * aspect; cam.right = half * aspect;
  }

  /** Screenshot of the whole canvas as a PNG data URL. */
  screenshot() { return this.canvas.toDataURL('image/png'); }
}

/** Frame an orthographic view on `box`, looking along -`dir` with `up` as screen-up. */
export function frameOrtho(viewport, view, box, dir, up) {
  if (box.isEmpty()) return;
  const centre = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, 0.01);
  const cam = view.camera;
  const rect = viewport.rect(view);
  const aspect = Math.max(rect.w, 1) / Math.max(rect.h, 1);
  // extent of the box along the screen axes
  const right = new THREE.Vector3().crossVectors(up, dir).normalize();
  const extent = (axis) => Math.abs(axis.x) * size.x + Math.abs(axis.y) * size.y + Math.abs(axis.z) * size.z;
  view.halfHeight = Math.max(extent(up) / 2, extent(right) / 2 / aspect, 0.05) * 1.15;
  cam.zoom = 1;
  cam.up.copy(up);
  cam.position.copy(centre).addScaledVector(dir.clone().normalize(), radius * 3 + 1);
  cam.near = 0.01; cam.far = radius * 8 + 10;
  view.controls.target.copy(centre);
  view.controls.update();
}

/** Move a perspective view to look at `box` from direction `dir` (scene space) so it just fits. */
export function frameBox(view, box, dir, up = new THREE.Vector3(0, 1, 0)) {
  if (box.isEmpty()) return;
  const centre = box.getCenter(new THREE.Vector3());
  const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 0.01);
  const cam = view.camera;
  cam.up.copy(up);
  const distance = radius / Math.sin(THREE.MathUtils.degToRad(cam.fov / 2));
  cam.position.copy(centre).addScaledVector(dir.clone().normalize(), distance);
  cam.near = radius / 200; cam.far = distance + radius * 20;
  view.controls.target.copy(centre);
  view.controls.update();
}
