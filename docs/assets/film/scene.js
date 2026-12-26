// The film behind docs/assets/hero-*.gif, film-*.mp4 and social.png.
// Everything is a function of time, so every render gives the same frames.
// Open index.html?mode=hero&lang=en to watch it, or run render.mjs.
"use strict";
const query = new URLSearchParams(location.search);
const LANG = query.get("lang") === "zh" ? "zh" : "en";
const MODE = query.get("mode") || "hero";
const EN = LANG === "en";
const [W, H] = { hero: [1200, 560], film: [1920, 1080], social: [1280, 640] }[MODE];
const canvas = document.querySelector("canvas");
canvas.width = W;
canvas.height = H;
const c = canvas.getContext("2d");
const MAP = window.MAP;

const NIGHT = "#0b1622", PAPER = "#f1eadb", INK = "#17202b";
const BLUE = "#7db4ec", OCHRE = "#efb44c", SOFT = "#93a4b5", WHITE = "#f4f7fa";
const SANS = '"IBM Plex Sans","Noto Sans SC","Noto Sans CJK SC",sans-serif';
const MONO = '"IBM Plex Mono","Noto Sans SC","Noto Sans CJK SC",monospace';

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const part = (t, from, to) => clamp((t - from) / (to - from));
const smooth = (v) => v * v * (3 - 2 * v);
const out = (v) => 1 - (1 - v) ** 3;
const mix = (a, b, v) => a + (b - a) * v;
const noise = (i) => { const s = Math.sin(i * 127.1 + 11.7) * 43758.5453; return s - Math.floor(s); };

function font(size, weight = 400, family = SANS) { c.font = `${weight} ${size}px ${family}`; }
function say(value, x, y, size, color, { weight = 400, align = "left", family = SANS, alpha = 1 } = {}) {
  if (alpha <= 0) return;
  c.save();
  c.globalAlpha *= alpha;
  font(size, weight, family);
  c.textAlign = align;
  c.fillStyle = color;
  c.fillText(value, x, y);
  c.restore();
}

// ---------------------------------------------------------------- the two layers

let view = {};
/** Orthographic camera: at 45 degrees the two layers are the two diamonds of the logo. */
function look(x, y, size, turn, tilt, lift) {
  view = { x, y, size, cos: Math.cos(turn), sin: Math.sin(turn), tilt: Math.sin(tilt), up: Math.cos(tilt), lift };
}
function at(x, z, h) {
  const { cos, sin, size, tilt, up } = view;
  return [view.x + (x * cos - z * sin) * size, view.y + (x * sin + z * cos) * size * tilt - h * size * up];
}
function flat(x, z, h, draw) {
  const [ox, oy] = at(x, z, h), [ax, ay] = at(x + 1, z, h), [bx, by] = at(x, z + 1, h);
  c.save();
  c.transform(ax - ox, ay - oy, bx - ox, by - oy, ox, oy);
  draw();
  c.restore();
}

/** Contour lines of a made-up terrain, once, as line segments on the lower layer. */
const CONTOURS = (() => {
  const n = 64, height = (x, z) =>
    Math.sin(x * 2.3 + 0.6) * Math.cos(z * 2.1 - 0.4) + 0.55 * Math.sin(x * 4.1 - z * 3.2 + 1.3) + 0.3 * Math.cos(x * 6.2 + z * 5.1);
  const grid = Array.from({ length: n + 1 }, (_, i) => Array.from({ length: n + 1 }, (_, j) => height((i / n) * 2 - 1, (j / n) * 2 - 1)));
  const lines = [];
  for (let level = -1.4; level < 1.5; level += 0.28)
    for (let i = 0; i < n; i++)
      for (let j = 0; j < n; j++) {
        const corners = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j + 1]], cuts = [];
        for (let k = 0; k < 4; k++) {
          const [a, b] = [corners[k], corners[(k + 1) % 4]];
          const [p, q] = [grid[a[0]][a[1]] - level, grid[b[0]][b[1]] - level];
          if (p * q < 0) {
            const s = p / (p - q);
            cuts.push([(mix(a[0], b[0], s) / n) * 2 - 1, (mix(a[1], b[1], s) / n) * 2 - 1]);
          }
        }
        for (let k = 0; k + 1 < cuts.length; k += 2) lines.push([cuts[k], cuts[k + 1]]);
      }
  return lines;
})();

function plate(h, fill, edge, alpha) {
  if (alpha <= 0) return;
  const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, z]) => at(x, z, h));
  c.save();
  c.globalAlpha *= alpha;
  c.beginPath();
  corners.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
  c.closePath();
  c.fillStyle = fill;
  c.fill();
  c.strokeStyle = edge;
  c.lineWidth = view.size / 190;
  c.stroke();
  c.restore();
}

const FOCUS = MAP.nodes.findIndex((n) => n.en === "Emergency purchase");
const POLICY = MAP.files.findIndex((f) => f.path.includes("2025版_现行"));
const MINUTES = MAP.files.findIndex((f) => f.path.includes("2025-06-18"));
const ROOT = MAP.files.findIndex((f) => !f.path.includes("/"));

/** st: files, build, focus (0..1 each), pulse (seconds since the question), glow */
function stage(st) {
  const low = -view.lift, high = view.lift, s = view.size / 340, dim = 1 - 0.72 * st.focus;
  plate(low, "#1a1f22", "#8a6426", st.plates);
  c.save();
  c.globalAlpha = 0.34 * st.plates * mix(1, 0.6, st.focus);
  c.strokeStyle = "#a87a33";
  c.lineWidth = 0.9 * s;
  c.beginPath();
  for (const [a, b] of CONTOURS) { c.moveTo(...at(a[0], a[1], low)); c.lineTo(...at(b[0], b[1], low)); }
  c.stroke();
  c.restore();

  for (const [i, f] of MAP.folders.entries())
    flat(f.x, f.z, low, () => {
      c.globalAlpha = 0.9 * part(st.files, i * 0.12, i * 0.12 + 0.2) * dim;
      c.fillStyle = OCHRE;
      c.textAlign = "center";
      c.scale(0.01, 0.01); // glyphs need whole pixels to keep their shape
      font(9, 600);
      c.fillText(EN ? f.en : f.zh, 0, -20);
    });

  MAP.files.forEach((f, i) => {
    const land = out(part(st.files, i * 0.026, i * 0.026 + 0.35));
    if (land <= 0) return;
    const source = i === POLICY || i === MINUTES, hot = source ? st.focus : 0;
    const h = low + 0.012 + (1 - land) * 1.1 + hot * 0.07;
    flat(f.x, f.z, h, () => {
      c.globalAlpha = land * (source ? 1 : dim);
      if (hot) { c.shadowColor = OCHRE; c.shadowBlur = 26 * s * hot; }
      c.fillStyle = PAPER;
      c.fillRect(-0.055, -0.08, 0.11, 0.16);
      c.shadowBlur = 0;
      if (/csv|xlsx/.test(f.path)) {
        c.fillStyle = "#5f7f9a";
        c.fillRect(-0.045, -0.068, 0.09, 0.024);
        c.fillStyle = "#b9b8ae";
        for (let r = 0; r < 4; r++) for (let k = 0; k < 3; k++) c.fillRect(-0.045 + k * 0.031, -0.036 + r * 0.026, 0.027, 0.017);
      } else {
        c.fillStyle = "#6f7780";
        c.fillRect(-0.042, -0.064, 0.05, 0.013);
        c.fillStyle = "#b9b8ae";
        for (let r = 0; r < 6; r++) c.fillRect(-0.042, -0.04 + r * 0.019, 0.084 - 0.03 * noise(i * 9 + r), 0.008);
        const mark = Math.max(part(st.build, noise(i) * 0.6, noise(i) * 0.6 + 0.12), hot);
        c.fillStyle = hot ? "#e08a00" : OCHRE;
        c.fillRect(-0.045, -0.006, 0.086 * mark, 0.014);
      }
    });
  });

  // Evidence: every node hangs on the files its quotes come from.
  const born = MAP.nodes.map((n, i) => 0.05 + 0.62 * noise(i * 3 + 1));
  const spot = MAP.nodes.map((n) => at(n.x, n.z, high));
  c.save();
  c.lineWidth = 1.1 * s;
  MAP.nodes.forEach((n, i) => {
    const grow = smooth(part(st.build, born[i], born[i] + 0.16));
    if (!grow) return;
    for (const k of n.files) {
      if (k === ROOT && n.files.length > 1) continue;
      const f = MAP.files[k], [x0, y0] = at(f.x, f.z, low + 0.02), [x1, y1] = spot[i];
      c.globalAlpha = mix(0.75, 0.17, part(st.build, born[i] + 0.12, born[i] + 0.3)) * mix(1, 0.25, st.focus);
      c.strokeStyle = OCHRE;
      c.beginPath();
      c.moveTo(x0, y0);
      c.lineTo(mix(x0, x1, grow), mix(y0, y1, grow));
      c.stroke();
      if (grow < 1) {
        c.globalAlpha = 1;
        c.fillStyle = "#ffd98a";
        c.beginPath();
        c.arc(mix(x0, x1, grow), mix(y0, y1, grow), 2.4 * s, 0, 7);
        c.fill();
      }
    }
  });
  c.restore();

  plate(high, "rgba(39,88,138,0.30)", "#4f86bd", st.plates);
  c.save();
  c.globalAlpha = 0.13 * st.plates;
  c.strokeStyle = BLUE;
  c.lineWidth = 0.8 * s;
  c.beginPath();
  for (let k = -0.8; k < 0.9; k += 0.2) {
    c.moveTo(...at(k, -1, high)); c.lineTo(...at(k, 1, high));
    c.moveTo(...at(-1, k, high)); c.lineTo(...at(1, k, high));
  }
  c.stroke();
  c.restore();

  c.save();
  c.strokeStyle = BLUE;
  for (const [a, b] of MAP.edges) {
    const start = Math.max(born[a], born[b]) + 0.14, grow = smooth(part(st.build, start, start + 0.14));
    if (!grow) continue;
    const near = a === FOCUS || b === FOCUS;
    c.globalAlpha = near ? mix(0.6, 0.95, st.focus) : 0.6 * dim;
    c.lineWidth = (near ? mix(1.3, 2.4, st.focus) : 1.3) * s;
    c.beginPath();
    c.moveTo(...spot[a]);
    c.lineTo(mix(spot[a][0], spot[b][0], grow), mix(spot[a][1], spot[b][1], grow));
    c.stroke();
  }
  c.restore();

  if (st.focus > 0) {
    c.save();
    for (const k of [POLICY, MINUTES]) {
      const f = MAP.files[k], [x0, y0] = spot[FOCUS], [x1, y1] = at(f.x, f.z, low + 0.09);
      const down = smooth(part(st.pulse, 0.5, 1.3));
      c.strokeStyle = OCHRE;
      c.lineWidth = 2.6 * s;
      c.globalAlpha = st.focus;
      c.beginPath();
      c.moveTo(x0, y0);
      c.lineTo(mix(x0, x1, down), mix(y0, y1, down));
      c.stroke();
      if (down === 1)
        for (let q = 0; q < 3; q++) {
          const v = ((st.pulse * 0.5 + q / 3) % 1);
          c.fillStyle = "#fff1cf";
          c.globalAlpha = st.focus * Math.sin(v * Math.PI);
          c.beginPath();
          c.arc(mix(x1, x0, v), mix(y1, y0, v), 3.4 * s, 0, 7);
          c.fill();
        }
    }
    const wave = part(st.pulse, 0, 1.1);
    if (wave > 0 && wave < 1)
      flat(MAP.nodes[FOCUS].x, MAP.nodes[FOCUS].z, high, () => {
        c.globalAlpha = (1 - wave) * 0.9;
        c.strokeStyle = WHITE;
        c.lineWidth = 0.012;
        c.beginPath();
        c.arc(0, 0, 0.05 + wave * 0.85, 0, 7);
        c.stroke();
      });
    c.restore();
  }

  MAP.nodes.forEach((n, i) => {
    const pop = out(part(st.build, born[i] + 0.13, born[i] + 0.24));
    if (!pop) return;
    const [x, y] = spot[i], hot = i === FOCUS ? st.focus : 0;
    const r = (2.6 + Math.sqrt(n.degree) * 1.35 + hot * 5) * s * pop;
    c.save();
    c.globalAlpha = i === FOCUS ? 1 : dim;
    const flash = 1 - part(st.build, born[i] + 0.2, born[i] + 0.36);
    if (flash > 0 && flash < 1) {
      c.fillStyle = OCHRE;
      c.globalAlpha *= flash * 0.5;
      c.beginPath(); c.arc(x, y, r * 2.4, 0, 7); c.fill();
      c.globalAlpha = i === FOCUS ? 1 : dim;
    }
    if (hot) { c.shadowColor = OCHRE; c.shadowBlur = 30 * s * hot; }
    c.fillStyle = hot > 0.5 ? OCHRE : n.degree > 5 ? "#d5e8fb" : BLUE;
    c.beginPath(); c.arc(x, y, r, 0, 7); c.fill();
    c.restore();
  });
  // Names last, so that nothing runs through them.
  const taken = [];
  const order = MAP.nodes.map((n, i) => i).filter((i) => MAP.nodes[i][LANG]);
  order.sort((a, b) => (b === FOCUS) - (a === FOCUS) || MAP.nodes[b].degree - MAP.nodes[a].degree);
  for (const i of order) {
    const n = MAP.nodes[i], own = i === FOCUS, size = (own ? mix(19, 25, st.focus) : 19) * s;
    font(size, own ? 700 : 600);
    const [x, y] = spot[i], w = c.measureText(n[LANG]).width, top = y - 13 * s - (own ? 5 * s * st.focus : 0);
    const box = [x - w / 2 - 4, top - size, x + w / 2 + 4, top + 5];
    if (taken.some((o) => box[0] < o[2] && box[2] > o[0] && box[1] < o[3] && box[3] > o[1])) continue;
    taken.push(box);
    const seen = part(st.build, born[i] + 0.2, born[i] + 0.32) * (own ? 1 : 1 - st.focus);
    c.save();
    c.lineJoin = "round";
    c.globalAlpha = seen;
    c.strokeStyle = "rgba(11,22,34,0.85)";
    c.lineWidth = 4 * s;
    c.textAlign = "center";
    c.strokeText(n[LANG], x, top);
    c.fillStyle = own && st.focus > 0.5 ? "#ffe2a6" : WHITE;
    c.fillText(n[LANG], x, top);
    c.restore();
  }
}

// ---------------------------------------------------------------- words and cards

function mark(x, y, size, alpha = 1) {
  const u = size / 32;
  c.save();
  c.globalAlpha *= alpha;
  c.translate(x, y);
  c.scale(u, u);
  c.strokeStyle = "#e2b35a"; c.lineWidth = 1.6; c.setLineDash([2, 1.3]);
  c.stroke(new Path2D("M9.5 8v15M22.5 8v15"));
  c.fillStyle = "#e2b35a"; c.fill(new Path2D("M16 17 30 23.5 16 30 2 23.5z"));
  c.fillStyle = "#6fa3d8"; c.fill(new Path2D("M16 1.5 30 8 16 14.5 2 8z"));
  c.fillStyle = NIGHT;
  for (const [a, b] of [[9.5, 8], [16, 5], [22.5, 8], [16, 11]]) { c.beginPath(); c.arc(a, b, 1.6, 0, 7); c.fill(); }
  c.restore();
}

const SOURCES = {
  en: [
    { file: "Purchasing policy, 2025 edition", text: ["file the paperwork within", "5 working days"], hot: 1 },
    { file: "Meeting minutes, 18 June 2025", text: ["from 1 July 2025: shortened", "from 5 to 3 working days"], hot: 1 },
  ],
  zh: [
    { file: "采购管理办法（2025 版）", text: ["可以先采购后补单，应在", "5 个工作日内补齐"], hot: 1 },
    { file: "2025-06-18 运营例会纪要", text: ["从 2025 年 7 月 1 日起，", "由 5 个工作日缩短为 3 个工作日"], hot: 1 },
  ],
}[LANG];

function card(k, x, y, w, unit, show) {
  if (show <= 0) return;
  const { file, text, hot } = SOURCES[k], h = 100 * unit, rise = (1 - out(show)) * 18 * unit;
  c.save();
  c.globalAlpha = show;
  c.translate(x, y + rise);
  c.fillStyle = PAPER;
  c.shadowColor = "rgba(0,0,0,.5)"; c.shadowBlur = 18 * unit;
  c.beginPath(); c.roundRect(0, 0, w, h, 4 * unit); c.fill();
  c.shadowBlur = 0;
  say(file, 14 * unit, 25 * unit, 15 * unit, "#8a5a12", { weight: 600 });
  text.forEach((line, i) => {
    font(18 * unit, 600);
    const width = c.measureText(line).width, base = (54 + i * 28) * unit;
    if (i === hot) {
      c.fillStyle = "#f6cd77";
      c.fillRect(11 * unit, base - 18 * unit, (width + 6 * unit) * smooth(part(show, 0.5, 1)), 24 * unit);
    }
    say(line, 14 * unit, base, 18 * unit, INK, { weight: i === hot ? 600 : 400 });
  });
  c.restore();
}

/** A string whose *marked* words are ochre. */
function rich(value, x, y, size, color, options = {}) {
  let left = x;
  value.split("*").forEach((piece, i) => {
    font(size, options.weight || 400);
    say(piece, left, y, size, i % 2 ? OCHRE : color, options);
    font(size, options.weight || 400);
    left += c.measureText(piece).width;
  });
}

const HERO = {
  en: {
    line: ["Turn a folder of office files", "into a map your agent can query"],
    files: ["25 office files.", "Which one is still current?"],
    built: ["nodes", "relations", "statements"],
    quote: "Each one linked to its exact sentence.",
    ask: ["“Emergency purchase: how long", "do we have for the paperwork?”"],
    answer: "3 working days", since: "since 1 July 2025. Not the 5 days", since2: "that the policy still says.",
  },
  zh: {
    line: ["把一堆办公文件", "变成 agent 能查询的地图"],
    files: ["25 份办公文件，", "哪一份说的才是现行规定？"],
    built: ["节点", "关系", "条知识"],
    quote: "每一条都连着原文里的那句话。",
    ask: ["“紧急采购之后，", "几天内要补齐请购单？”"],
    answer: "3 个工作日", since: "2025 年 7 月 1 日起执行，", since2: "制度里写的还是 5 天。",
  },
}[LANG];
const NUMBERS = [MAP.nodes.length, MAP.edges.length, MAP.statements];

function counters(x, y, step, size, build, alpha) {
  NUMBERS.forEach((n, i) => {
    say(String(Math.round(n * smooth(part(build, 0.08, 0.95)))), x + i * step, y, size, i === 2 ? OCHRE : WHITE, { weight: 700, alpha });
    say(HERO.built[i], x + i * step, y + size * 0.62, size * 0.42, SOFT, { alpha });
  });
}

function backdrop() {
  c.globalAlpha = 1;
  c.fillStyle = NIGHT;
  c.fillRect(0, 0, W, H);
}

/** The loop at the top of the README: 14 seconds, the last one leads back to the first. */
function hero(t) {
  backdrop();
  const leave = part(t, 13.2, 14);
  const st = {
    plates: 1, files: smooth(1) * part(t, 0.1, 2.1), build: part(t, 2.5, 6.6),
    focus: smooth(part(t, 8.0, 8.6)), pulse: t - 8.0,
  };
  look(806, 282, 236, Math.PI / 4, 0.6, 0.46);
  c.save();
  if (leave) c.globalAlpha = 1;
  stage({ ...st, files: st.files, build: st.build });
  c.restore();
  for (const [k, x, start] of [[POLICY, 640, 9.0], [MINUTES, 900, 9.5]]) {
    const [x0, y0] = at(MAP.files[k].x, MAP.files[k].z, -view.lift + 0.08);
    c.save();
    c.globalAlpha = 0.8 * part(t, start, start + 0.4);
    c.strokeStyle = PAPER;
    c.setLineDash([4, 4]);
    c.beginPath(); c.moveTo(x0, y0); c.lineTo(x, 438); c.stroke();
    c.restore();
  }
  card(0, 500, 436, 262, 1, part(t, 9.0, 9.7));
  card(1, 890, 436, 292, 1, part(t, 9.5, 10.2));
  if (leave) {
    c.save();
    c.globalAlpha = smooth(leave);
    backdropPart();
    c.restore();
  }
  panel(t);
}
function backdropPart() {
  const keep = c.globalAlpha;
  c.fillStyle = NIGHT;
  c.fillRect(440, 0, W - 440, H);
  c.globalAlpha = 1;
  if (keep > 0) { c.save(); plate2(keep); c.restore(); }
}
function plate2(alpha) {
  // Fade the empty stage in over the finished one.
  const off = plate2.c || (plate2.c = document.createElement("canvas"));
  if (!off.width || off.width !== W) { off.width = W; off.height = H; }
  if (!plate2.done) {
    const real = c.getImageData(0, 0, W, H);
    backdrop();
    stage({ plates: 1, files: 0, build: 0, focus: 0, pulse: 0 });
    off.getContext("2d").drawImage(canvas, 0, 0);
    c.putImageData(real, 0, 0);
    plate2.done = true;
  }
  c.globalAlpha = alpha;
  c.drawImage(off, 440, 0, W - 440, H, 440, 0, W - 440, H);
}

function panel(t) {
  const x = 44;
  mark(x - 4, 50, 62);
  say("DeepOntology", x + 68, 97, 42, WHITE, { weight: 700 });
  HERO.line.forEach((line, i) => say(line, x, 162 + i * 31, EN ? 23 : 24, "#c9d6e2"));
  const during = (a, b) => smooth(part(t, a, a + 0.4)) * (1 - smooth(part(t, b - 0.3, b)));
  const one = during(0.2, 2.8), two = during(2.8, 7.4), three = during(7.4, 13.9);
  HERO.files.forEach((line, i) => say(line, x, 330 + i * 36, 27, i ? OCHRE : WHITE, { weight: 600, alpha: one }));
  counters(x, 338, EN ? 126 : 124, 50, part(t, 2.5, 6.6), two);
  say(HERO.quote, x, 420, EN ? 20 : 21, "#c9d6e2", { alpha: two * smooth(part(t, 4, 4.5)) });
  const typed = part(t, 7.5, 8.4), all = HERO.ask.join("").length;
  let left = Math.round(typed * all);
  HERO.ask.forEach((line, i) => {
    say(line.slice(0, Math.max(0, left)), x, 286 + i * 31, EN ? 22 : 24, WHITE, { alpha: three });
    left -= line.length;
  });
  const answer = three * smooth(part(t, 10.3, 10.8));
  say(HERO.answer, x, 400, EN ? 46 : 50, OCHRE, { weight: 700, alpha: answer });
  say(HERO.since, x, 440, 21, "#c9d6e2", { alpha: answer });
  say(HERO.since2, x, 469, 21, "#c9d6e2", { alpha: answer });
}

const SCENES = { hero: [14, hero] };
window.SCENES = SCENES;
