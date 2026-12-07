// View cube: a small cube in the corner of the 3D view that follows the camera.
// Click a face, an edge or a corner to look at the model from there; drag the cube to orbit; the arrow
// buttons turn the view in 45 degree steps; the home button returns to the isometric view.
//
// The cube is drawn into the same WebGL canvas, in a corner rectangle of the main view, after the main
// scene. It is made of 26 small cubes ("cubelets"): the 6 face centres carry the labels, the 12 edge
// pieces and 8 corner pieces are the click zones for the diagonal views. Cube axes are the scene axes
// (Y up, metres), so spec +X is the cube's right side, spec +Z the top and spec -Y the front.
import * as THREE from 'three';

const SIZE = 118;               // px, the square the cube is drawn in
const MARGIN = 8;               // px from the top-right corner of the view
const DRAG_PIXELS = 4;          // a press that moves less than this is a click
const ANIMATION_MS = 320;
const HOVER = 0x4aa3ff, HOVER_OPACITY = 0.55, LINE = 0x5b6b7b;

/** Direction names for a cubelet vector, for the tooltip: "FRONT TOP RIGHT" for a corner. */
export function zoneName(vector) {
  const names = [];
  for (const [axis, plus, minus] of [[2, 'FRONT', 'BACK'], [1, 'TOP', 'BOTTOM'], [0, 'RIGHT', 'LEFT']]) {
    if (vector[axis] > 0) names.push(plus);
    if (vector[axis] < 0) names.push(minus);
  }
  return names.join(' ');
}

/** The 26 zone vectors: every combination of -1, 0, 1 except the centre. */
export function zoneVectors() {
  const out = [];
  for (const x of [-1, 0, 1]) for (const y of [-1, 0, 1]) for (const z of [-1, 0, 1]) if (x || y || z) out.push([x, y, z]);
  return out;
}

/**
 * Camera offset (from the target) and up vector for looking at the model from a zone.
 * Looking straight down or up keeps screen-up pointing to spec +Y (scene -Z), as the Top button does.
 */
export function viewFromZone(vector) {
  const direction = new THREE.Vector3(...vector).normalize();
  const vertical = vector[0] === 0 && vector[2] === 0;
  const up = vertical ? new THREE.Vector3(0, 0, vector[1] > 0 ? -1 : 1) : new THREE.Vector3(0, 1, 0);
  return { direction, up };
}

function labelTexture(text) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const g = canvas.getContext('2d');
  g.fillStyle = '#2b3642'; g.fillRect(0, 0, 128, 128);
  g.strokeStyle = '#3b4958'; g.lineWidth = 6; g.strokeRect(3, 3, 122, 122);
  g.fillStyle = '#d7dde4'; g.font = 'bold 30px system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, 64, 66);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

export class ViewCube {
  /** `view` is the main viewport view; `home()` is called by the home button. */
  constructor({ viewport, view, home }) {
    this.viewport = viewport;
    this.view = view;
    this.home = home;
    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-0.95, 0.95, 0.95, -0.95, 0.1, 10);
    this.raycaster = new THREE.Raycaster();
    this.cubelets = [];
    this.hovered = null;
    this.animation = null;
    this._build();
    this._buildDom();
    viewport.beforeRender.push((v, rect) => { if (v === this.view) this._render(rect); });
  }

  _build() {
    // The visible cube: one box whose six faces carry the labels. BoxGeometry face order: +x, -x, +y, -y, +z, -z.
    const labels = ['RIGHT', 'LEFT', 'TOP', 'BOTTOM', 'FRONT', 'BACK'];
    const body = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), labels.map((text) => new THREE.MeshBasicMaterial({ map: labelTexture(text) })));
    body.raycast = () => {};
    this.scene.add(body);
    this.scene.add(new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(1.003, 1.003, 1.003)),
      new THREE.LineBasicMaterial({ color: LINE })));
    // The click zones: 26 invisible cubelets (6 faces, 12 edges, 8 corners) that light up under the pointer.
    const step = 1 / 3, size = step * 1.012;
    for (const vector of zoneVectors()) {
      const material = new THREE.MeshBasicMaterial({ color: HOVER, transparent: true, opacity: 0, depthWrite: false });
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(size, size, size), material);
      mesh.position.set(vector[0] * step * 1.004, vector[1] * step * 1.004, vector[2] * step * 1.004);
      mesh.userData.vector = vector;
      this.scene.add(mesh);
      this.cubelets.push(mesh);
    }
  }

  _buildDom() {
    const holder = Object.assign(document.createElement('div'), { className: 'viewcube' });
    holder.style.cssText = `width:${SIZE}px;height:${SIZE}px;top:${MARGIN}px;right:${MARGIN}px`;
    const buttons = Object.assign(document.createElement('div'), { className: 'viewcube-buttons' });
    buttons.style.cssText = `top:${MARGIN + SIZE + 2}px;right:${MARGIN}px;width:${SIZE}px`;
    const add = (label, title, action) => {
      const b = Object.assign(document.createElement('button'), { textContent: label, title });
      b.addEventListener('click', action);
      buttons.append(b);
      return b;
    };
    add('◀', 'Turn the view 45° left', () => this.turn(-45, 0));
    add('▶', 'Turn the view 45° right', () => this.turn(45, 0));
    add('▲', 'Tilt the view up 45°', () => this.turn(0, 45));
    add('▼', 'Tilt the view down 45°', () => this.turn(0, -45));
    add('⌂', 'Back to the isometric view', () => this.home());
    this.el = holder;
    this.buttons = buttons;
    this.view.el.append(holder, buttons);
    this._bindPointer(holder);
  }

  _bindPointer(el) {
    let down = null;
    el.addEventListener('pointerdown', (e) => {
      e.stopPropagation();                        // the cube must not start a camera drag in the view behind it
      el.setPointerCapture(e.pointerId);
      down = { x: e.clientX, y: e.clientY, last: [e.clientX, e.clientY], dragged: false };
    });
    el.addEventListener('pointermove', (e) => {
      if (!down) { this._hover(this._zoneAt(e)); return; }
      if (!down.dragged && Math.hypot(e.clientX - down.x, e.clientY - down.y) > DRAG_PIXELS) down.dragged = true;
      if (down.dragged) {
        this.animation = null;
        this.orbitBy((e.clientX - down.last[0]) * 0.012, (e.clientY - down.last[1]) * 0.012);   // drag right: the model turns right; drag down: the camera rises
        this._hover(null);
      }
      down.last = [e.clientX, e.clientY];
    });
    el.addEventListener('pointerup', (e) => {
      const was = down;
      down = null;
      if (el.hasPointerCapture(e.pointerId)) el.releasePointerCapture(e.pointerId);
      if (was && !was.dragged) {
        const zone = this._zoneAt(e);
        if (zone) this.lookFrom(zone.userData.vector);
      }
    });
    el.addEventListener('pointerleave', () => { if (!down) this._hover(null); });
    el.addEventListener('wheel', (e) => e.stopPropagation(), { passive: true });
  }

  /** The cubelet under the pointer, or null. */
  _zoneAt(event) {
    const box = this.el.getBoundingClientRect();
    const ndc = new THREE.Vector2(((event.clientX - box.left) / box.width) * 2 - 1, -((event.clientY - box.top) / box.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.camera);
    return this.raycaster.intersectObjects(this.cubelets, false)[0]?.object ?? null;
  }

  /** Page position (client px) of a zone's point on the cube surface, as drawn now: used to click zones in tests and tours. */
  zoneScreenPoint(vector) {
    const box = this.el.getBoundingClientRect();
    this.camera.updateMatrixWorld();
    const p = new THREE.Vector3(...vector).multiplyScalar(0.495).project(this.camera);   // the zone's point on the cube surface
    return { x: box.left + (p.x * 0.5 + 0.5) * box.width, y: box.top + (-p.y * 0.5 + 0.5) * box.height };
  }

  _hover(mesh) {
    if (mesh === this.hovered) return;
    if (this.hovered) this.hovered.material.opacity = 0;
    this.hovered = mesh;
    if (mesh) mesh.material.opacity = HOVER_OPACITY;
    this.el.title = mesh ? `Look from ${zoneName(mesh.userData.vector)}` : '';
    this.el.style.cursor = mesh ? 'pointer' : 'grab';
  }

  // ------------------------------------------------------------------ moving the main camera
  _offset() {
    return this.view.camera.position.clone().sub(this.view.controls.target);
  }

  _place(offset, up) {
    const { camera, controls } = this.view;
    camera.up.copy(up);
    camera.position.copy(controls.target).add(offset);
    controls.update();
  }

  /** Look at the model from a zone vector (scene axes), keeping the current distance. Animated. */
  lookFrom(vector) {
    const { direction, up } = viewFromZone(vector);
    const distance = this._offset().length();
    this.animateTo(direction.multiplyScalar(distance), up);
  }

  animateTo(endOffset, endUp, duration = ANIMATION_MS) {
    const startOffset = this._offset(), startUp = this.view.camera.up.clone();
    const length0 = startOffset.length(), length1 = endOffset.length();
    const rotation = new THREE.Quaternion().setFromUnitVectors(startOffset.clone().normalize(), endOffset.clone().normalize());
    const begin = performance.now();
    this.animation = { begin };
    const token = this.animation;
    const tick = (now) => {
      if (this.animation !== token) return;                           // superseded or cancelled by a drag
      const t = Math.min(1, (now - begin) / duration), eased = t * t * (3 - 2 * t);
      const turn = new THREE.Quaternion().slerp(rotation, eased);      // identity -> rotation
      const offset = startOffset.clone().normalize().applyQuaternion(turn).multiplyScalar(length0 + (length1 - length0) * eased);
      this._place(offset, startUp.clone().lerp(endUp, eased).normalize());
      if (t < 1) requestAnimationFrame(tick); else this.animation = null;
    };
    requestAnimationFrame(tick);
  }

  /** Rotate the camera about the target: positive `yaw` turns the model to the right (the camera moves left),
   *  positive `pitch` raises the camera (radians). */
  orbitBy(yaw, pitch) {
    const { camera } = this.view;
    let offset = this._offset();
    const up = new THREE.Vector3(0, 1, 0);
    offset.applyAxisAngle(up, -yaw);
    const right = new THREE.Vector3().crossVectors(offset, up);
    if (right.lengthSq() < 1e-10) right.set(1, 0, 0);
    right.normalize();
    const limit = THREE.MathUtils.degToRad(89);
    const current = Math.asin(THREE.MathUtils.clamp(offset.clone().normalize().y, -1, 1));
    const next = THREE.MathUtils.clamp(current + pitch, -limit, limit);
    offset.applyAxisAngle(right, next - current);
    this._place(offset, camera.up.set(0, 1, 0));
  }

  /** Turn the view by whole steps (degrees), animated: used by the arrow buttons. */
  turn(yawDeg, pitchDeg) {
    const offset = this._offset();
    const up = new THREE.Vector3(0, 1, 0);
    const length = offset.length();
    const target = offset.clone().applyAxisAngle(up, -THREE.MathUtils.degToRad(yawDeg));
    const right = new THREE.Vector3().crossVectors(target, up).normalize();
    if (pitchDeg) {
      const current = Math.asin(THREE.MathUtils.clamp(target.clone().normalize().y, -1, 1));
      const next = THREE.MathUtils.clamp(current + THREE.MathUtils.degToRad(pitchDeg), -THREE.MathUtils.degToRad(89), THREE.MathUtils.degToRad(89));
      target.applyAxisAngle(right.lengthSq() ? right : new THREE.Vector3(1, 0, 0), next - current);
    }
    this.animateTo(target.setLength(length), up);
  }

  // ------------------------------------------------------------------ drawing
  _render(rect) {
    if (this.el.offsetParent === null) return;
    const renderer = this.viewport.renderer;
    const size = Math.min(SIZE, rect.w * 0.4, rect.h * 0.4);
    const x = rect.x + rect.w - size - MARGIN;
    const yTop = rect.y + MARGIN;
    const canvasHeight = this.viewport.canvas.clientHeight;
    const glY = canvasHeight - yTop - size;
    const offset = this._offset().normalize();
    this.camera.position.copy(offset).multiplyScalar(3);
    this.camera.up.copy(this.view.camera.up);
    this.camera.lookAt(0, 0, 0);
    const autoClear = renderer.autoClear;
    renderer.autoClear = false;
    renderer.setViewport(x, glY, size, size);
    renderer.setScissor(x, glY, size, size);
    renderer.clearDepth();
    const clipping = renderer.clippingPlanes;
    renderer.clippingPlanes = [];
    renderer.render(this.scene, this.camera);
    renderer.clippingPlanes = clipping;
    renderer.autoClear = autoClear;
  }
}
