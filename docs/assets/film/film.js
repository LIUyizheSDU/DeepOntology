// The film: 28 seconds, 120 beats a minute, one bar = 2 seconds. Cuts and hits sit on beats; score.py plays along.
import * as THREE from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { ShaderPass } from "three/addons/postprocessing/ShaderPass.js";
import { AMBER, BLUE, H, HOT, INK, LANG, MODE, PAPER, S, SOFT, W, WHITE, WIDE, backOut, clamp, expoIn, expoOut, mix, noise, part, smooth } from "./kit.js";
import { camera, jitter, map, mapAt, orbit, setMap, setStorm, storm } from "./world.js";

const COPY = window.COPY, EN = LANG === "en";
/** The hero is a shorter cut of the film: [from, to] in film time. It ends where it begins. */
export const CUTS = { film: [[0, 28]], hero: [[2.0, 3.6], [4.0, 5.9], [6.0, 13.5], [14.3, 18.0], [25.2, 27.3]], map: [[0, 12]], social: [[0, 1]] }[MODE];
export const LENGTH = CUTS.reduce((sum, [a, b]) => sum + b - a, 0);

// ---------------------------------------------------------------- picture

const renderer = new THREE.WebGLRenderer({ preserveDrawingBuffer: true, antialias: false });
renderer.setPixelRatio(1);
renderer.setSize(W, H, false);
const typeCanvas = document.createElement("canvas");
typeCanvas.width = W; typeCanvas.height = H;
const c = typeCanvas.getContext("2d");
const typeTexture = new THREE.CanvasTexture(typeCanvas);
typeTexture.premultiplyAlpha = true;
typeTexture.minFilter = THREE.LinearFilter;
typeTexture.generateMipmaps = false;

const composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType }));
const render = new RenderPass(map, camera);
composer.addPass(render);
const bloom = new UnrealBloomPass(new THREE.Vector2(W, H), 0.55, 0.6, 0.86);
composer.addPass(bloom);
bloom.setSize(W / 2, H / 2); // light is soft anyway
const last = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, type: { value: typeTexture }, full: { value: 0 }, split: { value: 0 }, rush: { value: 0 }, shift: { value: new THREE.Vector2() },
    lean: { value: 0 }, flash: { value: 0 }, dim: { value: 0 }, time: { value: 0 }, aspect: { value: W / H }, grain: { value: MODE === "film" ? 0.035 : 0 } },
  vertexShader: "varying vec2 v; void main() { v = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
  fragmentShader: `
    uniform sampler2D tDiffuse, type; uniform float full, split, rush, lean, flash, dim, time, aspect, grain; uniform vec2 shift; varying vec2 v;
    // Colours keep their exact value up to 0.75 (the logo has to), only lights above that are rolled off.
    vec3 tone(vec3 x) { x = max(x, 0.0); x = mix(x, 0.75 + 0.25 * (1.0 - exp(-(x - 0.75) / 0.25)), step(0.75, x)); return mix(12.92 * x, 1.055 * pow(x, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, x)); }
    vec3 at(vec2 p) {
      vec4 t = texture2D(type, p);
      if (full > 0.5) return t.rgb;
      float edge = length((p - 0.5) * vec2(1.0, 0.8));
      return tone(texture2D(tDiffuse, p).rgb * (1.0 - dim)) * (1.0 - 0.55 * smoothstep(0.35, 0.85, edge)) * (1.0 - t.a) + t.rgb;
    }
    float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + time) * 43758.5453); }
    void main() {
      vec2 p = v - 0.5; p.x *= aspect;
      p = mat2(cos(lean), -sin(lean), sin(lean), cos(lean)) * p; p.x /= aspect;
      p = p + 0.5 + shift;
      vec2 out_ = p - 0.5; vec3 sum = vec3(0.0); float n = rush > 0.001 ? 12.0 : 1.0;
      for (float i = 0.0; i < n; i++) {
        vec2 q = p - out_ * rush * (i / 12.0);
        sum += split > 0.0001 ? vec3(at(q + out_ * split).r, at(q).g, at(q - out_ * split).b) : at(q);
      }
      vec3 done = sum / n + (hash(gl_FragCoord.xy) - 0.5) * grain;
      gl_FragColor = vec4(mix(done, vec3(1.0), flash), 1.0);
    }`,
});
last.uniforms.type.value = typeTexture; // ShaderPass copies its uniforms, textures included
composer.addPass(last);

// ---------------------------------------------------------------- type

const DISPLAY = '"Archivo Variable","Noto Sans SC"', MONO = '"IBM Plex Mono","Noto Sans SC"';
function font(size, { weight = 900, wide = true, family = DISPLAY } = {}) {
  c.fontStretch = wide && EN ? "expanded" : "normal";
  c.font = `${weight} ${size}px ${family}`;
}
/** Text at x, y (baseline). `width` shrinks it to fit. Returns the width it takes. */
function say(text, x, y, size, color, { align = "left", alpha = 1, width = 0, track = 0, ...face } = {}) {
  font(size, face);
  c.letterSpacing = `${track}px`;
  let long = c.measureText(text).width;
  if (width && long > width) { size *= width / long; font(size, face); long = c.measureText(text).width; }
  if (alpha > 0) {
    c.save();
    c.globalAlpha *= clamp(alpha);
    c.textAlign = align; c.textBaseline = "alphabetic"; c.fillStyle = color;
    c.fillText(text, x, y);
    c.restore();
  }
  c.letterSpacing = "0px";
  return long;
}
const size = (text, width, most, face) => { font(100, face); return Math.min(most, (width / c.measureText(text).width) * 100); };
function around(x, y, draw, { scale = 1, sx = scale, sy = scale, turn = 0, skew = 0, alpha = 1 } = {}) {
  c.save();
  c.globalAlpha *= clamp(alpha);
  c.translate(x, y); c.rotate(turn); c.transform(sx, 0, skew * sy, sy, 0, 0);
  draw();
  c.restore();
}
/** A word that crashes in from large, on a beat. */
function slam(text, x, y, big, color, t, at, options = {}) {
  const v = part(t, at - 0.07, at + 0.2);
  if (v <= 0) return;
  around(x, y, () => say(text, 0, 0, big, color, options), { scale: mix(options.from || 2.2, 1, expoOut(v)) + 0.012 * Math.max(0, t - at), alpha: v * 5 });
}
/** A line that rises out of its own baseline. */
function rise(text, x, y, big, color, t, at, options = {}) {
  const v = part(t, at, at + 0.38);
  if (v <= 0) return;
  c.save();
  c.beginPath(); c.rect(x - WIDE, y - big * 0.98, WIDE * 2, big * 1.26); c.clip();
  say(text, x, y + big * 1.25 * (1 - expoOut(v)), big, color, options);
  c.restore();
}
function fill(color, t = 1, from = "left") { // a colour that wipes over the picture
  const v = expoOut(clamp(t));
  c.fillStyle = color;
  if (from === "left") { c.beginPath(); c.moveTo(-20, 0); c.lineTo((WIDE + 300) * v, 0); c.lineTo((WIDE + 300) * v - 260, 1080); c.lineTo(-20, 1080); c.fill(); }
  if (from === "up") c.fillRect(-20, 1100 * (1 - v), WIDE + 40, 1100);
  if (from === "right") { c.beginPath(); c.moveTo(WIDE + 20, 0); c.lineTo(WIDE - (WIDE + 300) * v + 260, 0); c.lineTo(WIDE - (WIDE + 300) * v, 1080); c.lineTo(WIDE + 20, 1080); c.fill(); }
}
function mark(x, y, k, dark = false) { // docs/assets/icon.svg, same paths
  around(x, y, () => {
    c.strokeStyle = dark ? INK : "#e2b35a"; c.lineWidth = 1.6; c.setLineDash([2, 1.3]);
    c.stroke(new Path2D("M9.5 8v15M22.5 8v15")); c.setLineDash([]);
    c.fillStyle = dark ? INK : "#e2b35a"; c.fill(new Path2D("M16 17 30 23.5 16 30 2 23.5z"));
    c.fillStyle = dark ? INK : "#6fa3d8"; c.fill(new Path2D("M16 1.5 30 8 16 14.5 2 8z"));
    c.fillStyle = dark ? AMBER : "#0f1721";
    for (const [a, b] of [[9.5, 8], [16, 5], [22.5, 8], [16, 11]]) { c.beginPath(); c.arc(a, b, 1.6, 0, 7); c.fill(); }
  }, { scale: k });
}
/** A page with a file name, lines of text and one sentence that a marker runs over. */
function page(name, text, marked, end, w, h, ink, strike = 0) {
  c.save();
  c.shadowColor = "rgba(0,0,0,.45)"; c.shadowBlur = 70 * S; c.shadowOffsetY = 30 * S;
  c.fillStyle = "#fffdf7"; c.fillRect(-w / 2, -h / 2, w, h);
  c.restore();
  const x = -w / 2 + 50, face = { weight: 500, wide: false };
  c.fillStyle = INK; c.fillRect(-w / 2, -h / 2, w, 14);
  say(name, x, -h / 2 + 82, 31, INK, { weight: 800, wide: false, width: w - 100 });
  c.fillStyle = "#d9d2c2"; c.fillRect(x, -h / 2 + 108, w - 100, 3);
  let y = -h / 2 + 172;
  for (const line of text) { say(line, x, y, 33, "#38424d", { ...face, width: w - 100 }); y += 54; }
  const long = Math.min(w - 90, say(marked, x, y + 14, 46, INK, { weight: 800, wide: false, alpha: 0, width: w - 100 }) + 22);
  c.fillStyle = AMBER; c.fillRect(x - 10, y - 32, long * ink, 62);
  say(marked, x, y + 14, 46, INK, { weight: 800, wide: false, width: w - 100 });
  if (strike > 0) { c.strokeStyle = HOT; c.lineWidth = 16; c.lineCap = "round"; c.beginPath(); c.moveTo(x - 14, y + 8); c.lineTo(x - 14 + (long + 8) * strike, y + 8 - 18 * strike); c.stroke(); }
  if (end) say(end, x, y + 84, 28, "#6b7480", { ...face, width: w - 100 });
}

// ---------------------------------------------------------------- shots

const M = WIDE / 2, L = 110 + (WIDE - 1920) / 2, R = WIDE - L, ROOM = R - L;
function typed(lines, count) { let left = count; return lines.map((l) => { const s = l.slice(0, Math.max(0, left)); left -= l.length; return s; }); }

function question(t) { // 0 - 2
  fill(INK);
  const all = COPY.ask.join("").length, shown = typed(COPY.ask, Math.floor(part(step(t), 0.12, 1.45) * all + 0.001)), leave = expoIn(part(t, 1.72, 2.0));
  const big = size(COPY.ask.reduce((a, b) => (b.length > a.length ? b : a)), ROOM * 0.9, 210); // it grows a little while it is typed
  around(L, 540, () => {
    say(COPY.agent, 0, -big * 1.35 - 70, 34, SOFT, { weight: 500, wide: false, alpha: part(t, 0, 0.2) });
    let at = [0, 0];
    shown.forEach((line, i) => { const w = say(line, 0, -big * 0.62 + i * big * 1.08, big, i === 2 ? AMBER : WHITE); if (line) at = [w, i]; });
    if (t < 1.5 || t % 0.25 < 0.14) { c.fillStyle = AMBER; c.fillRect(at[0] + 18, -big * 0.62 + at[1] * big * 1.08 - big * 0.74, big * 0.12, big * 0.84); }
  }, { scale: 1 + 0.05 * t + leave * 3.4, alpha: 1 - leave * 0.6 });
}
function five(t, color = INK) { // the poster that shot 3 cuts in half
  const at = 2.0;
  slam(COPY.five, L - 30, 900, 1080, color, t, at, { from: 3.2 });
  const x = L + (EN ? 740 : 720);
  slam(COPY.days, x, 900, EN ? 330 : 420, color, t, at + 0.25, { width: R - x });
}
function policy(t) { // 2 - 4
  fill(PAPER);
  five(t);
  const v = expoOut(part(t, 2.5, 2.95)), x = R - 370;
  around(mix(WIDE + 700, x, v), 330 - 12 * (t - 2.5), () => page(COPY.policyName, COPY.policy, COPY.policyMark, "", 800, 480, smooth(part(t, 2.95, 3.3))), { turn: mix(0.5, 0.055, v) - 0.012 * (t - 2.5) });
  rise(COPY.says, L, 1010, 46, INK, t, 3.0, { weight: 700, wide: false });
}
function wrong(t) { // 4 - 6
  fill(HOT);
  if (t < 5.0) {
    const cut = expoOut(part(t, 4.0, 4.5)), slide = 150 * cut + 40 * (t - 4) ;
    for (const half of [-1, 1]) { // the answer, cut along a slope and pushed apart
      c.save();
      c.beginPath();
      if (half < 0) { c.moveTo(-400, -400); c.lineTo(WIDE + 400, -400); c.lineTo(WIDE + 400, 430); c.lineTo(-400, 690); } else { c.moveTo(-400, 690); c.lineTo(WIDE + 400, 430); c.lineTo(WIDE + 400, 1500); c.lineTo(-400, 1500); }
      const push = [half * -slide * 0.9, half * slide * 0.75];
      c.translate(...push); c.clip();
      c.globalAlpha = 0.16; five(9, INK); c.globalAlpha = 1;
      c.restore();
    }
    const big = size(COPY.wrong, ROOM + 60, 620);
    slam(COPY.wrong, M, 540 + big * 0.36, big, INK, t, 4.06, { align: "center", from: 1.9 });
    rise(COPY.since, L, 1000, 52, INK, t, 4.4, { weight: 800, wide: false });
  } else {
    const big = Math.min(...COPY.meeting.map((l) => size(l, ROOM, EN ? 340 : 300)));
    COPY.meeting.forEach((line, i) => slam(line, L, 540 + (i - 1) * big * 0.98 + big * 0.36, big, i === 1 ? WHITE : INK, t, 5.0 + i * 0.25, { from: 1.5 }));
  }
}
function brand(t) { // 8 - 10 and 25 - 28
  const at = t < 12 ? 8.45 : 25.3, letters = "DeepOntology", big = 172, leave = t < 12 ? expoIn(part(t, 9.4, 9.85)) : 0;
  font(big, { weight: 800 });
  const whole = c.measureText(letters).width;
  let x = M - whole / 2;
  around(M, 830, () => {
    for (let i = 0; i < letters.length; i++) {
      font(big, { weight: 800 });
      const w = c.measureText(letters[i]).width, v = part(t, at + i * 0.022, at + i * 0.022 + 0.42);
      around(x - M + w / 2, (1 - expoOut(v)) * 190, () => say(letters[i], 0, 0, big, WHITE, { weight: 800, align: "center" }), { alpha: v * 3, turn: (1 - expoOut(v)) * 0.5 });
      x += w;
    }
  }, { scale: 1 + leave * 1.4, alpha: 1 - leave });
  return at;
}
function reveal(t) { // 8 - 10
  brand(t);
  rise(COPY.tag, M, 925, 46, "#d3deeb", t, 8.95, { weight: 500, wide: false, align: "center", alpha: 1 - part(t, 9.4, 9.65) });
}
function counting(t) { // 10 - 14.4
  const gone = 1 - part(t, 14.0, 14.3);
  COPY.counts.forEach(([n, what], i) => {
    const at = 10.5 + i * 0.75, next = i < 3 ? at + 0.75 : 99, leave = expoIn(part(t, next - 0.12, next));
    if (t < at - 0.05 || t >= next) return;
    around(L, 830 - leave * 160, () => {
      slam(String(Math.round(Number(n) * expoOut(part(step(t), at - 0.05, at + 0.4)))), 0, 0, 400, i === 3 ? AMBER : WHITE, t, at, { from: 1.35 });
      rise(what, 8, 96, 74, WHITE, t, at + 0.06, { weight: 700, wide: false });
    }, { alpha: (1 - leave) * gone });
  });
  rise(COPY.tied, L, 1000, 38, "#d3deeb", t, 12.95, { weight: 500, wide: false, alpha: gone });
}
function asked(t) { // 14 - 17
  const v = backOut(part(t, 14.1, 14.4), 1.2), leave = expoIn(part(t, 15.75, 16.0));
  if (v > 0 && leave < 1) {
    font(50, { weight: 600, wide: false });
    const w = c.measureText(COPY.query).width + 190;
    around(M, 170 - leave * 260, () => {
      c.fillStyle = "rgba(255,255,255,.96)"; c.beginPath(); c.roundRect(-w / 2, -58, w, 116, 58); c.fill();
      c.strokeStyle = INK; c.lineWidth = 8; c.lineCap = "round"; c.beginPath(); c.arc(-w / 2 + 68, -5, 18, 0, 7); c.moveTo(-w / 2 + 82, 9); c.lineTo(-w / 2 + 96, 24); c.stroke();
      const n = Math.floor(part(step(t), 14.15, 14.5) * COPY.query.length);
      say(COPY.query.slice(0, n), -w / 2 + 126, 18, 50, INK, { weight: 600, wide: false });
    }, { sx: v, sy: v });
  }
  const cards = [[COPY.policyName, COPY.policy, COPY.policyMark, "", 16.0, -1], [COPY.minutesName, COPY.minutes, COPY.minutesMark, COPY.minutesEnd, 16.25, 1]];
  for (const [name, text, marked, end, at, s] of cards) {
    const k = expoOut(part(t, at - 0.05, at + 0.4)), front = expoIn(part(t, 16.75, 17.0));
    if (k <= 0) continue;
    around(M + s * mix(1500, 455, k), 560 + s * 30 + (1 - k) * 200 - front * s * 40, () => {
      page(name, text, marked, end, 820, 500, smooth(part(t, at + 0.2, at + 0.45)), s < 0 ? smooth(part(t, 16.55, 16.75)) : 0);
    }, { turn: s * mix(0.5, 0.04, k), scale: (1 + 0.02 * (t - at)) * (1 + front * (s > 0 ? 1.6 : -0.3)), alpha: s < 0 ? 1 - front : 1 });
  }
}
function three(t) { // 17 - 18
  fill(AMBER);
  slam(COPY.three, L - 30, 900, 1080, INK, t, 17.0, { from: 3.2 });
  const x = L + (EN ? 740 : 720);
  slam(COPY.days, x, 900, EN ? 330 : 420, INK, t, 17.12, { width: R - x + 60 });
  rise(COPY.from, x + 10, EN ? 420 : 330, 74, INK, t, 17.25, { weight: 800, wide: false, width: R - x });
  rise(COPY.both, x + 10, EN ? 510 : 430, 74, INK, t, 17.38, { weight: 500, wide: false, width: R - x });
}
function posters(t) { // 18 - 20
  const i = Math.min(3, Math.floor((t - 18) * 2)), at = 18 + i * 0.5, words = COPY.posters[i], u = t - at;
  fill([AMBER, INK, BLUE, PAPER][i]);
  fill([INK, BLUE, PAPER, INK][i], u / 0.2, ["left", "up", "right", "left"][i]);
  if (i === 0) {
    const big = 262;
    words.forEach((w, k) => around(mix(k % 2 ? WIDE + 900 : -900, 0, expoOut(part(u, k * 0.04, k * 0.04 + 0.25))) - 40 * u * (k % 2 ? 1 : -1), 0, () => say(w, L, 260 + k * 250, big, [WHITE, AMBER, HOT, "#7db4ec"][k])));
  }
  if (i === 1) { slam(words[0], L - 20, 700, 760, WHITE, u, 0.04, { from: 1.7, width: ROOM }); rise(words[1], L, 985, 120, INK, u, 0.1, { weight: 800 , width: ROOM }); }
  if (i === 2) {
    around(R - 250, 830, () => say("”", 0, 400, 1200, AMBER, { align: "center" }), { scale: mix(0.4, 1, expoOut(part(u, 0, 0.3))), turn: 0.12 - u * 0.1 });
    const big = Math.min(...words.map((l) => size(l, ROOM * 0.86, 270)));
    words.forEach((w, k) => rise(w, L, 540 + (k - 0.62) * big * 1.05, big, INK, u, 0.02 + k * 0.05));
  }
  if (i === 3) { slam(words[0], L - 20, 900, 1050, AMBER, u, 0.04, { from: 1.7 }); rise(words[1], L + 720, 560, 150, WHITE, u, 0.08, { width: R - L - 720 }); rise(words[2], L + 720, 740, 150, WHITE, u, 0.14, { width: R - L - 720 }); }
}
function race(t) { // 20 - 24
  fill(INK);
  if (t < 22) {
    COPY.same.forEach((line, i) => { const v = expoOut(part(t, 20 + i * 0.25, 20.3 + i * 0.25)); say(line, L + (i * ROOM) / 3 + (1 - v) * 500, 190, 62, i === 2 ? AMBER : WHITE, { alpha: v, width: ROOM / 3 - 40 }); });
    const clock = 1053 * part(step(t), 20.6, 21.85) ** 1.15;
    [[1053, SOFT], [865, AMBER]].forEach(([end, color], i) => {
      const now = Math.min(clock, end), y = 330 + i * 330, long = (ROOM * now) / 1053, stopped = now >= end && i === 1;
      say(COPY.lanes[i], L, y + 26, 54, WHITE, { weight: 700, wide: false, alpha: part(t, 20.35, 20.6) });
      c.fillStyle = "rgba(255,255,255,.07)"; c.fillRect(L, y + 62, ROOM, 130);
      const glow = c.createLinearGradient(L, 0, L + long + 1, 0);
      glow.addColorStop(0, i ? "#8a4a00" : "#2b3644"); glow.addColorStop(1, color);
      c.fillStyle = glow; c.fillRect(L, y + 62, long, 130);
      if (!stopped && now > 0 && now < end) for (let k = 0; k < 9; k++) { c.fillStyle = `rgba(255,255,255,${0.5 * noise(k + i * 9)})`; const w = 80 + 300 * noise(k * 3 + Math.floor(t * 30)); c.fillRect(L + long - w, y + 68 + k * 14, w, 3); }
      const pop = stopped ? 1 + 0.35 * Math.exp(-9 * (t - 21.62)) : 1;
      around(R, y + 34, () => say(`${Math.round(now).toLocaleString("en-US")}${COPY.unit}`, 0, 0, 84, i ? AMBER : WHITE, { align: "right", weight: 800 }), { scale: pop, alpha: part(t, 20.5, 20.7) });
    });
    return;
  }
  const big = size(COPY.faster, ROOM + 40, 620);
  fill(BLUE, (t - 21.96) / 0.25, "up");
  slam(COPY.faster, M, 640, big, WHITE, t, 22.05, { align: "center", from: 2.4 });
  rise(COPY.per, L, 850, 150, INK, t, 22.3, { width: ROOM });
  rise(COPY.small, L, 990, 30, WHITE, t, 22.55, { weight: 500, wide: false, width: ROOM });
}
function ending(t) { // 24 - 28
  brand(t);
  rise(COPY.end, M, 950, 66, AMBER, t, 25.75, { weight: 800, align: "center" });
  const v = expoOut(part(t, 26.1, 26.5));
  say(COPY.open, M, 1022, 34, "#d3deeb", { weight: 500, wide: false, align: "center", alpha: v });
}
function social() {
  setMap({ view: { x: 0, y: 0.95, z: 0, turn: 2.4, tilt: 0.42, tall: 3.35, fov: 38, roll: -0.03, sx: 0.54, sy: 0 }, time: 1 });
  c.fillStyle = "rgba(4,7,12,.0)";
  mark(L - 20, 130, 6.4);
  say("DeepOntology", L + 200, 252, 96, WHITE, { weight: 800 });
  ["Office files in.", "A map your agent", "can query out."].forEach((l, i) => say(l, L, 520 + i * 126, 110, i ? WHITE : AMBER, { weight: 900 }));
  say("Every answer keeps its source.", L, 930, 42, "#d3deeb", { weight: 500, wide: false });
}

const HITS = [[2, 1], [4.06, 1.3], [5, 0.5], [5.25, 0.5], [5.5, 0.6], [6, 0.4], [6.5, 0.4], [7, 0.5], [8.12, 1.6], [16, 0.5], [16.25, 0.6], [17, 1.5], [18, 0.4], [18.5, 0.5], [19, 0.4], [19.5, 0.5], [21.62, 0.3], [22.05, 1.4], [25.2, 0.7]];

const step = (t) => Math.floor(t * 30 + 1e-6) / 30; // digits change once per frame, or the open shutter mixes them

/** Draw film time t. */
function draw(t) {
  const u = last.uniforms;
  c.setTransform(S, 0, 0, S, 0, 0);
  c.clearRect(-10, -10, WIDE + 20, 1100);
  let world = null, dim = 0;
  if (MODE === "map") { orbit(t); world = map; }
  else if (MODE === "social") { social(); world = map; }
  else if (t < 2) question(t);
  else if (t < 4) policy(t);
  else if (t < 6) wrong(t);
  else if (t < 8) { setStorm(t - 6); world = storm; }
  else if (t < 10) { mapAt(t); world = map; reveal(t); }
  else if (t < 17) { mapAt(t); world = map; counting(t); asked(t); dim = 0.62 * smooth(part(t, 15.95, 16.3)); }
  else if (t < 18) three(t);
  else if (t < 20) posters(t);
  else if (t < 24) race(t);
  else { mapAt(t); world = map; ending(t); dim = part(t, 27.6, 28); c.globalAlpha = 1; }
  if (t >= 10 && t < 16 && MODE !== "map" && MODE !== "social") say(COPY.demo, R, 1040, 25, SOFT, { weight: 500, wide: false, align: "right", alpha: part(t, 10.6, 11) });
  if (t > 27.6 && MODE === "film") { c.fillStyle = `rgba(4,7,12,${part(t, 27.6, 27.95)})`; c.fillRect(-10, -10, WIDE + 20, 1100); }

  let kick = 0, x = 0, y = 0, lean = 0;
  if (MODE === "film" || MODE === "hero") for (const [at, force] of HITS) {
    if (t < at || t > at + 0.6) continue;
    const d = t - at, k = force * Math.exp(-9 * d);
    kick += k; x += k * Math.sin(d * 71 + at) * 0.007; y += k * Math.cos(d * 83 + at) * 0.011; lean += k * Math.sin(d * 59) * 0.006;
  }
  u.shift.value.set(x, y); u.lean.value = lean;
  u.split.value = 0.0 + 0.010 * kick + 0.012 * (t > 7 && t < 8 ? (t - 7) ** 2 : 0);
  const into = (from, to) => (t < to ? expoIn(part(t, from, to)) : 0), after = (at, fade) => (t >= at && t < at + 1 ? Math.exp(-fade * (t - at)) : 0);
  u.rush.value = MODE === "map" || MODE === "social" ? 0 : 0.30 * into(1.75, 2) + 0.45 * into(7.4, 8) + 0.35 * after(8, 14) + 0.26 * into(9.4, 9.9) + 0.26 * (t >= 9.9 ? after(9.9, 5) : 0) + 0.22 * into(16.7, 17);
  u.flash.value = MODE === "map" || MODE === "social" ? 0 : (t >= 8 && t < 9 ? 0.6 * Math.exp(-11 * (t - 8)) : 0) + (t >= 25.18 && t < 26 ? 0.25 * Math.exp(-9 * (t - 25.18)) : 0);
  u.dim.value = dim; u.time.value = (t * 60) % 97; u.full.value = world ? 0 : 1;
  typeTexture.needsUpdate = true;
  if (world) { render.scene = world; render.enabled = true; composer.passes[1].enabled = true; } else { render.enabled = false; composer.passes[1].enabled = false; }
  composer.render();
}

// ---------------------------------------------------------------- playback

const canvas = document.querySelector("canvas");
canvas.width = W; canvas.height = H;
const screen = canvas.getContext("2d", { alpha: false });
const FAST = [[1.7, 2.3], [2.45, 2.9], [3.95, 4.4], [4.95, 5.7], [6, 8.5], [9.5, 10.8], [15.9, 17.4], [18, 20], [20, 20.8], [21.9, 22.3]];
const cutAt = (time) => { let left = time; for (const [a, b] of CUTS) { if (left < b - a) return [a + left, b]; left -= b - a; } return [CUTS.at(-1)[1] - 1e-3, 99]; };
/** Show output time `time`. With `blur` the shutter stays open for half a frame, sampled several times. */
window.seek = (time, fps = 30, blur = true) => {
  const [t, end] = cutAt(time), n = blur || MODE === "social" ? (FAST.some(([a, b]) => t >= a && t < b) ? 6 : 4) : 1;
  for (let i = 0; i < n; i++) {
    jitter.x = ((i + 0.5) / n - 0.5) / W; jitter.y = (((i * 3) % n + 0.5) / n - 0.5) / H; // samples a little apart smooth the edges
    draw(MODE === "social" ? t : Math.min(t + (i / n) * (0.6 / fps), end - 1e-4));
    screen.globalAlpha = 1 / (i + 1);
    screen.drawImage(renderer.domElement, 0, 0);
  }
  screen.globalAlpha = 1;
};
window.film = { LENGTH, W, H };
if (!new URLSearchParams(location.search).has("still")) {
  await window.loadType?.();
  const start = performance.now();
  (function play() { window.seek(((performance.now() - start) / 1000) % LENGTH, 30, false); requestAnimationFrame(play); })();
}
