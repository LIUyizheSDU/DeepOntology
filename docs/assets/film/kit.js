// Small helpers shared by the picture and the type. No state: everything is a function of time.
export const query = new URLSearchParams(location.search);
export const LANG = query.get("lang") === "zh" ? "zh" : "en";
export const MODE = query.get("mode") || "film";
export const [W, H] = { film: [1920, 1080], hero: [1280, 640], map: [960, 420], social: [1280, 640] }[MODE];
export const S = H / 1080; // the film is laid out for a height of 1080
export const WIDE = W / S; // width in the same units: 1920 for the film, 2160 for the hero

export const INK = "#070b12", PAPER = "#f4eddf", AMBER = "#ffb42e", BLUE = "#2f7cff", HOT = "#ff4b1f", WHITE = "#ffffff", SOFT = "#93a4b8";

export const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const part = (t, from, to) => clamp((t - from) / (to - from));
export const mix = (a, b, v) => a + (b - a) * v;
export const smooth = (v) => v * v * (3 - 2 * v);
export const expoOut = (v) => (v >= 1 ? 1 : 1 - 2 ** (-10 * v));
export const expoIn = (v) => (v <= 0 ? 0 : 2 ** (10 * v - 10));
export const backOut = (v, s = 1.9) => 1 + (s + 1) * (v - 1) ** 3 + s * (v - 1) ** 2;
export const noise = (i) => { const s = Math.sin(i * 127.1 + 11.7) * 43758.5453; return s - Math.floor(s); };

/** Smooth curve through key frames [[time, {name: value}], ...] with continuous speed. */
export function track(keys, t) {
  const n = keys.length;
  if (t <= keys[0][0]) return keys[0][1];
  if (t >= keys[n - 1][0]) return keys[n - 1][1];
  const i = keys.findIndex((k, j) => t < keys[j + 1][0]);
  const [t0, a] = keys[i], [t1, b] = keys[i + 1], d = t1 - t0, u = (t - t0) / d;
  const slope = (j, name) => (j <= 0 || j >= n - 1 || keys[j][1].stop ? 0
    : (keys[j + 1][1][name] - keys[j - 1][1][name]) / (keys[j + 1][0] - keys[j - 1][0]));
  const value = {};
  for (const name of Object.keys(a)) {
    if (name === "stop") continue;
    const u2 = u * u, u3 = u2 * u;
    value[name] = (2 * u3 - 3 * u2 + 1) * a[name] + (u3 - 2 * u2 + u) * d * slope(i, name)
      + (-2 * u3 + 3 * u2) * b[name] + (u3 - u2) * d * slope(i + 1, name);
  }
  return value;
}
