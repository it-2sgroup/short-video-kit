// `npx remotion render` that does not stop when the GPU fails: the same command again with the software renderer (slower, the same picture).
//
//   node render.mjs v1.json out/v1.mp4 [any flag of `remotion render`, e.g. --concurrency=5]
//
// It also halves the number of workers when Remotion loses frames of the clips ("No frame found at position": its cache is too small for so many
// workers, seen on a 16 GB machine with 4). H.264 at crf 18 and 4 workers unless --codec, --crf or --concurrency say otherwise. Run it from the render project's folder. Any other error is not tried twice.
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import os from "node:os";
import path from "node:path";
import { GPU_ERROR, keepGl, measureGl, pickGl } from "./gl.mjs";

const [project, out, ...rest] = process.argv.slice(2);
if (!project?.endsWith(".json") || !out || out.startsWith("--")) {
  console.error("usage: node render.mjs PROJECT.json OUT.mp4 [remotion render flags]");
  process.exit(2);
}
const NO_FRAME = /no frame found at position/i;
// --concurrency=N or --concurrency N, taken out of the flags because a second try changes it
const at = rest.findIndex((f) => /^--concurrency(=|$)/.test(f));
const given = at < 0 ? "4" : rest[at].includes("=") ? rest[at].split("=")[1] : rest[at + 1];
const flags = at < 0 ? rest : rest.filter((_, i) => i !== at && !(i === at + 1 && !rest[at].includes("=")));
const cpus = os.availableParallelism();
const asked = Math.max(1, Math.min(cpus, given.endsWith("%") ? Math.floor((cpus * parseFloat(given)) / 100) : parseInt(given, 10) || 4)); // Remotion refuses more workers than cores
const has = (name) => flags.some((f) => f === name || f.startsWith(`${name}=`));
const defaults = has("--codec") ? [] : ["--codec=h264", ...(has("--crf") ? [] : ["--crf=18"])];

const require = createRequire(path.join(process.cwd(), "package.json"));
const cli = process.env.SVK_REMOTION_CLI || path.join(path.dirname(require.resolve("@remotion/cli/package.json")), "remotion-cli.js");

function render(gl, workers) {
  return new Promise((resolve) => {
    let tail = "";
    const p = spawn(process.execPath, [cli, "render", "src/index.ts", "Short", out, `--props=${project}`, ...defaults, ...flags, `--concurrency=${workers}`],
      { env: { ...process.env, SVK_GL: gl }, stdio: ["inherit", "pipe", "pipe"] });
    for (const [from, to] of [[p.stdout, process.stdout], [p.stderr, process.stderr]]) {
      from.on("data", (d) => {
        to.write(d);
        tail = (tail + d).slice(-20000);
      });
    }
    p.on("error", (err) => resolve({ code: 1, tail: String(err) }));
    p.on("close", (code) => resolve({ code: code ?? 1, tail }));
  });
}

let gl = await pickGl();
let workers = asked;
let r = await render(gl, workers);
for (let again = 0; r.code && again < 3; again++) {
  if (NO_FRAME.test(r.tail) && workers > 1) {
    workers = Math.floor(workers / 2);
    console.error(`\nrender: the frame cache was too small for the clips (little free memory); again with ${workers} worker(s)`);
  } else if (GPU_ERROR.test(r.tail) && gl !== "swangle") {
    console.error(`\nrender: the GPU (${gl}) failed; the same render again with the software renderer (swangle): much slower, the same picture`);
    gl = "swangle";
  } else {
    break;
  }
  r = await render(gl, workers);
  if (!r.code && gl === "swangle" && !process.env.SVK_GL) {
    // a card that no longer draws at all is not tried first next time; one that only ran out of memory is
    const now = await measureGl().catch(() => null);
    if (now) keepGl(now);
  }
}
process.exit(r.code);
