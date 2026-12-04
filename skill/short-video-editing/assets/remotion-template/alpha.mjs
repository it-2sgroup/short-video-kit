// Render ProRes 4444 alpha overlay/caption clips (and optional Storyboard stills) using a persistent Webpack bundle cache
// and GPU-accelerated ANGLE (with automatic software ANGLE fallback), enabling ~4-5s hot single-overlay re-renders for CapCut.
//
//   node alpha.mjs tasks.json
//
// Run from the render project's folder (`<job>/render`).
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, renderStill, selectComposition } from "@remotion/renderer";

const [specPath] = process.argv.slice(2);
if (!specPath) {
  console.error("usage: node alpha.mjs tasks.json");
  process.exit(2);
}

const spec = JSON.parse(fs.readFileSync(specPath, "utf8"));
const tasks = spec.tasks ?? [];
const stills = spec.stills ?? [];
if (!tasks.length && !stills.length) {
  process.exit(0);
}

const cpuCount = os.cpus()?.length ?? 4;
const concurrency = Math.min(6, Math.max(2, Math.floor(cpuCount / 2)));

function collectStrings(val, out) {
  if (typeof val === "string") {
    out.add(val);
  } else if (Array.isArray(val)) {
    for (const item of val) collectStrings(item, out);
  } else if (val && typeof val === "object") {
    for (const v of Object.values(val)) collectStrings(v, out);
  }
}

function srcTreeSig(srcDir) {
  const entries = [];
  function walk(dir) {
    if (!fs.existsSync(dir)) return;
    for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, ent.name);
      if (ent.isDirectory()) {
        walk(full);
      } else if (ent.isFile()) {
        const st = fs.statSync(full);
        entries.push(`${path.relative(srcDir, full)}:${st.size}:${Math.floor(st.mtimeMs)}`);
      }
    }
  }
  walk(srcDir);
  entries.sort();
  return crypto.createHash("sha256").update(entries.join("|")).digest("hex").slice(0, 20);
}

function syncPublicAssets(publicSrc, targetPublicDir, refs, includeAllScenes) {
  if (!fs.existsSync(publicSrc)) return;
  const skipMedia = new Set([".mp4", ".mov", ".m4v", ".mkv", ".wav", ".mp3", ".m4a", ".aac", ".flac"]);

  function walk(sDir, dDir, relPrefix = "") {
    fs.mkdirSync(dDir, { recursive: true });
    for (const ent of fs.readdirSync(sDir, { withFileTypes: true })) {
      const sPath = path.join(sDir, ent.name);
      const dPath = path.join(dDir, ent.name);
      const rel = relPrefix ? `${relPrefix}/${ent.name}` : ent.name;
      if (ent.isDirectory()) {
        // Never copy `.wav` / `audio/` / `sfx/` into an alpha/still bundle
        if (ent.name === "audio" || ent.name === "sfx") continue;
        walk(sPath, dPath, rel);
      } else if (ent.isFile()) {
        const ext = path.extname(ent.name).toLowerCase();
        const stem = path.basename(ent.name, path.extname(ent.name));
        if (skipMedia.has(ext)) {
          const needed = (includeAllScenes && ext === ".mp4") || refs.has(stem) || refs.has(ent.name) || refs.has(rel);
          if (!needed) continue;
        }
        if (fs.existsSync(dPath)) continue;
        try {
          fs.linkSync(sPath, dPath);
        } catch {
          fs.copyFileSync(sPath, dPath);
        }
      }
    }
  }

  walk(publicSrc, targetPublicDir);
}

async function ensureCachedBundle() {
  const refs = new Set();
  for (const t of tasks) {
    if (t.props?.overlaysOnly !== "captions") {
      collectStrings(t.props?.overlays, refs);
    }
  }
  for (const st of stills) {
    collectStrings(st.clips ?? [], refs);
    collectStrings(st.props?.overlays, refs);
  }

  const cacheRoot = path.resolve("out/capcut_alpha/.bundle_cache");
  const sigFile = path.join(cacheRoot, ".svk_bundle_sig");
  const wantSig = srcTreeSig(path.resolve("src"));
  const publicSrc = path.resolve("public");

  const hasBundle =
    fs.existsSync(path.join(cacheRoot, "index.html")) &&
    fs.existsSync(sigFile) &&
    fs.readFileSync(sigFile, "utf8").trim() === wantSig;

  if (!hasBundle) {
    const stagePub = fs.mkdtempSync(path.join(os.tmpdir(), "svk-alpha-pub-"));
    try {
      syncPublicAssets(publicSrc, stagePub, refs, false);
      fs.rmSync(cacheRoot, { recursive: true, force: true });
      await bundle({
        entryPoint: path.resolve("src/index.ts"),
        outDir: cacheRoot,
        publicDir: stagePub,
      });
      fs.writeFileSync(sigFile, wantSig, "utf8");
    } finally {
      fs.rmSync(stagePub, { recursive: true, force: true });
    }
  } else {
    // Incrementally hardlink any newly referenced clip/asset right into `cacheRoot/public` in <1ms without re-bundling
    syncPublicAssets(publicSrc, path.join(cacheRoot, "public"), refs, false);
  }
  return cacheRoot;
}

const serveUrl = await ensureCachedBundle();

async function executeAll(glMode) {
  const chromiumOptions = { gl: glMode };
  const browser = await openBrowser("chrome", { chromiumOptions });
  try {
    for (const task of tasks) {
      const t0 = Date.now();
      const composition = await selectComposition({
        serveUrl,
        id: "Short",
        inputProps: task.props,
        puppeteerInstance: browser,
        chromiumOptions,
      });
      const maxFrame = Math.max(0, composition.durationInFrames - 1);
      const f0 = Math.max(0, Math.min(maxFrame, Math.round(task.frameRange?.[0] ?? 0)));
      const f1 = Math.max(f0, Math.min(maxFrame, Math.round(task.frameRange?.[1] ?? maxFrame)));
      fs.mkdirSync(path.dirname(path.resolve(task.out)), { recursive: true });

      const runPass = async (cc) =>
        renderMedia({
          composition,
          serveUrl,
          codec: "prores",
          proResProfile: "4444",
          imageFormat: "png",
          pixelFormat: "yuva444p10le",
          outputLocation: path.resolve(task.out),
          inputProps: task.props,
          frameRange: [f0, f1],
          muted: true,
          overwrite: true,
          puppeteerInstance: browser,
          chromiumOptions,
          concurrency: cc,
          offthreadVideoThreads: 2,
          timeoutInMilliseconds: 180000,
          logLevel: "error",
        });

      try {
        await runPass(concurrency);
      } catch (err) {
        console.warn(`alpha: retrying ${task.id} at concurrency=2 (${glMode}): ${err?.message ?? err}`);
        await runPass(2);
      }
      const sec = ((Date.now() - t0) / 1000).toFixed(2);
      console.log(`alpha: ${task.id} [${f0}..${f1}] (${f1 - f0 + 1}f, gl=${glMode}) -> ${task.out} (${sec}s)`);
    }

    for (const st of stills) {
      const composition = await selectComposition({
        serveUrl,
        id: "Short",
        inputProps: st.props,
        puppeteerInstance: browser,
        chromiumOptions,
      });
      const maxFrame = Math.max(0, composition.durationInFrames - 1);
      const frame = Math.max(0, Math.min(maxFrame, Math.round((st.time ?? 0) * composition.fps)));
      fs.mkdirSync(path.dirname(path.resolve(st.out)), { recursive: true });
      await renderStill({
        composition,
        serveUrl,
        output: path.resolve(st.out),
        frame,
        inputProps: st.props,
        imageFormat: st.out.toLowerCase().endsWith(".png") ? "png" : "jpeg",
        ...(st.out.toLowerCase().endsWith(".png") ? {} : { jpegQuality: 88 }),
        puppeteerInstance: browser,
        chromiumOptions,
        timeoutInMilliseconds: 120000,
        logLevel: "error",
      });
      console.log(`still: ${st.out} @ frame ${frame}`);
    }
  } finally {
    await browser.close({ silent: true });
  }
}

const preferredGl = process.env.SVK_GL ?? "angle";
try {
  await executeAll(preferredGl);
} catch (err) {
  if (preferredGl !== "swangle") {
    console.warn(`alpha: GPU ${preferredGl} failed (${err?.message ?? err}); falling back to swangle`);
    await executeAll("swangle");
  } else {
    throw err;
  }
}
