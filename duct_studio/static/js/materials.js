// Materials: plain steel, and brick with a procedural brick-and-mortar texture.
import * as THREE from 'three';

const BRICK_UNITS_MM = 1000; // one texture tile covers 1 m: 4 bricks across, 12 courses high

function brickTexture(colorHex) {
  const w = 512, h = 504, courses = 12, perRow = 4;
  const canvas = document.createElement('canvas');
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#cdc4b6'; // mortar
  ctx.fillRect(0, 0, w, h);
  const base = new THREE.Color(colorHex);
  const bw = w / perRow, bh = h / courses, gap = 3;
  let seed = 7;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let row = 0; row < courses; row++) {
    const shift = row % 2 ? bw / 2 : 0;
    for (let col = -1; col <= perRow; col++) {
      const shade = 0.85 + rand() * 0.3;
      ctx.fillStyle = `#${base.clone().multiplyScalar(shade).getHexString()}`;
      ctx.fillRect(col * bw + shift + gap / 2, row * bh + gap / 2, bw - gap, bh - gap);
    }
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** One shared material per spec material key. */
export function makeMaterial(key, info) {
  if (key === 'brick') {
    return new THREE.MeshStandardMaterial({ map: brickTexture(info.color), roughness: 0.92, metalness: 0,
      side: THREE.DoubleSide });
  }
  return new THREE.MeshStandardMaterial({ color: info.color, roughness: 0.38, metalness: 0.55,
    side: THREE.DoubleSide });
}

/** Planar-projected UVs (1 unit = 1 m) so the brick pattern follows each flat face. */
export function addBrickUVs(geometry) {
  const pos = geometry.attributes.position, nrm = geometry.attributes.normal;
  const uv = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    const nx = Math.abs(nrm.getX(i)), ny = Math.abs(nrm.getY(i)), nz = Math.abs(nrm.getZ(i));
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    let u, v;
    if (nx >= ny && nx >= nz) { u = y; v = z; } else if (ny >= nz) { u = x; v = z; } else { u = x; v = y; }
    uv[2 * i] = u / BRICK_UNITS_MM;
    uv[2 * i + 1] = v / BRICK_UNITS_MM;
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}
