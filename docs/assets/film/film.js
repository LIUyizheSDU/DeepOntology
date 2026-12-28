// The film, the README animation and the social preview. One canvas, drawn from the time alone.
//   ?mode=film|poster|hero|social&lang=en|zh   add &still to stop it from playing by itself
// kit.js draws pages, notes and the agent; world.js holds the desk and the map; this file is the story.
import { C, INK, BLUE, AMBER, PEN, GREEN, RED, BACK, THREAD, clamp, mix, on, smooth, brake, back, pop, ring, shown, tint, cam, project, flat, upright, pinned, between, place, g, size, use, plain, box, say, wide, shade, line, curve, faded, marks, page, note, noteWidth, noteHeight, agent, bubble, tick } from "./kit.js";
import { H, SIGNED, docs, doc, hub, world, lying } from "./world.js";

const query = new URLSearchParams(location.search), mode = query.get("mode") || "film", zh = query.get("lang") === "zh";
const LENGTH = { film: 40, poster: 40, hero: 4, social: 1 }[mode], tall = mode === "film" || mode === "poster";
const TALL = tall ? 1080 : mode === "hero" ? 720 : 960;
size(...(tall ? [1920, 1080] : mode === "hero" ? [1600, 600] : [1280, 640]), 1920);

// ---------------------------------------------------------------- moving the camera and the agent
function shoot(t, keys) { // keys: [time, seconds, {what changes}], each move starts from where the last one ended
  const now = { x: 0, y: 0, z: 0, zoom: 1, pitch: 0, yaw: 0, sx: 960, sy: TALL / 2 };
  for (const [at, d, to] of keys) { const k = d ? smooth(on(t, at, d)) : +(t >= at); for (const p in to) now[p] = mix(now[p], to[p], k); }
  Object.assign(cam, now);
}
// hops: [time, seconds, height, where()] with where() -> [x, y, scale] on the screen
function walk(t, hops, look = {}) {
  let i = 0; while (i + 1 < hops.length && t >= hops[i + 1][0]) i++;
  const [at, d, high, where] = hops[i], to = where(), from = i ? hops[i - 1][3]() : to, k = i ? on(t, at, d) : 1, next = hops[i + 1]?.[0] ?? 1e9;
  const x = mix(from[0], to[0], smooth(k) * 0.35 + k * 0.65), y = mix(from[1], to[1], k), size = mix(from[2], to[2], k), air = high * 4 * k * (1 - k);
  const since = t - at - d, way = Math.sign(to[0] - from[0]);
  const land = since > 0 && i ? 0.34 * Math.exp(-9 * since) * Math.cos(since * 17) : 0, crouch = 0.2 * smooth(on(t, next - 0.16, 0.14)), stretch = k < 1 ? -0.16 * Math.sin(k * Math.PI) : 0;
  const idle = 0.018 * Math.sin(t * 4.2), beat = (t * 0.37) % 1;
  if (k >= 1 || air < 400) { use([size, 0, 0, size * mix(1, 0.45, clamp(cam.pitch)), x, y]); const r = 56 * (1 - clamp(air / 500)); for (const q of [1.2, 1]) { g.beginPath(); g.ellipse(0, 0, r * q, r * q * 0.42, 0, 0, 7); g.fillStyle = "rgba(18,28,48,.16)"; g.fill(); } }
  agent([size, 0, 0, size, x, y - air], { squash: land + crouch + stretch + idle, lag: k < 1 ? -way * 0.9 * Math.cos(k * 2.4) : -way * 0.5 * ring(since + 0.05, 2.6, 4) + 0.06 * Math.sin(t * 3), lean: k < 1 ? -way * 0.12 * Math.cos(k * 3) : 0, blink: beat > 0.96 ? 1 : 0, look: [way * (k < 1 ? 1 : 0), 0], ...look });
  return [x, y - air - 132 * size, size];
}
const land = (t, list) => list.reduce((s, at) => s + ring(t - at, 2.2, 6), 0);
const inWorld = (x, y, z = 0, s = 1) => () => { const [X, Y] = project(x, y, z); return [X, Y, cam.zoom * s]; };
const onScreen = (x, y, s) => () => [x, y, s];

function label(text, k) { // the few letters that name a scene
  if (k <= 0) return; const px = 40, w = wide(text, px, 800) + 56;
  use(pinned(72 - (1 - k) * 60, 984)); faded(k, () => { box(0, -40, w, 76, 38, INK); say(text, 28, -2, px, { weight: 800, color: "#fff" }); });
}
const veil = (k) => faded(k, () => { plain(); g.fillStyle = "#1b55c0"; g.fillRect(0, 0, 1920, TALL); });

// ---------------------------------------------------------------- the same pieces in the film and in the README animation
const penAt = (t, scan) => (d) => (d.id === "staff" ? 0 : brake(on(t, scan(d.x) + 0.02, 0.35)));
const STORY = new Set(["hub", "policy", "minutes"]), TABLES = new Set(["contracts", "suppliers"]);

// Two pages held up side by side: which one counts?
function compare(t, s, { policy, minutes, scale, from, strike, done }) {
  const k = (late) => smooth(on(t, from + late, 0.85)) * (1 - smooth(on(t, done + late * 0.6, 0.6)));
  const old = smooth(on(t, strike, 0.5)) * (1 - on(t, done, 0.5)), A = scale * mix(1, 0.9, old), B = scale * mix(1, 1.06, old);
  s.away.policy = { k: k(0), to: pinned(policy[0], policy[1] + old * 16, A, -0.02 - old * 0.03) };
  s.away.minutes = { k: k(0.14), to: pinned(minutes[0], minutes[1], B, 0.012) };
  return () => { for (const id of ["policy", "minutes"]) if (s.away[id].k > 0) page(doc[id], lying(doc[id], s), { pen: 1, lift: 26 * s.away[id].k, grey: id === "policy" ? old * 0.9 : 0, strike: id === "policy" ? brake(on(t, strike, 0.35)) * (1 - on(t, done, 0.3)) : 0 }); };
}
function sourceLines(t, at, until, bub, s) { // from the answer back to both pages
  const a = shown(t, at, until, 0.7); if (a <= 0) return;
  [["policy", 0.45], ["minutes", 1]].forEach(([id, strong], i) => {
    const [x, y, w, h] = marks(doc[id])[0], M = lying(doc[id], s), to = i ? place(M, -doc[id].w / 2 + 30, doc[id].h / 2 + 2) : place(M, -doc[id].w / 2, y + h / 2), from = i ? bub.low : bub.side;
    const p = i ? curve(from, [from[0] + 60, bub.dip], [to[0] - 60, bub.dip], to, 0, a) : curve(from, [mix(from[0], to[0], 0.5), from[1]], [mix(from[0], to[0], 0.5), to[1]], to, 0, a);
    plain(); faded(strong, () => { line(p, 7, i ? PEN : "#fff", [[17, 11], -t * 40]); });
  });
}

// ---------------------------------------------------------------- the film
function film(t) {
  shoot(t, [
    [0, 0, { zoom: 1.0, y: 0 }], [0, 2.4, { zoom: 1.05 }], [2.2, 1.6, { zoom: 1.16, x: 60, y: -20 }], [4.0, 0.9, { zoom: 2.05, x: -205, y: -28 }], [5.1, 0.7, { x: -165 }],
    [6.9, 1.0, { zoom: 0.985, x: 0, y: 0 }], [8.9, 2.2, { pitch: 1.08, yaw: -0.42, zoom: 0.7, z: 380 }], [10.9, 3.0, { yaw: 0.2, zoom: 0.71 }],
    [13.5, 1.0, { x: -165, y: 0, z: H + 60, zoom: 1.2, yaw: 0.12 }], [15.3, 1.3, { x: 0, y: 0, z: 380, zoom: 0.71, yaw: 0.04 }], [17.2, 4, { yaw: 0.14 }],
    [20.9, 1.0, { x: 420, y: 60, z: H + 30, zoom: 1.12, yaw: -0.05 }], [22.4, 3.6, { yaw: 0.05 }], [25.8, 1.2, { x: -500, y: -330, z: 60, zoom: 1.75, yaw: -0.16 }], [27.8, 0.85, { x: -480, y: -300, z: H - 10, zoom: 1.5 }], [28.7, 1.0, { x: -40, y: 0, z: 380, zoom: 0.72, yaw: 0.02 }],
  ]);
  const scan = (x) => 7.7 + ((x + 1000) / 2000) * 2.3, visits = [[0, 375, 0.1], [560, 375, 2.2], [280, 0, 2.62], [280, -375, 3.04], [-560, -375, 3.46]];
  const fresh = 27.2; // a new edition of the travel rules lands
  const s = {
    away: {}, noteScale: 1.2, flow: t * 34, lock: shown(t, 7.2, 40, 0.3), scan: t > 7.6 && t < 10.4 ? -1000 + ((t - 7.7) / 2.3) * 2000 : -2000,
    pen: penAt(t, scan), rise: (d) => (d.note ? smooth(on(t, scan(d.x) + 1.35 + 0.25 * (d.n % 3), 1.25)) : 0),
    lift: (d) => {
      const step = visits.filter(([x, y]) => Math.abs(d.x - x) < 9 && Math.abs(d.y - y) < 20).reduce((a, v) => a + 26 * Math.abs(ring(t - v[2] - 0.38, 1.4, 5)), 0);
      const read = d.id === "staff" ? 0 : 30 * Math.max(0, ring(t - scan(d.x) + 0.05, 1.1, 4)), told = d.id === "minutes" ? 46 * smooth(on(t, 5.3, 0.4)) * (1 - on(t, 6.9, 0.4)) : 0;
      return step + read + told;
    },
    slab: smooth(on(t, 9.7, 1.5)), hub: pop(t, 11.5), edges: on(t, 11.5, 1.7), sag: -70 * ring(t - 14.42, 1.5, 3.4) , ripple: t - 15.5 > 0 && t < 18 ? t - 15.5 : 0,
    look: (d) => (d.id === "minutes" ? { ring: smooth(on(t, 5.55, 0.45)) * (1 - on(t, 6.9, 0.3)), pen: t < 7 ? 0 : penAt(t, scan)(d) } : d.id === "travel" ? { grey: 1.3 * on(t, fresh - 0.15, 0.2) } : {}),
    pulse: (d) => (STORY.has(d.id) ? on(t, 16.0, 0.75) : TABLES.has(d.id) ? on(t, 21.9, 0.5) : d.id === "travel" ? 1 - on(t, 27.85, 0.7) : 0),
    noteLook: (n) => {
      const mine = STORY.has(n.id) ? shown(t, 15.7, 21, 0.4) : TABLES.has(n.id) ? shown(t, 21.4, 26, 0.35) : n.id === "travel" ? shown(t, 28.5, 40, 0.3) : 0;
      return { scale: 1 + 0.16 * mine, glow: mine, flip: n.id === "travel" ? Math.cos(smooth(on(t, 28.5, 0.55)) * Math.PI * 2) : 1 };
    },
  };
  s.only = t < 21 ? STORY : t < 26 ? TABLES : new Set(["travel"]);
  s.focus = t < 21 ? shown(t, 15.7, 20.6) : t < 26 ? shown(t, 21.3, 25.6) : shown(t, 27.4, 40);

  // which pages leave the desk
  const pages = compare(t, s, { policy: [1010, 540], minutes: [1545, 540], scale: 2.12, from: 16.7, strike: 18.3, done: 20.7 });
  const up = (late) => smooth(on(t, 22.3 + late, 0.8)) * (1 - smooth(on(t, 25.75, 0.6)));
  s.away.contracts = { k: up(0), to: pinned(1010, 500, 2.6) }; s.away.suppliers = { k: up(0.12), to: pinned(1622, 500, 2.6) };
  if (t > fresh - 0.4 && t < 40) s.over = () => {
    const d = doc.travel, k = on(t, fresh - 0.4, 0.45), z = 190 * (1 - k * k) + 24 * Math.abs(ring(t - fresh - 0.05, 1.6, 6));
    if (k > 0) page({ ...d, n: 61 }, flat(d.x + 12 - 1100 * (1 - brake(k)), d.y + 8, z, 0.05 - 0.5 * (1 - k)), { lift: z * 0.4 + 6, pen: brake(on(t, fresh + 0.3, 0.35)) });
  };
  plain(); g.fillStyle = BACK; g.fillRect(0, 0, 1920, TALL);
  if (t < 30.5) world(s);
  veil(0.9 * Math.max(shown(t, 16.7, 20.8, 0.8), shown(t, 22.3, 25.8, 0.8)));
  if (t < 30.5) { pages(); tables(t, s); }

  if (t < 30.5) {
    const hops = [
      [-1, 0.1, 0, onScreen(960, -300, 1.2)], [0.12, 0.4, 0, inWorld(0, 400, 0, 1.25)], [2.2, 0.38, 150, inWorld(560, 390, 0, 1.25)], [2.62, 0.38, 150, inWorld(280, 20, 0, 1.25)], [3.04, 0.38, 70, inWorld(280, -262, 0, 1.25)], [3.46, 0.42, 60, inWorld(-560, -262, 0, 1.25)], [3.96, 0.46, 190, inWorld(-462, 92, 0, 1.0)],
      [6.95, 0.6, 420, onScreen(300, -320, 1.4)], [13.95, 0.47, 0, inWorld(-165, 118, H, 1.12)], [16.7, 0.75, 260, onScreen(380, 900, 1.95)], [26.0, 0.75, 260, inWorld(-405, -205, 0, 0.92)],
    ];
    const bad = on(t, 5.95, 0.1) * (t < 7 ? 1 : 0), happy = shown(t, 19.0, 20.9, 0.05) > 0.5 || shown(t, 24.75, 26, 0.05) > 0.5 || t > 28.55;
    const [hx, hy, hs] = walk(t, hops, { mood: bad ? -1 : happy ? 1 : 0, ...(t > 0.6 && t < 2 ? { look: [0, -1] } : t > 5.35 && t < 5.95 ? { look: [1, 0] } : t > 17.4 && t < 19 ? { look: [1, -0.4] } : t > 23 && t < 24.7 ? { look: [1, -0.4] } : t > 26.8 && t < 28.6 ? { look: [-0.9, t < 27.15 || t > 27.9 ? -1 : 0] } : {}) });
    bubble(hx, hy, C.question, Math.max(0, pop(t, 0.6)) * (1 - on(t, 2.05, 0.15)), { px: 50 });
    [2.5, 2.92, 3.34, 3.8].forEach((a) => bubble(hx, hy, ["?"], pop(t, a, 0.16) * (1 - on(t, a + 0.2, 0.08)), { px: 54, side: 0, weight: 800 }));
    bubble(hx + 10 * ring(t - 5.95, 7, 7), hy, [C.old], pop(t, 4.55) * (1 - on(t, 6.8, 0.15)), { px: 62, side: 0, weight: 800, mark: bad ? "no" : "", badge: pop(t, 5.95, 0.3) });
    bubble(hx, hy, C.question, pop(t, 14.55) * (1 - on(t, 15.35, 0.16)), { px: 46 });
    if (t > 17.5 && t < 22) {
      const k = pop(t, 18.95, 0.5) * (1 - on(t, 20.65, 0.2)), px = Math.min(72, 440 / wide(C.now, 1, 800)), w = bubble(hx, hy, [C.now], k, { px, side: 0, weight: 800, mark: "yes" });
      sourceLines(t, 19.4, 20.6, { side: [hx + w / 2 + 6, hy - 24 - px * 1.1], low: [hx + 120, hy + 130], dip: 1010 }, s);
    }
    bubble(hx, hy, C.sumQuestion, pop(t, 21.35) * (1 - on(t, 23.6, 0.16)), { px: zh ? 46 : 40, side: 0 });
    if (t > 23.7 && t < 26.2) {
      const got = SIGNED.reduce((a, v, i) => a + (t > arrive(i) ? v : 0), 0), bump = 1 + 0.07 * SIGNED.reduce((a, _, i) => a + Math.max(0, ring(t - arrive(i), 3, 12)), 0);
      bubble(hx, hy, [C.sum(got)], pop(t, 23.75, 0.3) * bump * (1 - on(t, 25.7, 0.2)), { px: 62, side: 0, weight: 800, mark: t > 24.8 ? "yes" : "", badge: pop(t, 24.8, 0.3) });
      amounts(t, s, [hx, hy - 90]);
    }
  }
  race(t); ending(t);
  [["alone", 0.5, 6.8], ["build", 7.7, 13.5], ["ask", 14.4, 20.8], ["join", 21.4, 25.8], ["update", 26.5, 29.7]].forEach(([k, a, b]) => label(C.acts[k], shown(t, a, b, 0.35)));
}

// ---------------------------------------------------------------- one question, two spreadsheets
const arrive = (i) => 23.95 + i * 0.14;
const rowSpot = (id, j, s, x) => place(lying(doc[id], s), x, -doc[id].h / 2 + 50 + 20 + j * 17.4 + 8);
function tables(t, s) {
  const c = doc.contracts, p = doc.suppliers; if (!(s.away.contracts.k > 0)) return;
  const hitSupplier = brake(on(t, 23.0, 0.25)), link = (i) => smooth(on(t, 23.15 + i * 0.05, 0.35)), off = 1 - on(t, 25.6, 0.3);
  const mine = (r) => r[1] === "S006", order = (j) => c.rows.slice(0, j).filter(mine).length, dim = on(t, 23.2, 0.4) * off;
  page(p, lying(p, s), { pen: 0, lift: 26 * s.away.suppliers.k, rows: { hit: (r) => (r[0] === "S006" ? hitSupplier * off : 0), mine: (r) => r[0] === "S006", dim } });
  page(c, lying(c, s), { pen: 0, lift: 26 * s.away.contracts.k, rows: { hit: (r, j) => (mine(r) ? on(link(order(j)), 0.8, 0.2) * off : 0), mine, dim }, amounts: 1 });
  plain(); const from = rowSpot("suppliers", 5, s, -p.w / 2 + 14);
  if (hitSupplier > 0) faded(off, () => c.rows.forEach((r, j) => { if (!mine(r)) return; const k = link(order(j)), to = rowSpot("contracts", j, s, c.w / 2 - 10); if (k > 0) line(curve(from, [from[0] - 60, from[1]], [to[0] + 60, to[1]], to, 0, k), 7, GREEN); }));
}
function amounts(t, s, to) { // the matching amounts fly into the answer
  let i = -1;
  doc.contracts.rows.forEach((r, j) => {
    if (r[1] !== "S006") return; i++;
    const k = on(t, arrive(i) - 0.45, 0.45); if (k <= 0 || k >= 1) return;
    const a = rowSpot("contracts", j, s, 70), e = k * k * (3 - 2 * k), x = mix(a[0], to[0], e), y = mix(a[1], to[1], e) - 120 * 4 * e * (1 - e) * 0.6;
    use(pinned(x, y, mix(1, 0.85, e) * (1 - on(k, 0.86, 0.14)))); const w = wide(r[2], 32, 800) + 34; shade(w, 50, 10, 8, 0.35); box(-w / 2, -25, w, 50, 10, "#6fdca9"); say(r[2], 0, 0, 32, { weight: 800, align: "center" });
  });
}

// ---------------------------------------------------------------- the measured difference: same tasks, the true ratio of times
const START = 30.45, SPAN = 2.6, RATIO = 865 / 1053, TRACK = [250, 1450], FOLD = 36.2;
function race(t) {
  if (t < 29.8 || t >= FOLD) return;
  const a = smooth(on(t, 29.8, 0.55)), b = smooth(on(t, 29.88, 0.55)), N = 8, away = smooth(on(t, 33.15, 0.4));
  plain(); g.fillStyle = AMBER; g.fillRect(-1920 + 1920 * a, 0, 1920, 541); g.fillStyle = BLUE; g.fillRect(1920 - 1920 * b, 540, 1920, 540);
  [0, 1].forEach((lane) => {
    const top = lane * 540, y = top + 325, shift = (lane ? 1 - b : a - 1) * 1920, ink = lane ? "#fff" : INK, X = (i) => mix(...TRACK, i / N);
    const long = SPAN * (lane ? RATIO : 1), end = START + long, run = clamp((t - START) / long), over = t - end, going = run > 0 && run < 1;
    use(pinned(shift, 0)); faded(1 - on(t, FOLD - 0.35, 0.25), () => say(C.lanes[lane], 72, top + 86, 52, { weight: 800, color: ink }));
    faded(1 - away, () => {
      if (lane) line([[X(0), y + 46], [X(N), y + 46]], 6, "rgba(255,255,255,.5)");
      for (let i = 0; i <= N; i++) { // over every file, or along the map with a look at three of them
        const hit = 12 * Math.abs(ring(t - START - (i / N) * long, 2, 6)) * (t > START ? 1 : 0), picks = [0, 3, 8, 13, 16, 17, 19, 20, 5];
        if (lane && [2, 5, 7].includes(i)) { use(pinned(shift, 0)); line([[X(i), y + 60], [X(i), y + 120]], 5, "#fff", [[9, 7], 0]); page({ ...docs[picks[i]], title: "" }, pinned(X(i) + shift, y + 152 + hit, 0.42)); }
        if (lane) { const n = docs.filter((q) => q.note)[i].note; note({ ...n, label: "", color: i % 3 === 1 ? "#6fdca9" : PEN }, pinned(X(i) + shift, y + 46 + hit, 1.9)); }
        else page({ ...docs[picks[i]], title: "" }, pinned(X(i) + shift, y + 84 + hit, 0.6, (i % 2 ? 1 : -1) * 0.05));
      }
      use(pinned(shift + TRACK[1] + 92, y + 30)); line([[0, 0], [0, -200]], 9, ink); for (let r = 0; r < 3; r++) for (let c = 0; c < 4; c++) { g.fillStyle = (r + c) % 2 ? "#fff" : INK; g.fillRect(5 + c * 30, -200 + r * 30, 30, 30); }
      const sec = Math.round(Math.min(1053 * clamp((t - START) / SPAN), lane ? 865 : 1053));
      use(pinned(shift + 1848, top + 92, 1 + 0.2 * Math.max(0, ring(over, 2, 5)))); say(sec.toLocaleString("en-US") + (zh ? " 秒" : " s"), 0, 0, 84, { weight: 800, align: "right", color: ink });
      const f = run * N, k = f % 1, high = going ? 88 * 4 * k * (1 - k) : over > 0 ? 70 * Math.abs(Math.sin(over * 6)) * Math.exp(-over * 1.3) : 0;
      agent([1.6, 0, 0, 1.6, X(f) + shift, y + (lane ? 22 : 24) - high], { squash: going ? 0.17 * Math.cos(k * Math.PI * 2) : 0.018 * Math.sin(t * 5), look: [run < 1 ? 1 : 0, 0], lag: going ? -0.7 : 0.1 * Math.sin(t * 5), mood: over > 0 ? 1 : 0 });
    });
  });
  const tag = pop(t, 30.35) * (1 - smooth(on(t, 33.1, 0.2)));
  if (tag > 0) { const w = wide(C.acts.race, 44, 800) + 64; use(pinned(960, 540, tag)); box(-w / 2, -42, w, 84, 42, "#fff"); say(C.acts.race, 0, 0, 44, { weight: 800, align: "center" }); }
  // the three results, files only above and with the map below
  C.bars.forEach(([name, x, y, change], i) => {
    const cx = 330 + i * 630, at = 33.3 + i * 0.14, off = 1 - smooth(on(t, FOLD - 0.42 + i * 0.05, 0.28)), k = pop(t, at, 0.4) * off; if (k <= 0) return;
    use(pinned(cx, 330, k)); say(x, 0, 0, 92, { weight: 800, align: "center" });
    use(pinned(cx, 760, pop(t, at + 0.12, 0.45) * off)); say(y, 0, 0, 124, { weight: 800, align: "center", color: "#fff" });
    use(pinned(cx, 905, pop(t, at + 0.3, 0.4) * off)); const l = wide(change, 50, 800) + 52; box(-l / 2, -42, l, 84, 42, PEN); say(change, 0, 0, 50, { weight: 800, align: "center" });
    use(pinned(cx, 540, k)); const w = wide(name, 40, 800) + 60; box(-w / 2, -38, w, 76, 38, "#fff"); say(name, 0, 0, 40, { weight: 800, align: "center" });
  });
}

// ---------------------------------------------------------------- both halves fold into the logo
const LOGO = (x, y, k, up) => [14 * k, 6.5 * k, -14 * k, 6.5 * k, x, y + (up ? -7.75 : 7.75) * k];
export function logo(x, y, k, p = () => 1) {
  for (const up of [0, 1]) {
    const M = between([1920, 0, 0, 540, 960, up ? 810 : 270], LOGO(x, y, k, up), p("fold"));
    if (up) { plain(); faded(p("dots"), () => { for (const s of [-1, 1]) { const X = x + s * 6.5 * k, a = y - 7.75 * k; line([[X, a], [X, a + 15 * k * p("dots")]], 1.6 * k, "#b7791f", [[2 * k, 1.3 * k], 0]); } }); }
    use(M); g.fillStyle = up ? tint(BLUE, "#1f5fd0", 1) : tint(AMBER, "#b7791f", p("fold")); g.fillRect(-0.5, -0.5, 1, 1);
  }
  plain(); [[-6.5, 0], [0, -3], [6.5, 0], [0, 3]].forEach(([a, b], i) => { const r = 1.6 * k * p("dot", i); if (r > 0) { g.beginPath(); g.arc(x + a * k, y + (b - 7.75) * k, r, 0, 7); g.fillStyle = "#fff"; g.fill(); } });
}
function ending(t) {
  if (t < FOLD) return;
  plain(); g.fillStyle = BACK; g.fillRect(0, 0, 1920, TALL);
  const move = smooth(on(t, FOLD + 1.05, 0.6)), x = 960, y = mix(500, 300, move), k = mix(17, 11.5, move);
  logo(x, y, k, (what, i) => (what === "fold" ? smooth(on(t, FOLD, 0.8)) : what === "dots" ? brake(on(t, FOLD + 0.75, 0.3)) : pop(t, FOLD + 0.68 + i * 0.07, 0.3)));
  const rise = (at, yy, text, px, color, weight) => { const e = brake(on(t, at, 0.5)); faded(e, () => { plain(); say(text, 960, yy + (1 - e) * 40, px, { weight, align: "center", color }); }); };
  rise(FOLD + 1.35, 590, "DeepOntology", 150, INK, 800); rise(FOLD + 1.65, 748, C.end, zh ? 62 : 54, INK, 700); rise(FOLD + 2, 890, C.works, 36, "#5a6b7f", 500);
}

// ---------------------------------------------------------------- README: files, map and answer side by side, whole at any moment; only the flow between them moves
const TILE = [[40, 54, 600, 528], [716, 54, 600, 528]], EASE = 0.9;
const PILE = [["slides", 164, 158, 0.9, -0.05], ["paid", 354, 150, 0.9, 0.04], ["photo", 540, 190, 0.86, 0.05], ["budget", 520, 456, 0.94, -0.04], ["policy", 178, 402, 1.16, -0.04], ["minutes", 408, 396, 1.22, 0.03]];
const PINS = { hub: [1000, 222, zh ? 1.1 : 0.84], policy: [870, 356, zh ? 0.92 : 0.7], minutes: [1110, 468, zh ? 1.2 : 1.02], paid: [1212, 116, 1], budget: [1218, 332, 1], slides: [792, 116, 1], photo: [800, 512, 1] };
const LINKS = [["hub", "policy"], ["hub", "minutes"], ["hub", "slides"], ["hub", "paid"], ["hub", "budget"], ["paid", "budget"], ["policy", "photo"], ["photo", "minutes"], ["budget", "minutes"]];
function hero(t) {
  const L = LENGTH, since = (at) => (((t - at) % L) + L) % L, kick = (at, hz, damp) => ring(since(at), hz, damp), dash = (n) => [[13, 9], -(t / L) * 22 * n]; // everything repeats after L seconds
  const pile = PILE.map(([id, x, y, k, r]) => { // a light passes over the desk, each page hops and sends its key sentence to the map
    const at = 0.1 + ((x - 40) / 600) * 1.1, hop = Math.max(0, kick(at, 1.2, 4));
    return { id, d: doc[id], at, hop, M: pinned(x, y - 16 * hop, k * (1 + 0.05 * hop), r) };
  });
  const spot = (id) => PINS[id], land = (at) => at + 0.12 + EASE, noteAt = (id, up = 0) => pinned(spot(id)[0], spot(id)[1] - up, spot(id)[2]);
  const middle = ({ d, M }) => { const [x, y, w, h] = marks(d)[0]; return place(M, x + w, y + h / 2); };
  const way = (p) => { const a = middle(p), [x, y] = spot(p.id), b = [x - noteWidth(doc[p.id].note) * spot(p.id)[2] * 0.5, y]; return curve(a, [mix(a[0], b[0], 0.55), a[1]], [mix(a[0], b[0], 0.45), b[1]], b); };
  plain(); g.fillStyle = BACK; g.fillRect(0, 0, 1920, TALL);
  [[TILE[0], AMBER, "#bd7e17"], [TILE[1], BLUE, "#153f8f"]].forEach(([[x, y, w, h], color, side]) => { plain(); box(x, y + 14, w, h, 30, side); box(x, y, w, h, 30, color); });
  plain(); g.beginPath(); for (let i = 1; i < 8; i++) { g.moveTo(716 + i * 75, 54); g.lineTo(716 + i * 75, 582); } for (let i = 1; i < 7; i++) { g.moveTo(716, 54 + i * 75.4); g.lineTo(1316, 54 + i * 75.4); } g.lineWidth = 2; g.strokeStyle = "rgba(255,255,255,.13)"; g.stroke();

  // a thread leaves each page and passes below the pages on top of it
  const string = (p) => { const main = p.id === "minutes"; plain(); faded(main ? 1 : 0.5, () => line(way(p), main ? 7 : 4, main ? INK : "#4a6ca6", dash(main ? 8 : 4))); };
  const flying = (p, below) => { // the sentence on its way: over the desk it passes below the pages on top of its own
    const k = since(p.at + 0.12) / EASE; if (k >= 1) return;
    const e = smooth(k) * 0.6 + k * 0.4, path = way(p), n = p.d.note, i = e * (path.length - 1), a = path[Math.floor(i)], b = path[Math.min(path.length - 1, Math.floor(i) + 1)], half = noteWidth(n) * spot(p.id)[2] * 0.5, f = i % 1;
    const x = mix(a[0], b[0], f) + half * e - half * 0.8 * (1 - e); if (x < 520 === below) note(n, pinned(x, mix(a[1], b[1], f), mix(0.55, spot(p.id)[2], e)));
  };
  pile.forEach((p) => { const { d, M, hop } = p; page(d, M, { pen: 1, lift: 26 * hop, strike: +(d.id === "policy"), grey: d.id === "policy" ? 0.35 : 0 }); string(p); flying(p, true); });
  const x = mix(-20, 860, on(t, 0, 1.4)); // the light
  g.save(); plain(); g.beginPath(); g.roundRect(...TILE[0], 30); g.clip();
  const l = g.createLinearGradient(x - 200, 0, x, 0); l.addColorStop(0, "rgba(255,255,255,0)"); l.addColorStop(1, "rgba(255,255,255,.55)"); g.fillStyle = l; g.fillRect(x - 200, 54, 200, 528); g.restore();

  // the map
  LINKS.forEach(([a, b]) => { const [p, q] = [spot(a), spot(b)], main = b === "minutes" && a === "hub"; plain(); faded(main ? 1 : 0.5, () => line([p, q], main ? 9 : 5, "#fff")); });
  const from = [spot("minutes")[0] + noteWidth(doc.minutes.note) * spot("minutes")[2] * 0.5, spot("minutes")[1]], to = [1392, 284], answer = curve(from, [from[0] + 90, from[1]], [to[0] - 80, to[1]], to);
  plain(); line(answer, 7, INK, dash(8));
  for (const id of Object.keys(PINS)) {
    const p = pile.find((q) => q.id === id), n = id === "hub" ? hub : doc[id].note, bump = p ? kick(land(p.at), 2.6, 5) : 0, wave = p ? since(land(p.at)) : 9;
    if (wave < 0.6) { plain(); faded((1 - wave / 0.6) * 0.8, () => { const k = spot(id)[2], w = noteWidth(n) * k + wave * 90, h = noteHeight(n) * k + wave * 90; g.beginPath(); g.roundRect(spot(id)[0] - w / 2, spot(id)[1] - h / 2, w, h, 18); g.lineWidth = 6; g.strokeStyle = "#fff"; g.stroke(); }); }
    const M = noteAt(id, 0), s = 1 + 0.16 * bump; note(n, [M[0] * s, 0, 0, M[3] * s, M[4], M[5]], { glow: +(id === "minutes"), strike: +(id === "policy"), grey: id === "policy" ? 0.8 : 0 });
  }
  pile.forEach((p) => flying(p, false));

  // question and answer
  const X = 1392, q = C.question, px = Math.min(38, 430 / Math.max(...q.map((s) => wide(s, 1, 700)))), W = 488;
  use(pinned(X + W / 2, 118)); shade(W, 128, 26, 10, 0.2); box(-W / 2, -64, W, 128, 26, INK); q.forEach((s, i) => say(s, -W / 2 + 30, (i - 0.5) * px * 1.36, px, { color: "#fff" }));
  const told = land(pile[5].at) + 0.45, beat = kick(told, 2.2, 5), mark = kick(told + 0.08, 2.4, 4.5), big = Math.min(54, 344 / wide(C.now, 1, 800));
  const ball = since(land(pile[5].at)) / 0.45; if (ball < 1) { const [bx, by] = answer[Math.round(ball * (answer.length - 1))]; plain(); for (const [r, a] of [[30, 0.25], [20, 0.5], [12, 1]]) { g.beginPath(); g.arc(bx, by, r, 0, 7); g.fillStyle = `rgba(255,190,30,${a})`; g.fill(); } }
  const jump = since(told + 0.1), air = jump < 0.42 ? 30 * 4 * (jump / 0.42) * (1 - jump / 0.42) : 0, after = kick(told + 0.52, 2.4, 7);
  use(pinned(X + W / 2, 288, 1 + 0.05 * beat)); shade(W, 164, 26, 14, 0.24); g.beginPath(); g.moveTo(-126, 78); g.lineTo(-104, 112); g.lineTo(-82, 78); g.fillStyle = "#fff"; g.fill(); box(-W / 2, -82, W, 164, 26, "#fff");
  say(C.now, -W / 2 + 30, -34, big, { weight: 800 }); g.save(); g.translate(W / 2 - 56, -34); g.scale(1 + 0.3 * mark, 1 + 0.3 * mark); tick("yes", 32); g.restore();
  const src = C.minutes.title, sp = Math.min(29, 380 / wide(src, 1, 700)), sw = wide(src, sp, 700); box(-W / 2 + 26, 18, sw + 22, 44, 8, PEN); say(src, -W / 2 + 37, 40, sp);
  use(pinned(X + 140, 578)); g.beginPath(); g.ellipse(0, 0, 80 - air * 0.4, 13, 0, 0, 7); g.fillStyle = "rgba(18,28,48,.16)"; g.fill();
  const blink = since(3.3) < 0.12 || since(0.75) < 0.12;
  agent([1.3, 0, 0, 1.3, X + 140, 578 - air], { squash: 0.22 * after + (air ? -0.1 : 0), look: [since(told) < 1.5 ? 0.3 : -1, -0.5], lag: 0.12 * Math.sin((t / L) * Math.PI * 4) + 0.5 * after, blink: +blink, mood: since(told) < 1.9 ? 1 : 0 });
  C.strip.forEach((s, i) => { const at = [340, 1016, X + W / 2][i]; plain(); say(s, at, 664, 46, { weight: 800, align: "center", max: 440 }); if (i) { const w = [678, 1354][i - 1]; line([[w - 11, 644], [w + 11, 664], [w - 11, 684]], 8, "#8b9bb0"); } });
}

function social() { // the name, and the whole idea in one still
  Object.assign(cam, { x: 0, y: 0, z: 380, zoom: 0.5, pitch: 1.08, yaw: -0.13, sx: 1345, sy: 488 });
  plain(); g.fillStyle = BACK; g.fillRect(0, 0, 1920, TALL);
  world({ away: {}, noteScale: zh ? 1.42 : 1.24, flow: 0, scan: -2000, pen: () => 1, rise: (d) => +!!d.note, slab: 1, hub: 1, edges: 1, only: STORY, focus: 1, noteLook: (n) => (STORY.has(n.id) ? { scale: 1.14, glow: 1, strike: +(n.id === "policy"), grey: +(n.id === "policy") } : {}) });
  logo(170, 210, 6.4); plain(); say("DeepOntology", 80, 400, 88, { weight: 800 });
  C.social.forEach((l, i) => say(l, 80, 520 + i * 74, 54, { weight: 700, color: "#3c4c60" }));
}

// ---------------------------------------------------------------- run
await Promise.all([500, 700, 800].flatMap((w) => ["Archivo Variable", "Noto Sans SC"].map((f) => document.fonts.load(`${w} 20px "${f}"`, JSON.stringify(C) + "DeepOntology0123456789,.%−秒元"))));
window.seek = (t) => {
  g.globalAlpha = 1; t %= LENGTH; ({ film, poster: film, hero, social })[mode](t);
  if (mode === "poster") { use(pinned(960, 540)); g.beginPath(); g.arc(0, 0, 104, 0, 7); g.fillStyle = INK; g.fill(); g.beginPath(); g.moveTo(-28, -46); g.lineTo(50, 0); g.lineTo(-28, 46); g.closePath(); g.fillStyle = "#fff"; g.fill(); }
};
window.film = { LENGTH };
seek(0);
if (!query.has("still")) { const from = performance.now(); (function tick() { seek(((performance.now() - from) / 1000) % LENGTH); requestAnimationFrame(tick); })(); }
