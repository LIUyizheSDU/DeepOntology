// The two 3D scenes: the storm of papers, and the map whose two layers are the logo.
import * as THREE from "three";
import { AMBER, LANG, MODE, W, H, WHITE, backOut, clamp, expoIn, expoOut, mix, noise, part, smooth, track } from "./kit.js";

const MAP = window.MAP;
const GAP = 1.768; // distance of the layers: seen from 45 degrees, the two squares are the diamonds of the logo
const TILT = Math.asin(6.5 / 14);
const colour = (hex, k = 1) => new THREE.Color(hex).multiplyScalar(k);
const up = new THREE.Vector3(0, 1, 0);

export const jitter = { x: 0, y: 0 };
export const camera = new THREE.PerspectiveCamera(40, W / H, 0.01, 400);

/** Point the camera at x, y, z; `tall` is the height of the picture at that point, `sx`, `sy` shift the picture. */
function look({ x, y, z, turn, tilt, tall, fov, roll = 0, sx = 0, sy = 0 }) {
  const far = tall / 2 / Math.tan((fov * Math.PI) / 360);
  camera.fov = fov;
  camera.near = Math.max(0.01, far - 8);
  camera.far = far + 40;
  camera.position.set(x + far * Math.cos(tilt) * Math.sin(turn), y + far * Math.sin(tilt), z + far * Math.cos(tilt) * Math.cos(turn));
  camera.up.set(0, 1, 0);
  camera.lookAt(x, y, z);
  camera.rotateZ(roll);
  camera.updateProjectionMatrix();
  camera.projectionMatrix.elements[8] = -sx + 2 * jitter.x;
  camera.projectionMatrix.elements[9] = -sy + 2 * jitter.y;
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
  camera.updateMatrixWorld();
}

function drawn(w, h, paint) {
  const canvas = document.createElement("canvas");
  canvas.width = w; canvas.height = h;
  paint(canvas.getContext("2d"), w, h);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** Four kinds of office paper. They only hint at content. */
const papers = [0, 1, 2, 3].map((kind) => drawn(360, 480, (c, w, h) => {
  c.fillStyle = "#f6f1e6"; c.fillRect(0, 0, w, h);
  c.fillStyle = ["#1d4e7a", "#2b7a4b", "#b7472a", "#8a5a12"][kind];
  c.fillRect(30, 34, kind === 2 ? 300 : 180, 22);
  c.fillStyle = "#b9b3a5";
  if (kind === 1) for (let r = 0; r < 13; r++) for (let k = 0; k < 4; k++) { c.globalAlpha = r ? 0.55 : 1; c.fillRect(30 + k * 76, 88 + r * 28, 68, 16); }
  else if (kind === 2) for (let k = 0; k < 6; k++) { const v = 60 + 200 * noise(k + 5); c.fillStyle = k % 2 ? "#e2b35a" : "#6f9cc8"; c.fillRect(36 + k * 50, 430 - v, 36, v); }
  else for (let r = 0; r < 14; r++) c.fillRect(30, 90 + r * 26, 300 - 130 * noise(r + kind * 31) * (r % 4 === 3 ? 1 : 0.25), 9);
  c.globalAlpha = 1;
}));
const sheet = new THREE.PlaneGeometry(0.75, 1);
const pose = new THREE.Object3D();

// ---------------------------------------------------------------- the storm

export const storm = new THREE.Scene();
storm.background = new THREE.Color("#070d18");
const COUNT = 640, DEEP = 70;
const flying = papers.map((map) => {
  const mesh = new THREE.InstancedMesh(sheet, new THREE.MeshBasicMaterial({ map, side: THREE.DoubleSide }), COUNT / 4);
  mesh.frustumCulled = false;
  storm.add(mesh);
  return mesh;
});
const lines = window.COPY.storm.map((text, row) => {
  const texture = drawn(2400, 520, (c) => {
    c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "#fff";
    let size = 460;
    const font = () => { c.font = `900 ${size}px "Archivo Variable","Noto Sans SC"`; c.fontStretch = "expanded"; };
    font();
    while (c.measureText(text).width > 2360) { size -= 10; font(); }
    c.fillText(text, 1200, 275);
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(12, 2.6), new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false }));
  mesh.material.color = row === 1 ? colour(AMBER, 1) : colour(WHITE, 0.84);
  storm.add(mesh);
  return mesh;
});

export function setStorm(t) { // t from 0 to 2
  const went = 9 * t + 11 * t * t, pull = expoIn(part(t, 1.25, 2.0)), tint = new THREE.Color();
  for (let i = 0; i < COUNT; i++) {
    const angle = noise(i) * Math.PI * 2 + 0.25 * t + pull * 3.2, wide = 3.3 + 9 * noise(i + 0.37) ** 1.3;
    let z = -((((noise(i + 0.71) * DEEP - went) % DEEP) + DEEP) % DEEP);
    z = mix(z, -22, pull);
    const r = wide * (1 - pull);
    pose.position.set(r * Math.cos(angle) * 1.5, r * Math.sin(angle), z);
    const spin = t * (0.6 + 1.6 * noise(i + 0.13));
    pose.rotation.set(noise(i + 0.2) * 6 + spin, noise(i + 0.4) * 6 + spin * 0.7, noise(i + 0.6) * 6);
    pose.scale.setScalar((1.5 + 1.1 * noise(i + 0.9)) * (1 - pull * 0.85));
    pose.updateMatrix();
    const mesh = flying[i % 4], k = i >> 2, near = clamp(1 + z / DEEP);
    mesh.setMatrixAt(k, pose.matrix);
    if (i % 9 === 4) tint.set(i % 2 ? AMBER : "#5b9cff").multiplyScalar(0.25 + 1.25 * near * near);
    else tint.set("#c9d8ee").multiplyScalar(0.03 + 0.85 * near * near);
    mesh.setColorAt(k, tint);
  }
  for (const mesh of flying) { mesh.instanceMatrix.needsUpdate = true; mesh.instanceColor.needsUpdate = true; }
  lines.forEach((mesh, row) => {
    const at = part(t, row * 0.5, row * 0.5 + 0.28);
    mesh.visible = at > 0 && pull < 0.98;
    mesh.position.set(0, (1 - row) * 2.35 * (1 - pull), mix(-60, -12.5, expoOut(at)) - pull * 14 + t * 0.6);
    mesh.scale.setScalar(1 - pull);
    mesh.rotation.z = pull * -1.2;
    mesh.material.opacity = at;
  });
  look({ x: 0, y: 0, z: -12, turn: 0.10 * Math.sin(t * 1.3), tilt: 0.05 * Math.sin(t), tall: 9.2, fov: 42, roll: mix(-0.10, 0.13, smooth(t / 2)) });
}

// ---------------------------------------------------------------- the map

export const map = new THREE.Scene();
map.background = new THREE.Color("#070d18");
const glass = (hex, y) => {
  const group = new THREE.Group();
  group.position.y = y;
  const face = new THREE.Mesh(new THREE.PlaneGeometry(2, 2).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: hex, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  const grid = [];
  for (let i = -10; i <= 10; i++) { const p = i / 10; grid.push(p, 0, -1, p, 0, 1, -1, 0, p, 1, 0, p); }
  const wires = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(grid, 3)),
    new THREE.LineBasicMaterial({ color: hex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  group.add(face, wires);
  for (let k = 0; k < 4; k++) {
    const rim = new THREE.Mesh(new THREE.BoxGeometry(2.012, 0.006, 0.012), new THREE.MeshBasicMaterial({ color: colour(hex, 1.6), transparent: true }));
    rim.position.set([0, 1, 0, -1][k], 0, [1, 0, -1, 0][k]);
    rim.rotation.y = k * Math.PI / 2;
    group.add(rim);
  }
  map.add(group);
  return { group, face, wires, rims: group.children.slice(2) };
};
const lower = glass("#e2a53a", 0), upper = glass("#4d94e6", GAP);

// The dots and dashed posts of the mark.
const side = new THREE.Vector3(1, 0, -1).normalize(), ahead = new THREE.Vector3(1, 0, 1).normalize();
const dots = [[-1, 0], [1, 0], [0, -1], [0, 1]].map(([a, b]) => {
  const dot = new THREE.Mesh(new THREE.SphereGeometry(0.16, 40, 24), new THREE.MeshBasicMaterial({ color: "#0b1420", transparent: true, depthTest: false }));
  dot.home = side.clone().multiplyScalar(a * 0.656).addScaledVector(ahead, b * 0.653);
  dot.renderOrder = 5;
  map.add(dot);
  return dot;
});
const posts = [-1, 1].flatMap((a) => [0, 1, 2, 3, 4].map((k) => {
  const post = new THREE.Mesh(new THREE.PlaneGeometry(0.16, 0.2), new THREE.MeshBasicMaterial({ color: "#e2b35a", transparent: true, side: THREE.DoubleSide, depthWrite: false }));
  post.position.copy(side).multiplyScalar(a * 0.656).setY(0.17 + k * 0.342);
  post.rotation.y = Math.PI / 4;
  post.renderOrder = -1;
  map.add(post);
  return post;
}));

const rods = (count, hex, additive = true) => {
  const mesh = new THREE.InstancedMesh(new THREE.CylinderGeometry(1, 1, 1, 6, 1, true).translate(0, 0.5, 0),
    new THREE.MeshBasicMaterial({ color: hex, transparent: true, depthWrite: false, blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending }), count);
  mesh.frustumCulled = false;
  map.add(mesh);
  return mesh;
};
const balls = (count) => {
  const mesh = new THREE.InstancedMesh(new THREE.SphereGeometry(1, 20, 14), new THREE.MeshBasicMaterial({ color: "#fff" }), count);
  mesh.frustumCulled = false;
  map.add(mesh);
  return mesh;
};
const dir = new THREE.Vector3(), here = new THREE.Vector3(), there = new THREE.Vector3(), tint = new THREE.Color();
function rod(mesh, i, from, to, thick, grown, shade) {
  dir.subVectors(to, from);
  const length = dir.length();
  pose.position.copy(from);
  pose.quaternion.setFromUnitVectors(up, dir.divideScalar(length));
  pose.scale.set(grown > 0 ? thick : 0, Math.max(length * grown, 1e-5), grown > 0 ? thick : 0);
  pose.updateMatrix();
  mesh.setMatrixAt(i, pose.matrix);
  mesh.setColorAt(i, shade);
}
function ball(mesh, i, at, size, shade) {
  pose.position.copy(at); pose.quaternion.identity(); pose.scale.setScalar(Math.max(size, 1e-5)); pose.updateMatrix();
  mesh.setMatrixAt(i, pose.matrix);
  mesh.setColorAt(i, shade);
}

const NODES = MAP.nodes.map((n, i) => ({ ...n, at: new THREE.Vector3(n.x, GAP, n.z), size: 0.016 + 0.0085 * Math.sqrt(n.degree), wait: noise(i + 3) }));
const FILES = MAP.files.map((f, i) => ({ ...f, at: new THREE.Vector3(f.x, 0, f.z), wait: noise(i + 77) }));
const LINKS = NODES.flatMap((n, i) => n.files.map((f) => ({ node: i, file: f, wait: noise(i * 31 + f) })));
const ASKED = NODES.findIndex((n) => n.zh === "紧急采购");
const FOUND = [6, 21]; // the policy in force and the minutes of 18 June 2025
/** Labels shown while the whole map is in view. */
const NAMED = new Set(["请购单", "运营例会", "付款流水", "安全库存", "退款", "盘点差异", ...(MODE === "film" || MODE === "hero" ? ["工单"] : [])]);
const NEAR = new Set([ASKED, ...MAP.edges.flatMap(([a, b]) => (a === ASKED ? [b] : b === ASKED ? [a] : []))]);

const nodeMesh = balls(NODES.length), edgeMesh = rods(MAP.edges.length, "#fff"), linkMesh = rods(LINKS.length, "#fff"), pulseMesh = balls(LINKS.length), beamMesh = rods(4, "#fff");
const fileMeshes = FILES.map((f, i) => {
  const mesh = new THREE.Mesh(sheet, new THREE.MeshBasicMaterial({ map: papers[f.path.endsWith("csv") || f.path.endsWith("xlsx") ? 1 : i % 3 === 0 ? 3 : 0], side: THREE.DoubleSide }));
  map.add(mesh);
  return mesh;
});
const labels = NODES.map((n) => {
  if (!n[LANG]) return null;
  let long = 0;
  const texture = drawn(640, 96, (c) => {
    c.font = '600 46px "Archivo Variable","Noto Sans SC"'; c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "#fff"; c.fillText(n[LANG], 320, 50);
    long = c.measureText(n[LANG]).width / 640;
  });
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: false }));
  sprite.renderOrder = 9;
  sprite.userData.long = long;
  map.add(sprite);
  return sprite;
});
/** The labels by importance. */
const ORDER = NODES.map((_, i) => i).filter((i) => labels[i]).sort((a, b) => (b === ASKED) - (a === ASKED) || NODES[b].degree - NODES[a].degree);
const spot = new THREE.Vector3(), edge = new THREE.Vector3(), across = new THREE.Vector3();
/** Where two labels meet on the screen, the less important one fades. Depends on the view alone, so nothing pops. */
function partLabels() {
  across.setFromMatrixColumn(camera.matrixWorld, 0);
  const seen = [];
  for (const i of ORDER) {
    const label = labels[i], paint = label.material;
    if (paint.opacity < 0.004) continue;
    spot.copy(label.position); edge.copy(spot).addScaledVector(across, (label.scale.x * label.userData.long) / 2);
    spot.project(camera); edge.project(camera);
    const box = { x: spot.x * camera.aspect, y: spot.y, w: Math.hypot((edge.x - spot.x) * camera.aspect, edge.y - spot.y) };
    box.h = (box.w * 0.3 * label.scale.y) / (label.scale.x * label.userData.long / 2);
    let free = 1;
    for (const o of seen) free *= 1 - o.on * (1 - smooth(part(Math.max(Math.abs(box.x - o.x) - box.w - o.w, Math.abs(box.y - o.y) - box.h - o.h), 0.005, 0.06)));
    paint.opacity *= free;
    seen.push({ ...box, on: Math.min(1, paint.opacity * 8) });
  }
}
const ring = new THREE.Mesh(new THREE.RingGeometry(0.97, 1, 96).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: colour(AMBER, 2.2), transparent: true, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending }));
map.add(ring);
const dust = new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(Array.from({ length: 2100 }, (_, i) => [5, 3.4, 5][i % 3] * (noise(i + 900) - (i % 3 === 1 ? 0.25 : 0.5))), 3)),
  new THREE.PointsMaterial({ color: "#7fb2ff", size: 0.011, transparent: true, opacity: 0.6, depthWrite: false, blending: THREE.AdditiveBlending }));
map.add(dust);

/** solid: 1 = the flat logo, 0 = glass layers. slam: the layers fly together. files/build: 0..1. focus: 0..1 dims the rest. */
export function setMap({ view, solid = 0, slam = 1, files = 1, build = 1, focus = 0, wave = -1, beam = 0, time = 0 }) {
  look(view);
  const drop = 1 - slam;
  lower.group.position.y = -5 * drop;
  upper.group.position.y = GAP + 5 * drop;
  for (const layer of [lower, upper]) {
    layer.group.rotation.y = drop * 2.4 * (layer === lower ? -1 : 1);
    layer.face.material.opacity = mix(0.07, 1, solid);
    layer.face.material.color.set(layer === lower ? "#e2a53a" : "#4d94e6").multiplyScalar(mix(0.7, 1, solid));
    layer.wires.material.opacity = 0.16 * (1 - solid) * (1 - focus * 0.5);
    for (const rim of layer.rims) rim.material.opacity = (1 - solid) * (1 - focus * 0.4);
  }
  for (const dot of dots) {
    dot.position.copy(dot.home).setY(upper.group.position.y);
    dot.visible = solid > 0.01;
    dot.scale.setScalar(Math.max(1e-4, solid));
  }
  posts.forEach((post, i) => { post.visible = solid > 0.01; post.material.opacity = solid; post.scale.setY(Math.max(1e-4, clamp(part(slam, 0.6, 1) * 5 - (i % 5) * 0.8))); });

  const breathe = (i) => 0.012 * Math.sin(time * 1.728 + i * 2.1);
  const pop = (n) => backOut(part(build, 0.22 + 0.42 * n.wait, 0.34 + 0.42 * n.wait));
  FILES.forEach((f, i) => {
    const on = backOut(part(files, f.wait * 0.55, f.wait * 0.55 + 0.45)), hit = beam * FOUND.includes(i), mesh = fileMeshes[i];
    mesh.visible = files > 0.001;
    mesh.position.copy(f.at).setY(0.075 * on + 0.05 * hit);
    mesh.scale.setScalar(Math.max(1e-4, (0.14 + 0.09 * hit) * on));
    mesh.rotation.set(0, view.turn, 0);
    mesh.material.color.set(hit > 0.3 ? "#ffffff" : "#cfe0f5").multiplyScalar(mix(0.95, 0.28, focus * (1 - hit)) * (1 + 0.5 * hit));
  });
  NODES.forEach((n, i) => {
    const mine = NEAR.has(i), glow = i === ASKED ? focus : 0;
    here.copy(n.at).setY(GAP + breathe(i) * build);
    const fresh = 1 - part(build, 0.34 + 0.42 * n.wait, 0.5 + 0.42 * n.wait);
    tint.set(glow > 0.5 ? AMBER : n.degree > 3 ? "#9cc8ff" : "#4d94e6").multiplyScalar(mix(0.8 + 1.5 * fresh, mine ? 0.9 : 0.1, focus) + glow * 1.1);
    ball(nodeMesh, i, here, n.size * Math.max(0, pop(n)) * (1 + glow * 1.1) * (solid < 1), tint);
    const label = labels[i];
    if (label) {
      label.position.copy(here).setY(here.y + n.size + 0.06 + glow * 0.05);
      const k = view.tall * 0.05 * (1 + glow * 0.5);
      label.scale.set(k * 6.67, k, 1);
      label.material.opacity = part(build, 0.75, 0.95) * mix(NAMED.has(n.zh) ? 0.9 : 0, mine ? (glow ? 1 : 0.5) : 0, focus) * (1 - solid);
    }
  });
  partLabels();
  MAP.edges.forEach(([a, b], i) => {
    const mine = a === ASKED || b === ASKED, grown = smooth(part(build, 0.55 + 0.3 * noise(i), 0.7 + 0.3 * noise(i)));
    here.copy(NODES[a].at).setY(GAP + breathe(a)); there.copy(NODES[b].at).setY(GAP + breathe(b));
    tint.set(mine && focus > 0.5 ? AMBER : "#69a9ff").multiplyScalar(mix(0.62, mine ? 1.3 : 0.05, focus));
    rod(edgeMesh, i, here, there, 0.0032, grown * (solid < 1), tint);
  });
  LINKS.forEach((l, i) => {
    here.copy(FILES[l.file].at).setY(0.12); there.copy(NODES[l.node].at);
    const start = 0.42 * NODES[l.node].wait, grown = smooth(part(build, start, start + 0.24)), fresh = 1 - part(build, start + 0.2, start + 0.5);
    tint.set(AMBER).multiplyScalar(mix(0.13 + 0.75 * fresh, 0.02, focus));
    rod(linkMesh, i, here, there, 0.0026, grown * (solid < 1), tint);
    const u = (time * 0.55 + l.wait) % 1;
    here.lerp(there, u);
    tint.set("#ffd58a").multiplyScalar(2.2);
    ball(pulseMesh, i, here, 0.0065 * (grown >= 1) * (1 - focus) * (solid < 1) * (i % 2), tint);
  });
  FOUND.forEach((f, i) => {
    const grown = smooth(part(beam, i * 0.15, 0.75 + i * 0.15));
    here.copy(NODES[ASKED].at); there.copy(FILES[f].at).setY(0.24);
    rod(beamMesh, i * 2, here, there, 0.0032, grown, tint.set("#fff3d6").multiplyScalar(1.7));
    rod(beamMesh, i * 2 + 1, here, there, 0.011, grown, tint.set(AMBER).multiplyScalar(0.55));
  });
  ring.visible = wave >= 0 && wave < 1;
  ring.position.copy(NODES[ASKED].at);
  ring.scale.setScalar(Math.max(1e-3, 2.4 * (1 - expoOut(clamp(wave)))));
  ring.material.opacity = smooth(clamp(wave * 5)) * (1 - clamp(wave) ** 4);
  dust.rotation.y = MODE === "map" ? 0 : time * 0.03;
  dust.material.opacity = 0.6 * (1 - solid);
  for (const mesh of [nodeMesh, edgeMesh, linkMesh, pulseMesh, beamMesh]) { mesh.instanceMatrix.needsUpdate = true; mesh.instanceColor.needsUpdate = true; }
}

/** The logo seen from the front: `size` is the height of the picture in units of the mark, `sy` lifts it. */
export const logoView = (tall, sy = 0, turn = 0, sx = 0) => ({ x: 0, y: GAP / 2, z: 0, turn: Math.PI / 4 + turn, tilt: TILT, tall, fov: 4, roll: 0, sx, sy });

const node = NODES[ASKED].at, files = FOUND.map((f) => FILES[f].at), middle = files[0].clone().add(files[1]).multiplyScalar(0.5);
const FLIGHT = [
  [9.5, { ...logoView(7.075, 0.24), stop: true }],
  [10.7, { x: 0.1, y: 0.35, z: 0.1, turn: 0.95, tilt: 0.16, tall: 1.5, fov: 48, roll: -0.06, sx: 0, sy: 0 }],
  [12.2, { x: 0, y: 0.95, z: 0, turn: 1.7, tilt: 0.2, tall: 2.7, fov: 46, roll: 0.03, sx: 0.12, sy: 0 }],
  [13.6, { x: 0, y: 1.25, z: 0, turn: 2.5, tilt: 0.5, tall: 3.0, fov: 40, roll: 0, sx: 0.22, sy: -0.02 }],
  [14.6, { x: 0, y: 1.4, z: 0, turn: 2.85, tilt: 0.62, tall: 2.7, fov: 40, roll: 0, sx: 0.05, sy: -0.05 }],
  [15.2, { x: node.x, y: GAP, z: node.z, turn: 3.2, tilt: 0.34, tall: 0.95, fov: 44, roll: 0.05, sx: 0, sy: 0 }],
  [16.0, { x: middle.x, y: 0.55, z: middle.z, turn: 3.75, tilt: 0.3, tall: 2.0, fov: 50, roll: -0.03, sx: 0, sy: 0 }],
  [17.2, { x: middle.x, y: 0.5, z: middle.z, turn: 4.0, tilt: 0.26, tall: 1.85, fov: 50, roll: -0.03, sx: 0, sy: 0 }],
];
const RETURN = [
  [24.0, { x: 0.1, y: 1.1, z: 0, turn: 0.785 - 1.9, tilt: 0.75, tall: 2.0, fov: 50, roll: 0.12, sx: 0, sy: 0 }],
  [25.3, { ...logoView(7, 0.24), stop: true }],
];
/** The map at a moment of the film. */
export function mapAt(t) {
  if (t < 9.5) {
    const slam = expoOut(part(t, 8.0, 8.55)), bump = Math.exp(-7 * Math.max(0, t - 8.12)) * Math.sin((t - 8.12) * 26) * 0.05 * (t > 8.12);
    return setMap({ view: logoView(7 * (1 + bump * 2) + (t - 8) * 0.05, 0.24), solid: 1, slam, files: 0, build: 0, time: t });
  }
  if (t < 20) return setMap({
    view: track(FLIGHT, t), solid: 1 - smooth(part(t, 9.85, 10.4)), files: part(t, 10.05, 11.05), build: part(t, 10.7, 13.7),
    focus: smooth(part(t, 14.7, 15.15)), wave: part(t, 14.5, 15.2) || -1, beam: part(t, 15.3, 15.95), time: t,
  });
  const back = part(t, 24.0, 25.1);
  setMap({ view: track(RETURN, t), solid: smooth(part(t, 24.75, 25.2)), files: 1 - smooth(part(back, 0.4, 0.9)), build: 1 - smooth(part(back, 0.1, 0.85)) * 0.999, time: t });
}
/** An endless quiet orbit, 12 seconds long, for the README. */
export function orbit(t) {
  const turn = (t / 12) * Math.PI * 2;
  setMap({ view: { x: 0, y: 0.92, z: 0, turn, tilt: 0.36 + 0.06 * Math.sin(turn), tall: 3.05, fov: 34, roll: 0, sx: 0, sy: 0 }, time: (t / 12) * (10 / 0.55) * 1 });
}
if (MODE === "social") camera.aspect = W / H;
