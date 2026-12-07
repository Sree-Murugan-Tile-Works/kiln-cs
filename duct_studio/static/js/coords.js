// The spec is Z up in millimetres. The three.js scene is Y up in metres. All geometry lives in a
// `world` group rotated and scaled by this module, so code outside the group works in spec millimetres
// and only cameras, lights and clipping planes need the converters below.
import * as THREE from 'three';

export const MM = 0.001;

/** Spec millimetres [x, y, z] to a scene-space Vector3 (metres, Y up). */
export function toScene(p) {
  return new THREE.Vector3(p[0] * MM, p[2] * MM, -p[1] * MM);
}

/** Spec direction [x, y, z] to a scene-space unit direction. */
export function dirToScene(d) {
  return new THREE.Vector3(d[0], d[2], -d[1]).normalize();
}

/** Scene-space point (metres) back to spec millimetres. */
export function toSpec(v) {
  return [v.x / MM, -v.z / MM, v.y / MM];
}

/** Put the group into spec space: Z up, millimetres. */
export function applySpecTransform(group) {
  group.rotation.x = -Math.PI / 2;
  group.scale.setScalar(MM);
}

const AXIS_UNIT = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

/**
 * Clipping plane for a section cut at `positionMm` along spec axis 0/1/2 (x/y/z).
 * Keeps the part of the model with coordinate below the cut, or above it when `keepAbove` is set.
 */
export function clipPlane(axis, positionMm, keepAbove = false) {
  const dir = dirToScene(AXIS_UNIT[axis]);
  const normal = keepAbove ? dir : dir.clone().negate();   // three.js keeps the positive side
  const point = dir.clone().multiplyScalar(positionMm * MM);
  return new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point);
}
