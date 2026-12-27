// Render many stills of one project from ONE bundle and ONE Chromium session
// (a `remotion still` call per frame re-bundles and re-launches Chrome every time).
//
//   node stills.mjs project.json out/d1 1.0 2.5 12.2        -> out/d1_0001.00.jpg, out/d1_0002.50.jpg, out/d1_0012.20.jpg
//   node stills.mjs project.json out/d1 --every 0.5 --from 0 --to 8        every half second between 0 and 8 s
//   node stills.mjs project.json out/d1 --cuts                              the middle of every scene and 0.1 s after every cut
//   node stills.mjs --html-shot board.html out/overview.jpg [--width 1880]  full-board screenshot of an HTML storyboard sheet
//
// Times are seconds of the video. For a pre-render full-video overview card sheet with labels, run:
//   python scripts/storyboard_overview.py RENDER/v1.json --plan edit-plan.md --out out/overview.jpg
// Run this file from the render project's folder.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { withGl } from "./gl.mjs"; // shader transitions need WebGL: the GPU where it is faster, software when there is none or it fails

const args = process.argv.slice(2);

const flag = (name, dflt) => {
  const i = args.indexOf(name);
  return i >= 0 ? parseFloat(args[i + 1]) : dflt;
};

async function shotHtml(browser, htmlFile, outFile, width) {
  const page = await browser.newPage({ contextId: null });
  try {
    await page.setViewport({ width, height: 240, deviceScaleFactor: 1 });
    await page.goto({ url: pathToFileURL(path.resolve(htmlFile)).href, timeout: 60000 });
    const height = await page.evaluate(async () => {
      if (document.fonts?.ready) await document.fonts.ready;
      const imgs = [...document.images];
      await Promise.all(
        imgs.map((im) =>
          im.complete
            ? Promise.resolve()
            : new Promise((resolve) => {
                im.onload = im.onerror = () => resolve();
              }),
        ),
      );
      const board = document.getElementById("board");
      const rectH = board ? Math.ceil(board.getBoundingClientRect().height) : 0;
      return Math.max(100, rectH || document.documentElement.scrollHeight);
    });
    const isPng = outFile.toLowerCase().endsWith(".png");
    const shot = await page._client().send("Page.captureScreenshot", {
      format: isPng ? "png" : "jpeg",
      ...(isPng ? {} : { quality: 91 }),
      captureBeyondViewport: true,
      clip: { x: 0, y: 0, width, height, scale: 1 },
    });
    const b64 = shot?.data ?? shot?.value?.data;
    if (!b64) throw new Error("Page.captureScreenshot returned no image data");
    fs.mkdirSync(path.dirname(path.resolve(outFile)), { recursive: true });
    fs.writeFileSync(outFile, Buffer.from(b64, "base64"));
    console.log(`sheet: ${outFile} (${width}x${height})`);
  } finally {
    await page.close();
  }
}

if (args[0] === "--html-shot") {
  const [, htmlFile, outFile] = args;
  if (!htmlFile || !outFile) {
    console.error("usage: node stills.mjs --html-shot board.html out/overview.jpg [--width 1880]");
    process.exit(2);
  }
  const width = Math.max(400, Math.round(flag("--width", 1880)));
  await withGl(async (gl) => {
    const browser = await openBrowser("chrome", { chromiumOptions: { gl } });
    try {
      await shotHtml(browser, htmlFile, outFile, width);
    } finally {
      await browser.close({ silent: true });
    }
  });
  process.exit(0);
}

const [project, prefix] = args;
if (!project || !prefix) {
  console.error("usage: node stills.mjs project.json out/prefix [seconds ...] [--every S --from A --to B] [--cuts]");
  process.exit(2);
}
const props = JSON.parse(fs.readFileSync(project, "utf8"));

// bare numbers are seconds; the number after --every/--from/--to belongs to that flag, not to the list
const valued = new Set(["--every", "--from", "--to"]);
let times = args.slice(2).filter((a, i, all) => /^\d+(\.\d+)?$/.test(a) && !valued.has(all[i - 1])).map(Number);
const every = flag("--every", 0);
if (every > 0) {
  for (let t = flag("--from", 0); t <= flag("--to", props.duration ?? 60) + 1e-6; t += every) times.push(+t.toFixed(3));
}
if (args.includes("--cuts")) {
  // from the project's own scene table: just after each cut and the middle of each scene
  for (const s of props.scenes ?? []) {
    times.push(+(s.start + 0.1).toFixed(3), +(s.start + Math.max(0.2, (s.end - s.start) / 2)).toFixed(3));
  }
}
times = [...new Set(times)].sort((a, b) => a - b);
if (!times.length) {
  console.error("no times: give seconds, --every, or --cuts");
  process.exit(2);
}

// `bundle()` without `outDir` copies the whole `public/` folder (proxies: 1-4 GB) into the system Temp folder on every
// call and never removes it: 44 calls filled 99 GB of drive C:. So the bundle lives in the render project
// (`out/.stills_bundle`), is rebuilt only when `src/` changes, and `public/` is hard-linked into it (no copy, no disk).
function srcSig(dir) {
  const rows = [];
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.isFile()) rows.push(`${path.relative(dir, p)}:${fs.statSync(p).size}:${Math.floor(fs.statSync(p).mtimeMs)}`);
    }
  };
  walk(dir);
  return crypto.createHash("sha256").update(rows.sort().join("|")).digest("hex").slice(0, 20);
}

function linkTree(from, to) {
  fs.mkdirSync(to, { recursive: true });
  for (const e of fs.readdirSync(from, { withFileTypes: true })) {
    const s = path.join(from, e.name);
    const d = path.join(to, e.name);
    if (e.isDirectory()) linkTree(s, d);
    else if (e.isFile() && !fs.existsSync(d)) {
      try {
        fs.linkSync(s, d);
      } catch {
        fs.copyFileSync(s, d); // another drive: a copy is the only way
      }
    }
  }
}

async function cachedBundle() {
  const root = path.resolve("out/.stills_bundle");
  const sigFile = path.join(root, ".svk_sig");
  const sig = srcSig(path.resolve("src"));
  const fresh = fs.existsSync(path.join(root, "index.html")) && fs.existsSync(sigFile) && fs.readFileSync(sigFile, "utf8").trim() === sig;
  if (!fresh) {
    fs.rmSync(root, { recursive: true, force: true });
    const emptyPublic = fs.mkdtempSync(path.join(path.resolve("out"), ".nopublic-"));
    try {
      await bundle({ entryPoint: path.resolve("src/index.ts"), outDir: root, publicDir: emptyPublic });
    } finally {
      fs.rmSync(emptyPublic, { recursive: true, force: true });
    }
    fs.writeFileSync(sigFile, sig, "utf8");
  }
  if (fs.existsSync("public")) linkTree(path.resolve("public"), path.join(root, "public"));
  return root;
}

fs.mkdirSync(path.resolve("out"), { recursive: true });
const serveUrl = await cachedBundle();
await withGl(async (gl) => {
  const chromiumOptions = { gl };
  const browser = await openBrowser("chrome", { chromiumOptions });
  try {
    const composition = await selectComposition({
      serveUrl,
      id: "Short",
      inputProps: props,
      puppeteerInstance: browser,
      chromiumOptions,
    });
    fs.mkdirSync(path.dirname(prefix), { recursive: true });
    for (const t of times) {
      const frame = Math.min(composition.durationInFrames - 1, Math.max(0, Math.round(t * composition.fps)));
      await renderStill({
        composition,
        serveUrl,
        output: `${prefix}_${t.toFixed(2).padStart(7, "0")}.jpg`,
        frame,
        inputProps: props,
        imageFormat: "jpeg",
        jpegQuality: 88,
        puppeteerInstance: browser,
        chromiumOptions,
        timeoutInMilliseconds: 120000, // the template fetches its Google Fonts on the first frame
        logLevel: "error",
      });
    }
    console.log(`stills: ${times.length} in ${path.dirname(prefix)}`);
  } finally {
    await browser.close({ silent: true });
  }
});
