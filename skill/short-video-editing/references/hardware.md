# GPU or CPU (`hardware.py`, `gl.mjs`, `render.mjs`)

Nobody has to choose. Each machine is measured once; a step uses the GPU only where it opens, is at least 15 % faster and gives as good a picture, and when
the GPU fails later the same work runs again on the CPU. The results are in `~/.config/short-video-kit/hardware.json`, one file per machine, never shared.

```bash
python scripts/hardware.py            # what this machine uses and why (setup.sh runs it)
python scripts/hardware.py --measure  # again, after a new graphics card or driver (a new ffmpeg is noticed by itself)
node render.mjs v1.json out/v1.mp4 --concurrency=5     # in the render project: Remotion, with the way back to the CPU
```

| Step | How it is decided | When the GPU fails |
|---|---|---|
| Remotion renders, stills, alpha clips | `gl.mjs` draws one heavy WebGL2 shader on the GPU (`angle`) and in software (`swangle`) at the first render | `render.mjs`, `stills.mjs`, `alpha.mjs` start again with `swangle`, only for an error of the GPU |
| Remotion's workers | `--concurrency` (4 when not given) | "No frame found at position": `render.mjs` starts again with half the workers |
| Proxies, corrected clips, matched colour, `batch.py` | 3 s of 1080x1920 through a resize: NVENC, QSV, AMF or VideoToolbox against x264 `veryfast`; the GPU's quality number is raised until SSIM is within 0.004, then time and size count | the same ffmpeg command with x264 |
| Whisper | only with an NVIDIA card CTranslate2 can use: the encoder on CUDA against the CPU | the model is loaded on the CPU and the file starts again |
| Person and object masks | only when the installed onnxruntime has a GPU provider (the kit's package has none) | a CPU session |
| Rough-cut export | as before: the first hardware encoder that opens (`--encoder` overrides) | choose `--encoder x264` |

The last masters (`finish_video.py`, `burn_captions.py`) stay on x264 `slow`/`medium`: they are short and their quality is the delivered one.

Switches: `SVK_GPU=off` = the CPU everywhere; `SVK_GL=angle|swangle` = the browser alone. `npx remotion render` still works and uses the measured
choice, but does not start again after a failure. A render project made before 1.15.0 gets the new files with `new_remotion_project.py DIR --update`
(it replaces `src/`: set a changed `theme.ts` again).

## Measured (Intel UHD 730, i5-14400, Windows 11)

- Drawing: the test shader took 34-65 ms on the GPU and 310-450 ms in software, so Remotion uses the GPU.
- The same 4 s sample (1080x1920, three shader transitions, 2 workers): 26 s with `angle`, 298 s with `swangle`, SSIM between the two 0.995.
- "No frame found at position" (4 s sample, 4 workers, 2-4 GB free): failed 2 times out of 4 with Remotion's own cache size, once in 2 with 512 MB, never in 3 with
  `--offthreadvideo-cache-size-in-bytes=2147483648`, never with 2 or 3 workers. It is lost frames, not a failed GPU: software would not help, fewer workers do.
- Encoding: x264 `veryfast` 1.1 s, QSV 1.2 s with a lower SSIM (0.917 against 0.933), so ffmpeg stays on the CPU.
- NVIDIA, AMD and Apple machines were not available: their paths were tested with simulated failures only. Read `hardware.py`'s report on the first one.
