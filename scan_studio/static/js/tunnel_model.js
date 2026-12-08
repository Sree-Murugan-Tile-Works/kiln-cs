// Draws the clean metal tunnel (GET /api/scan/tunnel.json, built by scan_studio/tunnel.py from model/tunnel.yaml).
// All the geometry is made in Python: the shell with the openings already left out, and the corner strips and the flow grille. This file
// only turns those lists into a three.js group, so it can be copied to Duct Studio as it is.
//
// Units and axes are the tunnel frame's: millimetres, origin on the centre line at the middle of the START face,
// +y along the tunnel, +x across, +z up. The group carries `userData.attach`: where the tunnel's two ends are (point,
// outward normal, size) so a caller can place the start face on a tunnel opening with one transform; and
// `userData.frameInScan`: where that origin sits in the scan's model frame (to lay the model over the scan).
import * as THREE from 'three';

const SHELL_COLOR = 0xffb454;
const STRIP_COLOR = 0xff6b6b;
const EDGE_COLOR = 0xfff0d6;
const COVER_COLOR = 0x2ecc71;    // the service hatch cover: always green, so it stands out from the metal

function surface(positions, indices, material) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(positions), 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return new THREE.Mesh(geometry, material);
}

/** A text label (sprite) a little above the middle of a mesh's top, given as a flat positions list (mm). */
export function labelSprite(text, colour, positions, lift = 150) {
  let x = 0, y = 0, top = -Infinity;
  const count = positions.length / 3;
  for (let i = 0; i < count; i++) { x += positions[3 * i]; y += positions[3 * i + 1]; top = Math.max(top, positions[3 * i + 2]); }
  const canvas = Object.assign(document.createElement('canvas'), { width: 512, height: 96 });
  const ctx = canvas.getContext('2d');
  ctx.font = 'bold 56px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.lineWidth = 8; ctx.strokeStyle = '#000'; ctx.strokeText(text, 256, 50);
  ctx.fillStyle = '#' + colour.toString(16).padStart(6, '0'); ctx.fillText(text, 256, 50);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), depthTest: false }));
  sprite.scale.set(800, 150, 1);
  sprite.position.set(x / count, y / count, top + lift);
  sprite.renderOrder = 11;
  return sprite;
}

/** A THREE.Group: the shell, the corner plates, the grille, and a line round each end of the tunnel. Scan Studio draws the shell translucent
 *  (orange, over the scan); a caller that has its own materials (Duct Studio's metal) passes `shellMaterial` / `plateMaterial`. */
export function buildTunnelModel(model, { opacity = 0.5, shellMaterial = null, plateMaterial = null } = {}) {
  const group = new THREE.Group();
  group.name = 'tunnel';
  group.add(surface(model.positions, model.indices, shellMaterial ??
    new THREE.MeshStandardMaterial({ color: SHELL_COLOR, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false })));
  if (model.strips.indices.length) {
    group.add(surface(model.strips.positions, model.strips.indices,
      plateMaterial ?? new THREE.MeshStandardMaterial({ color: STRIP_COLOR, side: THREE.DoubleSide })));
  }
  if (model.grille && model.grille.indices.length) {       // the flow grille standing in the slot, same material as the plates
    group.add(surface(model.grille.positions, model.grille.indices,
      plateMaterial ?? new THREE.MeshStandardMaterial({ color: STRIP_COLOR, side: THREE.DoubleSide })));
  }
  if (model.cover && model.cover.indices.length) {         // the closed service hatch: its own colour, whatever the metal looks like
    const lid = surface(model.cover.positions, model.cover.indices, new THREE.MeshStandardMaterial({ color: COVER_COLOR, side: THREE.DoubleSide }));
    lid.name = 'service hatch cover';
    group.add(lid, labelSprite('SERVICE HATCH', COVER_COLOR, model.cover.positions));
  }
  const n = model.ring_points;
  const lines = new THREE.LineBasicMaterial({ color: EDGE_COLOR });
  for (const ring of [0, model.stations_mm.length - 1]) {
    const points = [];
    for (let k = 0; k < n; k++) {
      const i = (ring * n + k) * 3;
      points.push(new THREE.Vector3(model.positions[i], model.positions[i + 1], model.positions[i + 2]));
    }
    group.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(points), lines));
  }
  group.userData.attach = model.attach;
  group.userData.frameInScan = model.frame.origin_in_scan_mm;
  return group;
}

/** Move a built tunnel group into the scan's model frame, so it lies over the scan. */
export function overlayOnScan(group) {
  group.position.set(...group.userData.frameInScan);
  return group;
}
