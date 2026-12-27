// The film, the README animation and the social preview. One canvas, drawn from the time alone.
//   ?mode=film|poster|hero|social&lang=en|zh   add &still to stop it from playing by itself
// kit.js draws pages, notes and the agent; world.js holds the desk and the map; this file is the story.
import { C, INK, BLUE, AMBER, PEN, GREEN, RED, BACK, THREAD, clamp, mix, on, smooth, brake, back, pop, ring, shown, tint, cam, project, flat, upright, pinned, between, place, g, size, use, plain, box, say, wide, shade, line, curve, faded, marks, page, note, agent, bubble, tick } from "./kit.js";
import { H, SIGNED, docs, doc, hub, world, lying } from "./world.js";

const query = new URLSearchParams(location.search), mode = query.get("mode") || "film", zh = query.get("lang") === "zh";
const LENGTH = { film: 40, poster: 40, hero: 10, social: 1 }[mode], tall = mode === "film" || mode === "poster";
size(tall ? 1920 : 1280, tall ? 1080 : 640, 1920);
const TALL = tall ? 1080 : 960;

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

// ---------------------------------------------------------------- README: files below, map above, answer beside them
function hero(t) {
  const L = LENGTH; // the camera rests once the map is up: a moving one would make the file four times as large
  const near = 1 - smooth(on(t, 1.35, 1.5)) + smooth(on(t, 9.0, 0.95)); // starts and ends close above the desk
  Object.assign(cam, { x: mix(0, 90, near), y: mix(0, 60, near), z: mix(380, 0, near), zoom: mix(0.56, 1.08, near), pitch: mix(1.08, 0, near), yaw: mix(-0.13, 0, near), sx: mix(618, 960, near), sy: mix(492, 480, near) });
  const scan = (x) => 0.9 + ((x + 1000) / 2000) * 1.4, home = 8.5, gone = 1 - smooth(on(t, home + 0.05, 0.65));
  const s = {
    away: {}, noteScale: zh ? 1.42 : 1.24, calm: 1, flow: t * 34, lock: 0, scan: t > 0.8 && t < 2.6 ? -1000 + ((t - 0.9) / 1.4) * 2000 : -2000, pen: (d) => penAt(t, scan)(d) * (1 - on(t, home + 0.8, 0.4)),
    rise: (d) => (d.note ? smooth(on(t, scan(d.x) + 0.55 + 0.15 * (d.n % 3), 1.0)) * gone : 0), lift: (d) => (d.id === "staff" ? 0 : 34 * Math.max(0, ring(t - scan(d.x) + 0.05, 1.2, 4))),
    slab: smooth(on(t, 2.1, 0.8)) * (1 - smooth(on(t, home + 0.25, 0.5))), hub: pop(t, 3.0) * gone, edges: on(t, 3.0, 1.1) * (1 - on(t, home, 0.4)), sag: -90 * ring(t - 4.62, 1.5, 3.6), ripple: t > 4.75 && t < 7 ? t - 4.75 : 0,
    pulse: (d) => (STORY.has(d.id) ? on(t, 5.1, 0.6) : 0), only: STORY, focus: shown(t, 4.9, home - 0.2), noteLook: (n) => ({ scale: 1 + 0.14 * (STORY.has(n.id) ? shown(t, 4.9, home) : 0), glow: STORY.has(n.id) ? shown(t, 4.9, home) : 0, strike: n.id === "policy" ? brake(on(t, 6.7, 0.3)) * (1 - on(t, home, 0.2)) : 0, grey: n.id === "policy" ? shown(t, 6.7, home) : 0 }),
  };
  const pages = compare(t, s, { policy: [1352, 650], minutes: [1712, 650], scale: 1.6, from: 5.55, strike: 6.65, done: home });
  plain(); g.fillStyle = BACK; g.fillRect(0, 0, 1920, TALL); world(s); pages();
  const HERE = onScreen(mix(1310, 1250, near), mix(392, 800, near), mix(1.2, 1.5, near));
  const [hx, hy] = walk(t < 0.2 ? t + L : t, [[-1, 0.1, 0, HERE], [4.15, 0.45, 120, inWorld(-165, 125, H, 1.55)], [5.6, 0.6, 170, HERE]], { mood: t > 7 && t < home ? 1 : 0, look: t > 0.9 && t < 4 ? [-1, 0.2] : t > 6.2 && t < 7 ? [0.4, 1] : [0, 0] });
  bubble(hx + mix(128, 0, near) + 6, hy + mix(118, 0, near), C.question, pop(t, 0.35) * (1 - on(t, 4.0, 0.14)), { px: zh ? 42 : 34, side: 2 });
  const px = Math.min(58, 350 / wide(C.now, 1, 800));
  bubble(hx + 76 + px * 1.3, hy + 118, [C.now], pop(t, 7.0, 0.45) * (1 - on(t, home, 0.18)), { px, side: 2, weight: 800, mark: "yes" });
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
const OPEN = { hero: 7.4 }[mode] || 0; // the README animation opens on the finished picture, so that a still of it explains itself
window.seek = (t) => {
  g.globalAlpha = 1; t = (t + OPEN) % LENGTH; ({ film, poster: film, hero, social })[mode](t);
  if (mode === "poster") { use(pinned(960, 540)); g.beginPath(); g.arc(0, 0, 104, 0, 7); g.fillStyle = INK; g.fill(); g.beginPath(); g.moveTo(-28, -46); g.lineTo(50, 0); g.lineTo(-28, 46); g.closePath(); g.fillStyle = "#fff"; g.fill(); }
};
window.film = { LENGTH };
seek(0);
if (!query.has("still")) { const from = performance.now(); (function tick() { seek(((performance.now() - from) / 1000) % LENGTH); requestAnimationFrame(tick); })(); }
