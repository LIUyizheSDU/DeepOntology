// The 32 second film and the social preview, built from the same stage as the hero.
"use strict";
const FILM = {
  en: {
    tag: "Turn a folder of office files into a map your agent can query",
    one: ["Your agent opens a folder it has never seen.", "25 files. Two purchasing policies. Which rule is current?"],
    two: ["DeepOntology reads it once and draws the map.", "Every statement is tied to the exact sentence it came from."],
    ask: "emergency purchase paperwork deadline",
    three: "Now the agent asks the map, not the folder.",
    answer: "3 working days", since: "since 1 July 2025", note: "The policy still says 5. The map shows both, with their sources.",
    facts: "Same agent, same files, same 79 tasks. One group could ask the map.",
    bars: [["Time per task", "−17.8%", "1,053 s → 865 s", "95% interval −25.7 … −9.6"],
      ["Tokens per task", "−11.5%", "3.12 M → 2.76 M", "95% interval −21.6 … −0.6"],
      ["Pass rate", "+3.8 pt", "56.0% → 59.8%", "95% interval −0.3 … +7.8, includes zero"]],
    small: "Workspace-Bench, 316 sessions, one workspace, one model, tasks already used during development. Limits and raw data: README and bench/.",
    end: ["One SQLite file on your machine. Four read-only MCP tools.", "No API key needed for the demo."],
    demo: "Demo map: a fictional company, labels translated from Chinese",
  },
  zh: {
    tag: "把一堆办公文件，变成 agent 能查询的地图",
    one: ["agent 打开一个从没见过的文件夹。", "25 份文件，两版采购制度，到底以哪条规定为准？"],
    two: ["DeepOntology 通读一遍，画出地图。", "每一条知识，都连着原文里的那句话。"],
    ask: "紧急采购 补单 期限",
    three: "现在，agent 先问地图，不用翻文件夹。",
    answer: "3 个工作日", since: "2025 年 7 月 1 日起", note: "制度里写的还是 5 天。两种说法和出处，地图都会给出。",
    facts: "同一个 agent、同样的文件、同样 79 道题，其中一组可以问地图。",
    bars: [["每题用时", "−17.8%", "1,053 秒 → 865 秒", "95% 区间 −25.7 到 −9.6"],
      ["每题 token", "−11.5%", "312 万 → 276 万", "95% 区间 −21.6 到 −0.6"],
      ["通过率", "+3.8", "56.0% → 59.8%（百分点）", "95% 区间 −0.3 到 +7.8，包含 0"]],
    small: "Workspace-Bench，316 次会话，一个工作区、一个模型，题目在开发时用过。局限和原始数据见 README 与 bench/。",
    end: ["一个本机的 SQLite 文件，四个只读的 MCP 工具。", "打开自带示例不需要密钥。"],
    demo: "示例图谱：一家虚构的公司",
  },
}[LANG];

function film(t) {
  backdrop();
  const during = (a, b) => smooth(part(t, a, a + 0.5)) * (1 - smooth(part(t, b - 0.4, b)));
  // One camera move for the whole stage part: from the flat logo to the open map.
  const open = smooth(part(t, 2.2, 4.0)), gone = smooth(part(t, 21.6, 22.4));
  const turn = Math.PI / 4 + 0.30 * Math.sin(Math.max(0, t - 4) * 0.16) * open;
  if (t > 2 && gone < 1) {
    c.save();
    look(mix(960, 1330, open), mix(560, 540, open), mix(130, 405, open), turn, 0.56, mix(0.5, 0.47, open));
    c.globalAlpha = 1;
    stage({ plates: smooth(part(t, 2.0, 2.8)), files: part(t, 3.8, 6.4), build: part(t, 7.6, 12.6), focus: smooth(part(t, 16.0, 16.8)), pulse: t - 16.0 });
    c.restore();
  }
  const intro = during(0.2, 2.6);
  mark(560, 392, 190, intro);
  say("DeepOntology", 780, 520, 104, WHITE, { weight: 700, alpha: intro });
  say(FILM.tag, 960, 690, EN ? 40 : 44, "#c9d6e2", { align: "center", alpha: intro });

  const one = during(4.2, 7.6), two = during(7.8, 13.4);
  for (const [lines, alpha] of [[FILM.one, one], [FILM.two, two]]) {
    say(lines[0], 90, 110, 44, WHITE, { weight: 600, alpha });
    say(lines[1], 90, 164, 32, "#c9d6e2", { alpha });
  }
  counters(90, 930, 210, 88, part(t, 7.6, 12.6), two);
  say(FILM.demo, 1830, 1030, 22, SOFT, { align: "right", alpha: during(4.2, 22.0) });

  const three = during(13.8, 22.0);
  if (three) {
    say(FILM.three, 90, 110, 44, WHITE, { weight: 600, alpha: three });
    c.save();
    c.globalAlpha = three;
    c.fillStyle = "#060d15";
    c.strokeStyle = "#2c3f52";
    c.lineWidth = 2;
    c.beginPath(); c.roundRect(90, 176, 640, 148, 8); c.fill(); c.stroke();
    c.restore();
    say("$ deepontology search", 118, 232, 29, BLUE, { family: MONO, alpha: three });
    const typed = `"${FILM.ask}"`.slice(0, Math.round((FILM.ask.length + 2) * part(t, 14.6, 15.8)));
    say(typed, 118, 284, EN ? 25 : 30, WHITE, { family: MONO, alpha: three });
    card(0, 90, 372, 500, 1.72, part(t, 17.2, 18) * three);
    card(1, 90, 572, 560, 1.72, part(t, 17.8, 18.6) * three);
    const answer = three * smooth(part(t, 18.8, 19.4));
    say(FILM.answer, 90, 858, 84, OCHRE, { weight: 700, alpha: answer });
    say(FILM.since, 90, 916, 38, WHITE, { weight: 600, alpha: answer });
    say(FILM.note, 90, 972, EN ? 29 : 32, "#c9d6e2", { alpha: answer });
  }

  const facts = during(22.3, 28.2);
  if (facts) {
    say(FILM.facts, 140, 250, 44, WHITE, { weight: 600, alpha: facts });
    FILM.bars.forEach(([name, change, values, interval], i) => {
      const alpha = facts * smooth(part(t, 22.9 + i * 0.45, 23.5 + i * 0.45)), y = 420 + i * 170, solid = i < 2;
      say(name, 140, y, 36, SOFT, { alpha });
      say(change, 520, y + 10, 92, solid ? OCHRE : "#c9d6e2", { weight: 700, alpha });
      say(values, 1000, y - 14, 38, WHITE, { weight: 600, alpha });
      say(interval, 1000, y + 32, 28, SOFT, { alpha });
      c.save();
      c.globalAlpha = 0.5 * alpha; c.fillStyle = "#2c3f52"; c.fillRect(140, y + 68, 1640, 1.5);
      c.restore();
    });
    say(FILM.small, 140, 940, EN ? 24 : 26, SOFT, { alpha: facts });
  }

  const end = smooth(part(t, 28.4, 29));
  if (end) {
    mark(560, 260, 170, end);
    say("DeepOntology", 760, 376, 100, WHITE, { weight: 700, alpha: end });
    FILM.end.forEach((line, i) => say(line, 960, 540 + i * 56, 38, "#c9d6e2", { align: "center", alpha: end }));
    say("$ deepontology demo", 960, 760, 56, OCHRE, { align: "center", family: MONO, alpha: end * smooth(part(t, 29.2, 29.8)) });
  }
}

function social() {
  backdrop();
  look(905, 320, 262, Math.PI / 4, 0.6, 0.47);
  stage({ plates: 1, files: 1, build: 1, focus: 0, pulse: 0 });
  mark(60, 176, 84);
  say("DeepOntology", 60, 330, 60, WHITE, { weight: 700 });
  HERO.line.forEach((line, i) => say(line, 60, 390 + i * 38, 28, "#c9d6e2"));
  say(EN ? "MCP server · CLI · local SQLite" : "MCP 服务 · 命令行 · 本机 SQLite", 60, 500, 22, OCHRE, { weight: 600 });
}

SCENES.film = [32, film];
SCENES.social = [0, social];
window.LENGTH = SCENES[MODE][0];
window.seek = (t) => SCENES[MODE][1](t);
document.fonts.ready.then(() => {
  if (query.has("still")) return;
  const begin = performance.now();
  const step = (now) => { seek(LENGTH ? ((now - begin) / 1000) % LENGTH : 0); requestAnimationFrame(step); };
  requestAnimationFrame(step);
});
