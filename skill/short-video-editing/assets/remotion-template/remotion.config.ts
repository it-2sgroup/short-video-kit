// CLI config. Node.js render APIs ignore this file; pass the same options to them directly.
import { spawnSync } from "node:child_process";
import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
Config.setDefaultPremountInSeconds(2);
// Shader transitions (crossZoom, filmBurn, zoomBlur...) and @remotion/effects (the +leak accent) need WebGL in headless Chrome. gl.mjs says how this machine
// draws it: "angle" on the GPU (several times faster, integrated GPUs included) or "swangle" in software. SVK_GL overrides. This file is synchronous, so the
// answer comes from a child process; it is measured once per machine and then only read.
const gl = process.env.SVK_GL || spawnSync(process.execPath, ["gl.mjs"], { encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] }).stdout?.trim().split("\n").pop()?.trim();
Config.setChromiumOpenGlRenderer(gl === "swangle" ? "swangle" : "angle");
