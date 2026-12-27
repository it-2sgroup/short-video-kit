#!/usr/bin/env python3
"""GPU or CPU, decided by measuring this machine: the GPU is used only where it opens, is faster and is as good; when it fails later, the
same work runs again on the CPU. Results are kept in ~/.config/short-video-kit/hardware.json, one file per machine (references/hardware.md).

    python scripts/hardware.py              # what this machine uses, and why (measures what was never measured; under a minute)
    python scripts/hardware.py --measure    # again: a new graphics card, driver or ffmpeg
    python scripts/hardware.py --json

Parts: `encoder` (ffmpeg proxies, corrected clips, batches), `whisper` (CTranslate2 on CUDA), `matte` (the person model on onnxruntime), `gl` (the browser
that draws Remotion frames: measured by the render project's gl.mjs at its first render, only shown here).
SVK_GPU=off: the CPU everywhere, measured or not. SVK_GL=angle|swangle still decides the browser alone.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _svk import model_dirs  # noqa: E402

T = TypeVar("T")
FASTER = 1.15            # a GPU must win by 15 %: less than that is noise, and the CPU path is the one tested most
SSIM_LOSS, BIGGER = 0.004, 1.6      # against x264
HW = ("nvenc", "qsv", "amf", "videotoolbox")
_lock = threading.Lock()
_failed: set[str] = set()           # parts whose GPU failed in this process: not tried again


def store() -> Path:
    return Path(os.environ.get("SVK_HARDWARE") or Path.home() / ".config/short-video-kit/hardware.json")


def read() -> dict:
    try:
        d = json.loads(store().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write(part: str, value: dict | None) -> None:
    d = read()
    d.pop(part, None)
    if value is not None:
        d[part] = value
    f = store()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        os.replace(tmp, f)
    except OSError as err:
        print(f"hardware: cannot keep the result ({err}); it is measured again next time", file=sys.stderr)


def off() -> bool:
    return os.environ.get("SVK_GPU", "").strip().lower() in ("off", "0", "no", "cpu")


def chosen(part: str, seal: str, measure: Callable[[], dict]) -> str:
    """The kept choice of a part, measured now when there is none or when `seal` (ffmpeg, library, number of cards) changed."""
    if off() or part in _failed:
        return "cpu"
    with _lock:         # several encodes start together: one of them measures, the others wait for it
        d = read().get(part, {})
        if d.get("seal") != seal or not d.get("use"):
            print(f"hardware: measuring the GPU for '{part}' (once per machine)", file=sys.stderr)
            d = {**measure(), "seal": seal, "when": time.strftime("%Y-%m-%d")}
            write(part, d)
    return d["use"]


def fall_back(part: str, err: object) -> None:
    _failed.add(part)
    line = (str(err).strip().splitlines() or [type(err).__name__])[-1][:200]
    print(f"hardware: the GPU failed for '{part}' ({line}); going on with the CPU", file=sys.stderr)


# ---------------------------------------------------------------- video encoder
def encoder_args(name: str, crf: int, preset: str = "veryfast") -> list[str]:
    q = str(crf)
    return {"nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", q, "-b:v", "0", "-pix_fmt", "yuv420p"],
            "qsv": ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", q, "-pix_fmt", "nv12"],
            "amf": ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", q, "-qp_p", str(crf + 2), "-pix_fmt", "yuv420p"],
            "videotoolbox": ["-c:v", "h264_videotoolbox", "-q:v", str(max(1, 100 - 2 * crf)), "-pix_fmt", "yuv420p"],
            "cpu": ["-c:v", "libx264", "-preset", preset, "-crf", q, "-pix_fmt", "yuv420p"]}[name]


def _ff(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *a], capture_output=True, text=True, encoding="utf-8", errors="replace")


def measure_encoder() -> dict:
    opens = [n for n in HW if _ff("-v", "error", "-f", "lavfi", "-i", "testsrc=size=256x256:rate=30:d=0.2", *encoder_args(n, 19), "-f", "null", "-").returncode == 0]
    if not opens:
        return {"use": "cpu", "why": "no hardware encoder opens"}
    res = {}
    with tempfile.TemporaryDirectory() as tmp:
        src = str(Path(tmp) / "src.mp4")
        if _ff("-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=3", "-vf", "noise=alls=10:allf=t,gblur=0.8", "-c:v", "libx264", "-preset", "ultrafast",
               "-crf", "8", "-pix_fmt", "yuv420p", src).returncode:
            return {"use": "cpu", "why": "the test clip could not be made"}
        def one(name: str, shift: int, runs: int) -> dict | None:
            out, best = str(Path(tmp) / f"{name}.mp4"), 1e9
            for _ in range(runs):
                t = time.time()
                # with the resize every proxy and scene has: an encoder alone would look better than it is in real work
                if _ff("-v", "error", "-i", src, "-vf", "scale=1620:2880,scale=1080:1920", *encoder_args(name, 19 - shift), out).returncode:
                    return None
                best = min(best, time.time() - t)
            m = re.search(r"All:([\d.]+)", _ff("-i", out, "-i", src, "-lavfi", "ssim", "-f", "null", "-").stderr)
            return {"s": round(best, 2), "ssim": float(m[1]), "mb": round(Path(out).stat().st_size / 1e6, 2), "shift": shift} if m else None

        cpu = one("cpu", 0, 2)
        if not cpu:
            return {"use": "cpu", "why": "the CPU test failed"}
        res["cpu"] = cpu
        for name in opens:
            for shift in (0, 3, 6):     # the same number means another quality to another encoder: raise it until the picture is as good
                got = one(name, shift, 2)
                if not got:
                    break
                res[name] = got
                if got["ssim"] >= cpu["ssim"] - SSIM_LOSS or got["s"] * FASTER > cpu["s"]:
                    break
    good = [n for n, r in res.items() if n != "cpu" and r["s"] * FASTER <= cpu["s"] and r["ssim"] >= cpu["ssim"] - SSIM_LOSS and r["mb"] <= cpu["mb"] * BIGGER]
    use = min(good, key=lambda n: res[n]["s"], default="cpu")
    return {"use": use, "why": "faster, as good" if good else "no hardware encoder is faster at the same quality", "measured": res}


def encoder() -> str:
    exe = shutil.which("ffmpeg") or ""
    seal = f"{platform.node()} {exe} {os.path.getsize(exe) if exe else 0}"
    return chosen("encoder", seal, measure_encoder)


def encode(run: Callable[[list[str]], T], crf: int, preset: str = "veryfast") -> T:
    """run(encoder arguments) with the encoder this machine is best at; when that is a GPU and it fails, once more with x264."""
    name = encoder()
    shift = read().get("encoder", {}).get("measured", {}).get(name, {}).get("shift", 0)
    try:
        return run(encoder_args(name, crf - shift, preset))
    except (RuntimeError, OSError, subprocess.CalledProcessError, SystemExit) as err:
        if name == "cpu":
            raise
        fall_back("encoder", err)
        return run(encoder_args("cpu", crf, preset))


# ---------------------------------------------------------------- Whisper
def _whisper_run(path: str, device: str, compute: str) -> float:
    import numpy as np
    from faster_whisper import WhisperModel
    m = WhisperModel(path, device=device, compute_type=compute)
    sound = (np.random.default_rng(1).standard_normal(16000 * 20) * 0.05).astype(np.float32)
    feats = m.feature_extractor(sound)[:, :3000]
    m.encode(feats)             # missing CUDA libraries show here, not when the model loads
    t = time.time()
    for _ in range(2):
        m.encode(feats)
    return time.time() - t


def measure_whisper(path: str) -> dict:
    try:
        gpu = _whisper_run(path, "cuda", "int8_float16")
    except (RuntimeError, ValueError, OSError) as err:
        return {"use": "cpu", "why": f"CUDA does not run: {str(err)[:160]}"}
    try:
        cpu = _whisper_run(path, "cpu", "int8")
    except RuntimeError:
        cpu = _whisper_run(path, "cpu", "int8_float32")
    return {"use": "cuda" if gpu * FASTER <= cpu else "cpu", "why": "measured", "measured": {"cuda": {"s": round(gpu, 2)}, "cpu": {"s": round(cpu, 2)}}}


def cuda_cards() -> int:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception:           # no package, or a build without CUDA
        return 0


def whisper_device(path: str) -> str:
    cards = 0 if off() else cuda_cards()
    if not cards:
        return "cpu"            # nothing to measure, nothing to keep: a card added later is seen at once
    import ctranslate2
    return chosen("whisper", f"{platform.node()} {ctranslate2.__version__} {cards}", lambda: measure_whisper(path))


class Whisper:
    """A faster-whisper model on the device this machine is best at. A card that fails, while loading or in the middle of a file (too little
    memory left), is given up: the model is loaded on the CPU and the same file starts again."""

    def __init__(self, path: str, threads: int = 0):
        self.path, self.threads, self.model = path, threads, None
        self.device = whisper_device(path)
        if self.device == "cuda":
            try:
                self.model = self._load("cuda", "int8_float16")
            except (RuntimeError, ValueError, OSError) as err:
                fall_back("whisper", err)
        if self.model is None:
            self._cpu()

    def _load(self, device: str, compute: str):
        from faster_whisper import WhisperModel
        return WhisperModel(self.path, device=device, compute_type=compute, cpu_threads=self.threads)

    def _cpu(self) -> None:
        self.device = "cpu"
        try:
            self.model = self._load("cpu", "int8")
        except RuntimeError:    # some CPUs/MKL builds fail "mkl_malloc" on int8 (seen on Windows 11): int8_float32 loads
            self.model = self._load("cpu", "int8_float32")

    def transcribe(self, audio, **options) -> list:
        """The segments as a list (faster-whisper gives a generator that does the work, and fails, only while it is read)."""
        try:
            return list(self.model.transcribe(audio, **options)[0])
        except RuntimeError as err:
            if self.device == "cpu":
                raise
            fall_back("whisper", err)
            self.model = None
            self._cpu()
            return list(self.model.transcribe(audio, **options)[0])


# ---------------------------------------------------------------- onnxruntime (person and object masks)
ORT = {"cuda": "CUDAExecutionProvider", "directml": "DmlExecutionProvider", "coreml": "CoreMLExecutionProvider"}


def _ort_time(path: str, provider: str) -> float:
    import numpy as np
    import onnxruntime as ort
    s = ort.InferenceSession(path, providers=[provider])
    if provider not in s.get_providers():       # onnxruntime goes to the CPU without an error when a provider cannot start
        raise RuntimeError(f"{provider} did not start")
    i = s.get_inputs()[0]
    x = {i.name: np.zeros([d if isinstance(d, int) else 1 if k == 0 else 320 for k, d in enumerate(i.shape)], np.float32)}
    s.run(None, x)
    t = time.time()
    for _ in range(3):
        s.run(None, x)
    return time.time() - t


def measure_matte(path: str, have: list[str]) -> dict:
    res = {}
    for n in ["cpu", *have]:
        try:
            res[n] = {"s": round(_ort_time(path, ORT.get(n, "CPUExecutionProvider")), 2)}
        except Exception as err:        # onnxruntime raises its own classes
            res[n] = {"error": str(err)[:160]}
    good = [n for n in have if "s" in res[n] and "s" in res["cpu"] and res[n]["s"] * FASTER <= res["cpu"]["s"]]
    return {"use": min(good, key=lambda n: res[n]["s"], default="cpu"), "why": "measured", "measured": res}


def ort_session(path: str | Path):
    """An onnxruntime session on the device this machine is best at."""
    import onnxruntime as ort
    path = str(path)
    have = [] if off() else [n for n, p in ORT.items() if p in ort.get_available_providers()]
    use = chosen("matte", f"{platform.node()} {ort.__version__} {' '.join(have)}", lambda: measure_matte(path, have)) if have else "cpu"
    if use != "cpu":
        try:
            s = ort.InferenceSession(path, providers=[ORT[use], "CPUExecutionProvider"])
            if ORT[use] in s.get_providers():
                return s
            raise RuntimeError(f"{ORT[use]} did not start")
        except Exception as err:
            fall_back("matte", err)
    return ort.InferenceSession(path, providers=["CPUExecutionProvider"])


# ---------------------------------------------------------------- report
def survey() -> dict[str, dict]:
    """Every part with its choice; measures what is missing."""
    out: dict[str, dict] = {}
    encoder()
    out["encoder"] = read().get("encoder", {"use": "cpu"})
    model = next((d / "faster-whisper-small" for d in model_dirs() if (d / "faster-whisper-small/model.bin").exists()), None)
    if not cuda_cards():
        out["whisper"] = {"use": "cpu", "why": "no NVIDIA card that CTranslate2 can use"}
    elif model:
        whisper_device(str(model))
        out["whisper"] = read().get("whisper", {"use": "cpu"})
    else:
        out["whisper"] = {"use": "cpu", "why": "no Whisper model on this machine yet"}
    try:
        import onnxruntime as ort
        have = [n for n, p in ORT.items() if p in ort.get_available_providers()]
        out["matte"] = read().get("matte") or {"use": "cpu", "why": "measured at the first mask" if have else "the installed onnxruntime package has no GPU support"}
    except ImportError:
        out["matte"] = {"use": "cpu", "why": "onnxruntime is not installed"}
    out["gl"] = read().get("gl") or {"use": "?", "why": "measured at the first Remotion render"}
    if off():
        out = {k: {**v, "use": "cpu", "why": "SVK_GPU=off"} for k, v in out.items()}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Which steps use the GPU on this machine, by measurement.")
    ap.add_argument("--measure", action="store_true", help="forget the kept results and measure again")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.measure:
        for part in ("encoder", "whisper", "matte", "gl"):
            write(part, None)
    r = survey()
    if a.json:
        print(json.dumps(r, indent=1))
        return 0
    for part, what in (("encoder", "video encoding"), ("whisper", "Whisper"), ("matte", "person masks"), ("gl", "Remotion drawing")):
        d = r[part]
        name = {"angle": "GPU (angle)", "swangle": "CPU (swangle)", "cpu": "CPU", "?": "not measured"}.get(d["use"], f"GPU ({d['use']})")
        nums = "; ".join(f"{n} {v['s']} s" + (f", SSIM {v['ssim']:.4f}, {v['mb']} MB" if "ssim" in v else "") for n, v in d.get("measured", {}).items() if "s" in v)
        print(f"{what:16} {name:18} {d.get('why', '')}" + (f"  [{nums}]" if nums else ""))
    print(f"kept in {store()}")
    return 0


if __name__ == "__main__":
    # the libraries live in the kit's venv; without them the report still covers the encoder
    try:
        import ctranslate2  # noqa: F401
    except ImportError:
        from _svk import real_python
        py = real_python()
        if not os.environ.get("SVK_REEXEC") and Path(py).exists() and Path(py).resolve() != Path(sys.executable).resolve():
            sys.exit(subprocess.run([py, "-X", "utf8", *sys.argv], env={**os.environ, "SVK_REEXEC": "1"}).returncode)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
