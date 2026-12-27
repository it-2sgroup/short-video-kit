#!/usr/bin/env python3
"""Rough cut (selects) of raw footage of any kind: which take of each line, which seconds of each shot, nothing else.

An editor's rough cut. Where someone talks to camera: drop the slate/countdown ("ok, two, three"), the director's "again",
false starts, talk with the crew between takes, the dead air before and after; keep each line's best take (the last
complete one) with a little handle on both sides, and keep the other takes of the line as alternates. Where nobody talks
(product, food, property B-roll; events, travel, music): keep every usable stretch of picture, dropping the record-button
head and tail, black or blown frames, soft (focus hunting), shaking and whip-panning stretches. No grade, no effects, hard
cuts. Full method, thresholds and the pitfalls met: references/rough-cut.md. The /cattho skill runs the whole loop.

    python scripts/rough_cut.py transcribe RAW --work WORK [--jobs auto]   # Whisper, one JSON per clip (WORK/transcript/), N worker processes
    python scripts/rough_cut.py look       RAW --work WORK [--jobs 4]   # the picture, every clip (WORK/look/); run it beside transcribe
    python scripts/rough_cut.py plan       RAW --work WORK [--edits edits.json] [--kind auto|talk|silent]
    python scripts/rough_cut.py refine     RAW --work WORK           # pass 2: each chosen range transcribed alone, tightened
    python scripts/rough_cut.py review     RAW --work WORK [--sheets] [--person]   # READ THIS before exporting
    python scripts/rough_cut.py export     RAW --work WORK --out OUT [--encoder auto|qsv|nvenc|amf|x264] [--names en|vi]
    python scripts/rough_cut.py capcut     RAW --work WORK [--name PROJECT] [--names en|vi]   # CapCut drafts on the ORIGINAL files
    python scripts/rough_cut.py sessions|assign|batch ROOT --work-root WR ...   # a folder with SEVERAL projects: rough_batch.py (references/rough-cut.md 1b)

RAW holds one sub-folder per speaker or subject (or the clips directly). WORK keeps transcripts, look, plan.json, plan.md,
review.md: put it outside the repo (e.g. $SVK_DATA/jobs/<job>/rough-cut). `--kind silent` needs no transcript. OUT gets, per
group: 00_ROUGH-CUT_<group>.mp4 (the picks in shooting order), 00_ROUGH-CUT_<group>_VOICE.mp4 (picks whose picture is
unusable, marked in edits.json), 00_ROUGH-CUT_<group>_BROLL.mp4 (the silent shots), 01_selects/, 02_alternates/, 03_broll/,
04_voice-only/, and OUT/_log/cut-log.md + .csv (every clip: kept seconds, file, words, why the rest was dropped).
`capcut` writes the same cut as CapCut drafts instead of files (nothing re-encoded): per group "<PROJECT> <group>" (the picks in
line order on the main track, voice-only picks in place), "... CANH"/"BROLL" (silent shots) and "... TAKE-PHU"/"ALT" (the other
takes, line by line); CapCut must be closed (scripts/capcut_draft.py, references/capcut-timeline.md).

edits.json holds the human's decisions after reading plan.md / review.md (all keys optional):
    {"clips": {"SPEAKER/CLIP_A.MP4": [[0.7, 5.5, "drop", "crew-talk"],   # chunks inside a..b are dropped
                                      [15.0, 26.0, "trim", null, 23.9],  # chunk inside a..b: new start/end (word time)
                                      [21.9, 24.3, "alt"],               # keep, but only as an alternate
                                      [58.0, 70.0, "pick"]]},            # keep as a pick even if another take wins
     "voice_only": {"SPEAKER": ["CLIP_B"]},          # nobody in frame: the voice is usable, the picture is not
     "broll": {"SPEAKER/CLIP_C.MP4": [0.0, 3.9, "silent cutaway"],   # or a list of [a, b, note]; [] = no shot from this clip
               "SPEAKER/CLIP_E.MP4": []},
     "notes": {"SPEAKER/CLIP_D.MP4": "camera carried, mic test"}}

Needs ffmpeg/ffprobe; transcribe/refine need faster-whisper (the kit's venv) and the Whisper model (WHISPER_MODEL_DIR,
$SVK_DATA/models or ~/.cache/short-video-kit/models; --model-dir). Whisper's words are NOT captions: they only find lines.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _svk import auto_jobs, boost_priority, model_dirs, whisper_threads  # noqa: E402
from _venv import ensure_venv  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".mxf", ".mts", ".m4v", ".mkv"}
SPLIT_GAP = 1.6      # silence longer than this inside a take is cut out (shorter pauses stay: tightening is the fine cut)
PRE, POST = 0.30, 0.45   # handles before / after the words
GUARD = 0.12         # never pad into a dropped neighbour (countdown, cue, NG) closer than this
MIN_WORDS = 4
WIN = 0.02
NORM_AF = "highpass=f=90,dynaudnorm=f=150:g=15:p=0.9:m=30"   # the slate is often 15 dB louder than the talent: level first

# Words of a slate or a director's cue (Vietnamese and English). A number word alone is ambiguous ("ba" = three, but
# Whisper also writes "Bạn" as "Bác"), so a countdown needs two numbers, or "ok", "again", "cut".
NUM = {"một", "1", "hai", "2", "ba", "3", "bác", "bạ", "bát", "bốn", "4", "năm", "5", "one", "two", "three", "four", "five"}
COUNT = NUM - {"một", "1", "one"}
CUE_WORDS = NUM | {"ok", "oke", "okay", "alo", "a", "lô", "hello", "rồi", "lại", "luôn", "đi", "nha", "nhé", "cắt", "action",
                   "bắt", "đầu", "quay", "lần", "nữa", "chưa", "được", "à", "ờ", "ừ", "ừm", "vâng", "dạ",
                   "again", "cut", "go", "rolling", "take", "and", "speed"}
STRONG = {"ok", "oke", "okay", "lại", "cắt", "alo", "hello", "action", "cut", "again", "rolling"}
RETAKE = re.compile(r"\b(lại luôn|lại đi|lại nha|lại nhé|làm lại|quay lại|nói lại|lại lại|cắt|sai rồi|nhầm|lộn rồi|"
                    r"lúc nữa đi|lần nữa đi|again|one more|cut)\b")
CREW = re.compile(r"(anh ơi|kìa anh|hả anh|không anh|được chứ|đợi em|đợi xí|để xí|em xin|đúng rồi anh|tiếp luôn|tiếp quay|"
                  r"câu cuối|quay cuối|nói đi|tắt rồi|tắt luôn|kìa trời|lại nhanh|một phút|1 phút|hả\?$|anh\?$|"
                  r"is it rolling|are we rolling|hold on|wait a sec)")
NAMES = {"en": {"sel": "01_selects", "alt": "02_alternates", "broll": "03_broll", "vo": "04_voice-only", "vo_sfx": "_VOICE",
                "br_sfx": "_BROLL", "cc_broll": "BROLL", "cc_alt": "ALT"},
         "vi": {"sel": "01_take-chon", "alt": "02_take-phu", "broll": "03_canh-khong-thoai", "vo": "04_giong-doc-khong-hinh",
                "vo_sfx": "_GIONG-DOC", "br_sfx": "_CANH", "cc_broll": "CANH", "cc_alt": "TAKE-PHU"}}

# The picture (any footage, with or without speech): measured on a 256 x 256 grey copy at 10 frames a second.
LOOK_FPS, LOOK_PX = 10, 256
HEAD, TAIL = 0.5, 0.7    # the press of the record button and the reach to stop it
MIN_SHOT = 1.5           # a usable stretch shorter than this is not a shot
DARK, BLOWN = 0.07, 0.93 # mean luma: lens covered / black, or blown out
SOFT = 0.45              # detail under this share of the clip's own 90th percentile: focus hunting or motion blur
WHIP = 0.08              # the frame moves more than 8 % of its width in 1/10 s: a whip pan, unusable
SHAKE = 0.012            # mean jerk (motion minus its 1 s average) over 1 s, in frame widths per 1/10 s
BRIEF = 1.5              # a shaky or soft patch shorter than this, between good frames, is part of the shot (the fine cut trims it), not a cut. A 0.4 s shake measures ~1.1 s after the 1 s smoothing
BAD = {"D": "dark", "B": "blown", "S": "soft", "W": "whip", "J": "shaky", "E": "head/tail"}


# ---------------------------------------------------------------- small helpers
def norm(t: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFC", t.lower())).split()


def wtext(ws) -> str:
    return " ".join(w["w"] for w in ws)


def is_cue(text: str) -> bool:
    w = norm(text)
    if not (0 < len(w) <= 6 and all(x in CUE_WORDS for x in w)):
        return False
    if len(w) == 1:
        return w[0] in STRONG | {"2", "3", "hai", "two", "three"}
    return sum(x in COUNT for x in w) >= 2 or any(x in STRONG for x in w) or ("lần" in w and "nữa" in w)


def eff(text: str) -> int:
    """Word count without stutters: distinct word pairs (a phrase said three times counts once)."""
    w = norm(text)
    return len(set(zip(w, w[1:]))) + 1 if w else 0


def sim(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    k = min(6, len(a), len(b))
    head = SequenceMatcher(None, a[:k], b[:k]).ratio()
    return max(SequenceMatcher(None, a, b).ratio(), 0.9 * head if k >= 4 else 0)


def ffprobe_duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def pcm(clip: Path, ss: float | None = None, to: float | None = None, af: str = NORM_AF):
    import numpy as np
    cut = ["-ss", f"{ss:.3f}", "-to", f"{to:.3f}"] if ss is not None else []
    raw = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000", "-af", af,
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def energy(clip: Path, ss=None, to=None):
    import numpy as np
    a = pcm(clip, ss, to, "highpass=f=150,lowpass=f=4000")
    n = int(16000 * WIN)
    a = a[: len(a) // n * n].reshape(-1, n)
    return 20 * np.log10(np.sqrt((a ** 2).mean(1)) + 1e-9)


def energy_cached(work: Path, g: str, clip: Path):
    """energy() of a whole clip, kept in WORK/energy/: the first `plan` decodes every clip's audio (slow on a busy or cold disk), later ones read it back."""
    import numpy as np
    f = work / "energy" / g / f"{clip.name}.npy"
    if f.exists():
        try:
            return np.load(f)
        except (OSError, ValueError):
            pass
    db = energy(clip)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.stem + f".{os.getpid()}.{threading.get_ident()}.tmp.npy")
    np.save(tmp, db.astype(np.float32))
    tmp.replace(f)
    return db


def snap(db, t: float, direction: int, limit: float) -> float:
    """Move t outward while the voice is still above the floor + 8 dB (at most `limit` s)."""
    import numpy as np
    thr = float(np.percentile(db, 5)) + 8
    i = int(t / WIN)
    for _ in range(int(limit / WIN)):
        j = i + direction
        if j < 0 or j >= len(db) or db[j] < thr:
            break
        i = j
    return i * WIN


def runs(mask, fps: float, min_len: float, gap: float = 0.3) -> list[list[float]]:
    """True stretches of a per-frame mask as [start, end] seconds; gaps up to `gap` closed, stretches under `min_len` dropped."""
    out = []
    for i, ok in enumerate(mask):
        if not ok:
            continue
        t = i / fps
        if out and t - out[-1][1] <= gap + 1e-6:
            out[-1][1] = t + 1 / fps
        else:
            out.append([t, t + 1 / fps])
    return [[round(a, 2), round(b, 2)] for a, b in out if b - a >= min_len]


def look_clip(clip: Path) -> dict:
    """Per frame (10 fps): light, detail, motion. Usable = not dark/blown, sharp for this clip, no whip pan, no shake,
    away from the record button. The camera's motion is the median of a 3 x 3 grid of phase correlations between
    consecutive grey frames. The camera's own motion is read from the 4 slowest tiles (the median of all 9 read a hand or a shoe filling
    most of the frame as a shaking camera and cut 8 s clips down to 2 s): a really shaking camera moves every tile, a moving subject does not.
    Patches of shake or softness shorter than BRIEF between good frames are not cut: a rough cut is generous."""
    import numpy as np
    n, m = LOOK_PX, LOOK_PX // 3
    win = np.outer(np.hanning(m), np.hanning(m)).astype(np.float32)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "0", "-i", str(clip), "-an", "-vf",
                          f"fps={LOOK_FPS},scale={n}:{n},format=gray", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    luma, detail, vx, vy, prev = [], [], [], [], None
    while True:
        buf = p.stdout.read(n * n)
        if len(buf) < n * n:
            break
        f = np.frombuffer(buf, np.uint8).reshape(n, n).astype(np.float32)
        luma.append(float(f.mean()) / 255)
        detail.append(float(np.abs(4 * f[1:-1, 1:-1] - f[:-2, 1:-1] - f[2:, 1:-1] - f[1:-1, :-2] - f[1:-1, 2:]).mean()))
        tiles = f[:3 * m, :3 * m].reshape(3, m, 3, m).transpose(0, 2, 1, 3).reshape(9, m, m)
        spec = np.fft.rfft2((tiles - tiles.mean((1, 2), keepdims=True)) * win)
        if prev is None:
            vx.append(0.0)
            vy.append(0.0)
        else:
            r = prev * np.conj(spec)
            c = np.fft.irfft2(r / (np.abs(r) + 1e-9), s=(m, m)).reshape(9, -1)
            y, x = np.unravel_index(np.argmax(c, 1), (m, m))
            tx, ty = np.where(x < m / 2, x, x - m) / n, np.where(y < m / 2, y, y - m) / n
            slow = np.argsort(np.hypot(tx, ty))[:4]
            vx.append(float(np.median(tx[slow])))
            vy.append(float(np.median(ty[slow])))
        prev = spec
    p.wait()
    if not luma:
        return {"fps": LOOK_FPS, "frames": 0, "bad": "", "ranges": [], "why": {}}
    L, Dt, X, Y = map(np.array, (luma, detail, vx, vy))
    k = LOOK_FPS   # 1 s
    smooth = lambda v: np.convolve(v, np.ones(k + 1) / (k + 1), mode="same")
    jerk = np.hypot(X - smooth(X), Y - smooth(Y))
    shake = np.convolve(jerk, np.ones(k) / k, mode="same")
    ref = float(np.percentile(Dt, 90)) or 1.0
    t = np.arange(len(L)) / LOOK_FPS
    dur = len(L) / LOOK_FPS
    code = np.full(len(L), ".", dtype="<U1")
    for mask, c in ((shake > SHAKE, "J"), (np.hypot(X, Y) > WHIP, "W"), (Dt < SOFT * ref, "S"),
                    (L > BLOWN, "B"), (L < DARK, "D"), ((t < HEAD) | (t > dur - TAIL), "E")):
        code[mask] = c   # later rules win: the most basic reason is the one reported
    for c in "JS":      # a brief shake or soft patch inside a good shot stays in it
        i = 0
        while i < len(code):
            if code[i] != c:
                i += 1
                continue
            j = i
            while j < len(code) and code[j] == c:
                j += 1
            if 0 < i and j < len(code) and code[i - 1] == "." and code[j] == "." and (j - i) / LOOK_FPS < BRIEF:
                code[i:j] = "."
            i = j
    bad = "".join(code)
    why = {BAD[c]: round(bad.count(c) / LOOK_FPS, 1) for c in BAD if c in bad}
    return {"fps": LOOK_FPS, "frames": len(L), "bad": bad, "ranges": runs([c == "." for c in bad], LOOK_FPS, MIN_SHOT),
            "why": why, "detail_p90": round(ref, 2), "luma": round(float(L.mean()), 3),
            "shake": [round(float(v), 4) for v in shake], "speed": [round(float(v), 4) for v in np.hypot(X, Y)]}


def look_path(work: Path, g: str, clip: Path) -> Path:
    return work / "look" / g / f"{clip.name}.json"


FRAMES_MAX, FRAMES_MIN_STEP, FRAME_PX = 24, 1.0, 320   # a strip of at most 24 small frames per clip: enough to see what is on, light to show


def frames_dir(work: Path, g: str, clip: Path) -> Path:
    return work / "frames" / g / clip.name


def frames_clip(clip: Path, dst: Path, duration: float, step: float | None = None) -> int:
    """Grab a strip of frames, evenly spaced (the middle of each slot), as small JPEGs + index.json: the picture the Hub shows for the clip
    and the human reads while deciding what to cut. Returns how many frames were written."""
    if duration <= 0:
        return 0
    step = step or max(FRAMES_MIN_STEP, round(duration / FRAMES_MAX * 2) / 2)
    step = min(step, duration / 2) if duration >= 0.5 else duration
    dst.mkdir(parents=True, exist_ok=True)
    for old in dst.glob("f_*.jpg"):
        old.unlink()
    vf = f"fps=1/{step:.3f},scale={FRAME_PX}:{FRAME_PX}:force_original_aspect_ratio=decrease"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{step / 2:.3f}", "-i", str(clip), "-an", "-vf", vf, "-q:v", "5",
                        str(dst / "f_%03d.jpg")], capture_output=True, text=True)
    files = sorted(dst.glob("f_*.jpg"))
    if r.returncode and not files:
        print(f"frames: {clip.name}: {r.stderr.strip()[:200]}", file=sys.stderr)
        return 0
    frames = [{"t": round(step / 2 + i * step, 2), "f": f.name} for i, f in enumerate(files) if step / 2 + i * step <= duration + 0.01]
    for f in files[len(frames):]:
        f.unlink()
    (dst / "index.json").write_text(json.dumps({"clip": clip.name, "duration": round(duration, 2), "step": step, "frames": frames}), encoding="utf-8")
    return len(frames)


HUB_RAW: Path | None = None
HUB_RAW_BY_WORK: dict[str, Path] = {}      # work folder -> raw folder, when several projects run at once (rough_batch.py)
HUB_SHOWN = False


def hub_step(work: Path, phase: str, status: str, message: str, raw: Path | None = None, **kw) -> None:
    """Tell the Workflow Hub (flow_hub.py) which rough-cut phase moved: on the campaign whose folder holds WORK, or, when the cut was asked for
    in a chat and a Hub is running, on the campaign opened for the raw folder (so the user sees it live). Never fails."""
    global HUB_SHOWN
    try:
        import flow_hub
        raw = raw or HUB_RAW_BY_WORK.get(str(work)) or HUB_RAW
        slug = flow_hub.auto_rough(work, phase, status, message, raw=raw, **kw)
        if slug and not HUB_SHOWN:
            HUB_SHOWN = True
            found = flow_hub.rough_campaign_for(work, raw)
            if found:
                print(f"Workflow Hub: {flow_hub.hub_url_for(found[0], slug) or slug}", file=sys.stderr)
    except Exception:
        pass


# command -> (hub phase, message while it runs, message and status when it ends); the Hub shows each phase as a block
HUB_PHASE = {
    "look": ("measure", "Đang đo hình từng clip", "Đã đo hình và chụp khung hình (còn phiên âm nếu có lời nói)", "idle"),
    "transcribe": ("measure", "Đang phiên âm bằng Whisper", "Đã đo hình và phiên âm", "done"),
    "plan": ("plan", "Đang lập kế hoạch cắt", "Đã lập kế hoạch (còn refine nếu có lời nói)", "idle"),
    "refine": ("plan", "Đang tinh chỉnh từng đoạn đã chọn", "Đã lập kế hoạch và tinh chỉnh", "done"),
    "review": ("review", "Đang lập review.md và các sheet", None, None),      # cmd_review reports waiting_approval itself
    "export": ("export", "Đang mã hoá bản cắt thô, một lần", "Đã export bản cắt thô", "done"),
    "capcut": ("export", "Đang ghi bản nháp CapCut trên file gốc", "Đã ghi bản nháp CapCut (không mã hoá)", "done"),
}


def run_with_hub(a, fn) -> None:
    global HUB_RAW
    HUB_RAW = a.raw
    ph = HUB_PHASE[a.cmd]
    phase, doing, done, end_status = ph
    silent_plan = a.cmd == "plan" and getattr(a, "kind", "") == "silent"
    if a.cmd == "plan":
        hub_step(a.work, "measure", "done", "Đã đo xong, bắt đầu lập kế hoạch")
    hub_step(a.work, phase, "running", doing)
    try:
        fn(a)
    except BaseException as e:      # SystemExit with a message is how the script reports a problem
        if not isinstance(e, SystemExit) or e.code not in (0, None):
            hub_step(a.work, phase, "error", f"Lỗi ở {a.cmd}: {e if not isinstance(e, SystemExit) else e.code}")
        raise
    if done:
        extra = {"source_path": str(a.out.resolve()), "out_dir": str(a.out.resolve())} if a.cmd == "export" else {}
        hub_step(a.work, phase, "done" if silent_plan else end_status, done if not silent_plan else "Đã lập kế hoạch (footage không lời)", **extra)


def cmd_look(a) -> None:
    """Measure the picture of every clip (light, sharpness, camera motion) and grab its strip of frames for the Hub's storyboard."""
    ensure_venv("numpy")
    every = [(g, c) for g, cs in clips_of(a.raw).items() for c in cs]
    todo = [(g, c) for g, c in every if a.force or not look_path(a.work, g, c).exists() or (a.frames and not (frames_dir(a.work, g, c) / "index.json").exists())]

    def one(gc):
        g, c = gc
        dst = look_path(a.work, g, c)
        if a.force or not dst.exists():
            d = look_clip(c)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(json.dumps(d), encoding="utf-8")
        else:
            d = json.loads(dst.read_text(encoding="utf-8"))
        n = frames_clip(c, frames_dir(a.work, g, c), d["frames"] / LOOK_FPS, a.step) if a.frames else 0
        return f"{g}/{c.name}: usable {sum(q - p for p, q in d['ranges']):.1f}s of {d['frames'] / LOOK_FPS:.1f}s  {d['why']}" + (f"  {n} frames" if n else "")

    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for i, line in enumerate(ex.map(one, todo), 1):
            print(f"{i}/{len(todo)} {line}", flush=True)
            hub_step(a.work, "measure", "running", f"Đo hình {i}/{len(todo)}: {line.split(':')[0]}", progress=round(100 * i / len(todo)))


def load_look(work: Path, g: str, clip_name: str) -> dict | None:
    p = work / "look" / g / f"{clip_name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def bad_share(lk: dict | None, ranges) -> dict:
    """Seconds of each picture problem inside the ranges (head/tail of the clip not counted: a pick's handle may sit there)."""
    if not lk:
        return {}
    out: dict[str, float] = {}
    for p, q in ranges:
        for ch in lk["bad"][int(p * lk["fps"]):int(q * lk["fps"])]:
            if ch not in ".E":
                out[BAD[ch]] = out.get(BAD[ch], 0) + 1 / lk["fps"]
    return {k: round(v, 1) for k, v in out.items()}


def clips_of(raw: Path) -> dict[str, list[Path]]:
    subs = sorted(d for d in raw.iterdir() if d.is_dir() and not d.name.startswith((".", "_")))
    groups = {d.name: sorted(p for p in d.iterdir() if p.suffix.lower() in VIDEO_EXT) for d in subs}
    groups = {k: v for k, v in groups.items() if v}
    direct = sorted(p for p in raw.iterdir() if p.suffix.lower() in VIDEO_EXT)
    if direct:
        groups[raw.name] = direct
    if not groups:
        sys.exit(f"no clips ({', '.join(sorted(VIDEO_EXT))}) in {raw} or its sub-folders")
    return groups


def clip_path(raw: Path, group: str, clip: str) -> Path:
    p = raw / group / clip
    return p if p.exists() else raw / clip


# ---------------------------------------------------------------- Whisper
def resolve_model(size: str, model_dir: str | None) -> str:
    cands = [Path(model_dir) / f"faster-whisper-{size}" if model_dir else None, Path(model_dir) if model_dir else None] + \
            [d / f"faster-whisper-{size}" for d in model_dirs()]      # $WHISPER_MODEL_DIR, $SVK_MODEL_DIR, <data>/models, <data>/.svk/models, ~/.cache/...
    for c in cands:
        if c and (c / "model.bin").exists():
            print(f"Using local model: {c}", file=sys.stderr)
            return str(c)
    return size


def load_model(size: str, model_dir: str | None, threads: int | None = None):
    """A faster-whisper model on the CPU, or on an NVIDIA card where that is faster (hardware.py). `threads` (default: $SVK_WHISPER_THREADS, else all the CPUs) is what ONE model uses: with several
    worker processes each gets cpus // workers. The process is put at above-normal priority first (Windows: a background Whisper at the
    default priority sat in Ready for minutes while the CPU idled, references/rough-cut.md section 4)."""
    import hardware
    boost_priority()
    return hardware.Whisper(resolve_model(size, model_dir), threads or whisper_threads(1))


def whisper(model, audio, lang: str, prompt: str | None) -> list[dict]:
    # No initial prompt by default: on slate-first takes a prompt made Whisper stop after "ok, two, three" (references/rough-cut.md)
    segs = model.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True,
                               vad_parameters={"min_silence_duration_ms": 400}, condition_on_previous_text=False,
                               beam_size=5, initial_prompt=prompt or None)
    return [{"start": s.start, "end": s.end, "text": s.text.strip(),
             "words": [{"w": w.word.strip(), "s": w.start, "e": w.end, "p": w.probability} for w in (s.words or [])]}
            for s in segs]


_WORKER_MODEL = None


def _tx_init(size: str, model_dir: str | None, threads: int) -> None:
    global _WORKER_MODEL
    _WORKER_MODEL = load_model(size, model_dir, threads)


def _tx_task(t: dict) -> dict:
    """One Whisper job (a whole clip, or ss..to of it) in a worker; writes its JSON where it will be read, so a stopped run resumes."""
    clip, dst = Path(t["clip"]), Path(t["dst"])
    flag = os.environ.get("SVK_TEST_KILL_WORKER_FLAG")      # selftest only: the first worker to get here dies, as one short of memory does
    if flag and not Path(flag).exists():
        Path(flag).write_text("x")
        os._exit(1)
    segs = whisper(_WORKER_MODEL, pcm(clip, t.get("ss"), t.get("to")), t["lang"], t.get("prompt"))
    meta = dict(t["meta"])
    if meta.get("duration") is None:
        meta["duration"] = ffprobe_duration(clip)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({**meta, "segments": segs}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"label": t["label"], "dst": str(dst), "text": " | ".join(x["text"] for x in segs)[:150]}


class WhisperPool:
    """N Whisper workers, each a process with its own model and cpu_threads = cpus // N (one model with every thread did not scale, and a
    single 16-thread process stopped on Windows). N = 1 runs in this process. Jobs go to the longest first so no worker ends alone.
    A worker that dies (out of memory: "mkl_malloc: failed to allocate memory") does not end the run: the jobs without a JSON go again
    with half the workers, down to one."""

    def __init__(self, size: str, model_dir: str | None, jobs: int):
        self.size, self.model_dir, self.jobs = size, model_dir, max(1, jobs)
        if self.jobs > 1:
            import hardware             # measured once here, not by every worker at the same time; one card does not feed four models
            if hardware.whisper_device(resolve_model(size, model_dir)) == "cuda":
                self.jobs = min(self.jobs, 2)
        self.gen, self._lock = 0, threading.Lock()
        self.ex = self._make()

    def _make(self):
        if self.jobs == 1:
            _tx_init(self.size, self.model_dir, whisper_threads(1))
            return ThreadPoolExecutor(1)
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        return ProcessPoolExecutor(max_workers=self.jobs, mp_context=multiprocessing.get_context("spawn"),
                                   initializer=_tx_init, initargs=(self.size, self.model_dir, whisper_threads(self.jobs)))

    def _renew(self, gen: int) -> None:
        with self._lock:
            if gen != self.gen:         # another caller already replaced the broken pool
                return
            self.jobs = max(1, self.jobs // 2)
            old, self.ex, self.gen = self.ex, self._make(), self.gen + 1
            old.shutdown(wait=False, cancel_futures=True)

    def run(self, tasks: list[dict], on_done=None) -> None:
        from concurrent.futures import as_completed
        from concurrent.futures.process import BrokenProcessPool
        pending, n, finished = sorted(tasks, key=lambda t: -t["weight"]), len(tasks), 0
        while pending:
            gen, ex = self.gen, self.ex
            futs = {ex.submit(_tx_task, t): t for t in pending}
            failed = []
            for f in as_completed(futs):
                try:
                    r = f.result()
                except BrokenProcessPool:
                    failed.append(futs[f])
                    continue
                finished += 1
                if on_done:
                    on_done(finished, n, r)
            pending = []
            for t in failed:
                if Path(t["dst"]).exists():         # finished just as its worker went down
                    finished += 1
                    if on_done:
                        on_done(finished, n, {"label": t["label"], "text": "(done)"})
                else:
                    pending.append(t)
            if pending:
                if self.jobs <= 1:
                    sys.exit("a Whisper worker keeps dying even alone: free some memory (close other programs) and run the command again, it resumes")
                print(f"a Whisper worker died (out of memory: mkl_malloc): {len(pending)} job(s) go again with {max(1, self.jobs // 2)} worker(s)",
                      file=sys.stderr, flush=True)
                self._renew(gen)

    def close(self) -> None:
        self.ex.shutdown(wait=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def parse_jobs(v, kind: str = "whisper") -> int:
    """--jobs: a number, or `auto` (Whisper: min(4, cpus // 4); picture work and frames: about half the CPUs)."""
    return auto_jobs(kind) if str(v).lower() == "auto" else max(1, int(v))


def run_whisper_tasks(tasks: list[dict], a, on_done=None, pool: WhisperPool | None = None) -> None:
    """Run the jobs through a pool (a given one, or one made for this call), calling on_done(i, n, result) as they end."""
    if not tasks:
        return
    if pool is not None:
        pool.run(tasks, on_done)
        return
    with WhisperPool(a.model, a.model_dir, min(parse_jobs(a.jobs), len(tasks))) as own:
        own.run(tasks, on_done)


def clip_tasks(a, force: bool) -> list[dict]:
    out = []
    for g, cs in clips_of(a.raw).items():
        for clip in cs:
            dst = a.work / "transcript" / g / f"{clip.name}.json"
            if dst.exists() and not force:
                continue
            out.append({"clip": str(clip), "dst": str(dst), "lang": a.lang, "prompt": a.prompt, "label": f"{g}/{clip.name}",
                        "meta": {"clip": clip.name, "group": g, "duration": None}, "weight": clip.stat().st_size})
    return out


def cmd_transcribe(a) -> None:
    ensure_venv("faster_whisper", "numpy")
    tasks = clip_tasks(a, a.force)
    t0 = time.time()

    def done(i, n, r):
        print(f"{i}/{n} {r['label']}: {r['text']}", flush=True)
        hub_step(a.work, "measure", "running", f"Phiên âm {i}/{n}: {r['label']}", progress=round(100 * i / n))

    run_whisper_tasks(tasks, a, done)
    print(f"transcribed {len(tasks)} clip(s) in {time.time() - t0:.0f} s", flush=True)


# ---------------------------------------------------------------- the rules for one take
def analyse(d: dict, clip: Path, edits=(), ss=None, to=None, energy_fn=None):
    """Transcript of one clip (or of ss..to of it, times relative to ss) -> (chunks with a status, kept segments)."""
    dur = (to - ss) if ss is not None else d["duration"]
    units = []   # Whisper segments with the slate peeled off the front and cues off the back
    for s in d["segments"]:
        ws = [w for w in s["words"] if w["w"]]
        head = []
        while ws and len(head) < 5 and all(x in CUE_WORDS for x in norm(ws[0]["w"])):
            head.append(ws.pop(0))
        if head and not is_cue(wtext(head)):
            ws, head = head + ws, []
        tail = []
        while ws and len(tail) < 6 and all(x in CUE_WORDS for x in norm(ws[-1]["w"])):
            tail.insert(0, ws.pop())
        tn = norm(wtext(tail))
        if tail and not (RETAKE.search(" ".join(tn)) or all(x in {"ok", "oke", "okay", "cắt", "cut"} for x in tn)):
            ws, tail = ws + tail, []
        for part, kind in ((head, "cue"), (ws, "speech"), (tail, "cue")):
            if part:
                units.append({"words": part, "kind": kind})
    # restart inside a take: a unit whose opening comes again within the next 3 units (and what follows is not shorter)
    sp = [k for k, u in enumerate(units) if u["kind"] == "speech"]
    i = 0
    while i < len(sp):
        k, jump = sp[i], i + 1
        ha = norm(wtext(units[k]["words"]))[:4]
        for k2 in sp[i + 1:i + 4]:
            hb = norm(wtext(units[k2]["words"]))[:4]
            before = sum(len(norm(wtext(units[kk]["words"]))) for kk in range(k, k2))
            after = sum(len(norm(wtext(units[kk]["words"]))) for kk in sp[sp.index(k2):])
            if len(ha) >= 2 and SequenceMatcher(None, ha, hb).ratio() >= 0.7 and after >= 0.6 * before:
                for kk in range(k, k2):
                    if units[kk]["kind"] == "speech":
                        units[kk]["kind"] = "restart"
                jump = sp.index(k2)   # the retake starts at k2: go on from there, never mark the retake itself
                break
        i = jump
    chunks = []  # consecutive speech units with gaps <= SPLIT_GAP; a cue or a restart always breaks a chunk
    for u in units:
        if u["kind"] == "restart":
            chunks.append({"words": u["words"], "cue": "ng-restart"})
        elif u["kind"] == "cue" or is_cue(wtext(u["words"])):
            chunks.append({"words": u["words"], "cue": "cue"})
        elif chunks and not chunks[-1]["cue"] and u["words"][0]["s"] - chunks[-1]["words"][-1]["e"] <= SPLIT_GAP:
            chunks[-1]["words"] += u["words"]
        else:
            chunks.append({"words": list(u["words"]), "cue": None})
    for c in chunks:   # countdown glued to the line ("2, 3 next...") or a stutter ("not even | not even 500...")
        if c["cue"]:
            continue
        ws = c["words"]
        nw = [" ".join(norm(w["w"])) for w in ws]
        cut_at = 0
        for j in range(1, min(10, len(ws) - 1)):
            if nw[j - 1] in COUNT and nw[j] in COUNT:
                cut_at = j + 1 + (nw[j + 1] in {"ok", "oke", "okay"} if j + 1 < len(nw) else 0)
            for i2 in range(0, j - 1):
                if nw[i2] and j - i2 <= 4 and nw[i2:i2 + 2] == nw[j:j + 2]:
                    cut_at = max(cut_at, j)
        if 0 < cut_at < len(ws):
            c["stumble"], c["words"] = ws[:cut_at], ws[cut_at:]
    info = []
    for c in chunks:
        if c.get("stumble"):
            st = c["stumble"]
            info.append({"s": st[0]["s"], "e": st[-1]["e"], "text": wtext(st), "n": 0, "status": "stumble"})
        txt = wtext(c["words"])
        info.append({"s": c["words"][0]["s"], "e": c["words"][-1]["e"], "text": txt, "n": len(norm(txt)),
                     "status": c["cue"] or "keep"})
    for c in info:
        if c["status"] != "keep":
            continue
        t = " ".join(norm(c["text"]))
        if c["n"] < MIN_WORDS:
            c["status"] = "short"
        elif c["n"] <= 12 and CREW.search(t + ("?" if c["text"].rstrip().endswith("?") else "")):
            c["status"] = "crew-talk"
        elif RETAKE.search(t[-25:]):
            c["status"] = "ng-retake"
    for i, c in enumerate(info[:-1]):   # a line followed by "again" is NG
        if c["status"] == "keep" and info[i + 1]["status"] in ("cue", "short") and \
                RETAKE.search(" ".join(norm(info[i + 1]["text"]))):
            c["status"] = "ng-retake"
    keep = [c for c in info if c["status"] == "keep"]
    for i, c in enumerate(keep):   # same opening later in the clip: false start; a short repeat of a full take: fragment
        if any(sim(c["text"], later["text"]) >= 0.55 and later["n"] >= 0.6 * c["n"] for later in keep[i + 1:]):
            c["status"] = "ng-restart"
        elif any(e["status"] == "keep" and c["n"] < 0.6 * e["n"] and
                 SequenceMatcher(None, norm(c["text"])[:5], norm(e["text"])[:5]).ratio() >= 0.6 for e in keep[:i]):
            c["status"] = "ng-fragment"
    for o in edits:   # the human's decisions win
        a, b, what = o[:3]
        for c in info:
            if c["s"] >= a - 0.05 and c["e"] <= b + 0.05:
                if what == "trim":
                    if o[3] is not None:
                        c["s"], c["fix_s"] = o[3], True
                    if len(o) > 4 and o[4] is not None:
                        c["e"], c["fix_e"] = o[4], True
                elif what in ("alt", "pick"):
                    c[what] = True
                elif what == "drop":
                    c["status"] = o[3] if len(o) > 3 else "dropped-by-hand"
                elif what == "keep":
                    c["status"] = "keep"
    segments = []
    good = [c for c in info if c["status"] == "keep"]
    if good:
        db = energy_fn() if energy_fn else energy(clip, ss, to)
        groups, g = [], [good[0]]
        for c in good[1:]:
            if any(g[-1]["e"] <= x["s"] < c["s"] and x["status"] != "keep" for x in info):
                groups.append(g)
                g = [c]
            else:
                g.append(c)
        groups.append(g)
        for g in groups:
            k = next(i for i, c in enumerate(info) if c is g[0])
            kl = next(i for i, c in enumerate(info) if c is g[-1])
            lo = info[k - 1]["e"] + GUARD if k > 0 else 0.0
            hi = info[kl + 1]["s"] - GUARD if kl + 1 < len(info) else dur - 0.05
            ranges = []
            for x in g:   # a hand-set point is word-exact: tight and unguarded; otherwise snap to the voice, pad, guard
                s = max(0.0, x["s"] - 0.06) if x.get("fix_s") else \
                    max(snap(db, x["s"], -1, 0.5) - PRE, min(lo, x["s"] - 0.04), 0.0)
                e = min(dur - 0.05, x["e"] + POST) if x.get("fix_e") else \
                    min(snap(db, x["e"], +1, 0.8) + POST, max(hi, x["e"] + 0.04), dur - 0.05)
                if ranges and s <= ranges[-1][1] + 0.3:
                    ranges[-1][1] = e
                else:
                    ranges.append([s, e])
            txt = " ".join(x["text"] for x in g)
            segments.append({"ranges": [[round(p, 3), round(q, 3)] for p, q in ranges], "text": txt, "words": eff(txt),
                             "alt": any(x.get("alt") for x in g), "pick": any(x.get("pick") for x in g)})
    for c in info:
        for key in ("fix_s", "fix_e", "alt", "pick"):
            c.pop(key, None)
    return info, segments


def load_edits(path: Path | None) -> dict:
    if not path:
        return {}
    e = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(e) - {"clips", "voice_only", "broll", "notes"}
    if unknown:
        sys.exit(f"{path}: unknown keys {sorted(unknown)} (clips, voice_only, broll, notes)")
    return e


def subtract(ranges, holes, min_len: float) -> list[list[float]]:
    out = []
    for p, q in ranges:
        pieces = [[p, q]]
        for h0, h1 in holes:
            nxt = []
            for x, y in pieces:
                if h1 <= x or h0 >= y:
                    nxt.append([x, y])
                    continue
                if h0 > x:
                    nxt.append([x, h0])
                if h1 < y:
                    nxt.append([h1, y])
            pieces = nxt
        out += [[round(x, 2), round(y, 2)] for x, y in pieces if y - x >= min_len]
    return out


def broll_of(edit) -> list[list]:
    """edits.json "broll" value: [] (none), [a, b, "note"], or a list of those."""
    if not edit:
        return []
    return [list(edit)] if isinstance(edit[0], (int, float)) else [list(x) for x in edit]


def cmd_plan(a) -> None:
    ensure_venv("numpy")
    edits = load_edits(a.edits)
    groups = clips_of(a.raw)
    plan = {}

    def plan_clip(g: str, clip: Path) -> dict:
        jf = a.work / "transcript" / g / f"{clip.name}.json"
        if a.kind == "silent":   # music, events, ambience: the sound is not speech, only the picture counts
            d = {"duration": ffprobe_duration(clip), "segments": []}
        elif not jf.exists():
            sys.exit(f"no transcript {jf}: run `rough_cut.py transcribe` first (or `plan --kind silent` for footage without speech)")
        else:
            d = json.loads(jf.read_text(encoding="utf-8"))
        key = f"{g}/{clip.name}"
        info, segs = analyse(d, clip, edits.get("clips", {}).get(key, []), energy_fn=lambda: energy_cached(a.work, g, clip))
        e = {"clip": clip.name, "duration": d["duration"], "text": " ".join(s["text"] for s in d["segments"]),
             "chunks": info, "segments": segs}
        if key in edits.get("broll", {}):
            bl = broll_of(edits["broll"][key])
            e["broll"] = [[b[0], b[1]] for b in bl]
            e["note"] = "; ".join(str(b[2]) for b in bl if len(b) > 2)
        elif not segs and a.kind != "talk":
            # no line kept: the clip is a shot. Its usable picture, minus anyone talking (lips moving in a cutaway)
            lp = look_path(a.work, g, clip)
            if not lp.exists():
                lp.parent.mkdir(parents=True, exist_ok=True)
                lp.write_text(json.dumps(look_clip(clip)), encoding="utf-8")
            lk = json.loads(lp.read_text(encoding="utf-8"))
            holes = [(c["s"] - 0.3, c["e"] + 0.3) for c in info]
            e["broll"] = subtract(lk["ranges"], holes, MIN_SHOT)
            e["picture"] = lk["why"]
        if key in edits.get("notes", {}):
            e["note"] = edits["notes"][key]
        vo = set(edits.get("voice_only", {}).get(g, []))
        for s in segs:
            s["voice_only"] = Path(clip.name).stem in vo or clip.name in vo
        return e

    with ThreadPoolExecutor(max_workers=parse_jobs(a.jobs, "picture")) as ex:     # one ffmpeg per clip: the decoding runs side by side
        results = {g: list(ex.map(lambda c, g=g: plan_clip(g, c), clips)) for g, clips in groups.items()}
    for g, out in results.items():
        # takes of one line: consecutive segments (window of 6 lines) whose words match
        lines: list[list[dict]] = []
        for s in (s for e in out for s in e["segments"]):
            best, bestg = 0.0, None
            for grp in lines[-6:]:
                r = max(sim(s["text"], m["text"]) for m in grp)
                if r > best:
                    best, bestg = r, grp
            if best >= 0.45 and bestg is not None:
                bestg.append(s)
            else:
                lines.append([s])
        for n, grp in enumerate(lines, 1):
            cand = [m for m in grp if not m["alt"]]
            mx = max((m["words"] for m in cand), default=0)
            chosen = [m for m in cand if m["words"] >= 0.8 * mx][-1] if cand else None   # the LAST complete take
            if len(grp) == 1 and grp[0]["words"] < 8 and not grp[0]["pick"]:
                chosen = None          # a lone short remark between takes: kept aside, not in the cut
            for m in grp:
                m["line"], m["takes"] = n, len(grp)
                m["role"] = "pick" if (m is chosen or m["pick"]) else "alt"
        plan[g] = out
    a.work.mkdir(parents=True, exist_ok=True)
    (a.work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    write_plan_md(plan, a.work / "plan.md")
    for g, out in plan.items():
        picks = [s for e in out for s in e["segments"] if s["role"] == "pick"]
        secs = sum(q - p for s in picks for p, q in s["ranges"])
        br = [r for e in out for r in e.get("broll", [])]
        print(f"{g}: {len(out)} clips, {sum(e['duration'] for e in out) / 60:.1f} min raw -> {len(picks)} picks, {secs / 60:.1f} min"
              f"; {len(br)} silent shots, {sum(q - p for p, q in br) / 60:.1f} min")
    print(f"wrote {a.work / 'plan.md'}: read it, then `refine`")


def write_plan_md(plan: dict, path: Path) -> None:
    lines = []
    for g, out in plan.items():
        lines.append(f"# {g}\n")
        for e in out:
            lines.append(f"## {e['clip']} ({e['duration']:.1f}s){'  NOTE: ' + e['note'] if e.get('note') else ''}")
            for c in e["chunks"]:
                lines.append(f"  - [{c['status']}] {c['s']:.1f}-{c['e']:.1f}  {c['text']}")
            for s in e["segments"]:
                rr = ", ".join(f"{p:.2f}-{q:.2f}" for p, q in s["ranges"])
                extra = (" VOICE-ONLY" if s.get("voice_only") else "") + (f"  [pass 2: {s['pass2']}]" if s.get("pass2") else "")
                lines.append(f"  => L{s['line']:03d} {s['role']} ({s['takes']} take{'s' if s['takes'] > 1 else ''}) {rr}{extra}")
            if e.get("broll"):
                lines.append("  => b-roll " + ", ".join(f"{p:.2f}-{q:.2f}" for p, q in e["broll"]))
            elif not e["segments"]:
                lines.append("  => nothing usable" + (f" (picture: {e['picture']})" if e.get("picture") else ""))
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def load_plan(work: Path) -> dict:
    p = work / "plan.json"
    if not p.exists():
        sys.exit(f"no {p}: run `rough_cut.py plan` first")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- pass 2
def cmd_refine(a) -> None:
    """Each pick transcribed on its own (short audio = better word timing), the same rules run on it. Conservative: a cut
    moves only where a dropped chunk (slate, NG, crew talk) justifies it; Whisper hearing nothing is no reason to cut."""
    ensure_venv("faster_whisper", "numpy")
    plan = load_plan(a.work)
    tasks = []      # every pick's ranges transcribed on their own, through the pool (resumable: a JSON that exists is kept)
    for g, out in plan.items():
        for e in out:
            clip = clip_path(a.raw, g, e["clip"])
            for s in e["segments"]:
                for p, q in (s.get("ranges_pass1", s["ranges"]) if s["role"] == "pick" else []):
                    jf = a.work / "transcript-pass2" / g / f"{Path(e['clip']).stem}_{p:.3f}.json"
                    if not jf.exists():
                        tasks.append({"clip": str(clip), "ss": p, "to": q, "dst": str(jf), "lang": a.lang, "prompt": None, "weight": q - p,
                                      "label": f"{g}/{e['clip']} {p:.1f}-{q:.1f}",
                                      "meta": {"clip": e["clip"], "in": p, "out": q, "duration": q - p}})

    def done(i, n, r):
        hub_step(a.work, "plan", "running", f"Tinh chỉnh {i}/{n}: {r['label']}", progress=round(100 * i / n))

    t0 = time.time()
    run_whisper_tasks(tasks, a, done, pool=getattr(a, "pool", None))      # rough_batch.py passes the pool it already runs
    if tasks:
        print(f"pass 2: {len(tasks)} range(s) transcribed in {time.time() - t0:.0f} s", flush=True)
    for g, out in plan.items():
        for e in out:
            clip = clip_path(a.raw, g, e["clip"])
            for s in e["segments"]:
                if s["role"] != "pick":
                    continue
                base = s.get("ranges_pass1", s["ranges"])
                new, notes = [], []
                for p, q in base:
                    jf = a.work / "transcript-pass2" / g / f"{Path(e['clip']).stem}_{p:.3f}.json"
                    d = json.loads(jf.read_text(encoding="utf-8"))
                    info, segs = analyse(d, clip, (), p, q)
                    drop = [c for c in info if c["status"] != "keep"]
                    if not segs:
                        new.append([p, q])
                        continue
                    rr = [list(r) for sg in segs for r in sg["ranges"]]
                    if not any(c["e"] <= rr[0][0] + PRE + 0.05 for c in drop):
                        rr[0][0] = 0.0
                    if not any(c["s"] >= rr[-1][1] - POST - 0.05 for c in drop):
                        rr[-1][1] = q - p
                    merged = [rr[0]]
                    for x, y in rr[1:]:
                        if any(merged[-1][1] - 0.6 <= c["s"] and c["e"] <= x + 0.6 for c in drop):
                            merged.append([x, y])
                        else:
                            merged[-1][1] = y
                    new += [[round(p + x, 3), round(p + y, 3)] for x, y in merged]
                    if merged != [[0.0, q - p]]:
                        notes.append("also dropped " + "; ".join(f"{c['status']}: {c['text'][:40]}" for c in drop))
                s["ranges_pass1"], s["ranges"], s["pass2"] = base, new, " | ".join(notes)
                if notes:
                    print(f"{g}/{e['clip']} L{s['line']:03d}: {base} -> {new}  ({' | '.join(notes)[:120]})")
    (a.work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    write_plan_md(plan, a.work / "plan.md")
    print(f"refined {a.work / 'plan.json'}: now `review`")


# ---------------------------------------------------------------- review before encoding
def pick_words(work: Path, g: str, e: dict, s: dict) -> str:
    """The words inside a pick's final ranges: from the pass-2 transcripts when `refine` ran, else from pass 1."""
    words = []   # (absolute time, word)
    p2 = [work / "transcript-pass2" / g / f"{Path(e['clip']).stem}_{p:.3f}.json" for p, _ in s.get("ranges_pass1", [])]
    if p2 and all(f.exists() for f in p2):
        for f in p2:
            d = json.loads(f.read_text(encoding="utf-8"))
            words += [(d["in"] + w["s"], w["w"]) for sg in d["segments"] for w in sg["words"]]
    else:
        d = json.loads((work / "transcript" / g / f"{e['clip']}.json").read_text(encoding="utf-8"))
        words = [(w["s"], w["w"]) for sg in d["segments"] for w in sg["words"]]
    return " ".join(w for t, w in sorted(words) if any(p - 0.05 <= t <= q for p, q in s["ranges"]))


def person_probe(model: str | None):
    """t -> share of 3 frames with a person, using person_matte.py's model; None when the model is missing."""
    ensure_venv("numpy", "onnxruntime")
    import hardware
    import person_matte as pm
    try:
        session = hardware.ort_session(str(pm.find_model(None if model == "auto" else model)))
    except SystemExit as err:
        print(f"--person skipped: {err}", file=sys.stderr)
        return None
    return lambda clip, ts: sum((pm.matte(session, pm.grab(clip, t)) > 127).mean() > 0.02 for t in ts) / len(ts)


def cmd_review(a) -> None:
    plan = load_plan(a.work)
    md = ["# Rough-cut review (read before `export`)\n",
          "Each pick in the order it will be joined. FLAGS: `count` (starts with a countdown), `cue` (ends with ok/again), "
          "`dup Lnnn` (same words as another pick: two takes of one line both picked), `crew?` (sounds like talk with the "
          "crew), `soft`/`shaky`/`dark`/`whip` N s (picture problems inside the pick, from `look`), `nobody?` (no person "
          "found in 3 frames, --person). Fix with edits.json, run `plan` + `refine` again. With --sheets, LOOK at the "
          "pictures: nobody in frame means `voice_only`.\n"]
    person = person_probe(a.person) if a.person else None
    flagged = 0
    for g, out in plan.items():
        picks = sorted(((s, e) for e in out for s in e["segments"] if s["role"] == "pick"),
                       key=lambda x: (x[0]["line"], x[1]["clip"]))
        md += [f"\n## {g}: {len(picks)} picks, {sum(q - p for s, _ in picks for p, q in s['ranges']) / 60:.1f} min\n",
               "| # | Line | Clip | Seconds | Flags | Words |", "|---|---|---|---|---|---|"]
        texts = []
        for i, (s, e) in enumerate(picks, 1):
            words = pick_words(a.work, g, e, s)
            w = norm(words)
            flags = []
            if len(w) >= 2 and w[0] in COUNT and w[1] in COUNT | {"ok"}:
                flags.append("count")
            if w and w[-1] in STRONG and w[-2:] != ["gặp", "lại"]:   # "hẹn gặp lại" (see you) is not a retake
                flags.append("cue")
            for line, t in texts:   # whole-text ratio: versions of a shared line (a CTA) share the opening, not the rest
                tw = norm(t)
                if line != s["line"] and len(w) >= 6 and 0.7 <= len(w) / max(1, len(tw)) <= 1.4 and \
                        SequenceMatcher(None, w, tw).ratio() >= 0.55:
                    flags.append(f"dup L{line:03d}")
            if CREW.search(" ".join(w)):
                flags.append("crew?")
            for k, v in bad_share(load_look(a.work, g, e["clip"]), s["ranges"]).items():
                if v >= 0.5:
                    flags.append(f"{k} {v:.1f}s")
            if person and not s.get("voice_only"):
                p0, q0 = s["ranges"][0][0], s["ranges"][-1][1]
                if person(clip_path(a.raw, g, e["clip"]), [p0 + f * (q0 - p0) for f in (0.15, 0.5, 0.85)]) < 0.5:
                    flags.append("nobody?")
            texts.append((s["line"], words))
            flagged += bool(flags)
            rr = ", ".join(f"{p:.2f}-{q:.2f}" for p, q in s["ranges"])
            md.append(f"| {i} | L{s['line']:03d} | {e['clip']}{' (voice)' if s.get('voice_only') else ''} | {rr} | "
                      f"{' '.join(flags)} | {words[:160]} |")
        if a.sheets and picks:
            sheet = a.work / f"review_{g}.png"
            make_sheet(a.raw, g, picks, sheet, work=a.work, jobs=parse_jobs(a.jobs, "picture"))
            md.append(f"\nPictures: `{sheet.name}` (row = # above; 3 frames per pick)")
        shots = [({"ranges": [r]}, e) for e in out for r in e.get("broll", [])]
        if shots:
            md += [f"\n### {g}: {len(shots)} silent shots, {sum(q - p for s, _ in shots for p, q in s['ranges']) / 60:.1f} min\n",
                   "| # | Clip | Seconds | Picture dropped elsewhere in the clip |", "|---|---|---|---|"]
            md += [f"| B{i} | {e['clip']} | {s['ranges'][0][0]:.2f}-{s['ranges'][0][1]:.2f} | "
                   f"{', '.join(f'{k} {v}s' for k, v in (e.get('picture') or {}).items())} |" for i, (s, e) in enumerate(shots, 1)]
            if a.sheets:
                sheet = a.work / f"review_{g}_broll.png"
                make_sheet(a.raw, g, shots, sheet, work=a.work, jobs=parse_jobs(a.jobs, "picture"))
                md.append(f"\nPictures: `{sheet.name}` (row = B# above): LOOK for empty, accidental or repeated shots; "
                          "drop one with `\"broll\": {\"<group>/<clip>\": []}` or set its range by hand")
    (a.work / "review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"wrote {a.work / 'review.md'}: {flagged} pick(s) flagged")
    hub_step(a.work, "review", "waiting_approval", f"Đã có review.md ({flagged} đoạn cần xem): đọc và nhìn các sheet trước khi export")


def nearest_frame(work: Path | None, g: str, clip: Path, t: float, tol: float = 0.4) -> Path | None:
    """The frame `look` already grabbed for this clip when one lies within `tol` s of t (no seek into the video), else None."""
    if work is None:
        return None
    ix = frames_dir(work, g, clip) / "index.json"
    if not ix.exists():
        return None
    try:
        d = json.loads(ix.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    best = min(d.get("frames") or [], key=lambda f: abs(f["t"] - t), default=None)
    f = frames_dir(work, g, clip) / best["f"] if best and abs(best["t"] - t) <= tol else None
    return f if f and f.exists() else None


def sheet_row(work: Path | None, g: str, clip: Path, times: list[float], out: Path, w: int) -> Path | None:
    """One row of a sheet: the frames side by side. ONE ffmpeg with a seek per frame (it was one process per frame and one more to join
    them: 4 per row, in sequence); a frame `look` grabbed near the time is read from its JPEG instead of seeking into the video."""
    ins, chain = [], []
    for k, t in enumerate(times):
        near = nearest_frame(work, g, clip, t)
        ins += ["-i", str(near)] if near else ["-ss", f"{t:.3f}", "-i", str(clip)]
        chain.append(f"[{k}:v]scale={w}:-2[s{k}]")
    fc = ";".join(chain) + ";" + "".join(f"[s{k}]" for k in range(len(times))) + f"hstack=inputs={len(times)}"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", fc, "-frames:v", "1", str(out)], capture_output=True)
    if r.returncode == 0 and out.exists():
        return out
    tiles = []      # a seek past the end of the clip fails the one command: take the frames that exist, one by one
    for k, t in enumerate(times):
        tp = out.with_name(out.stem + f"_{k}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(clip), "-frames:v", "1", "-vf", f"scale={w}:-2", str(tp)],
                       capture_output=True)
        if tp.exists():
            tiles.append(tp)
    if not tiles:
        return None
    subprocess.run(["ffmpeg", "-v", "error", "-y", *sum((["-i", str(t)] for t in tiles), []), "-filter_complex",
                    "".join(f"[{j}]" for j in range(len(tiles))) + f"hstack=inputs={len(tiles)}" if len(tiles) > 1 else "null", str(out)],
                   capture_output=True)
    return out if out.exists() else None


def make_sheet(raw: Path, g: str, picks, out: Path, w: int = 120, work: Path | None = None, jobs: int = 4) -> None:
    t0 = time.time()
    with tempfile.TemporaryDirectory() as td:
        def build(item):
            i, (s, e) = item
            clip = clip_path(raw, g, e["clip"])
            p, q = s["ranges"][0][0], s["ranges"][-1][1]
            return sheet_row(work, g, clip, [p + f * (q - p) for f in (0.15, 0.5, 0.85)], Path(td) / f"row_{i:03d}.png", w)

        with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:       # rows are independent: grab them side by side
            rows = [r for r in ex.map(build, enumerate(picks)) if r]
        # several columns of rows so a long list stays readable
        cols = 4
        per = -(-len(rows) // cols) if rows else 0
        colfiles = []
        for c in range(cols):
            chunk = rows[c * per:(c + 1) * per]
            if not chunk:
                continue
            cf = Path(td) / f"col_{c}.png"
            ins = sum((["-i", str(r)] for r in chunk), [])
            subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                            f"{''.join(f'[{j}]' for j in range(len(chunk)))}vstack=inputs={len(chunk)}" if len(chunk) > 1
                            else "null", str(cf)], check=False)
            if cf.exists():
                colfiles.append(cf)
        if colfiles:
            ins = sum((["-i", str(c)] for c in colfiles), [])
            pads = "".join(f"[{j}]pad=iw+16:{per * w * 16 // 9 + 64}:0:0:black[p{j}];" for j in range(len(colfiles)))
            subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                            pads + "".join(f"[p{j}]" for j in range(len(colfiles))) + f"hstack=inputs={len(colfiles)}"
                            if len(colfiles) > 1 else "null", str(out)], check=False)
    print(f"  {out.name}: {len(picks)} rows, columns of {per} (read down each column, left to right), {time.time() - t0:.0f} s")


# ---------------------------------------------------------------- export
def encoder_args(name: str) -> list[str]:
    return {"qsv": ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", "18"],
            "nvenc": ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0"],
            "amf": ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"],
            "x264": ["-c:v", "libx264", "-preset", "fast", "-crf", "16"]}[name]


def pick_encoder(want: str) -> str:
    if want != "auto":
        return want
    for name in ("qsv", "nvenc", "amf"):   # a hardware encoder that really opens on this machine (listed is not enough)
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=256x256:rate=30:d=0.2",
                            *encoder_args(name), "-pix_fmt", "nv12" if name == "qsv" else "yuv420p", "-f", "null", "-"],
                           capture_output=True)
        if r.returncode == 0:
            return name
    return "x264"


_ENC_SEM: threading.BoundedSemaphore | None = None


def set_encode_slots(n: int) -> None:
    """At most n encodes at once in this process, however many projects are exporting: a hardware encoder (QSV) has a limit on sessions."""
    global _ENC_SEM
    _ENC_SEM = threading.BoundedSemaphore(max(1, n))


def encoding():
    return _ENC_SEM or nullcontext()


def cmd_export(a) -> None:
    plan = load_plan(a.work)
    names = NAMES[a.names]
    enc = pick_encoder(a.encoder)
    if _ENC_SEM is None:
        set_encode_slots(a.jobs)
    V = encoder_args(enc) + ["-pix_fmt", "nv12" if enc == "qsv" else "yuv420p", "-g", "60"]
    A = ["-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2"]
    print(f"encoder: {enc}")

    def cut(src: Path, p: float, q: float, dst: Path) -> None:
        if dst.exists() and dst.stat().st_size > 0 and not a.force:
            return
        d = q - p
        tmp = dst.with_name(dst.stem + "_part" + dst.suffix)
        with encoding():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{p:.3f}", "-i", str(src), "-t", f"{d:.3f}",
                            "-map", "0:v:0", "-map", "0:a:0?", *V,
                            "-af", f"afade=t=in:d=0.02,afade=t=out:st={max(0.0, d - 0.03):.3f}:d=0.03", *A,
                            "-map_metadata", "-1", "-movflags", "+faststart", str(tmp)], check=True)
        for attempt in range(10):   # Windows: a scanner or the indexer may hold the new file for a moment
            try:
                tmp.replace(dst)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.5)

    jobs, rows, md = [], [], ["# Rough-cut log\n", "Seconds are in the raw clip. `L###` = one line of speech; its pick is in "
                              f"`{names['sel']}` (or `{names['vo']}`), its other takes in `{names['alt']}`.\n"]
    assemblies = {}
    for g, out in plan.items():
        gd = a.out / g
        md += [f"\n## {g}\n", "| Clip | Kept (s) | File | Words (Whisper, unedited) | Dropped |", "|---|---|---|---|---|"]
        picks, voice, shots = [], [], []
        for e in out:
            src = clip_path(a.raw, g, e["clip"])
            stem = Path(e["clip"]).stem
            dropped = "; ".join(f"{c['s']:.1f}-{c['e']:.1f} {c['status']}" for c in e["chunks"] if c["status"] != "keep")
            pic = ", ".join(f"{k} {v}s" for k, v in (e.get("picture") or {}).items())
            if e.get("broll"):
                for k, (p, q) in enumerate(e["broll"]):
                    suf = f"_{'abcdefghijklmnopqrstuvwxyz'[k]}" if len(e["broll"]) > 1 else ""
                    dst = gd / names["broll"] / f"{stem}{suf}.mp4"
                    jobs.append((src, p, q, dst))
                    shots.append((len(shots), dst, q - p))
                    md.append(f"| {stem} | {p:.2f}-{q:.2f} | {names['broll']}/{dst.name} | (no speech) {e.get('note', '')} | "
                              f"{'; '.join(x for x in (dropped, pic) if x)} |")
                    rows.append([g, stem, "broll", "", f"{p:.2f}", f"{q:.2f}", dst.name, e.get("note", "") or pic])
                continue
            if not e["segments"]:
                why = e.get("note") or "; ".join(x for x in (dropped, pic and "picture: " + pic) if x) or "no speech, no usable picture"
                md.append(f"| {stem} | - | - | {e['text'][:80]} | whole clip: {why} |")
                rows.append([g, stem, "dropped", "", "", "", "", why])
                continue
            for s in e["segments"]:
                sub = (names["vo"] if s.get("voice_only") else names["sel"]) if s["role"] == "pick" else names["alt"]
                files = []
                # one clip can hold two takes of one line: number them, or the second overwrites the first
                twin = sum(1 for o in e["segments"] if o["line"] == s["line"] and o["role"] == s["role"]) > 1
                take = f"_t{sum(1 for o in e['segments'][:e['segments'].index(s)] if o['line'] == s['line'] and o['role'] == s['role']) + 1}" \
                    if twin else ""
                for k, (p, q) in enumerate(s["ranges"]):
                    suf = f"_{'abcdefghij'[k]}" if len(s["ranges"]) > 1 else ""
                    dst = gd / sub / f"L{s['line']:03d}_{stem}{take}{suf}.mp4"
                    jobs.append((src, p, q, dst))
                    files.append(dst.name)
                    if s["role"] == "pick":
                        (voice if s.get("voice_only") else picks).append((s["line"], dst, q - p))
                    rows.append([g, stem, s["role"] + ("/voice" if s.get("voice_only") else ""), s["line"],
                                 f"{p:.2f}", f"{q:.2f}", dst.name, s["text"]])
                rr = ", ".join(f"{p:.2f}-{q:.2f}" for p, q in s["ranges"])
                md.append(f"| {stem} | {rr} | {sub}/{', '.join(files)} | L{s['line']:03d} ({s['takes']} takes) "
                          f"{s['text'][:90]} | {dropped} |")
        assemblies[g] = [(picks, ""), (voice, names["vo_sfx"]), (shots, names["br_sfx"])]
    dups = {j[3] for j in jobs if sum(1 for o in jobs if o[3] == j[3]) > 1}
    if dups:
        sys.exit("two ranges would write the same file: " + ", ".join(sorted(str(d) for d in dups)))
    for d in {j[3].parent for j in jobs}:
        d.mkdir(parents=True, exist_ok=True)
    print(f"cutting {len(jobs)} files ({sum(j[2] - j[1] for j in jobs) / 60:.1f} min) with {a.jobs} worker(s)")
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        list(ex.map(lambda j: cut(*j), jobs))
    for g, sets in assemblies.items():
        for items, suffix in sets:
            if not items:
                continue
            items.sort(key=lambda x: (x[0], x[1].name))   # lines in order; silent shots in shooting order
            safe = unicodedata.normalize("NFD", g).encode("ascii", "ignore").decode().replace(" ", "-") or "group"
            rc = a.out / g / f"00_ROUGH-CUT_{safe}{suffix}.mp4"
            lst = a.out / g / "_concat.txt"
            lst.write_text("".join(f"file '{p.as_posix()}'\n" for _, p, _ in items), encoding="utf-8")
            with encoding():
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), *V, *A,
                                "-movflags", "+faststart", str(rc)], check=True)
            lst.unlink()
            t = 0.0
            md.append(f"\nWhere each line sits in `{g}/{rc.name}`:\n")
            for line, p, d in items:
                md.append(f"- {int(t // 60):02d}:{t % 60:05.2f}  {p.parent.name}/{p.name}")
                t += d
            md.append(f"- total {int(t // 60):02d}:{t % 60:05.2f}")
            print(f"{rc}: {t / 60:.1f} min")
    log = a.out / "_log"
    log.mkdir(parents=True, exist_ok=True)
    (log / "cut-log.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    with open(log / "cut-log.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["speaker", "clip", "role", "line", "in_s", "out_s", "file", "words_or_reason"])
        w.writerows(rows)
    (log / "source.json").write_text(json.dumps({"raw": str(a.raw.resolve()), "work": str(a.work.resolve()), "names": a.names},
                                                ensure_ascii=False, indent=1), encoding="utf-8")   # for `capcut` from OUT later
    print(f"wrote {log / 'cut-log.md'}")


def cmd_capcut(a) -> None:
    """The plan as CapCut drafts on the original files: picks (main track), silent shots, other takes."""
    from capcut_draft import drafts_dir, write
    plan = load_plan(a.work)
    names = NAMES[a.names]
    prefix = a.name or a.raw.resolve().name
    canvas = [int(x) for x in a.canvas.lower().split("x")] if a.canvas else None
    out_dir = a.work / "capcut"
    out_dir.mkdir(parents=True, exist_ok=True)
    root = drafts_dir(a.drafts)
    made = []
    for g, out in plan.items():
        picks, alts, shots = [], [], []
        for e in out:
            src = str(clip_path(a.raw, g, e["clip"]))
            for p, q in e.get("broll", []):
                shots.append({"path": src, "in": p, "out": q})
            for s in e["segments"]:
                for k, (p, q) in enumerate(s["ranges"]):
                    (picks if s["role"] == "pick" else alts).append((s["line"], len(picks) + len(alts), k, {"path": src, "in": p, "out": q}))
        drafts = [(f"{prefix} {g}", [x[3] for x in sorted(picks, key=lambda x: x[:3])], "Picks"),
                  (f"{prefix} {g} {names['cc_broll']}", shots, "B-roll"),
                  (f"{prefix} {g} {names['cc_alt']}", [x[3] for x in sorted(alts, key=lambda x: x[:3])] if a.alternates else [], "Alternates")]
        for name, clips, track in drafts:
            if not clips:
                continue
            tl = {"name": name, "tracks": [{"name": track, "clips": clips}]}
            if canvas:
                tl["canvas"] = canvas
            jf = out_dir / f"{name}.json"
            jf.write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
            made.append(write(tl, root, a.replace, a.dry_run))
    print(f"{len(made)} draft(s) {'planned' if a.dry_run else 'written'}; timelines in {out_dir}. Open CapCut: they are in the draft list.")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in ("sessions", "assign", "batch"):      # several projects in one folder: rough_batch.py
        import rough_batch
        sys.exit(rough_batch.main(sys.argv[1:]))
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("transcribe", "look", "plan", "refine", "review", "export", "capcut"):
        p = sub.add_parser(name)
        p.add_argument("raw", type=Path, help="raw clips: one sub-folder per speaker/subject, or the clips directly")
        p.add_argument("--work", type=Path, required=True, help="working folder (outside the repo)")
        if name == "look":
            p.add_argument("--jobs", type=int, default=4, help="clips measured at once (default 4; 4K: 2)")
            p.add_argument("--force", action="store_true", help="measure again even if the JSON exists")
            p.add_argument("--no-frames", dest="frames", action="store_false", help="do not grab the strip of frames of each clip")
            p.add_argument("--step", type=float, help="seconds between frames of the strip (default: about 24 frames per clip)")
        if name in ("transcribe", "refine"):
            p.add_argument("--jobs", default="auto", help="Whisper worker processes, each with its own model and cpus // N threads "
                                                          "(default auto = min(4, cpus // 4); 1 = this process). $SVK_WHISPER_THREADS sets the threads of one model")
            p.add_argument("--model", default="small")
            p.add_argument("--model-dir", help="folder holding faster-whisper-<model>/")
            p.add_argument("--lang", default="vi")
        if name == "transcribe":
            p.add_argument("--prompt", help="Whisper initial prompt (off by default: it can stop Whisper after a slate)")
            p.add_argument("--force", action="store_true", help="transcribe again even if the JSON exists")
        if name in ("plan", "review"):
            p.add_argument("--jobs", default="auto", help="clips analysed / sheet rows grabbed at once (default auto = about half the CPUs)")
        if name == "plan":
            p.add_argument("--edits", type=Path, help="edits.json: the human's decisions")
            p.add_argument("--kind", default="auto", choices=["auto", "talk", "silent"],
                           help="auto: lines from speech, clips with no line become silent shots (default); talk: lines only; "
                                "silent: picture only, the sound is ignored (music, events, ambience)")
        if name == "review":
            p.add_argument("--sheets", action="store_true", help="also a picture per pick (3 frames) to spot nobody in frame")
            p.add_argument("--person", nargs="?", const="auto", metavar="MODEL",
                           help="flag picks with nobody in frame (u2net_human_seg model, see person_matte.py)")
        if name == "export":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--encoder", default="auto", choices=["auto", "qsv", "nvenc", "amf", "x264"])
            p.add_argument("--names", default="en", choices=sorted(NAMES), help="folder names (vi = Vietnamese)")
            p.add_argument("--jobs", type=int, default=2, help="files encoded at once (default 2; 4K: use 1)")
            p.add_argument("--force", action="store_true", help="re-encode files that already exist")
        if name == "capcut":
            p.add_argument("--name", help="project name, the start of every draft's name (default: RAW's folder name)")
            p.add_argument("--names", default="en", choices=sorted(NAMES), help="draft name suffixes (vi = Vietnamese)")
            p.add_argument("--canvas", metavar="WxH", help="e.g. 1080x1920 (default: the footage's own shape, upright)")
            p.add_argument("--no-alternates", dest="alternates", action="store_false", help="no draft of the other takes")
            p.add_argument("--drafts", help="CapCut's drafts folder (default: found per OS, or $SVK_CAPCUT_DRAFTS)")
            p.add_argument("--replace", action="store_true", help="a draft of the same name is moved aside, not refused")
            p.add_argument("--dry-run", action="store_true", help="print the drafts, write nothing")
    a = ap.parse_args()
    boost_priority()        # Windows: above-normal and out of EcoQoS (Whisper workers raise themselves in load_model)
    run_with_hub(a, {"transcribe": cmd_transcribe, "look": cmd_look, "plan": cmd_plan, "refine": cmd_refine, "review": cmd_review,
                     "export": cmd_export, "capcut": cmd_capcut}[a.cmd])


if __name__ == "__main__":
    main()
