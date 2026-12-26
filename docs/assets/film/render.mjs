// Render the README pictures of this folder. Needs Node 20+, Chromium, and once:
//   npm i --no-save playwright-core ffmpeg-static @fontsource/ibm-plex-sans @fontsource/ibm-plex-mono @fontsource/noto-sans-sc
//   node render.mjs hero|film|social en|zh OUTPUT [--at 1.5,8]
// CHROME points to a Chromium executable. --at writes single PNG frames instead of the whole thing.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { chromium } from "playwright-core";
import ffmpeg from "ffmpeg-static";

const here = dirname(fileURLToPath(import.meta.url));
const [mode, lang, output, flag, times] = process.argv.slice(2);
const FPS = { hero: 20, film: 30, social: 1 }[mode];
const size = { hero: [1200, 560], film: [1920, 1080], social: [1280, 640] }[mode];

let modules = here;
while (!existsSync(join(modules, "node_modules"))) modules = dirname(modules);
const fonts = [
  ["ibm-plex-sans", ["latin-400", "latin-600", "latin-700"]],
  ["ibm-plex-mono", ["latin-400"]],
  ["noto-sans-sc", ["400", "600", "700"]],
].flatMap(([name, files]) => files.map((f) => join(modules, "node_modules/@fontsource", name, `${f}.css`)));

async function open(browser) {
  const page = await browser.newPage({ viewport: { width: size[0], height: size[1] } });
  await page.goto(`${pathToFileURL(join(here, "index.html"))}?mode=${mode}&lang=${lang}&still`);
  for (const file of fonts) {
    const css = readFileSync(file, "utf8").replaceAll("url(./", `url(${pathToFileURL(dirname(file))}/`);
    await page.addStyleTag({ content: css });
  }
  // Canvas text does not load web fonts by itself: ask for every character in every weight.
  await page.evaluate(async () => {
    const text = await Promise.all(["scene.js", "film.js", "data.js"].map((f) => [...document.scripts].find((s) => s.src.endsWith(f)).src));
    const words = JSON.stringify([HERO, FILM, SOURCES, MAP.nodes.map((n) => n.zh + n.en), MAP.folders]) + "DeepOntology$0123456789−→…·";
    for (const w of [400, 600, 700]) for (const f of ["IBM Plex Sans", "Noto Sans SC"]) await document.fonts.load(`${w} 20px "${f}"`, words + text.length);
    await document.fonts.load('400 20px "IBM Plex Mono"', words);
  });
  return page;
}
const shot = (page, t, type) => page.evaluate(([t, type]) => {
  seek(t);
  return document.querySelector("canvas").toDataURL(type, 0.97).split(",")[1];
}, [t, type]).then((data) => Buffer.from(data, "base64"));

const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--allow-file-access-from-files"] });
if (flag === "--at" || mode === "social") {
  const page = await open(browser);
  for (const t of (times || "0").split(",")) {
    writeFileSync(times ? `${output}-${t}.png` : output, await shot(page, Number(t), "image/png"));
  }
  await browser.close();
  process.exit(0);
}

const work = mkdtempSync(join(tmpdir(), "film-"));
const total = Math.round({ hero: 14, film: 32 }[mode] * FPS);
const PAGES = 6;
await Promise.all(Array.from({ length: PAGES }, async (_, k) => {
  const page = await open(browser);
  for (let i = k; i < total; i += PAGES) {
    writeFileSync(join(work, `${String(i).padStart(5, "0")}.png`), await shot(page, i / FPS, "image/png"));
  }
}));
await browser.close();
const input = ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", join(work, "%05d.png")];
const encode = {
  hero: ["-filter_complex", "split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", "-loop", "0"],
  film: ["-c:v", "libx264", "-preset", "slow", "-crf", "22", "-vf", "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
}[mode];
const [code] = await once(spawn(ffmpeg, [...input, ...encode, resolve(output)], { stdio: "inherit" }), "exit");
rmSync(work, { recursive: true });
process.exit(code);
