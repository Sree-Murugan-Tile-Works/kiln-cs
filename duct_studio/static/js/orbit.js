// Orbit: slow automatic turn of the 3D view around the model, and double-click to centre on a point.
// Uses OrbitControls' own autoRotate (it turns about the camera's up axis around the controls target).
import * as THREE from 'three';

export const SPEEDS = { min: 0.5, max: 8, step: 0.5, initial: 2 };   // OrbitControls units: 2 is about 30 seconds a turn at 60 fps

export class AutoOrbit {
  /** `view` is a viewport view with OrbitControls. `onChange(on)` lets the button follow the state. */
  constructor(view, { onChange = () => {} } = {}) {
    this.controls = view.controls;
    this.onChange = onChange;
    this.controls.autoRotateSpeed = SPEEDS.initial;
    // Touching the view (drag, wheel, pan) stops the orbit: the user takes over.
    this.controls.addEventListener('start', () => this.set(false));
  }

  get on() { return this.controls.autoRotate; }

  set(on) {
    if (on === this.controls.autoRotate) return;
    this.controls.autoRotate = on;
    this.onChange(on);
  }

  toggle() { this.set(!this.on); }

  /** Speed in OrbitControls units; negative turns the other way. */
  setSpeed(speed) {
    const magnitude = THREE.MathUtils.clamp(Math.abs(speed), SPEEDS.min, SPEEDS.max);
    this.controls.autoRotateSpeed = Math.sign(speed || 1) * magnitude;
  }

  get speed() { return this.controls.autoRotateSpeed; }
}

/**
 * Double-click in a view moves the orbit centre to the point under the pointer (the camera moves with it,
 * so the picture does not jump). `pick(view, x, y)` returns a hit with a world `point`, or null.
 */
export function bindFocusOnDoubleClick(view, pick, { enabled = () => true, animate = true } = {}) {
  view.el.addEventListener('dblclick', (e) => {
    if (!enabled() || e.target.closest('button, input, .viewcube')) return;
    const hit = pick(view, e.clientX, e.clientY);
    if (!hit) return;
    const { camera, controls } = view;
    const shift = hit.point.clone().sub(controls.target);
    const startTarget = controls.target.clone(), startCamera = camera.position.clone();
    const begin = performance.now(), duration = animate ? 250 : 0;
    const tick = (now) => {
      const t = duration ? Math.min(1, (now - begin) / duration) : 1, eased = t * t * (3 - 2 * t);
      controls.target.copy(startTarget).addScaledVector(shift, eased);
      camera.position.copy(startCamera).addScaledVector(shift, eased);
      controls.update();
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

/** Toolbar button (key O) and speed slider for the automatic orbit. Both are put before the element `anchorId`. */
export function bindOrbitUi(orbit, anchorId = 'btn-fit') {
  const anchor = document.getElementById(anchorId);
  const button = Object.assign(document.createElement('button'), { id: 'btn-orbit', textContent: 'Orbit', title: 'Turn the model slowly (O). Touch the view to stop.' });
  const speed = Object.assign(document.createElement('input'), { id: 'orbit-speed', type: 'range', min: SPEEDS.min, max: SPEEDS.max, step: SPEEDS.step, value: orbit.speed, title: 'Orbit speed' });
  speed.style.cssText = 'width:64px';
  anchor.before(button, speed);
  button.addEventListener('click', () => orbit.toggle());
  speed.addEventListener('input', () => orbit.setSpeed(Number(speed.value)));
  orbit.onChange = (on) => button.classList.toggle('on', on);
  document.addEventListener('keydown', (e) => {
    if (e.target.closest?.('input, textarea, select') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'o' || e.key === 'O') orbit.toggle();
  });
  return { button, speed };
}
