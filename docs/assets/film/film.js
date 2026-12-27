// The film, the README animation and the social preview: a page of ordinary HTML whose animations are moved by seek().
//   ?mode=film|poster|hero|social&lang=en|zh   add &still to stop it from playing by itself
const query = new URLSearchParams(location.search), mode = query.get("mode") || "film", zh = query.get("lang") === "zh";
const C = COPY, stage = document.querySelector("main"), LENGTH = { film: 40, poster: 40, hero: 10, social: 1 }[mode];
stage.classList.add(mode, zh ? "zh" : "en");
document.documentElement.lang = zh ? "zh-CN" : "en";

// ---------------------------------------------------------------- helpers
const SOFT = "cubic-bezier(.2,.8,.2,1)", all = [];
function add(parent, cls, style = "", html = "") {
  const e = document.createElement("div");
  e.className = cls; e.style.cssText = style; e.innerHTML = html;
  parent.append(e);
  return e;
}
function move(e, frames, at, seconds = 0.45, easing = SOFT, fill = "both") {
  const a = e.animate(frames, { delay: at * 1000, duration: seconds * 1000, easing, fill });
  a.pause(); all.push(a);
  return e;
}
const enter = (e, at, y = 18, seconds) => move(e, [{ opacity: 0, transform: `translateY(${y}px)` }, { opacity: 1, transform: "none" }], at, seconds);
const leave = (e, at, seconds = 0.3) => move(e, [{ opacity: 1 }, { opacity: 0 }], at, seconds, "ease-in", "forwards");
const wipe = (e, at, seconds = 0.45) => move(e, [{ transform: "scaleX(0)" }, { transform: "none" }], at, seconds);
const pop = (e, at) => move(e, [{ opacity: 0, transform: "scale(1.5)" }, { opacity: 1, transform: "none" }], at, 0.28);
const mark = (words) => `<em><i></i><span>${words}</span></em>`;
const LOGO = (s) => `<svg width="${s}" height="${s}" viewBox="0 0 32 32"><path d="M9.5 8v15M22.5 8v15" stroke="#b7791f" stroke-width="1.6" stroke-dasharray="2 1.3"/><path d="M16 17 30 23.5 16 30 2 23.5z" fill="#b7791f"/><path d="M16 1.5 30 8 16 14.5 2 8z" fill="#1f5fd0"/><g fill="#fff"><circle cx="9.5" cy="8" r="1.6"/><circle cx="16" cy="5" r="1.6"/><circle cx="22.5" cy="8" r="1.6"/><circle cx="16" cy="11" r="1.6"/></g></svg>`;
function type(e, words, at, seconds) { // letter by letter, without changing the layout
  const letters = [...words].map((c) => `<span>${c}</span>`).join("");
  e.innerHTML = letters;
  [...e.children].forEach((s, i, l) => move(s, [{ opacity: 0 }, { opacity: 1 }], at + (seconds * i) / l.length, 0.01, "linear"));
}
function paper(parent, style, name, [text, key], tag = "", at = 0) {
  const d = add(parent, "doc", style, `<b>${name}${tag}</b>${text} ${mark(key)}`);
  enter(d, at);
  wipe(d.querySelector("em i"), at + 0.45, 0.4);
  return d;
}

// ---------------------------------------------------------------- film
function film() {
  const scene = (from, to) => { const s = add(stage, "abs", "inset:0"); if (to) leave(s, to - 0.3); return s; };
  const head = (words, from, to, sub) => {
    const e = enter(add(stage, "head", "", words), from + 0.05, 14, 0.4); if (to) leave(e, to - 0.25, 0.2);
    if (sub) { const s = enter(add(stage, "sub", "", sub), from + 0.5); leave(s, to - 0.25, 0.2); }
  };
  const TOP = 236, LEFT = 110, KIND = { docx: "#2b579a", md: "#5a6878", csv: "#1d7a46", xlsx: "#1d7a46" };

  // the folder stays on screen from the question to the right answer
  const drive = add(stage, "panel", `left:${LEFT}px;top:${TOP}px;width:560px;height:764px`, `<div class="bar">${C.folder}</div>`);
  const rows = C.files.map((f) => { const k = f.split(".").pop(); return add(drive, "row", f === C.files[0] ? "margin-top:14px" : "", `<span class="ico" style="background:${KIND[k]}">${k.toUpperCase()}</span><span>${f}</span>`); });
  const light = (i, color, from, to) => { const l = document.createElement("div"); l.className = `lit ${color}`; rows[i].prepend(l); move(l, [{ opacity: 0 }, { opacity: 1 }], from, 0.25); if (to) leave(l, to); };
  leave(drive, 26.7);

  const talk = (s) => add(s, "panel", `left:720px;top:${TOP}px;width:1090px;height:764px`, `<div class="bar">${C.chat}</div>`);

  // 0-12: one file, one wrong answer
  head(C.heads.ask, -1, 3.4);
  const first = scene(0, 12), chat = talk(first); chat.style.height = "570px";
  const ask = add(chat, "me", "top:92px"); type(ask, C.question, 0.4, 1.1);
  move(ask, [{ opacity: 0 }, { opacity: 1 }], 0.3, 0.2);
  head(C.heads.one, 3.4, 7.4);
  const no = enter(add(chat, "tag red", "position:absolute;right:24px;top:9px", C.without), 3.4, 0);
  light(0, "red", 3.9, 12);
  const y = 212;
  enter(add(chat, "step", `top:${y}px`, `<span class="dot" style="background:#8a97a6"></span>${C.opened}`), 3.8);
  paper(chat, `left:36px;right:36px;top:${y + 46}px`, C.policy, C.policyText, "", 4.2);
  const bad = enter(add(chat, "answer bad", `top:${y + 206}px;height:122px;display:flex;align-items:center`, `<strong>${C.five}</strong>`), 5.6);
  head(C.heads.moved, 7.4, 12);
  light(2, "amber", 7.8, 12);
  const other = paper(first, `left:720px;top:${TOP + 594}px;width:1090px;height:170px;border-color:#efc968;background:#fffaf0;font-size:31px;padding:24px 36px`, C.minutes, C.minutesText, `<span class="tag" style="background:#fff0c4;color:#8a5200;font-size:22px;padding:5px 14px">${C.missed}</span>`, 7.8);
  other.querySelector("b").style.fontSize = "26px";
  pop(add(bad, "verdict red", "", C.wrong), 9.6);
  const word = bad.querySelector("strong"), s = add(bad, "strike", `left:30px;top:60px;height:5px;width:${word.offsetWidth}px`);
  wipe(s, 9.4, 0.3);

  // 12-20: the folder becomes a map
  head(C.heads.map, 12, 20, C.mapSub);
  const map = scene(12, 20), NS = "http://www.w3.org/2000/svg", wires = document.createElementNS(NS, "svg");
  wires.classList.add("wires"); map.append(wires);
  const wire = (d, color, at, dash) => {
    const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); p.style.stroke = color; wires.append(p);
    const n = p.getTotalLength(); p.style.strokeDasharray = n;
    move(p, [{ strokeDashoffset: n }, { strokeDashoffset: 0 }], at, 0.6, "ease-in-out");
  };
  C.files.forEach((_, i) => light(i, "blue", 12.5 + i * 0.16, 13.6 + i * 0.12));
  const BOX = [[880, 246, 930, 326], [880, 606, 930, 118], [880, 752, 930, 118], [880, 898, 930, 118]], FROM = [[0, 2], [3], [4], [5]];
  C.cards.forEach((c, i) => {
    const [x, top, w, h] = BOX[i], at = [14.2, 16.4, 16.7, 17][i];
    const lines = c.lines.map(([tag, say, from], k) => i
      ? `<div class="from" style="font-size:24px;margin-top:8px;display:flex;justify-content:space-between"><span style="color:var(--ink);font-weight:500">${say}</span><span>${from}</span></div>`
      : `<div class="line"><div class="say" style="margin-top:20px;font-size:32px"><u class="${k ? "n" : "o"}">${tag}</u>${say}</div><div class="from" style="margin-left:${zh ? 58 : 78}px;font-size:24px">${from}</div></div>`).join("");
    const card = enter(add(map, `card ${i ? "" : "main"}`, `left:${x}px;top:${top}px;width:${w}px;height:${h}px;${i ? "padding:16px 26px" : "padding:28px 32px"}`, `<h3 style="${i ? "font-size:27px" : "font-size:40px"}">${c.name}<small>${c.kind}</small></h3>${lines}`), at);
    card.querySelectorAll(".line").forEach((l, k) => enter(l, at + 0.5 + k * 0.7));
    FROM[i].forEach((f, k) => {
      const y0 = TOP + 66 + 14 + 36 + f * 72 + 2, y1 = i ? top + h / 2 : top + 128 + k * 104, x0 = 672, bend = 776;
      wire(`M${x0} ${y0}C${bend} ${y0} ${bend} ${y1} ${x} ${y1}`, i ? "#9fb0c3" : k ? "#14804a" : "#1f5fd0", at + 0.2 + k * 0.7);
      light(f, i ? "blue" : k ? "amber" : "blue", at + 0.1 + k * 0.7, 20);
    });
  });

  // 20-27: the same question, answered from both files
  head(C.heads.again, 20, 27);
  const second = scene(20, 27), chat2 = talk(second);
  enter(chat2, 20, 0, 0.3);
  add(chat2, "tag blue", "position:absolute;right:24px;top:9px", C.withMap);
  add(chat2, "me", "top:92px", C.question);
  enter(add(chat2, "step", `top:${y}px`, `<span class="dot"></span>${C.searched}<span class="tag blue" style="font-size:22px;padding:4px 14px">${C.found}</span>`), 20.5);
  light(0, "blue", 20.8, 27); light(2, "blue", 21.1, 27);
  const half = `width:498px;height:176px;top:${y + 58}px;`;
  paper(chat2, half + "left:36px", C.policy, C.policyText, `<span class="tag grey" style="font-size:20px;padding:3px 12px">${C.old}</span>`, 20.8);
  paper(chat2, half + "right:36px;border-color:#9fd6b8", C.minutes, C.minutesText, `<span class="tag green" style="font-size:20px;padding:3px 12px">${C.now}</span>`, 21.1);
  const good = enter(add(chat2, "answer good", `top:${y + 262}px`, `<strong>${C.three}</strong><p>${C.threeMore}</p><p style="color:var(--green);font-weight:650;font-size:24px">${C.sources}${zh ? "：" : ": "}${C.minutes}${zh ? "；" : "; "}${C.policy}</p>`), 22);
  pop(add(good, "verdict green", "", `✓ ${C.right}`), 22.7);

  // 27-33: what else
  head(C.heads.more, 27, 33);
  const more = scene(27, 33);
  const tiles = C.tiles.map(([a, b], i) => enter(add(more, "tile", `left:${110 + (i % 2) * 870}px;top:${230 + (i >> 1) * 396}px`, `<h3>${a}</h3><p>${b}</p>`), 27.3 + i * 0.6));
  const at = (i) => 27.5 + i * 0.6;
  const chips = add(tiles[0], "chips");
  C.kinds.forEach((k, i) => enter(add(chips, "chip", "", k), at(0) + i * 0.08, 10, 0.3));
  const list = (tile, rows, colors, start) => { const l = add(tile, "lines"); rows.forEach(([a, b], i) => enter(add(l, "", "", `<span>${a}</span><span class="tag ${colors[i]}">${b}</span>`), start + i * 0.15, 10, 0.3)); };
  list(tiles[1], C.versions, ["grey", "green", "grey"], at(1));
  enter(add(tiles[2], "sheet", "left:38px;top:166px;width:368px", C.join[0]), at(2), 10); enter(add(tiles[2], "sheet", "right:38px;top:166px;width:368px", C.join[1]), at(2) + 0.12, 10);
  enter(add(tiles[2], "total", "", `<span>${C.join[2]}</span><span>${C.join[3]}</span>`), at(2) + 0.5, -14);
  list(tiles[3], C.rules, ["blue", "blue", "red"], at(3));

  // 33-37: the measurement
  head(C.heads.proof, 33, 37, C.bench);
  const proof = scene(33, 37), SHARE = [[1, 865 / 1053], [1, 2.76 / 3.12], [0.56, 0.598]];
  C.bars.forEach(([name, a, b, change], i) => {
    const [, big, unit] = change.match(/^(\S+)\s*(.*)$/), m = enter(add(proof, "metric", `left:${110 + i * 580}px;top:300px`, `<h3>${name}</h3><strong>${big}<small>${unit}</small></strong>`), 33.1 + i * 0.1);
    [a, b].forEach((value, k) => {
      const l = add(m, "lane", `top:${272 + k * 126}px`, `<p style="color:${k ? "var(--blue)" : "var(--soft)"}"><span>${C.lanes[k]}</span><span style="color:var(--ink)">${value}</span></p><div style="width:${SHARE[i][k] * 100}%;background:${k ? "var(--blue)" : "#a9b5c2"}"></div>`);
      wipe(l.querySelector("div"), 33.4 + i * 0.1 + k * 0.15, 0.5);
    });
  });

  // 37-40: name and first command
  const end = add(stage, "abs", "inset:0;text-align:center");
  enter(add(end, "abs", "left:0;right:0;top:190px;display:flex;align-items:center;justify-content:center;gap:30px", `${LOGO(150)}<span class="name" style="font-size:116px">DeepOntology</span>`), 37.1);
  enter(add(end, "abs", `left:0;right:0;top:400px;font-size:${zh ? 68 : 60}px;font-weight:700`, C.heads.end), 37.4);
  const cmd = enter(add(end, "cmd", "left:50%;top:556px", "$ deepontology demo"), 37.7); cmd.style.marginLeft = `${-cmd.offsetWidth / 2}px`;
  enter(add(end, "abs", "left:0;right:0;top:730px;font-size:32px;font-weight:550;color:var(--soft);line-height:1.7", `${C.works}<br>${C.open}`), 38);
}

// ---------------------------------------------------------------- README: what it does, in three steps
function hero() {
  const X = [28, 392, 856], W = [330, 430, 396], c = C.cards;
  const col = C.steps.map(([a, b], i) => add(stage, `part ${i === 1 ? "main" : ""}`, `left:${X[i]}px;width:${W[i]}px`, `<h2><span>${i + 1}</span>${a}</h2><p>${b}</p>`));
  const body = col.map((k) => { const b = add(k, "abs", "inset:0"); leave(b, 9.65, 0.3); return b; });
  C.files.slice(0, 7).forEach((f, i) => { const k = f.split(".").pop(); const r = add(col[0], "file", `top:${112 + i * 62}px`, `<span class="ico ${k}">${k.toUpperCase()}</span>${f.replace(/(-18)?\.\w+$/, "").replace("06-18", "06").replace(" (current)", "")}`); const l = add(body[0], "scan", `top:${108 + i * 62}px`); move(l, [{ opacity: 0 }, { opacity: 1 }], 0.3 + i * 0.12, 0.25); if (i && i !== 2) leave(l, 1.6 + i * 0.1); r.style.zIndex = 1; });
  const main = enter(add(body[1], "fact on", "top:112px;height:212px", `<h3>${c[0].name}</h3>`), 1.4);
  [[C.old, "grey", C.short[0], C.policy], [C.now, "green", C.short[1], C.minutes]].forEach(([tag, color, say, from], k) => enter(add(main, "abs", `left:20px;top:${62 + k * 72}px;white-space:nowrap`, `<span class="tag ${color}">${tag}</span> <b style="font-size:${zh ? 22 : 19}px">${say}</b><small>${from}</small>`), 1.8 + k * 0.6));
  [c[1], c[2], c[3]].forEach((f, k) => enter(add(body[1], "fact", `top:${338 + k * 74}px;height:62px`, `<h3>${f.name}<span class="tag blue">${f.kind}</span></h3>`), 3 + k * 0.25));
  enter(add(body[2], "said", "top:112px", C.question), 4.2);
  const a = enter(add(body[2], "answer good", `left:20px;right:20px;top:226px;height:322px;padding:22px 24px`, `<strong>${C.three}</strong><p>${C.threeMore}</p>`), 5.2);
  enter(add(a, "abs", "left:24px;right:24px;bottom:20px;font-size:20px;line-height:1.55;font-weight:600;color:var(--green)", `${C.sources}<br>1. ${C.minutes}<br>2. ${C.policy}`), 5.9);
  [0, 1].forEach((i) => enter(add(stage, "arrow", `left:${X[i + 1] - 34}px`, `<svg width="34" height="34" viewBox="0 0 34 34"><path d="M5 17h21M18 8l9 9-9 9" fill="none" stroke="#1f5fd0" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>`), -2));
}

// ---------------------------------------------------------------- social preview
function sources(parent, a, b) {
  paper(parent, "top:122px", C.policy, C.policyText, `<span class="tag grey">${C.old}</span>`, a);
  paper(parent, "top:252px;border-color:#9fd6b8", C.minutes, C.minutesText, `<span class="tag green">${C.now}</span>`, b);
}

function social() {
  add(stage, "abs", "left:70px;top:70px;display:flex;align-items:center;gap:18px", `${LOGO(76)}<span class="name" style="font-size:54px;letter-spacing:-1px">DeepOntology</span>`);
  add(stage, "abs", "left:70px;top:210px;font-size:58px;line-height:1.16;font-weight:800;letter-spacing:-1.5px;white-space:nowrap", C.social.join("<br>"));
  add(stage, "abs", "left:72px;top:392px;width:500px;font-size:29px;line-height:1.42;font-weight:500;color:var(--soft)", C.socialSub);
  const c = add(stage, "col right", "right:56px;top:74px;width:560px", `<span class="tag blue">${C.withMap}</span>`);
  add(c, "step", "", `<span class="dot"></span>${C.found}`);
  sources(c, -2, -2);
  add(add(c, "answer good", "", `<strong>${C.three}</strong>`), "verdict green", "", `✓ ${C.right}`);
}

await Promise.all([400, 500, 550, 600, 650, 700, 750, 800].flatMap((w) => ["Archivo Variable", "Noto Sans SC"].map((f) => document.fonts.load(`${w} 20px "${f}"`, JSON.stringify(C) + "DeepOntology$✓"))));
({ film, poster: film, hero, social })[mode]();
if (mode === "poster") add(stage, "abs", "inset:0;background:rgba(20,32,46,.28);display:flex;align-items:center;justify-content:center", `<svg width="220" height="220" viewBox="0 0 100 100"><circle cx="50" cy="50" r="48" fill="#1f5fd0"/><path d="M40 30 72 50 40 70z" fill="#fff"/></svg>`);
// The README animation opens on the finished picture, so that a still of it explains itself.
const START = { hero: 6.6 }[mode] || 0;
window.seek = (t) => { t = (t + START) % LENGTH; for (const a of all) a.currentTime = t * 1000; };
window.film = { LENGTH };
seek(0);
if (!query.has("still")) { const from = performance.now(); (function tick() { seek(((performance.now() - from) / 1000) % LENGTH); requestAnimationFrame(tick); })(); }
