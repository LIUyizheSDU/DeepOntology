// Render the README pictures of this folder. Needs Node 20+, Chromium, and once, here or in a parent folder:
//   npm i --no-save playwright-core ffmpeg-static @fontsource-variable/archivo @fontsource/noto-sans-sc
//   node render.mjs film|poster|social en|zh OUTPUT [--at 1.5,8]       film takes the sound from score.py: SCORE=score.wav
//   node render.mjs hero en|zh FOLDER                                  writes frames, webp.py makes the animation
//   node render.mjs watch                                              play it in a browser
// CHROME points to a Chromium executable, PAGES sets how many render at once. --at writes single PNG frames.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { createReadStream, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { dirname, extname, join, normalize, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
let root = here;
while (!existsSync(join(root, "node_modules"))) root = dirname(root);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2" };
const server = createServer((request, response) => {
  const path = normalize(decodeURIComponent(new URL(request.url, "http://x").pathname));
  const file = join(path.startsWith("/node_modules/") ? root : here, path);
  if (!existsSync(file)) { response.writeHead(404).end(); return; }
  response.writeHead(200, { "content-type": TYPES[extname(file)] || "application/octet-stream" });
  createReadStream(file).pipe(response);
}).listen(process.argv[2] === "watch" ? 8123 : 0, "127.0.0.1");
await once(server, "listening");
const site = `http://127.0.0.1:${server.address().port}/index.html`;
const [mode, lang, output, flag, times] = process.argv.slice(2);
if (mode === "watch") { console.log(`${site}?mode=film&lang=en`); await new Promise(() => {}); }

const { chromium } = await import("playwright-core");
const { default: ffmpeg } = await import("ffmpeg-static");
const FPS = { film: 60, hero: 20 }[mode];
const browsers = [];
async function open() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME });
  browsers.push(browser);
  const page = await browser.newPage({ viewport: { film: { width: 1920, height: 1080 }, poster: { width: 1920, height: 1080 }, hero: { width: 1600, height: 600 }, social: { width: 1280, height: 640 } }[mode] });
  page.on("pageerror", (e) => console.error(String(e)));
  page.on("console", (m) => { if (m.type() === "error") console.error(m.text()); });
  await page.goto(`${site}?mode=${mode}&lang=${lang}&still`);
  await page.waitForFunction(() => window.film, null, { timeout: 60000 });
  return page;
}
const shot = async (page, t) => { await page.evaluate((t) => seek(t), t); return page.screenshot(); };

const STILL = { social: "0", poster: "13.3" }[mode];
if (flag === "--at" || STILL) {
  const list = (times || STILL).split(",");
  await Promise.all([0, 1, 2, 3, 4, 5].map(async (k) => {
    if (k >= list.length) return;
    const page = await open();
    for (let i = k; i < list.length; i += 6) writeFileSync(times ? `${output}-${list[i]}.png` : output, await shot(page, Number(list[i])));
  }));
  await Promise.all(browsers.map((b) => b.close()));
  process.exit(0);
}

const work = mode === "hero" ? resolve(output) : mkdtempSync(join(tmpdir(), "film-"));
mkdirSync(work, { recursive: true });
const first = await open(), total = Math.round((await first.evaluate(() => film.LENGTH)) * FPS), PAGES = Number(process.env.PAGES || 6);
await Promise.all(Array.from({ length: PAGES }, async (_, k) => {
  const page = k ? await open() : first;
  for (let i = k; i < total; i += PAGES) writeFileSync(join(work, `${String(i).padStart(5, "0")}.png`), await shot(page, i / FPS));
}));
await Promise.all(browsers.map((b) => b.close()));
if (mode === "hero") process.exit(0);
const sound = process.env.SCORE ? ["-i", process.env.SCORE, "-c:a", "aac", "-b:a", "192k", "-shortest"] : [];
const encode = [...sound, "-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", "26", "-vf", "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-pix_fmt", "yuv420p", "-movflags", "+faststart"];
const [code] = await once(spawn(ffmpeg, ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", join(work, "%05d.png"), ...encode, resolve(output)], { stdio: "inherit" }), "exit");
rmSync(work, { recursive: true });
process.exit(code);
