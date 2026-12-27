// Drawing kit: time curves, an orthographic camera, and the things the film is made of.
// Everything is drawn from the time alone, so frames can be rendered in any order.
export const C = COPY;
export const INK = "#14202e", BLUE = "#1f5fd0", AMBER = "#f0b13c", PEN = "#ffe14d", GREEN = "#3ecf8e", RED = "#e5484d", PAPER = "#ffffff", BACK = "#f3f6fb", THREAD = "#1f5fd0";

// ---------------------------------------------------------------- time
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const mix = (a, b, k) => a + (b - a) * k;
export const on = (t, at, d = 0.5) => clamp((t - at) / d);
export const smooth = (k) => (k < 0.5 ? 4 * k ** 3 : 1 - (2 - 2 * k) ** 3 / 2);
export const brake = (k) => 1 - (1 - k) ** 3;
export const back = (k, s = 1.9) => 1 + (s + 1) * (k - 1) ** 3 + s * (k - 1) ** 2;
export const pop = (t, at, d = 0.42) => (t < at ? 0 : back(on(t, at, d)));
export const ring = (t, hz = 2.4, damp = 5) => (t <= 0 ? 0 : Math.exp(-damp * t) * Math.sin(2 * Math.PI * hz * t));
export const shown = (t, a, b, d = 0.4) => brake(on(t, a, d)) * (1 - smooth(on(t, b, d)));
export const chance = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
export const tint = (a, b, k) => { const p = rgb(a), q = rgb(b); return "#" + p.map((v, i) => Math.round(mix(v, q[i], clamp(k))).toString(16).padStart(2, "0")).join(""); };

// ---------------------------------------------------------------- camera: planes stay planes, so text and pages stay sharp
export const cam = { x: 0, y: 0, z: 0, zoom: 1, pitch: 0, yaw: 0, sx: 960, sy: 540 };
export function project(x, y, z = 0) {
  const dx = x - cam.x, dy = y - cam.y, c = Math.cos(cam.yaw), n = Math.sin(cam.yaw), far = dx * n + dy * c;
  return [cam.sx + cam.zoom * (dx * c - dy * n), cam.sy + cam.zoom * (far * Math.cos(cam.pitch) - (z - cam.z) * Math.sin(cam.pitch)), far];
}
export function flat(x, y, z, r = 0, s = 1) {
  const c = Math.cos(r + cam.yaw), n = Math.sin(r + cam.yaw), p = Math.cos(cam.pitch), k = cam.zoom * s, [X, Y] = project(x, y, z);
  return [k * c, k * n * p, -k * n, k * c * p, X, Y];
}
export const upright = (x, y, z, s = 1) => { const [X, Y] = project(x, y, z); return [cam.zoom * s, 0, 0, cam.zoom * s, X, Y]; };
export const pinned = (x, y, s = 1, r = 0) => [s * Math.cos(r), s * Math.sin(r), -s * Math.sin(r), s * Math.cos(r), x, y];
export const between = (A, B, k) => A.map((v, i) => mix(v, B[i], k));
export const place = (M, x, y) => [M[0] * x + M[2] * y + M[4], M[1] * x + M[3] * y + M[5]];

// ---------------------------------------------------------------- canvas
export const g = document.querySelector("canvas").getContext("2d");
let unit = 1;
export function size(w, h, W) { g.canvas.width = w; g.canvas.height = h; unit = w / W; }
export const use = (M) => g.setTransform(...M.map((v) => v * unit));
export const plain = () => use([1, 0, 0, 1, 0, 0]);
export function box(x, y, w, h, r, fill) { g.beginPath(); g.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2)); if (fill) { g.fillStyle = fill; g.fill(); } }
export function shade(w, h, r, spread, dark) { // only the soft shadow of a box: the box itself is drawn far outside the picture
  const m = g.getTransform(), s = Math.hypot(m.a, m.b), far = 9000; g.save();
  g.shadowColor = `rgba(18,28,48,${dark})`; g.shadowBlur = spread * s * 2; g.shadowOffsetX = far; g.translate(0, 0); g.setTransform(m.a, m.b, m.c, m.d, m.e - far, m.f);
  box(-w / 2, -h / 2, w, h, r, "#000"); g.restore();
}
export const font = (px, weight = 700) => { g.font = `${weight} ${px}px "Archivo Variable","Noto Sans SC",sans-serif`; };
const widths = new Map();
export function wide(text, px, weight = 700) { const k = text + weight; if (!widths.has(k)) { font(100, weight); widths.set(k, g.measureText(text).width / 100); } return widths.get(k) * px; }
export function say(text, x, y, px, { weight = 700, color = INK, align = "left", max } = {}) {
  if (max) px = Math.min(px, max / wide(text, 1, weight));
  font(px, weight); g.fillStyle = color; g.textAlign = align; g.textBaseline = "middle"; g.fillText(text, x, y + px * 0.04);
  return px;
}
export function line(points, width, color, dash) {
  g.beginPath(); points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.lineWidth = width; g.strokeStyle = color; g.lineCap = dash ? "butt" : "round"; g.lineJoin = "round";
  if (dash) { g.setLineDash(dash[0]); g.lineDashOffset = dash[1]; }
  g.stroke(); g.setLineDash([]);
}
export const curve = (a, b, c, d, k0 = 0, k1 = 1, n = 26) => Array.from({ length: n + 1 }, (_, i) => { const k = mix(k0, k1, i / n), q = 1 - k; return [0, 1].map((j) => q ** 3 * a[j] + 3 * q * q * k * b[j] + 3 * q * k * k * c[j] + k ** 3 * d[j]); });
export function faded(alpha, draw) { if (alpha <= 0.004) return; const was = g.globalAlpha; g.globalAlpha = was * clamp(alpha); draw(); g.globalAlpha = was; }

// ---------------------------------------------------------------- pages
const KIND = { DOCX: "#2b5fc4", XLSX: "#1f8a50", CSV: "#1f8a50", PPT: "#d9602b", PDF: "#d13b3b", MD: "#5b6b7e", SCAN: "#8b7355" };
// Where the pen goes on each page, in page coordinates: [x, y, width, height]
export function marks(d) {
  const { w, h } = d;
  if (d.key) return [[-w / 2 + 12, 10, Math.min(w - 24, wide(d.key[2], 26, 800) + 12), 36]];
  if (d.table) return [[-w / 2 + 12, -h / 2 + 50, w - 24, 17]];
  if (d.kind === "PPT") return [[-w / 2 + 16, h / 2 - 40, 96, 15]];
  if (d.kind === "XLSX" || d.kind === "CSV") return [[-w / 2 + 14, -h / 2 + 50, w - 28, 15]];
  const a = 3 + Math.floor(chance(d.n) * 3);
  return [[-w / 2 + 16, -h / 2 + 66 + a * 17 - 4, (w - 36) * (0.72 + 0.28 * chance(d.n + 5)), 13]];
}
export function page(d, M, { pen = 0, lift = 0, grey = 0, lock = 0, strike = 0, ring: round = 0, rows, amounts = 1, drop = 1 } = {}) {
  const { w, h } = d, L = -w / 2 + 16, T = -h / 2;
  use(M);
  if (drop) { g.save(); g.translate(lift * 0.25, 3 + lift * 0.4); shade(w, h, 7, 6 + lift * 0.45, 0.34 * drop); g.restore(); }
  box(-w / 2, T, w, h, 6, d.kind === "SCAN" ? "#f4efe3" : PAPER);
  const scan = d.kind === "SCAN"; g.save(); if (scan) g.rotate(-0.035);
  const label = scan ? C.scan : d.kind;
  box(L, T + 14, wide(label, 10.5, 800) + 13, 17, 4, KIND[d.kind]); say(label, L + 6.5, T + 22.8, 10.5, { weight: 800, color: "#fff" });
  const bar = (x, y, l, hh = 5, c = "#d3dae4") => box(x, y, l, hh, 2.5, c);
  if (d.table) {
    say(d.title, w / 2 - 14, T + 23, 12.5, { align: "right", max: w - 80 });
    const at = d.cols, top = T + 50, step = 17.4;
    box(-w / 2 + 12, top, w - 24, 17, 3, "#e7edf5");
    d.head.forEach((c, i) => say(c, at[i][0], top + 8.8, 10.5, { color: "#5a6b7f", align: at[i][1], max: at[i][2] }));
    d.rows.forEach((r, j) => {
      const y = top + 20 + j * step, hit = rows?.hit(r, j) || 0, dim = rows ? mix(1, 0.28, rows.dim * (rows.mine(r) ? 0 : 1)) : 1;
      if (hit) box(-w / 2 + 12, y, (w - 24) * hit, step - 2, 3, tint(PAPER, GREEN, 0.55));
      faded(dim, () => r.forEach((c, i) => { if (i === 2 && rows?.mine(r)) faded(amounts, () => say(c, at[i][0], y + 8, 11, { weight: 700, align: at[i][1] })); else say(c, at[i][0], y + 8, 11, { weight: 500, align: at[i][1], max: at[i][2] }); }));
    });
  } else {
    if (d.title) say(d.title, L, T + 47, 14.5, { max: w - 30 }); else bar(L, T + 42, w * 0.5, 9, "#a9b5c4");
    if (d.kind === "PPT") {
      [0.35, 0.6, 0.45, 0.85].forEach((v, i) => box(L + i * 24, h / 2 - 48 - 62 * v, 16, 62 * v, 2, i === 3 ? "#d9602b" : "#f0c3a8"));
      [0, 1, 2, 3].forEach((i) => bar(L + 116, T + 72 + i * 16, w - 156 - 22 * chance(d.n + i)));
    } else if (d.kind === "XLSX" || d.kind === "CSV") {
      for (let r = 0; r < 7; r++) for (let c = 0; c < 4; c++) bar(L + (c * (w - 32)) / 4, T + 70 + r * 14.5, (w - 32) / 4 - 10 - 14 * chance(d.n + r * 4 + c), 5, r ? "#d3dae4" : "#9fb6a8");
    } else if (d.key) {
      say(d.key[0], L, -48, 14, { weight: 500, max: w - 32 }); say(d.key[1], L, -22, 14, { weight: 500, max: w - 32 });
      for (let i = 0; i < 4; i++) bar(L, 70 + i * 15, (w - 32) * (0.62 + 0.38 * chance(d.n + i)));
    } else {
      const n = Math.floor((h - 96) / 17);
      for (let i = 0; i < n; i++) if (chance(d.n + i * 3) > 0.1) bar(L, T + 66 + i * 17, (w - 34) * (i % 5 === 4 ? 0.5 : 0.74 + 0.26 * chance(d.n + i)));
      if (scan) { g.beginPath(); g.arc(w / 2 - 44, h / 2 - 46, 23, 0, 7); g.lineWidth = 3; g.strokeStyle = "rgba(209,59,59,.55)"; g.stroke(); }
    }
  }
  if (pen > 0) for (const [x, y, l, hh] of marks(d)) { g.globalCompositeOperation = "multiply"; box(x, y, l * clamp(pen), hh, 3, d.kind === "XLSX" || d.kind === "CSV" ? tint(PAPER, GREEN, 0.6) : PEN); g.globalCompositeOperation = "source-over"; }
  if (d.key) {
    const px = Math.min(26, (w - 34) / wide(d.key[2], 1, 800)); say(d.key[2], L + 1, 28, px, { weight: 800 });
    if (strike) line([[L - 4, 29], [L - 4 + (wide(d.key[2], px, 800) + 10) * strike, 27]], 4, RED);
    if (round) { g.beginPath(); g.ellipse(L + wide(d.key[2], px, 800) / 2, 28, wide(d.key[2], px, 800) / 2 + 13, 25, -0.04, -2.6, -2.6 + 6.6 * round); g.lineWidth = 4; g.strokeStyle = RED; g.lineCap = "round"; g.stroke(); }
  }
  g.restore();
  if (grey) faded(grey * 0.55, () => box(-w / 2, T, w, h, 6, "#aab4c2"));
  if (lock) faded(lock, () => {
    box(-w / 2, T, w, h, 6, "rgba(20,32,46,.8)");
    g.beginPath(); g.arc(0, -14, 19, Math.PI, 0); g.lineTo(19, 4); g.moveTo(-19, -14); g.lineTo(-19, 4); g.lineWidth = 8; g.lineCap = "butt"; g.strokeStyle = "#fff"; g.stroke(); box(-30, 0, 60, 46, 9, "#fff"); box(-4, 14, 8, 18, 4, INK);
  });
}

// ---------------------------------------------------------------- the notes of the map
export const noteWidth = (n) => (n.label ? wide(n.label, n.px, 800) + n.px * 1.1 : 46);
export const noteHeight = (n) => (n.label ? n.px * 1.75 : 30);
export function note(n, M, { w = noteWidth(n), h = noteHeight(n), text = 1, grey = 0, strike = 0, glow = 0, color = n.color, flip = 1, shadow = 1, dull = 0 } = {}) {
  use(M); g.save(); g.scale(Math.max(0.02, Math.abs(flip)), 1);
  if (glow) faded(glow, () => box(-w / 2 - 9, -h / 2 - 9, w + 18, h + 18, 17, "rgba(255,255,255,.95)"));
  if (shadow) { g.save(); g.translate(0, 5); shade(w, h, 9, 7, 0.4 * shadow * (1 - dull * 0.8)); g.restore(); }
  box(-w / 2, -h / 2, w, h, Math.min(10, h / 3), tint(tint(color, "#c3ccd8", grey), "#3a72d8", dull));
  faded(text, () => {
    if (!n.label) { box(-w / 2 + 9, -3, w - 18, 6, 3, dull > 0.5 ? "#9cbcf2" : "rgba(20,32,46,.45)"); return; }
    say(n.label, 0, 0, n.px, { weight: 800, align: "center", color: tint(tint(INK, "#66758a", grey), "#9cbcf2", dull) });
    if (strike) { const l = wide(n.label, n.px, 800) + 14; line([[-l / 2, 2], [-l / 2 + l * strike, -1]], n.px * 0.13, RED); }
  });
  g.restore();
}

// ---------------------------------------------------------------- the agent: feet at the origin
export function agent(M, { squash = 0, look = [0, 0], lag = 0, blink = 0, mood = 0, lean = 0 } = {}) {
  use(M); g.save(); g.transform(1 + squash * 0.8, 0, lean, 1 - squash, 0, 0);
  for (const x of [-21, 21]) box(x - 12, -13, 24, 14, 7, "#0c1521");
  g.beginPath(); g.moveTo(0, -96); g.quadraticCurveTo(lag * 9, -112, lag * 20, -121 + Math.abs(lag) * 5); g.lineWidth = 5; g.strokeStyle = INK; g.lineCap = "round"; g.stroke();
  g.beginPath(); g.arc(lag * 20, -123 + Math.abs(lag) * 5, 8.5, 0, 7); g.fillStyle = PEN; g.fill(); g.lineWidth = 3; g.strokeStyle = INK; g.stroke();
  box(-49, -100, 98, 92, 30, INK);
  box(-38, -84, 76, 50, 20, "#fff");
  const [lx, ly] = look, open = 1 - blink;
  for (const x of [-15, 15]) {
    if (mood > 0.5) { g.beginPath(); g.arc(x + lx * 6, -55 + ly * 4, 8, Math.PI * 1.08, Math.PI * 1.92); g.lineWidth = 5.5; g.strokeStyle = INK; g.lineCap = "round"; g.stroke(); }
    else if (mood < -0.5) line([[x + lx * 6 - 6 * Math.sign(x), -64], [x + lx * 6 + 5 * Math.sign(x), -58]], 5, INK), box(x + lx * 6 - 5, -57, 10, 11 * open + 1, 5, INK);
    else box(x + lx * 8 - 6, -59 + ly * 6 - 11 * open, 12, 22 * open + 2, 6, INK);
  }
  g.restore();
}
// Speech bubble with its tail at (x, y), growing from there
export function bubble(x, y, lines, k, { px = 40, mark, side = 1, weight = 700, tail = 1, color = "#fff", ink = INK, gap = 1.36, badge = 1 } = {}) {
  if (k <= 0.01) return 0;
  const inner = Math.max(...lines.map((l) => wide(l, px, weight))), w = inner + px * 1.5 + (mark ? px * 1.5 : 0), h = lines.length * px * gap + px * 0.95;
  const left = side > 0 ? -px * 1.3 : side < 0 ? px * 1.3 - w : -w / 2;
  use(pinned(x, y, k)); g.save(); g.translate(left + w / 2, -h / 2 - 24); g.save(); g.translate(0, 9); shade(w, h, 26, 18, 0.3); g.restore();
  if (tail) { g.beginPath(); g.moveTo(-left - w / 2 - 17, h / 2 - 3); g.lineTo(-left - w / 2, h / 2 + 24); g.lineTo(-left - w / 2 + 17, h / 2 - 3); g.fillStyle = color; g.fill(); }
  box(-w / 2, -h / 2, w, h, 26, color);
  lines.forEach((l, i) => say(l, -w / 2 + px * 0.75, (i - (lines.length - 1) / 2) * px * gap, px, { weight, color: ink }));
  if (mark && badge > 0) { g.translate(w / 2 - px * 1.15, 0); g.scale(badge, badge); tick(mark, px * 0.62); }
  g.restore();
  return w;
}
export function tick(kind, r) {
  g.beginPath(); g.arc(0, 0, r, 0, 7); g.fillStyle = kind === "yes" ? "#16a364" : RED; g.fill();
  if (kind === "yes") line([[-r * 0.42, r * 0.04], [-r * 0.1, r * 0.36], [r * 0.45, -r * 0.32]], r * 0.24, "#fff");
  else { line([[-r * 0.34, -r * 0.34], [r * 0.34, r * 0.34]], r * 0.24, "#fff"); line([[r * 0.34, -r * 0.34], [-r * 0.34, r * 0.34]], r * 0.24, "#fff"); }
}
