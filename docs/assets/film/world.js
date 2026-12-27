// The one place the film happens in: a desk with files below, a map above it, and threads between them. The logo is a picture of it.
import { C, INK, BLUE, AMBER, PEN, GREEN, PAPER, THREAD, clamp, mix, on, smooth, ring, chance, tint, cam, project, flat, upright, between, place, g, use, plain, box, line, curve, faded, marks, page, note, noteWidth, noteHeight, wide } from "./kit.js";

export const H = 760, DESK = [1000, 590];
const X = [-840, -560, -280, 0, 280, 560, 840], Y = [-375, 0, 375];
const T = C.titles, N = C.nodes;
const S = [["HT..07", "S006", 72000], ["HT..12", "S005", 24800], ["HT..15", "S006", 24800], ["HT..16", "S004", 24800], ["HT..20", "S006", 46800], ["HT..22", "S006", 72000], ["HT..23", "S007", 18500], ["HT..24", "S006", 118000], ["HT..26", "S006", 118000], ["HT..28", "S003", 72000]];
export const SIGNED = S.filter((r) => r[1] === "S006").map((r) => r[2]);

// id, column, row, kind, title, note on the map [label, x, y, green?]
export const docs = [
  ["slides", 0, 0, "PPT", "", ["", -800, -300]], ["travel", 1, 0, "MD", T.travel, [N.travel, -560, -400]], ["refund", 2, 0, "MD", T.refund, [N.refund, -200, -445]], ["report", 3, 0, "PDF", "", ["", 90, -470]],
  ["budget", 4, 0, "XLSX", T.budget, [N.budget, 330, -400, 1]], ["rate", 5, 0, "MD", T.rate, [N.rate, 700, -350]], ["staff", 6, 0, "DOCX", T.staff, null],
  ["before", 0, 1, "DOCX", T.before, [N.before, -800, -95]], ["scan1", 1, 1, "SCAN", "", ["", -690, 235]], ["policy", 2, 1, "DOCX", C.policy.title, [N.five, -490, 80]], ["minutes", 3, 1, "MD", C.minutes.title, [N.three, 160, 95]],
  ["contracts", 4, 1, "CSV", T.contracts, [N.contracts, 520, -25, 1]], ["suppliers", 5, 1, "CSV", T.suppliers, [N.suppliers, 800, 130, 1]], ["memo", 6, 1, "PDF", "", ["", 880, -120]],
  ["stock", 0, 2, "MD", T.stock, [N.stock, -720, 400]], ["count", 1, 2, "CSV", "", ["", -440, 330, 1]], ["photo", 2, 2, "SCAN", "", ["", -250, 470]], ["pay", 3, 2, "MD", T.pay, [N.pay, 60, 420]],
  ["paid", 4, 2, "CSV", T.paid, [N.paid, 470, 370, 1]], ["deck", 5, 2, "PPT", "", ["", 660, 480]], ["tickets", 6, 2, "XLSX", "", ["", 860, 350, 1]],
].map(([id, c, r, kind, title, n], i) => {
  const wideOne = kind === "PPT" || kind === "XLSX" || (kind === "CSV" && !["contracts", "suppliers"].includes(id));
  const d = { id, n: i * 7 + 3, kind, title, x: X[c], y: Y[r] + (chance(i) - 0.5) * 26, r: (chance(i + 40) - 0.5) * 0.15, w: wideOne ? 244 : 204, h: wideOne ? 184 : 268 };
  if (id === "policy" || id === "minutes") { d.key = C[id].key; d.w = 216; d.r = id === "policy" ? -0.035 : 0.045; }
  if (id === "contracts") Object.assign(d, { w: 230, h: 258, table: 1, head: C.contractsHead, cols: [[-101, "left", 62], [-28, "left", 58], [101, "right", 62]], rows: S.map((q) => [q[0].replace("..", "20250"), q[1], q[2].toLocaleString("en-US")]) });
  if (id === "suppliers") Object.assign(d, { w: 190, h: 206, table: 1, head: C.suppliersHead, cols: [[-81, "left", 40], [-34, "left", 116]], rows: C.supplierNames.map((s, k) => [`S00${k + 1}`, s]) });
  if (n) d.note = { id, label: n[0], x: n[1], y: n[2], px: ["policy", "minutes"].includes(id) ? 40 : 29, color: n[3] ? "#6fdca9" : PEN, n: i };
  return d;
});
export const doc = Object.fromEntries(docs.map((d) => [d.id, d]));
export const hub = { id: "hub", label: N.hub, x: -165, y: -205, px: 44, color: PAPER };
const EDGES = [["hub", "policy"], ["hub", "minutes"], ["policy", "before"], ["hub", "refund"], ["hub", "pay"], ["pay", "contracts"], ["contracts", "suppliers"], ["contracts", "paid"], ["paid", "rate"], ["budget", "rate"], ["travel", "refund"], ["before", "scan1"], ["scan1", "stock"], ["stock", "count"], ["count", "photo"], ["photo", "pay"], ["paid", "deck"], ["deck", "tickets"], ["suppliers", "memo"], ["memo", "rate"], ["slides", "travel"], ["refund", "report"], ["report", "budget"]];
const at = (id) => (id === "hub" ? hub : doc[id].note);

function slab(z, color, side, k = 1, thick = 24) {
  const [w, h] = DESK.map((v) => v * k);
  if (cam.pitch > 0.02) for (let i = thick; i > 0; i -= 3) { use(flat(0, 0, z - i)); box(-w, -h, 2 * w, 2 * h, 34, side); }
  use(flat(0, 0, z)); box(-w, -h, 2 * w, 2 * h, 34, color);
}

// How a page lies on the desk, or, when `away` says so, where it has gone
export const lying = (d, s) => { const a = s.away?.[d.id], z = s.lift?.(d) || 0, M = flat(d.x, d.y, z, d.r); return a?.k > 0 ? between(M, a.to, a.k) : M; };
export function noteMatrix(n, s, extra = 0) {
  const hop = s.ripple > 0 ? 70 * Math.max(0, ring(s.ripple - Math.hypot(n.x - hub.x, n.y - hub.y) / 1500, 1.3, 3.2)) : 0;
  return upright(n.x, n.y, H + (s.sag || 0) + 34 + hop + extra, s.noteScale || 1);
}
export function thread(d, s) {
  const [x, y, w, h] = marks(d)[0], from = place(lying(d, s), x + w / 2, y + h / 2), k = s.rise(d);
  const M = between(from2(d, s), noteMatrix(d.note, s), k), to = [M[4], M[5]], up = to[1] - from[1];
  return curve(from, [from[0], from[1] + up * 0.45], [to[0], to[1] - up * 0.45], to);
}
const from2 = (d, s) => { const [x, y, w, h] = marks(d)[0], M = flat(d.x, d.y, 0, d.r), [e, f] = place(M, x + w / 2, y + h / 2); return [M[0], M[1], M[2], M[3], e, f]; };

/* s: { pen(d), rise(d), lift(d), away{id: {k, to, look}}, slab, edges, hub, only: Set, focus, sag, ripple, pulse(d), scan, lock, veil, noteLook(n), flow } */
export function world(s) {
  slab(0, tint(AMBER, "#e6a42f", clamp(cam.pitch)), "#bd7e17");
  const home = docs.filter((d) => !s.away?.[d.id]?.k);
  for (const d of docs) if (s.away?.[d.id]?.k > 0) { use(flat(d.x, d.y, 0, d.r)); g.setLineDash([12, 9]); g.beginPath(); g.roundRect(-d.w / 2, -d.h / 2, d.w, d.h, 6); g.lineWidth = 3; g.strokeStyle = "rgba(255,255,255,.75)"; g.stroke(); g.setLineDash([]); }
  const draw = (d) => page(d, lying(d, s), { pen: s.pen(d), lift: s.lift?.(d) || 0, lock: d.id === "staff" ? s.lock || 0 : 0, ...(s.look?.(d) || {}) });
  home.filter((d) => d.id !== "staff").sort((a, b) => (s.lift?.(a) || 0) - (s.lift?.(b) || 0) || a.y - b.y).forEach(draw);
  if (s.scan > -1150 && s.scan < 1150) {
    use(flat(s.scan, 0, 2)); const l = g.createLinearGradient(-330, 0, 0, 0); l.addColorStop(0, "rgba(255,255,255,0)"); l.addColorStop(1, "rgba(255,255,255,.62)");
    g.save(); g.beginPath(); g.rect(-DESK[0] - s.scan, -DESK[1], 2 * DESK[0], 2 * DESK[1]); g.clip(); g.fillStyle = l; g.fillRect(-330, -DESK[1], 330, 2 * DESK[1]); box(-5, -DESK[1], 10, 2 * DESK[1], 5, "#fff"); g.restore();
  }
  draw(doc.staff);
  if (s.over) s.over();

  const dim = (id) => (s.only && !s.only.has(id) ? s.focus || 0 : 0);
  const strung = docs.filter((d) => d.note && s.rise(d) > 0.02);
  plain();
  for (const d of strung) faded(mix(1, 0.16, dim(d.id)) * clamp(s.rise(d) * 5), () => line(thread(d, s), 5 * mix(cam.zoom, 1, 0.45) * (s.only?.has(d.id) ? 1 + 0.5 * s.focus : 1), THREAD, [[13, 9], s.calm && !s.only.has(d.id) ? 0 : -(s.flow || 0)]));
  if (s.slab > 0) faded(clamp(s.slab * 2) * (s.glass ?? 0.93), () => {
    const z = H + (s.sag || 0); slab(z, BLUE, "#153f8f", s.slab, 18);
    g.save(); g.beginPath(); g.roundRect(-DESK[0] * s.slab, -DESK[1] * s.slab, 2 * DESK[0] * s.slab, 2 * DESK[1] * s.slab, 34); g.clip();
    g.strokeStyle = "rgba(255,255,255,.15)"; g.lineWidth = 2; g.beginPath();
    for (let i = -9; i <= 9; i++) { g.moveTo(i * 100, -600); g.lineTo(i * 100, 600); } for (let i = -5; i <= 5; i++) { g.moveTo(-1000, i * 100); g.lineTo(1000, i * 100); } g.stroke();
    if (s.ripple > 0) for (const late of [0, 0.22]) { const r = (s.ripple - late) * 1500; if (r > 0) faded(clamp(1.1 - r / 1500), () => { g.beginPath(); g.arc(hub.x, hub.y, r, 0, 7); g.lineWidth = 26 * clamp(1.2 - r / 1500); g.strokeStyle = "rgba(255,255,255,.85)"; g.stroke(); }); }
    g.restore();
  });
  // above the map
  const z = H + (s.sag || 0) + 1, spot = (n) => project(n.x, n.y, z);
  if (s.edges > 0) EDGES.forEach(([a, b], i) => {
    const k = smooth(on(s.edges, (i / EDGES.length) * 0.6, 0.4)); if (!k) return;
    const p = spot(at(a)), q = spot(at(b)), lit = s.only?.has(a) && s.only.has(b) ? s.focus : 0;
    plain(); faded(mix(mix(0.62, 0.12, s.only ? s.focus * (1 - lit) : 0), 1, lit), () => line([p, [mix(p[0], q[0], k), mix(p[1], q[1], k)]], (5 + 5 * lit) * mix(cam.zoom, 1, 0.3), "#fff"));
  });
  const all = strung.map((d) => ({ n: d.note, d, k: s.rise(d) })); if (s.hub > 0) all.push({ n: hub, k: s.hub, pop: 1 });
  all.sort((a, b) => project(a.n.x, a.n.y)[2] - project(b.n.x, b.n.y)[2]);
  for (const { n, d, k, pop } of all) {
    const look = s.noteLook?.(n) || {}, faint = dim(n.id), M1 = noteMatrix(n, s, look.up || 0), grow = look.scale || 1;
    const A = [M1[0] * grow, 0, 0, M1[3] * grow, M1[4], M1[5]];
    faded(1, () => {
      if (k > 0.97) { plain(); const p = spot(n); line([p, [A[4], A[5]]], 4 * cam.zoom, tint("#ffffff", "#5d8be2", faint)); use(flat(n.x, n.y, z)); g.beginPath(); g.arc(0, 0, 13, 0, 7); g.fillStyle = tint("#ffffff", "#5d8be2", faint); g.fill(); }
      if (pop) note(n, [A[0] * k, 0, 0, A[3] * k, A[4], A[5]], { ...look, dull: faint * 0.94 });
      else {
        const [, , w, h] = marks(d)[0], e = k;
        note(n, between(from2(d, s), A, e), { w: mix(w, noteWidth(n), e), h: mix(h, noteHeight(n), e), text: on(e, 0.3, 0.35), shadow: clamp(e * 3), ...look, dull: faint * 0.94 });
      }
    });
  }
  for (const d of strung) { const k = s.pulse?.(d); if (k > 0 && k < 1) { const p = thread(d, s), [x, y] = p[Math.round((1 - k) * (p.length - 1))]; plain(); for (const [r, a] of [[26, 0.25], [17, 0.5], [10, 1]]) { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = `rgba(255,225,77,${a})`; g.fill(); } g.lineWidth = 3; g.strokeStyle = INK; g.stroke(); } }
}
