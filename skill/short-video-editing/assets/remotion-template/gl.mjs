// Which WebGL the headless browser draws with: "angle" = the GPU, "swangle" = software (CPU). Decided once per machine by drawing with both, and kept in
// ~/.config/short-video-kit/hardware.json beside the measurements of scripts/hardware.py. Used by remotion.config.ts, stills.mjs, alpha.mjs, render.mjs.
//
//   node gl.mjs              prints angle or swangle        node gl.mjs --measure    measures again (a new card or driver)
//
// SVK_GL=angle|swangle decides without measuring; SVK_GPU=off means swangle. SVK_BROWSER = another Chromium to measure with.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const store = process.env.SVK_HARDWARE || path.join(os.homedir(), ".config", "short-video-kit", "hardware.json");
const SOFTWARE = /swiftshader|basic render|llvmpipe|softpipe|software/i;

const read = () => {
  try {
    return JSON.parse(fs.readFileSync(store, "utf8")) ?? {};
  } catch {
    return {};
  }
};

export function keepGl(value) {
  try {
    fs.mkdirSync(path.dirname(store), { recursive: true });
    const tmp = `${store}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify({ ...read(), gl: value }, null, 1));
    fs.renameSync(tmp, store);
  } catch (err) {
    console.error(`gl: cannot keep the result (${err.message}); it is measured again next time`);
  }
}

// A page that draws a heavy full-frame shader with WebGL2 and writes what drew it and how long it took.
const PAGE = `<!doctype html><body><script>
const c = document.createElement("canvas"); c.width = 1080; c.height = 1920;
const g = c.getContext("webgl2"); let out = "none";
if (g) {
  const sh = (t, s) => { const x = g.createShader(t); g.shaderSource(x, s); g.compileShader(x); return x; };
  const p = g.createProgram();
  g.attachShader(p, sh(g.VERTEX_SHADER, "#version 300 es\\nvoid main(){vec2 v=vec2(gl_VertexID&1,gl_VertexID>>1)*4.-1.;gl_Position=vec4(v,0,1);}"));
  g.attachShader(p, sh(g.FRAGMENT_SHADER, "#version 300 es\\nprecision highp float;uniform float t;out vec4 o;void main(){vec2 u=gl_FragCoord.xy/1080.;float s=0.;for(int i=0;i<40;i++){u+=.1*sin(u.yx*3.+t+float(i));s+=length(u)*.01;}o=vec4(fract(s),fract(u),1);}"));
  g.linkProgram(p); g.useProgram(p); g.viewport(0, 0, 1080, 1920);
  const px = new Uint8Array(4), draw = (i) => { g.uniform1f(g.getUniformLocation(p, "t"), i); g.drawArrays(g.TRIANGLES, 0, 3); g.readPixels(500, 900, 1, 1, g.RGBA, g.UNSIGNED_BYTE, px); };
  draw(0); const t0 = performance.now(); for (let i = 1; i <= 6; i++) draw(i);
  const ms = Math.round(performance.now() - t0), e = g.getExtension("WEBGL_debug_renderer_info");
  if (px[3] === 255 && !g.getError()) out = ms + "|" + g.getParameter(e ? e.UNMASKED_RENDERER_WEBGL : g.RENDERER);
}
document.body.textContent = "SVK[" + out + "]";
</script></body>`;

// Through Remotion's own launcher, with the flags a render gets. (Its headless shell never answers `--dump-dom` on Windows.)
async function draw(gl, page) {
  const { openBrowser } = await import("@remotion/renderer");
  let browser;
  const work = async () => {
    browser = await openBrowser("chrome", { chromiumOptions: { gl }, browserExecutable: process.env.SVK_BROWSER || null, logLevel: "error" });
    const tab = await browser.newPage({ contextId: null, logLevel: "error", indent: false });
    await tab.goto({ url: pathToFileURL(page).href, timeout: 30000 });
    return tab.evaluate(() => document.body.textContent);
  };
  let timer;
  try {
    const text = await Promise.race([work(), new Promise((_, no) => (timer = setTimeout(() => no(new Error("no answer in 40 s")), 40000)))]);
    const m = /SVK\[(\d+)\|([^\]]*)\]/.exec(text);
    return m ? { ms: Number(m[1]), renderer: m[2] } : { error: "no WebGL2" };
  } catch (err) {
    return { error: err.message };
  } finally {
    clearTimeout(timer);
    await browser?.close({ silent: true }).catch(() => {});
  }
}

export async function measureGl() {
  const { ensureBrowser } = await import("@remotion/renderer");
  if (!process.env.SVK_BROWSER) await ensureBrowser({ logLevel: "error" }); // a first download is not part of the measurement
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "svk-gl-"));
  try {
    const page = path.join(dir, "gl.html");
    fs.writeFileSync(page, PAGE);
    const gpu = await draw("angle", page);
    const soft = SOFTWARE.test(gpu.renderer ?? "");
    const cpu = soft ? {} : await draw("swangle", page);
    if (gpu.error && cpu.error) throw new Error(cpu.error); // the browser itself does not run: that says nothing about the GPU
    const use = gpu.error || soft || cpu.ms <= gpu.ms ? "swangle" : "angle";
    const why = gpu.error ? `the GPU does not draw: ${gpu.error}` : soft ? `no GPU: ${gpu.renderer}` : `${gpu.renderer}: ${gpu.ms} ms, software ${cpu.ms ?? "failed"} ms`;
    return { use, why, seal: os.hostname(), when: new Date().toISOString().slice(0, 10) };
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

export async function pickGl({ measure = false } = {}) {
  if (process.env.SVK_GL) return process.env.SVK_GL;
  if (/^(off|0|no|cpu)$/i.test(process.env.SVK_GPU ?? "")) return "swangle";
  const kept = read().gl;
  if (!measure && kept?.use && kept.seal === os.hostname()) return kept.use;
  console.error("gl: measuring how this machine draws WebGL (once per machine)");
  const got = await measureGl().catch((err) => ({ error: err }));
  if (got.error) {
    console.error(`gl: could not measure (${got.error.message}); using the GPU, render.mjs goes to software if it fails`);
    return "angle";
  }
  console.error(`gl: ${got.use} (${got.why})`);
  keepGl(got);
  return got.use;
}

// What a failed GPU says: no context, a lost context, a dead GPU process, or a browser that went away while drawing.
// Not the bare word "WebGL": Chrome writes harmless WebGL warnings into every software render.
export const GPU_ERROR =
  /webgl2? context|webgl[^\n]{0,40}(not supported|unavailable|disabled)|context[_ ](was )?lost|lost context|gpu process|(egl|d3d11)[^\n]{0,40}(fail|error)|target closed|page crashed|browser (has )?(crashed|disconnected)|out of memory/i;

/** run(gl) with this machine's choice, and once more in software when the GPU fails. Any other error is thrown as it is. */
export async function withGl(run) {
  const gl = await pickGl();
  try {
    return await run(gl);
  } catch (err) {
    if (gl === "swangle" || !GPU_ERROR.test(String(err?.stack ?? err))) throw err;
    console.error(`gl: the GPU (${gl}) failed (${err?.message ?? err}); again with the software renderer (swangle)`);
    return run("swangle");
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(fs.realpathSync(process.argv[1])).href) {
  const answer = await pickGl({ measure: process.argv.includes("--measure") });
  process.stdout.write(`${answer}\n`, () => process.exit(0)); // the last line is the answer: a page's own console can print before it
}
