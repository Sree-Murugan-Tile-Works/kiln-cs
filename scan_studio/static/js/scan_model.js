// Builds the clean duct model (scan_model.json from Scan Studio) as a three.js group: a loft through the station
// rings. No scan mesh is involved, so this file and the JSON are all Duct Studio needs to show the model later.
// Units are the model's: millimetres, Z up. A caller that works in other units or axes scales / rotates the group.
import * as THREE from 'three';

const LOFT_COLOR = 0x6fb4ff;
const RING_COLOR = 0xbfdcff;

/** A THREE.Group holding the lofted surface and one outline per station. */
export function buildScanModel(model, { color = LOFT_COLOR, opacity = 0.55 } = {}) {
  const group = new THREE.Group();
  const stations = model.stations;
  if (stations.length < 2) return group;
  const n = stations[0].ring.length;
  const positions = new Float32Array(stations.length * n * 3);
  stations.forEach((station, i) => station.ring.forEach((p, j) => positions.set(p, (i * n + j) * 3)));
  const indices = [];
  for (let i = 0; i + 1 < stations.length; i++) {
    for (let j = 0; j < n; j++) {
      const a = i * n + j, b = i * n + (j + 1) % n, c = (i + 1) * n + j, d = (i + 1) * n + (j + 1) % n;
      indices.push(a, c, b, b, c, d);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  const material = new THREE.MeshStandardMaterial({ color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false });
  group.add(new THREE.Mesh(geometry, material));
  const lines = new THREE.LineBasicMaterial({ color: RING_COLOR, transparent: true, opacity: 0.6 });
  for (const station of stations) {
    const ring = new THREE.BufferGeometry().setFromPoints(station.ring.map((p) => new THREE.Vector3(...p)));
    group.add(new THREE.LineLoop(ring, lines));
  }
  return group;
}
