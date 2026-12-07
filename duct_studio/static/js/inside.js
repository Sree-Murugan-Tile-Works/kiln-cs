// Fly-through: put the 3D camera inside the duct on the flow centreline. Drag to look around,
// slider or W/S (arrow keys) to move along the path.
import * as THREE from 'three';
import { toScene } from './coords.js';

const LOOK_DISTANCE = 0.2;   // how far ahead the orbit target sits: a tiny orbit radius = look around in place
const STEP = 0.25;           // metres per key press (x4 with Shift)
const INSIDE_FOV = 75;

export class InsideMode {
  constructor(world, view, { onChange } = {}) {
    this.world = world;
    this.view = view;
    this.onChange = onChange || (() => {});
    this.active = false;
    this.distance = 0;                 // metres along the path
    this.path = [];                    // scene-space points
    this.lengths = [];                 // cumulative length at each point
    this.saved = null;
    this.headlight = new THREE.PointLight(0xfff2dd, 6, 12, 1.5);
    this.marker = new THREE.Mesh(new THREE.SphereGeometry(0.35, 16, 12),
      new THREE.MeshBasicMaterial({ color: 0x35e0a1, depthTest: false }));
    this.marker.renderOrder = 20;
    this.marker.visible = false;
    world.scene.add(this.headlight, this.marker);
    this.headlight.visible = false;
    window.addEventListener('keydown', (e) => this._key(e));
  }

  /** Load the flow centreline (spec mm points). */
  setPath(points) {
    this.path = points.map((p) => toScene(p));
    this.lengths = [0];
    for (let i = 1; i < this.path.length; i++) {
      this.lengths.push(this.lengths[i - 1] + this.path[i].distanceTo(this.path[i - 1]));
    }
    this.total = this.lengths.at(-1) ?? 0;
    this.distance = Math.min(this.distance, this.total);
    if (this.active) this.moveTo(this.distance);
  }

  get available() { return this.path.length >= 2; }

  /** Point and unit direction on the path at `distance` metres. */
  sample(distance) {
    const d = THREE.MathUtils.clamp(distance, 0, this.total);
    let i = 1;
    while (i < this.path.length - 1 && this.lengths[i] < d) i++;
    const seg = this.path[i].clone().sub(this.path[i - 1]);
    const t = (d - this.lengths[i - 1]) / seg.length();
    return { point: this.path[i - 1].clone().addScaledVector(seg, t), dir: seg.normalize(), segment: i };
  }

  enter() {
    if (!this.available || this.active) return;
    const { camera, controls } = this.view;
    this.saved = { position: camera.position.clone(), target: controls.target.clone(), up: camera.up.clone(),
      fov: camera.fov, near: camera.near, far: camera.far,
      limits: [controls.enablePan, controls.enableZoom, controls.minDistance, controls.maxDistance] };
    this.active = true;
    camera.fov = INSIDE_FOV; camera.near = 0.02; camera.far = 200; camera.up.set(0, 1, 0);
    controls.enablePan = false; controls.enableZoom = false;
    controls.minDistance = 0.001; controls.maxDistance = 1;
    this.headlight.visible = true; this.marker.visible = true;
    this.segment = -1;
    this.moveTo(this.distance);
  }

  exit() {
    if (!this.active) return;
    const { camera, controls } = this.view, s = this.saved;
    this.active = false;
    camera.fov = s.fov; camera.near = s.near; camera.far = s.far; camera.up.copy(s.up);
    [controls.enablePan, controls.enableZoom, controls.minDistance, controls.maxDistance] = s.limits;
    camera.position.copy(s.position);
    controls.target.copy(s.target);
    controls.update();
    this.headlight.visible = false;
    this.marker.visible = false;
    this.onChange();
  }

  /** Move the camera to `distance` metres along the path, keeping the current look direction within a segment. */
  moveTo(distance) {
    this.distance = THREE.MathUtils.clamp(distance, 0, this.total);
    const { point, dir, segment } = this.sample(this.distance);
    const { camera, controls } = this.view;
    let look = controls.target.clone().sub(camera.position);
    if (segment !== this.segment || look.lengthSq() < 1e-12) look = dir.clone();   // new segment: face along it
    look.setLength(LOOK_DISTANCE);
    this.segment = segment;
    camera.position.copy(point);
    controls.target.copy(point).add(look);
    camera.updateProjectionMatrix();
    this.headlight.position.copy(point);
    this.marker.position.copy(point);
    this.onChange();
  }

  _key(event) {
    const focused = document.activeElement;
    const typing = focused && (focused.tagName === 'TEXTAREA' || (focused.tagName === 'INPUT' && focused.type !== 'range'
      && focused.type !== 'checkbox'));   // keep W/S for the sliders and checkboxes, never steal typed letters
    if (!this.active || typing) return;
    const step = STEP * (event.shiftKey ? 4 : 1);
    const key = event.key.toLowerCase();   // Shift turns 's' into 'S'
    if (key === 'w' || key === 'arrowup') { this.moveTo(this.distance + step); event.preventDefault(); }
    if (key === 's' || key === 'arrowdown') { this.moveTo(this.distance - step); event.preventDefault(); }
  }
}
