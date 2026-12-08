// The three.js scene: lights, ground grid, axes, and one mesh per spec part.
import * as THREE from 'three';
import { applySpecTransform, MM, toScene } from './coords.js';
import { addBrickUVs, makeMaterial } from './materials.js';
import { buildTunnelModel } from '/shared/tunnel_model.js';   // Scan Studio's drawer for the metal tunnel (the server shares it)

const EDGE_ANGLE_DEG = 25;

export class World {
  constructor() {
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x14181d);
    this.group = new THREE.Group(); // everything in spec millimetres lives here
    applySpecTransform(this.group);
    this.scene.add(this.group);
    this.parts = new Map();      // part id -> { data, mesh, edges, root }
    this.imports = new Map();    // import id -> THREE.Group (ready-made models such as the metal tunnel; drawn only, not selectable)
    this.materials = new Map();  // material key -> THREE material
    this.model = null;
    this._addLights();
    this._addAxes();
  }

  _addLights() {
    this.scene.add(new THREE.HemisphereLight(0xdfe9f5, 0x2a2420, 1.1));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(30, 60, 40);
    this.scene.add(sun);
    const fill = new THREE.DirectionalLight(0x9fb8d6, 0.9);
    fill.position.set(-40, 20, -30);
    this.scene.add(fill);
  }

  _addAxes() {
    this.axes = new THREE.Group();
    const length = 3000; // mm
    for (const [dir, color] of [[[1, 0, 0], 0xff5555], [[0, 1, 0], 0x55dd66], [[0, 0, 1], 0x5599ff]]) {
      const geometry = new THREE.BufferGeometry().setFromPoints(
        [new THREE.Vector3(), new THREE.Vector3(...dir).multiplyScalar(length)]);
      this.axes.add(new THREE.Line(geometry, new THREE.LineBasicMaterial({ color })));
    }
    this.group.add(this.axes);
  }

  _rebuildGrid(bounds, floorZ = 0) {
    if (this.grid) { this.scene.remove(this.grid); this.grid.geometry.dispose(); }
    const span = Math.max(bounds.max[0] - bounds.min[0], bounds.max[1] - bounds.min[1], 10000) * MM;
    const size = Math.ceil(span * 1.6 / 10) * 10;
    this.grid = new THREE.GridHelper(size, size, 0x4a5766, 0x2a323c); // 1 m cells, on the floor plane (Z = floor_z)
    this.grid.position.copy(toScene([(bounds.min[0] + bounds.max[0]) / 2, (bounds.min[1] + bounds.max[1]) / 2, floorZ]));
    this.grid.position.y -= 0.002;
    this.scene.add(this.grid);
  }

  /** Replace all parts with the ones in `model` (the /api/model payload). */
  setModel(model) {
    for (const { root } of this.parts.values()) {
      this.group.remove(root);
      root.traverse((o) => { o.geometry?.dispose(); });
    }
    this.parts.clear();
    for (const group of this.imports.values()) {
      this.group.remove(group);
      group.traverse((o) => { o.geometry?.dispose(); });
    }
    this.imports.clear();
    for (const m of this.materials.values()) { m.map?.dispose(); m.dispose(); }
    this.materials.clear();
    this.model = model;
    for (const [key, info] of Object.entries(model.materials)) this.materials.set(key, makeMaterial(key, info));
    for (const data of model.parts) this._addPart(data);
    for (const data of model.imports ?? []) this._addImport(data);
    this._rebuildGrid(model.bounds, model.floor_z ?? 0);
  }

  _addPart(data) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.positions, 3));
    geometry.setAttribute('normal', new THREE.Float32BufferAttribute(data.normals, 3));
    geometry.setIndex(data.indices);
    if (data.material === 'brick') addBrickUVs(geometry);
    const mesh = new THREE.Mesh(geometry, this.materials.get(data.material));
    mesh.userData = { partId: data.id, triFace: data.tri_face, faces: data.faces };
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, EDGE_ANGLE_DEG),
      new THREE.LineBasicMaterial({ color: 0x0b0e12, transparent: true, opacity: 0.6 }));
    const root = new THREE.Group();
    root.add(mesh, edges);
    this.group.add(root);
    this.parts.set(data.id, { data, mesh, edges, root });
  }

  /** A ready-made model (positions already in spec mm): the metal tunnel. */
  /** P1 / P2 pressure taps: a dot, a ring round the cross-section it is in, and a name above it. Drawn on top of the walls. */
  _addTaps(group, taps) {
    for (const tap of taps) {
      const colour = tap.name === 'p1' ? 0xff3b30 : 0x2f80ff;
      const [x, y, z] = tap.point_mm;
      const dot = new THREE.Mesh(new THREE.SphereGeometry(18, 16, 12), new THREE.MeshBasicMaterial({ color: colour, depthTest: false }));
      dot.position.set(x, y, z);
      dot.renderOrder = 10;
      const ring = new THREE.LineLoop(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(tap.ring, 3)),
        new THREE.LineBasicMaterial({ color: colour, depthTest: false }));
      ring.renderOrder = 10;
      const canvas = Object.assign(document.createElement('canvas'), { width: 128, height: 64 });
      const ctx = canvas.getContext('2d');
      ctx.font = 'bold 48px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.lineWidth = 6; ctx.strokeStyle = '#000'; ctx.strokeText(tap.name.toUpperCase(), 64, 34);
      ctx.fillStyle = '#' + colour.toString(16).padStart(6, '0'); ctx.fillText(tap.name.toUpperCase(), 64, 34);
      const label = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), depthTest: false }));
      label.scale.set(260, 130, 1);
      label.position.set(x, y, z + 150);
      label.renderOrder = 11;
      group.add(dot, ring, label);
    }
  }

  _addImport(data) {
    const metal = this.materials.get(data.material);       // made of the model's material (metal), like the other parts
    const group = buildTunnelModel(data.model, { shellMaterial: metal, plateMaterial: metal });
    group.userData.importId = data.id;
    this._addTaps(group, data.model.taps ?? []);
    this.group.add(group);
    this.imports.set(data.id, group);
  }

  setPartVisible(id, visible) { this.parts.get(id).root.visible = visible; }
  setEdges(on) { for (const p of this.parts.values()) p.edges.visible = on; }
  setWireframe(on) { for (const m of this.materials.values()) m.wireframe = on; }
  setGrid(on) { if (this.grid) this.grid.visible = on; }
  setAxes(on) { this.axes.visible = on; }

  /** Scene-space bounding box of one part, or of all visible parts when `id` is omitted. */
  box(id) {
    this.scene.updateMatrixWorld(true);  // transforms are only refreshed at render time otherwise
    const box = new THREE.Box3();
    for (const [pid, p] of this.parts) {
      if (id ? pid === id : p.root.visible) box.union(new THREE.Box3().setFromObject(p.mesh));
    }
    if (!id) for (const group of this.imports.values()) if (group.visible) box.union(new THREE.Box3().setFromObject(group));
    return box;
  }
}
