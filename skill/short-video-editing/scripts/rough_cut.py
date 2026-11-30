#!/usr/bin/env python3
"""Rough cut (selects) of raw talking takes: which take of each line, which seconds of it, nothing else.

An editor's rough cut of a shoot where someone talks to camera: drop the slate/countdown ("ok, two, three"), the
director's "again", false starts, talk with the crew between takes, the dead air before and after; keep each line's best
take (the last complete one) with a little handle on both sides, and keep the other takes of the line as alternates.
No grade, no effects, hard cuts. Full method, thresholds and the pitfalls met: references/rough-cut.md.

    python scripts/rough_cut.py transcribe RAW --work WORK           # Whisper, one JSON per clip (WORK/transcript/)
    python scripts/rough_cut.py plan       RAW --work WORK [--edits edits.json]
    python scripts/rough_cut.py refine     RAW --work WORK           # pass 2: each chosen range transcribed alone, tightened
    python scripts/rough_cut.py review     RAW --work WORK [--sheets]   # READ THIS before exporting: text + pictures of the picks
    python scripts/rough_cut.py export     RAW --work WORK --out OUT [--encoder auto|qsv|nvenc|amf|x264] [--names en|vi]

RAW holds one sub-folder per speaker (or the clips directly). WORK keeps transcripts, plan.json, plan.md, review.md: put it
outside the repo (e.g. $SVK_DATA/jobs/<job>/work/rough-cut). OUT gets, per speaker: 00_ROUGH-CUT_<speaker>.mp4 (the picks
in shooting order), 00_ROUGH-CUT_<speaker>_VOICE.mp4 (picks whose picture is unusable, marked in edits.json), 01_selects/,
02_alternates/, 03_broll/, 04_voice-only/, and OUT/_log/cut-log.md + .csv (every clip: kept seconds, file, words, why the
rest was dropped).

edits.json holds the human's decisions after reading plan.md / review.md (all keys optional):
    {"clips": {"SPEAKER/CLIP_A.MP4": [[0.7, 5.5, "drop", "crew-talk"],   # chunks inside a..b are dropped
                                      [15.0, 26.0, "trim", null, 23.9],  # chunk inside a..b: new start/end (word time)
                                      [21.9, 24.3, "alt"],               # keep, but only as an alternate
                                      [58.0, 70.0, "pick"]]},            # keep as a pick even if another take wins
     "voice_only": {"SPEAKER": ["CLIP_B"]},          # nobody in frame: the voice is usable, the picture is not
     "broll": {"SPEAKER/CLIP_C.MP4": [0.0, 3.9, "silent cutaway"]},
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
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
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
NAMES = {"en": {"sel": "01_selects", "alt": "02_alternates", "broll": "03_broll", "vo": "04_voice-only", "vo_sfx": "_VOICE"},
         "vi": {"sel": "01_take-chon", "alt": "02_take-phu", "broll": "03_canh-khong-thoai", "vo": "04_giong-doc-khong-hinh",
                "vo_sfx": "_GIONG-DOC"}}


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
    cands = [Path(model_dir) / f"faster-whisper-{size}" if model_dir else None,
             Path(model_dir) if model_dir else None,
             Path(os.environ["WHISPER_MODEL_DIR"]) / f"faster-whisper-{size}" if os.environ.get("WHISPER_MODEL_DIR") else None,
             Path(os.environ["SVK_DATA"]) / "models" / f"faster-whisper-{size}" if os.environ.get("SVK_DATA") else None,
             Path.home() / ".cache" / "short-video-kit" / "models" / f"faster-whisper-{size}"]
    for c in cands:
        if c and (c / "model.bin").exists():
            print(f"Using local model: {c}", file=sys.stderr)
            return str(c)
    return size


def load_model(size: str, model_dir: str | None):
    from faster_whisper import WhisperModel
    m = resolve_model(size, model_dir)
    try:
        return WhisperModel(m, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    except RuntimeError:   # some MKL builds fail "mkl_malloc" on int8 (seen on Windows 11)
        return WhisperModel(m, device="cpu", compute_type="int8_float32", cpu_threads=os.cpu_count() or 4)


def whisper(model, audio, lang: str, prompt: str | None) -> list[dict]:
    # No initial prompt by default: on slate-first takes a prompt made Whisper stop after "ok, two, three" (references/rough-cut.md)
    segs, _ = model.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True,
                               vad_parameters={"min_silence_duration_ms": 400}, condition_on_previous_text=False,
                               beam_size=5, initial_prompt=prompt or None)
    return [{"start": s.start, "end": s.end, "text": s.text.strip(),
             "words": [{"w": w.word.strip(), "s": w.start, "e": w.end, "p": w.probability} for w in (s.words or [])]}
            for s in segs]


def cmd_transcribe(a) -> None:
    ensure_venv("faster_whisper", "numpy")
    model = load_model(a.model, a.model_dir)
    groups = clips_of(a.raw)
    todo = [(g, c) for g, cs in groups.items() for c in cs]
    for i, (g, clip) in enumerate(todo, 1):
        dst = a.work / "transcript" / g / f"{clip.name}.json"
        if dst.exists() and not a.force:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        segs = whisper(model, pcm(clip), a.lang, a.prompt)
        dst.write_text(json.dumps({"clip": clip.name, "group": g, "duration": ffprobe_duration(clip), "segments": segs},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{i}/{len(todo)} {g}/{clip.name}: {' | '.join(s['text'] for s in segs)[:150]}", flush=True)


# ---------------------------------------------------------------- the rules for one take
def analyse(d: dict, clip: Path, edits=(), ss=None, to=None):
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
        db = energy(clip, ss, to)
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


def cmd_plan(a) -> None:
    ensure_venv("numpy")
    edits = load_edits(a.edits)
    groups = clips_of(a.raw)
    plan = {}
    for g, clips in groups.items():
        out = []
        for clip in clips:
            jf = a.work / "transcript" / g / f"{clip.name}.json"
            if not jf.exists():
                sys.exit(f"no transcript {jf}: run `rough_cut.py transcribe` first")
            d = json.loads(jf.read_text(encoding="utf-8"))
            key = f"{g}/{clip.name}"
            info, segs = analyse(d, clip, edits.get("clips", {}).get(key, []))
            e = {"clip": clip.name, "duration": d["duration"], "text": " ".join(s["text"] for s in d["segments"]),
                 "chunks": info, "segments": segs}
            if key in edits.get("broll", {}):
                b = edits["broll"][key]
                e["broll"], e["note"] = [b[0], b[1]], (b[2] if len(b) > 2 else "")
            if key in edits.get("notes", {}):
                e["note"] = edits["notes"][key]
            vo = set(edits.get("voice_only", {}).get(g, []))
            for s in segs:
                s["voice_only"] = Path(clip.name).stem in vo or clip.name in vo
            out.append(e)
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
        print(f"{g}: {len(out)} clips, {sum(e['duration'] for e in out) / 60:.1f} min raw -> {len(picks)} picks, {secs / 60:.1f} min")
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
                lines.append(f"  => b-roll {e['broll'][0]:.2f}-{e['broll'][1]:.2f}")
            elif not e["segments"]:
                lines.append("  => nothing usable")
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
    model = None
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
                    if not jf.exists():
                        model = model or load_model(a.model, a.model_dir)
                        jf.parent.mkdir(parents=True, exist_ok=True)
                        jf.write_text(json.dumps({"clip": e["clip"], "in": p, "out": q, "duration": q - p,
                                                  "segments": whisper(model, pcm(clip, p, q), a.lang, None)},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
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


def cmd_review(a) -> None:
    plan = load_plan(a.work)
    md = ["# Rough-cut review (read before `export`)\n",
          "Each pick in the order it will be joined. FLAGS: `count` (starts with a countdown), `cue` (ends with ok/again), "
          "`dup Lnnn` (same words as another pick: two takes of one line both picked), `crew?` (sounds like talk with the "
          "crew). Fix with edits.json, run `plan` + `refine` again. With --sheets, LOOK at the pictures: nobody in frame "
          "means `voice_only`.\n"]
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
            texts.append((s["line"], words))
            flagged += bool(flags)
            rr = ", ".join(f"{p:.2f}-{q:.2f}" for p, q in s["ranges"])
            md.append(f"| {i} | L{s['line']:03d} | {e['clip']}{' (voice)' if s.get('voice_only') else ''} | {rr} | "
                      f"{' '.join(flags)} | {words[:160]} |")
        if a.sheets:
            sheet = a.work / f"review_{g}.png"
            make_sheet(a.raw, g, picks, sheet)
            md.append(f"\nPictures: `{sheet.name}` (row = # above; 3 frames per pick)")
    (a.work / "review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"wrote {a.work / 'review.md'}: {flagged} pick(s) flagged")


def make_sheet(raw: Path, g: str, picks, out: Path, w: int = 120) -> None:
    with tempfile.TemporaryDirectory() as td:
        rows = []
        for i, (s, e) in enumerate(picks):
            clip = clip_path(raw, g, e["clip"])
            p, q = s["ranges"][0][0], s["ranges"][-1][1]
            tiles = []
            for k, f in enumerate((0.15, 0.5, 0.85)):
                t = Path(td) / f"{i:03d}_{k}.png"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{p + f * (q - p):.3f}", "-i", str(clip),
                                "-frames:v", "1", "-vf", f"scale={w}:-2", str(t)], check=False)
                if t.exists():
                    tiles.append(t)
            if tiles:
                row = Path(td) / f"row_{i:03d}.png"
                ins = sum((["-i", str(t)] for t in tiles), [])
                subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
                                f"{''.join(f'[{j}]' for j in range(len(tiles)))}hstack=inputs={len(tiles)}" if len(tiles) > 1
                                else "null", str(row)], check=False)
                if row.exists():
                    rows.append(row)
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
    print(f"  {out.name}: {len(picks)} picks, columns of {per} (read down each column, left to right)")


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


def cmd_export(a) -> None:
    plan = load_plan(a.work)
    names = NAMES[a.names]
    enc = pick_encoder(a.encoder)
    V = encoder_args(enc) + ["-pix_fmt", "nv12" if enc == "qsv" else "yuv420p", "-g", "60"]
    A = ["-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2"]
    print(f"encoder: {enc}")

    def cut(src: Path, p: float, q: float, dst: Path) -> None:
        if dst.exists() and dst.stat().st_size > 0 and not a.force:
            return
        d = q - p
        tmp = dst.with_name(dst.stem + "_part" + dst.suffix)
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
        picks, voice = [], []
        for e in out:
            src = clip_path(a.raw, g, e["clip"])
            stem = Path(e["clip"]).stem
            dropped = "; ".join(f"{c['s']:.1f}-{c['e']:.1f} {c['status']}" for c in e["chunks"] if c["status"] != "keep")
            if e.get("broll"):
                p, q = e["broll"]
                dst = gd / names["broll"] / f"{stem}.mp4"
                jobs.append((src, p, q, dst))
                md.append(f"| {stem} | {p:.2f}-{q:.2f} | {names['broll']}/{dst.name} | (no speech) {e.get('note', '')} | |")
                rows.append([g, stem, "broll", "", f"{p:.2f}", f"{q:.2f}", dst.name, e.get("note", "")])
                continue
            if not e["segments"]:
                why = e.get("note") or dropped or "no speech"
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
        assemblies[g] = [(picks, ""), (voice, names["vo_sfx"])]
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
            items.sort(key=lambda x: (x[0], x[1].name))
            safe = unicodedata.normalize("NFD", g).encode("ascii", "ignore").decode().replace(" ", "-") or "group"
            rc = a.out / g / f"00_ROUGH-CUT_{safe}{suffix}.mp4"
            lst = a.out / g / "_concat.txt"
            lst.write_text("".join(f"file '{p.as_posix()}'\n" for _, p, _ in items), encoding="utf-8")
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
    print(f"wrote {log / 'cut-log.md'}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("transcribe", "plan", "refine", "review", "export"):
        p = sub.add_parser(name)
        p.add_argument("raw", type=Path, help="raw clips: one sub-folder per speaker, or the clips directly")
        p.add_argument("--work", type=Path, required=True, help="working folder (outside the repo)")
        if name in ("transcribe", "refine"):
            p.add_argument("--model", default="small")
            p.add_argument("--model-dir", help="folder holding faster-whisper-<model>/")
            p.add_argument("--lang", default="vi")
        if name == "transcribe":
            p.add_argument("--prompt", help="Whisper initial prompt (off by default: it can stop Whisper after a slate)")
            p.add_argument("--force", action="store_true", help="transcribe again even if the JSON exists")
        if name == "plan":
            p.add_argument("--edits", type=Path, help="edits.json: the human's decisions")
        if name == "review":
            p.add_argument("--sheets", action="store_true", help="also a picture per pick (3 frames) to spot nobody in frame")
        if name == "export":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--encoder", default="auto", choices=["auto", "qsv", "nvenc", "amf", "x264"])
            p.add_argument("--names", default="en", choices=sorted(NAMES), help="folder names (vi = Vietnamese)")
            p.add_argument("--jobs", type=int, default=2, help="files encoded at once (default 2; 4K: use 1)")
            p.add_argument("--force", action="store_true", help="re-encode files that already exist")
    a = ap.parse_args()
    {"transcribe": cmd_transcribe, "plan": cmd_plan, "refine": cmd_refine, "review": cmd_review, "export": cmd_export}[a.cmd](a)


if __name__ == "__main__":
    main()
