#!/usr/bin/env python3
"""Check that this machine can run every part of the skill, and say exactly how to fix what it cannot.

Standard library only, so it runs on a machine where nothing else is installed yet. Changes nothing.

    python scripts/doctor.py              all checks, human-readable
    python scripts/doctor.py --json       the same, machine-readable
    python scripts/doctor.py --only ffmpeg   one group: python | venv | ffmpeg | model | node | key | disk | version

Exit code: 0 when everything REQUIRED is present, 1 otherwise. "Optional" items (Node for rendering,
the ElevenLabs key) only warn, because a video can be planned and graded without them.

Why filters are checked, not just `ffmpeg` on PATH: a distro build can lack libvidstab (stabilisation),
libzimg (HDR tone mapping) or the audio filters the voice chain uses, and the failure then appears
halfway through a 4K encode as "No such filter". Each filter below is the one a named script calls.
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _svk import is_store_stub, model_dirs, share_dirs, suggest_workspace, svk_data, venv_pythons  # noqa: E402

HOME = Path.home()
# $SVK_DATA is looked up at user level too (an agent's shell may not have it); the kit's share may sit in <data>/share or <data>/.svk/share
SHARE = next((s for s in share_dirs() if (s / "venv").is_dir()), share_dirs()[0])
KIT_PYTHON = SHARE / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MODEL_DIR = next((d for d in model_dirs() if (d / "faster-whisper-small" / "model.bin").exists()), model_dirs()[0])
KEYFILE = HOME / ".config" / "short-video-kit" / "env"
REPO_URL = "https://github.com/it-2sgroup/short-video-kit.git"   # private: needs `gh auth login --web`

# filter -> what stops working without it (every one is called by a script in this skill)
FILTERS = {
    "vidstabdetect": "stabilisation (prepare_footage, inspect_footage --measure)",
    "vidstabtransform": "stabilisation (prepare_footage)",
    "zscale": "HDR tone mapping (prepare_footage, inspect_footage)",
    "tonemap": "HDR tone mapping (prepare_footage, inspect_footage)",
    "haldclut": "colour grade and white balance (prepare_footage)",
    "haldclutsrc": "colour grade and white balance (prepare_footage)",
    "lenscorrection": "lens distortion (prepare_footage)",
    "hqdn3d": "denoise and its measurement (prepare_footage, inspect_footage)",
    "colorchannelmixer": "white balance (prepare_footage)",
    "signalstats": "light and colour measurement (inspect_footage)",
    "unsharp": "final sharpening (prepare_footage)",
    "afftdn": "noise reduction (process_audio)",
    "acompressor": "voice compression (process_audio)",
    "agate": "noise gate (process_audio)",
    "deesser": "sibilance (process_audio)",
    "alimiter": "loudness limiter (process_audio)",
    "ebur128": "loudness measurement (process_audio)",
    "asendcmd": "noise print (process_audio)",
    "equalizer": "voice EQ (process_audio)",
    "loudnorm": "loudness mastering (process_audio, finish_video)",
    "eq": "brightness and contrast (prepare_footage)",
    "tile": "contact sheets (contact_sheet, inspect_footage)",
    "aecho": "reverb tails (make_sfx, make_music)",
    "acrusher": "glitch sound (make_sfx)",
}
ENCODERS = {"libx264": "H.264 video (every proxy and render)", "aac": "AAC audio"}

DISK_WARN_GB = 5.0   # a 4K batch writes proxies, a Chromium download and renders
DISK_BAD_GB = 1.5


def os_name() -> str:
    s = platform.system()
    return {"Windows": "windows", "Darwin": "macos"}.get(s, "linux")


def hint(kind: str) -> str:
    o = os_name()
    table = {
        "python": {"windows": "winget install Python.Python.3.12, then open a NEW terminal",
                   "macos": "brew install python", "linux": "sudo apt install python3 python3-venv"},
        "ffmpeg": {"windows": "winget install Gyan.FFmpeg (the full build), then open a NEW terminal",
                   "macos": "brew install ffmpeg",
                   "linux": "sudo apt install ffmpeg, or ./setup.sh --download-ffmpeg (static build with every filter, ~40 MB)"},
        "node": {"windows": "winget install OpenJS.NodeJS.LTS, then open a NEW terminal",
                 "macos": "brew install node", "linux": "install Node 20+ (nodejs.org or your package manager)"},
    }
    return table[kind][o]


def run(cmd: list[str], timeout: int = 20) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def repo_path() -> Path | None:
    """Where setup.sh last ran from (it writes this file); None on a machine that never ran it."""
    try:
        p = Path((SHARE / "repo-path").read_text().strip())
    except OSError:
        return None
    return p if (p / "setup.sh").exists() else None


def setup_hint() -> str:
    repo = repo_path()
    if repo:
        return f"cd {repo} && ./setup.sh"
    return (f"get the kit: gh auth login --web && gh auth setup-git && git clone {REPO_URL}, "
            "then run its ./setup.sh (Windows: through Git Bash)")


def venv_python() -> str | None:
    for c in venv_pythons():
        if c.exists():
            return str(c)
    return None


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, group: str, name: str, status: str, detail: str = "", fix: str = "") -> None:
        # status: ok | missing (required) | warn (optional or advisory)
        self.rows.append({"group": group, "name": name, "status": status, "detail": detail, "fix": fix})


def check_python(rep: Report) -> None:
    v = sys.version_info
    if v >= (3, 10):
        rep.add("python", "Python 3.10+", "ok", f"{v.major}.{v.minor}.{v.micro}")
    else:
        rep.add("python", "Python 3.10+", "missing", f"found {v.major}.{v.minor}", hint("python"))
    on_path = shutil.which("python")
    if on_path and is_store_stub(on_path):
        real = venv_python() or sys.executable
        rep.add("python", "`python` on PATH is the Microsoft Store stub", "warn", f"{on_path} opens the Store and runs nothing",
                f"run the scripts with the real Python: {real} (or disable the stub: Settings > Apps > Advanced app settings > App execution aliases)")
    if os.name == "nt" and not os.environ.get("SVK_DATA") and svk_data():
        rep.add("python", "$SVK_DATA is set for the user but not in this shell", "warn", f"found {svk_data()} at user level",
                "the kit's scripts read it from the registry; start a new terminal so the shell has it too")


def check_workspace(rep: Report) -> None:
    data = svk_data()
    if data and data.is_dir():
        rep.add("workspace", "workspace", "ok", str(data))
    else:
        rep.add("workspace", "workspace", "warn", f"{data} does not exist" if data else "no folder chosen for videos, models and caches: they land in the home folder",
                f"ask the user where, then ./setup.sh --data DIR (suggested: {suggest_workspace()})")


def check_venv(rep: Report) -> None:
    vpy = venv_python()
    if not vpy:
        rep.add("venv", "kit virtualenv", "missing", "not found at " + ", ".join(str(p) for p in venv_pythons()),
                setup_hint())
        return
    for mod, pin in (("faster_whisper", "faster-whisper==1.2.1"), ("numpy", "numpy"), ("onnxruntime", "onnxruntime")):
        out = run([vpy, "-c", f"import {mod}; print(getattr({mod}, '__version__', 'ok'))"])
        if out.strip() and "Error" not in out:
            rep.add("venv", f"{pin.split('==')[0]} in the venv", "ok", out.strip().splitlines()[-1])
        else:
            rep.add("venv", f"{pin.split('==')[0]} in the venv", "missing", "import failed",
                    f"{vpy} -m pip install {pin}   (or {setup_hint()})")
    ocr = run([vpy, "-c", "import cv2, rapidocr; print(rapidocr.__version__ if hasattr(rapidocr, '__version__') else 'ok')"])
    if ocr.strip() and "Error" not in ocr:
        rep.add("venv", "rapidocr + opencv (optional OCR)", "ok", ocr.strip().splitlines()[-1])
    else:
        rep.add("venv", "rapidocr + opencv (optional OCR)", "warn",
                "not installed: only analyze_reference.py's text events and caption style need it", "./setup.sh --ocr (about 85 MB: ask the user first)")


def check_ffmpeg(rep: Report) -> None:
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ff and fp):
        rep.add("ffmpeg", "ffmpeg and ffprobe on PATH", "missing", "not found", hint("ffmpeg"))
        return
    ver = (run([ff, "-version"]).splitlines() or ["?"])[0]
    rep.add("ffmpeg", "ffmpeg and ffprobe on PATH", "ok", ver[:70])
    m = re.search(r"version\s+n?(\d+)", ver)
    if m and int(m.group(1)) < 6:
        rep.add("ffmpeg", "ffmpeg 6 or newer", "warn", ver[:70],
                "older builds lack some filter options this kit uses; the kit was tested on 7.0")
    filters = run([ff, "-hide_banner", "-filters"])
    have = {ln.split()[1] for ln in filters.splitlines() if len(ln.split()) >= 2 and ln[:3].strip()}
    lacking = {f: why for f, why in FILTERS.items() if f not in have}
    if lacking:
        by_use: dict[str, list[str]] = {}
        for f, why in lacking.items():
            by_use.setdefault(why.split(" (")[0], []).append(f)
        for use, names in by_use.items():
            rep.add("ffmpeg", f"ffmpeg lacks {', '.join(names)}", "missing", f"needed for {use}",
                    "use a full ffmpeg build: " + hint("ffmpeg"))
    else:
        rep.add("ffmpeg", f"all {len(FILTERS)} filters the scripts call", "ok", "vidstab, zscale, haldclut, afftdn, ...")
    enc = run([ff, "-hide_banner", "-encoders"])
    for e, why in ENCODERS.items():
        if re.search(rf"\s{e}\s", enc):
            rep.add("ffmpeg", f"encoder {e}", "ok", why)
        else:
            rep.add("ffmpeg", f"encoder {e}", "missing", why, "use a full ffmpeg build: " + hint("ffmpeg"))


def check_model(rep: Report) -> None:
    f = MODEL_DIR / "faster-whisper-small" / "model.bin"
    if f.exists():
        rep.add("model", "Whisper model (captions)", "ok", f"{f.stat().st_size // 2**20} MB at {MODEL_DIR}")
    else:
        rep.add("model", "Whisper model (captions)", "missing", "not in " + ", ".join(str(d) for d in model_dirs()[:4]),
                f"{setup_hint()} downloads ~460 MB (ask the user first)")
    check_person_model(rep)


PERSON_MODEL = "u2net_human_seg.onnx"
PERSON_SHA256 = "01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"   # the file this kit was tested with


def check_person_model(rep: Report) -> None:
    """Optional: only the agency-pitch recipe (silhouette flash, beauty light, cutaways away from the person) needs it."""
    dirs = [str(d) for d in model_dirs()]
    for d in dirs:
        f = Path(d) / PERSON_MODEL if d else None
        if f and f.is_file():
            import hashlib
            h = hashlib.sha256()
            with f.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            if h.hexdigest() == PERSON_SHA256:
                rep.add("model", "person-segmentation model (optional)", "ok", f"{f.stat().st_size // 2**20} MB at {f.parent}, checksum matches")
            else:
                rep.add("model", "person-segmentation model (optional)", "warn",
                        f"{f} differs from the file the kit was tested with (sha256 {h.hexdigest()[:12]}…)", "re-download: ./setup.sh --person-model")
            return
    rep.add("model", "person-segmentation model (optional)", "warn",
            f"{PERSON_MODEL} not found: needed only by person_matte.py (silhouette flash, beauty light) and find_cutaways.py --person",
            "./setup.sh --person-model downloads 168 MB (ask the user first)")


def check_node(rep: Report) -> None:
    node = shutil.which("node")
    if not node:
        rep.add("node", "Node 20+ (rendering only)", "warn", "not found", hint("node"))
        return
    ver = run([node, "-v"]).strip()
    major = int(re.sub(r"\D.*", "", ver.lstrip("v")) or 0)
    if major >= 20:
        rep.add("node", "Node 20+ (rendering only)", "ok", ver)
    else:
        rep.add("node", "Node 20+ (rendering only)", "warn", f"{ver} is too old for Remotion 4", hint("node"))
    if major >= 22:
        rep.add("node", "Node 22+ (HyperFrames renderer, optional)", "ok", ver)
    else:
        rep.add("node", "Node 22+ (HyperFrames renderer, optional)", "warn", f"{ver}: HyperFrames needs Node 22 or newer; Remotion does not",
                hint("node"))
    if not shutil.which("npm"):
        rep.add("node", "npm", "warn", "not found", "comes with Node")


def check_key(rep: Report) -> None:
    if KEYFILE.exists() or os.environ.get("ELEVENLABS_API_KEY"):
        rep.add("key", "ElevenLabs key", "ok", "present (value not shown)")
    else:
        rep.add("key", "ElevenLabs key", "warn", "absent: only needed to synthesize a voice; a supplied voice works without it",
                "the USER runs ./setup.sh --set-key (typed hidden; never paste a key into a chat)")


def check_disk(rep: Report) -> None:
    for label, p in (("home", HOME), ("temp", Path(os.environ.get("TMPDIR") or "/tmp" if os.name != "nt" else os.environ.get("TEMP", ".")))):
        try:
            free = shutil.disk_usage(p).free / 2**30
        except OSError:
            continue
        msg = f"{free:.1f} GB free on {label} ({p})"
        if free < DISK_BAD_GB:
            rep.add("disk", f"free space on {label}", "warn", msg + ": 4K proxies and renders will fail",
                    "free space or point work folders at another drive (SVK_PYTHON, WHISPER_MODEL_DIR for the venv and model)")
        elif free < DISK_WARN_GB:
            rep.add("disk", f"free space on {label}", "warn", msg + ": enough for one video, not a batch", "")
        else:
            rep.add("disk", f"free space on {label}", "ok", msg)


def check_version(rep: Report) -> None:
    """The skill's own version (the VERSION file beside SKILL.md) and whether the installed copy is the same one."""
    here = Path(__file__).resolve().parent.parent / "VERSION"
    mine = here.read_text(encoding="utf-8").strip() if here.exists() else ""
    if not mine:
        rep.add("version", "skill version", "warn", "no VERSION file next to SKILL.md", "update the skill: git pull, then ./setup.sh")
        return
    folder = HOME / ".claude" / "skills" / "short-video-editing"
    installed = folder / "VERSION"
    other = installed.read_text(encoding="utf-8").strip() if installed.exists() else ""
    if installed.exists() and here.resolve() == installed.resolve():
        rep.add("version", "skill version", "ok", f"{mine} (the installed copy)")
    elif not (folder / "SKILL.md").exists():
        rep.add("version", "skill version", "warn", f"{mine}; the skill is not installed in ~/.claude/skills", setup_hint())
    elif other != mine:
        rep.add("version", "skill version", "warn", f"this copy is {mine}, the installed skill is {other or 'older than version numbers'}",
                "run ./setup.sh (after every git pull), then start a NEW Claude Code session")
    else:
        rep.add("version", "skill version", "ok", f"{mine}; the installed skill is the same version")
    for cmd, what in (("cattho", "rough cut of raw footage"), ("timeline", "rough cut as CapCut drafts"),
                      ("phude", "captions for a finished video"), ("lamtieng", "clean and level the sound"),
                      ("suafootage", "correct raw clips for an editor"), ("khopmau", "match clips' colour to a reference"),
                      ("phantich", "take a reference video apart")):
        if not (HOME / ".claude" / "skills" / cmd / "SKILL.md").exists():
            rep.add("version", f"/{cmd} command", "warn", f"the {cmd} skill (the /{cmd} command: {what}) is not installed",
                    "run ./setup.sh, then start a NEW Claude Code session")


GROUPS = {"python": check_python, "workspace": check_workspace, "venv": check_venv, "ffmpeg": check_ffmpeg, "model": check_model,
          "node": check_node, "key": check_key, "disk": check_disk, "version": check_version}


def main() -> int:
    ap = argparse.ArgumentParser(description="Check this machine against everything the skill needs.")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--only", choices=sorted(GROUPS), help="run one group of checks")
    a = ap.parse_args()
    rep = Report()
    for name, fn in GROUPS.items():
        if a.only in (None, name):
            fn(rep)
    missing = [r for r in rep.rows if r["status"] == "missing"]
    if a.json:
        print(json.dumps({"os": os_name(), "ok": not missing, "checks": rep.rows}, indent=2, ensure_ascii=False))
        return 1 if missing else 0
    mark = {"ok": "✓", "missing": "✗", "warn": "!"}
    print(f"short-video-kit doctor ({os_name()}, Python {platform.python_version()})")
    for r in rep.rows:
        line = f"  {mark[r['status']]} {r['name']}" + (f"  ({r['detail']})" if r["detail"] else "")
        print(line)
        if r["status"] != "ok" and r["fix"]:
            print(f"      -> {r['fix']}")
    n_warn = sum(r["status"] == "warn" for r in rep.rows)
    if missing:
        print(f"\n{len(missing)} required item(s) missing. Fix them, ask before any download, then re-run.")
        return 1
    print("\nEverything required is in place" + (f" ({n_warn} optional note(s) above)." if n_warn else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
