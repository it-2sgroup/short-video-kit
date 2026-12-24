// CLI config. Node.js render APIs ignore this file; pass the same options to them directly.
import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
Config.setDefaultPremountInSeconds(2);
// Shader transitions (crossZoom, filmBurn, zoomBlur...) and @remotion/effects (the +leak accent) need WebGL in headless Chrome. "angle" draws on the GPU
// (several times faster, integrated GPUs included); set SVK_GL=swangle (software, CPU) on a machine without a GPU or when GPU renders fail.
Config.setChromiumOpenGlRenderer((process.env.SVK_GL as "angle" | "swangle" | undefined) ?? "angle");
