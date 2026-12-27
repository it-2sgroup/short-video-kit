#!/usr/bin/env python3
"""A batch of videos cut from one footage library over a few voices: plan, check, look, render, verify, deliver. One engine for every
batch; what belongs to the brand (voices, texts, folders, colours, rules) is in the job folder. Full guide: references/batch.md.

    python scripts/batch.py init JOB [--from OLD_JOB]      # batch.json, voices.json, texts.json (a new batch copies them from the last one)
    python scripts/batch.py voices JOB                     # word times of each voice (Whisper timing, the script's spelling)
    python scripts/batch.py pool JOB                       # what the library holds against what the batch needs
    python scripts/batch.py sheet JOB pool FUNC [--unused] # numbered pictures of the clips of one function, to review by eye
    python scripts/batch.py mark JOB FUNC --keep 1,4,7 --drop 2,3        # the decisions, by the numbers of that sheet
    python scripts/batch.py assign JOB [--apply]           # clips into every scene of every video
    python scripts/batch.py check JOB [N...]               # the gate: clips long enough, no hole, no early repeat, the rules
    python scripts/batch.py sheet JOB plan [N...]          # look BEFORE rendering
    python scripts/batch.py fix JOB 3.4 5.2=RESULT 7.1=w [--apply]       # replace scene 4 of video 3; show RESULT; another stretch
    python scripts/batch.py text JOB                       # role texts and caption style of each video (meta/vNN_text.json)
    python scripts/batch.py render JOB [N...] [--jobs 2]   # resumable: only what changed is rendered again
    python scripts/batch.py verify JOB [N...]              # length, loudness, peak, size, black frames of the finished files
    python scripts/batch.py sheet JOB final [N...]
    python scripts/batch.py deliver JOB FOLDER_NAME [--add 20] [--replace]   # copy to every folder of `deliver`, compare the bytes

N is a list: 1 2 5-9; none = the whole batch. `assign` and `fix` only report until --apply; the plans they replace go to work/plans_prev/.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import batch_plan as bp  # noqa: E402
import batch_text as bt  # noqa: E402
import hardware  # noqa: E402
import montage  # noqa: E402
import process_audio  # noqa: E402

EXAMPLE = SCRIPTS.parent / "assets" / "batch-example"
LUFS, PEAK = -14.0, -1.0


def numbers(items: list[str], count: int) -> list[int]:
    out: list[int] = []
    for x in items:
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", x)
        if not m:
            sys.exit(f"cannot read '{x}': write video numbers such as 1 2 5-9")
        out += range(int(m[1]), int(m[2] or m[1]) + 1)
    if any(not 1 <= n <= count for n in out):
        sys.exit(f"this batch has videos 1-{count}")
    return list(dict.fromkeys(out)) or list(range(1, count + 1))


def ffmpeg(args: list[str], cwd: Path | None = None) -> None:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-900:])


# ---------------------------------------------------------------- setting up
def cmd_init(a) -> int:
    src, root = (a.source or EXAMPLE).expanduser(), a.job.expanduser()
    names = ("batch.json", "voices.json", "texts.json")
    if (root / "batch.json").exists():
        sys.exit(f"{root} is a batch already")
    root.mkdir(parents=True, exist_ok=True)
    for f in names:
        shutil.copyfile(src / f, root / f)
    if a.source:        # the same voices: their word times, reviewed clips, pictures and reject lists come along
        for extra in ("voice", "assets"):
            for f in (src / extra).glob("*_words.json" if extra == "voice" else "*"):
                (root / extra).mkdir(exist_ok=True)
                shutil.copyfile(f, root / extra / f.name)
        for f in ("work/marks.json", "work/probe.json"):
            if (src / f).exists():
                (root / "work").mkdir(exist_ok=True)
                shutil.copyfile(src / f, root / f)
    print(f"created {root}: edit batch.json (videos, library, rules, look), voices.json and texts.json; references/batch.md explains every key")
    return 0


def cmd_voices(job: bp.Job, a) -> int:
    folder = job.path(job.conf["voices"]["dir"])
    failed = 0
    for v, e in enumerate(job.voices, 1):
        out = job.root / f"voice/{v:02d}_words.json"
        if out.exists() and not a.force:
            print(f"keep  {out.name}")
            continue
        out.parent.mkdir(exist_ok=True)
        script = out.with_name(f"{v:02d}_script.txt")
        script.write_text(" ".join(t for _, t in e["lines"]), encoding="utf-8")
        cmd = [sys.executable, "-X", "utf8", str(SCRIPTS / "align_captions.py"), str(folder / e["file"]), "--script", str(script), "--words", "7",
               "--out", str(out.with_name(f"{v:02d}.srt")), "--words-out", str(out)]
        if job.conf["voices"].get("prompt"):
            cmd += ["--prompt", job.conf["voices"]["prompt"]]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        failed += r.returncode != 0
        print(f"{'ok   ' if not r.returncode else 'FAIL '} {e['file']}: {(r.stdout + r.stderr).strip()[-200:]}")
    return 1 if failed else 0


# ---------------------------------------------------------------- clips
def cmd_pool(job: bp.Job, a) -> int:
    clips = job.pool()
    need, secs = collections.Counter(), collections.Counter()
    for n in range(1, job.count + 1):
        for s in bp.slots(job, n):
            need[s["F"]] += 1
            secs[s["F"]] += s["t1"] - s["t0"]
    print(f"{len(clips)} usable clips for {job.count} videos, {sum(need.values())} scenes")
    print(f"{'function':12} {'scenes':>6} {'avg s':>6} {'clips':>6} {'unused':>7} {'reviewed':>9}   by kind")
    short = False
    for f in sorted(set(need) | {c["F"] for c in clips}, key=lambda f: -need[f]):
        c = [x for x in clips if x["F"] == f]
        kinds = collections.Counter(x["kind"] for x in c)
        lack = len(c) < need[f]
        short |= lack
        print(f"{f:12} {need[f]:6} {secs[f] / need[f] if need[f] else 0:6.1f} {len(c):6} {sum(not x['used'] for x in c):7} {sum(x['kept'] for x in c):9}   "
              + " ".join(f"{k} {v}" for k, v in kinds.items()) + ("   ! clips will repeat" if lack else ""))
    return 0


def frame(src: str, t: float, w: int, h: int, label: str = "", vf: str = "") -> bytes:
    """One frame as raw rgb24, exactly w*h*3 bytes (black when it cannot be read)."""
    f = f"{vf}scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    ft = montage.font() if label else None
    if ft:
        f += f",drawtext=fontfile='{ft}':text='{label}':x=2:y=2:fontsize=12:fontcolor=yellow:box=1:boxcolor=black@0.7"
    r = subprocess.run(["ffmpeg", "-v", "error", "-threads", "1", "-ss", f"{max(t, 0):.2f}", "-i", src, "-frames:v", "1", "-vf", f,
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    size = w * h * 3
    return r.stdout[:size] if len(r.stdout) >= size else bytes(size)


def paste(frames: list[bytes], w: int, h: int, cols: int, out: Path) -> None:
    """Rows of `cols` frames into one JPEG."""
    frames = frames + [bytes(w * h * 3)] * (-len(frames) % cols)
    rows = []
    for r in range(0, len(frames), cols):
        line = frames[r:r + cols]
        rows += [f[y * w * 3:(y + 1) * w * 3] for y in range(h) for f in line]
    out.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w * cols}x{h * (len(frames) // cols)}", "-i", "-",
                        "-frames:v", "1", "-q:v", "4", str(out)], input=b"".join(rows), capture_output=True)
    if p.returncode:
        sys.exit(p.stderr.decode(errors="replace"))
    print(f"wrote {out}")


def grab(jobs: list[tuple]) -> list[bytes]:
    with ThreadPoolExecutor(6) as ex:
        return list(ex.map(lambda j: frame(*j), jobs))


def cmd_sheet(job: bp.Job, a) -> int:
    sheets = job.root / "work/sheets"
    if a.what == "pool":
        if len(a.items) != 1:
            sys.exit("sheet JOB pool FUNC: name one function")
        clips = [c for c in job.pool() if c["F"] == a.items[0] and not (a.unused and c["used"]) and not (a.unreviewed and c["kept"])][:a.limit]
        if not clips:
            sys.exit(f"no clip for {a.items[0]}")
        bp.save(job.root / f"work/review_{a.items[0]}.json", [c["src"] for c in clips])
        w, h, per = 84, 149, 3
        fr = grab([(c["src"], min(c["dur"], 4.5) * q, w, h, f"{i} {c['dur']:.1f}s" if q < 0.1 else "") for i, c in enumerate(clips) for q in (0.08, 0.5, 0.9)])
        for g in range(0, len(clips), 56):
            paste(fr[g * per:(g + 56) * per], w, h, 7 * per, sheets / f"pool_{a.items[0]}_{g // 56 + 1}.jpg")
        print(f"{len(clips)} clips, 3 frames each, numbered from 0. Look, then: batch.py mark JOB {a.items[0]} --keep ... --drop ...")
        return 0
    if a.what == "final":
        ns, w, h = numbers(a.items, job.count), 118, 210
        for g in range(0, len(ns), 8):
            todo = []
            for n in ns[g:g + 8]:
                f = final_file(job, n)
                if not f.exists():
                    sys.exit(f"video {n} is not rendered")
                d = bp.probe(str(f))[0]
                todo += [(str(f), t, w, h, f"{n}  {d:.0f}s" if k == 0 else "") for k, t in enumerate([0.05, 1.0, 2.2, 3.5] + [4.5 + (d - 4.65) * i / 11 for i in range(12)])]
            paste(grab(todo), w, h, 16, sheets / f"final_{ns[g]:02d}.jpg")
        return 0
    # plan: 4 frames of the hook, 2 of every other scene; scenes: 3 frames of the scenes named N.i
    w, h, look = 90, 160, "hflip," if job.conf.get("look", {}).get("mirror") else ""
    if a.what == "scenes":
        todo = []
        for x in a.items:
            n, i = map(int, x.split("=")[0].split("."))
            s = job.plan(n)[i - 1]
            todo += [(s["src"], s["ss"] + (s["t1"] - s["t0"]) * s.get("speed", 1) * q, w, h, f"{n}.{i} {s['F'][:4]}" if q < 0.1 else "", look) for q in (0.03, 0.5, 0.95)]
        paste(grab(todo), w, h, 18, sheets / "scenes.jpg")
        return 0
    ns = numbers(a.items, job.count)
    for g in range(0, len(ns), 5):
        frames = []
        for n in ns[g:g + 5]:
            todo = [(s["src"], s["ss"] + (s["t1"] - s["t0"]) * s.get("speed", 1) * q, w, h, f"{n}.{s['i']} {s['F'][:4]}" if j == 0 else "", look)
                    for s in job.plan(n) for j, q in enumerate((0.02, 0.33, 0.66, 0.95) if s["i"] == 1 else (0.1, 0.88))]
            fr = grab(todo)
            frames += fr + [bytes(w * h * 3)] * (-len(fr) % 20)
        paste(frames, w, h, 20, sheets / f"plan_{ns[g]:02d}.jpg")
    return 0


def cmd_mark(job: bp.Job, a) -> int:
    f = job.root / f"work/review_{a.func}.json"
    if not f.exists():
        sys.exit(f"make the sheet first: batch.py sheet JOB pool {a.func}")
    clips, n = bp.load(f), 0
    marks = bp.load(job.marks_file, {"_": 0})
    marks.pop("_", None)
    for spec, change in ((a.keep, {"keep": True, "F": a.func}), (a.drop, {"drop": True}), (a.move, {"keep": True, "F": a.to})):
        for i in [int(x) for x in re.split(r"[ ,]+", spec or "") if x]:
            if not 0 <= i < len(clips):
                sys.exit(f"the sheet has clips 0-{len(clips) - 1}")
            if change.get("F") is None and "drop" not in change:
                sys.exit("--move needs --to FUNC")
            m = marks.setdefault(bp.key(clips[i]), {})
            m.pop("drop", None)
            m.pop("keep", None)
            m.update(change)
            n += 1
    bp.save(job.marks_file, marks)
    print(f"{n} decision(s) saved; {sum('drop' in m for m in marks.values())} clips dropped in all")
    return 0


# ---------------------------------------------------------------- plans
def write_plans(job: bp.Job, plans: dict[int, list]) -> None:
    old = sorted((job.root / "work/plans").glob("v*.json"))
    if old:
        keep = job.root / "work/plans_prev" / time.strftime("%Y%m%d-%H%M%S")
        keep.mkdir(parents=True)
        for f in old:
            shutil.copy2(f, keep / f.name)
        print(f"the plans before this change: {keep}")
    for n, p in plans.items():
        bp.save(job.plan_file(n), p)


def report(job: bp.Job, plans: dict[int, list]) -> None:
    used = job.used_before()
    every = [s for p in plans.values() for s in p if "src" in s]
    fresh = sum(not used[bp.key(s["src"])] for s in every)
    times = collections.Counter(collections.Counter(bp.key(s["src"]) for s in every).values())
    print(f"{len(every)} scenes; {fresh} ({fresh / max(1, len(every)):.0%}) show a clip no earlier video used; shown once {times[1]}, twice {times[2]}, "
          f"more {sum(v for k, v in times.items() if k > 2)}")
    for kind in dict.fromkeys(e["kind"] for e in job.library):
        sh = [bp.share(p, kind) for p in plans.values()]
        print(f"  {kind}: {min(sh):.0%}-{max(sh):.0%} of each video")


def cmd_assign(job: bp.Job, a) -> int:
    plans, fail = bp.assign(job)
    report(job, plans)
    if fail:
        print(f"{len(fail)} scene(s) without a clip: " + ", ".join(fail[:20]) + ("..." if len(fail) > 20 else ""))
        print("Nothing written. Add clips to the library, review more of them, or loosen a rule (references/batch.md).")
        return 1
    if a.apply:
        write_plans(job, plans)
        print(f"{len(plans)} plans written. Next: batch.py check, then batch.py sheet JOB plan and look")
    else:
        print("dry run: --apply writes the plans")
    return 0


def cmd_fix(job: bp.Job, a) -> int:
    plans, fail, changed, dropped = bp.fix(job, a.flags)
    print(f"{len(changed)} scene(s) replaced: {' '.join(changed)}")
    for f in fail:
        print(f"  ! {f}")
    if fail:
        print("Nothing written.")
        return 1
    if a.apply:
        write_plans(job, plans)
        marks = bp.load(job.marks_file, {"_": 0})
        marks.pop("_", None)
        for k in dropped:
            marks[k] = {"drop": True}
        bp.save(job.marks_file, marks)
        print(f"written; {len(dropped)} clip(s) dropped for good. Look: batch.py sheet JOB scenes {' '.join(changed)}")
    else:
        print("dry run: --apply writes the plans")
    return 0


def cmd_check(job: bp.Job, a) -> int:
    ns = numbers(a.items, job.count)
    bad, note = bp.check(job, ns)
    for x in bad:
        print(f"ERROR {x}")
    for x in note:
        print(f"note  {x}")
    print(f"{len(ns)} plan(s): {len(bad)} error(s), {len(note)} note(s)")
    return 1 if bad else 0


def cmd_text(job: bp.Job, a) -> int:
    texts, conf = bp.load(job.root / "texts.json"), job.conf["text"]
    hooks, wrong, seen = texts.get("more_hooks", []), 0, collections.Counter()
    for n in numbers(a.items, job.count):
        v, _ = job.voice(n)
        lot = (n - 1) // len(job.voices)
        hook = hooks[(v * 3 + lot * 7) % len(hooks)] if lot and hooks else None
        spec, bad = bt.build_spec(conf, texts["voices"][str(v)], lot, [s["t0"] for s in job.plan(n)], hook)
        for b in bad:
            print(f"  ! v{n:02d}: {b}")
        wrong += len(bad)
        seen[next((t["lines"][0] for t in spec["texts"] if t["role"] == "hook"), "")] += 1
        bp.save(job.root / f"meta/v{n:02d}_text.json", spec)
    print(f"{sum(seen.values())} text spec(s) in meta/, {len(seen)} different hooks, {wrong} problem(s)")
    return 1 if wrong else 0


# ---------------------------------------------------------------- render
def title(job: bp.Job, n: int) -> str:
    """The voice's `title`, else its file name without the marks a file system or an uploader refuses."""
    _, e = job.voice(n)
    t = e.get("title") or re.sub(r"[^\w\s,\-.()]", "", Path(e["file"]).stem)
    return re.sub(r"\s+", " ", t).strip(" .")


def final_file(job: bp.Job, n: int) -> Path:
    return job.root / "final" / (job.conf.get("file_name", "{n:02d}_{title}").format(n=n, title=title(job, n)) + ".mp4")


def graph(job: bp.Job, plan: list[dict]) -> tuple[list[str], str]:
    """Inputs and filter graph of the picture: every scene cut to whole frames, mirrored, enlarged and given a slow push, joined, and the
    product picture laid over the scenes whose clip does not carry it already."""
    look, pack, fps = job.conf.get("look", {}), job.conf.get("pack"), job.fps
    zoom, push, slow = look.get("zoom", 1.0), look.get("push", 0.0), look.get("slow", {})
    zw, zh = round(1080 * zoom / 2) * 2, round(1920 * zoom / 2) * 2
    mirror, tone = "hflip," if look.get("mirror") else "", "," + look["filter"] if look.get("filter") else ""
    inputs, chain, on = [], [], []
    for k, s in enumerate(plan):
        first, last = round(s["t0"] * fps), round(s["t1"] * fps)
        n, crop, e = last - first, s.get("crop"), job.entry(s["src"])
        still = e.get("pack") == "baked" and not crop         # the clip shows the product picture: no push, no second one
        speed = s.get("speed")
        if not speed and slow and not still and s["role"] in slow["roles"] and k % slow["every"] == slow["offset"] and n >= slow["min_s"] * fps:
            speed = slow["speed"]
        inputs += ["-ss", f"{s['ss']:.2f}", "-t", f"{n / fps * (speed or 1) + 0.5:.2f}", "-i", s["src"]]
        pts = f"setpts={1 / speed:.4f}*(PTS-STARTPTS)," if speed else ""
        cut = f"crop=iw/{crop[0]}:ih/{crop[0]}:(iw-ow)*{crop[1]}:(ih-oh)*{crop[2]}," if crop else ""
        tail = f"setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration=0.5,trim=end_frame={n},setpts=PTS-STARTPTS"
        if still or not push:
            chain.append(f"[{k}:v]{pts}{mirror}{cut}scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,{tail}{tone}[s{k}]")
        else:
            z = f"{zoom}+{push}*on/{n}" if k % 2 == 0 else f"{zoom + push:.3f}-{push}*on/{n}"
            chain.append(f"[{k}:v]{pts}{mirror}{cut}scale=1620:2880:force_original_aspect_ratio=increase:flags=bicubic,crop=1620:2880,{tail},"
                         f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps={fps}{tone}[s{k}]")
        if not still:
            on.append((first, last - 1))
    chain.append("".join(f"[s{k}]" for k in range(len(plan))) + f"concat=n={len(plan)}:v=1:a=0[cv]")
    if pack and on:
        # By frame number, both ends included. With seconds, between() also takes the frame ON the cut: the product stood twice in the first
        # frame of the next scene (seen in a delivered batch).
        inputs += ["-i", str(job.path(pack["image"]))]
        chain.append(f"[cv][{len(plan)}:v]overlay={pack['x']}:{pack['y']}:format=auto:enable='" + "+".join(f"between(n,{a},{b})" for a, b in on) + "'[out]")
    else:
        chain.append("[cv]null[out]")
    return inputs, ";".join(chain)


def digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def stat(p: Path) -> list:
    return [p.stat().st_size, int(p.stat().st_mtime)]


class Renderer:
    def __init__(self, job: bp.Job, force: bool, keep_picture: bool):
        self.job, self.force, self.keep, self.lock = job, force, keep_picture, threading.Lock()
        self.state_file = job.root / "work/render.json"
        self.state = bp.load(self.state_file, {"videos": {}})
        self.voice_locks = collections.defaultdict(threading.Lock)

    def voice(self, v: int, src: Path) -> Path:
        """The voice at -14 LUFS / -1 dBTP, once per voice: the video then gets its sound in one encode instead of three."""
        out = self.job.root / f"work/voice/{v:02d}_level.wav"
        with self.voice_locks[v]:
            if self.force or not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name(out.stem + ".part.wav")
                process_audio.level(src, tmp, LUFS, PEAK, process_audio.stereo(src))
                tmp.replace(out)
        return out

    def one(self, n: int) -> str:
        job, t0 = self.job, time.time()
        plan, (v, e) = job.plan(n), job.voice(n)
        src, spec_file = job.path(job.conf["voices"]["dir"]) / e["file"], job.root / f"meta/v{n:02d}_text.json"
        base, out = job.root / f"work/base/v{n:02d}.mp4", final_file(job, n)
        words, spec = job.words(v), bp.load(spec_file)
        pack = job.conf.get("pack")
        inputs, fg = graph(job, plan)
        sig = {"base": digest(inputs, fg, [stat(Path(s["src"])) for s in plan], stat(job.path(pack["image"])) if pack else 0)}
        sig["final"] = digest(sig["base"], spec, words, stat(src), out.name)
        was = self.state["videos"].get(str(n), {})
        if not self.force and out.exists() and was.get("final") == sig["final"]:
            return "unchanged"
        level = self.voice(v, src)
        ass = job.root / f"work/ass/v{n:02d}.ass"
        ass.parent.mkdir(parents=True, exist_ok=True)
        bt.write_ass(job.conf["text"], spec, words, ass)
        out.parent.mkdir(parents=True, exist_ok=True)
        part = job.root / f"work/v{n:02d}.part.mp4"
        seconds = round(plan[-1]["t1"] * job.fps) / job.fps
        ready = not self.force and base.exists() and was.get("base") == sig["base"]
        if self.keep and not ready:
            base.parent.mkdir(parents=True, exist_ok=True)
            half = base.with_name(base.stem + ".part.mp4")
            hardware.encode(lambda enc: ffmpeg([*inputs, "-filter_complex", fg, "-map", "[out]", "-an", *enc, str(half)]), crf=17)
            half.replace(base)
            self.note(n, {"base": sig["base"]})
        how = "text only" if ready else "picture, then text" if self.keep else "one pass"
        if ready or self.keep:
            sources, chain = ["-i", str(base)], "[0:v]null"
        else:
            sources, chain = inputs, fg.removesuffix("[out]")
        # a relative path: libass's filter cannot take a Windows drive letter without two layers of escapes
        hardware.encode(lambda enc: ffmpeg([*sources, "-i", str(level), "-filter_complex", f"{chain}[pic];[pic]ass=work/ass/{ass.name}[out]", "-map", "[out]",
                                            "-map", f"{sources.count('-i')}:a", "-af", "apad", "-t", f"{seconds:.4f}", *enc, "-c:a", "aac", "-b:a", "192k",
                                            "-ar", "48000", "-movflags", "+faststart", str(part)], cwd=job.root), crf=19)
        if not ready and not self.keep:
            base.unlink(missing_ok=True)        # a picture of an older plan
        if out.exists():            # the version before this one is kept, one step back
            prev = job.root / "work/final_prev" / out.name
            prev.parent.mkdir(parents=True, exist_ok=True)
            out.replace(prev)
        part.replace(out)
        self.note(n, sig if ready or self.keep else {"final": sig["final"], "base": ""})
        return f"{how}, {seconds:.1f} s of video in {time.time() - t0:.0f} s"

    def note(self, n: int, sig: dict) -> None:
        with self.lock:
            self.state["videos"].setdefault(str(n), {}).update(sig)
            bp.save(self.state_file, self.state)


def cmd_render(job: bp.Job, a) -> int:
    ns = numbers(a.items, job.count)
    bad, note = bp.check(job, ns)
    if bad:
        print("\n".join(bad))
        sys.exit("the plans have errors: nothing rendered")
    missing = [n for n in ns if not (job.root / f"meta/v{n:02d}_text.json").exists()]
    if missing:
        sys.exit(f"no text spec for video {missing[0]}: run batch.py text first")
    names = collections.Counter(final_file(job, n).name.lower() for n in range(1, job.count + 1))
    if max(names.values()) > 1:
        sys.exit(f"two videos would be written to {names.most_common(1)[0][0]}: put {{n:02d}} in file_name")
    if note:
        print(f"{len(note)} rule note(s): see batch.py check")
    r, failed = Renderer(job, a.force, a.keep_picture), []

    def work(n: int) -> None:
        try:
            print(f"v{n:02d} {r.one(n)}", flush=True)
        except (RuntimeError, OSError, KeyError, ValueError, SystemExit) as err:      # one broken video does not stop the others
            failed.append(n)
            print(f"v{n:02d} FAILED: {type(err).__name__}: {err}", flush=True)

    hardware.encoder()          # measured before the videos start, not beside them
    t0 = time.time()
    with ThreadPoolExecutor(max(1, a.jobs)) as ex:
        list(ex.map(work, ns))
    print(f"{len(ns) - len(failed)} of {len(ns)} video(s) in {time.time() - t0:.0f} s" + (f"; FAILED: {' '.join(map(str, sorted(failed)))}" if failed else ""))
    return 1 if failed else 0


# ---------------------------------------------------------------- after the render
def cmd_verify(job: bp.Job, a) -> int:
    def one(n: int) -> tuple[int, bool, str]:
        f = final_file(job, n)
        if not f.exists():
            return n, False, "not rendered"
        i, want = bp.probe(str(f)), job.plan(n)[-1]["t1"]
        e = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vf", "fps=10,scale=90:160,blackdetect=d=0.3:pix_th=0.06",
                            "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
        loud, peak = re.findall(r"I:\s+(-?[\d.]+) LUFS", e), re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)
        if not i or not loud or not peak:
            return n, False, "cannot be read, or has no sound"
        black = re.findall(r"black_start:([\d.]+)", e)
        wrong = [t for t, w in ((f"length, planned {want:.2f} s", abs(i[0] - want) > 0.2), ("loudness", abs(float(loud[-1]) - LUFS) > 0.8),
                                ("peak", float(peak[-1]) > -0.5), ("size", i[1:] != [1080, 1920]), (f"black at {', '.join(black)} s", bool(black))) if w]
        return n, not wrong, f"{i[0]:.2f} s  {loud[-1]} LUFS  {peak[-1]} dBTP  {i[1]}x{i[2]}" + (f"  WRONG: {'; '.join(wrong)}" if wrong else "")

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, numbers(a.items, job.count)))
    for n, ok, t in res:
        print(f"v{n:02d} {'ok  ' if ok else 'FAIL'} {t}")
    good = sum(ok for _, ok, _ in res)
    print(f"{good} of {len(res)} pass. Not listened to, and no picture was judged: batch.py sheet JOB final")
    return 0 if good == len(res) else 1


def md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cmd_deliver(job: bp.Job, a) -> int:
    if re.search(r'[\\/:*?"<>|]', a.name) or a.name.strip(" .") != a.name or not a.name:
        sys.exit("FOLDER_NAME is one folder name, without slashes")
    roots = [job.path(d) for d in job.conf.get("deliver", [])]
    if not roots:
        sys.exit("batch.json has no `deliver` folders")
    for r in roots:
        if not r.is_dir():
            sys.exit(f"not there: {r}")
    files = [final_file(job, n) for n in range(1, job.count + 1)]
    lost = [f.name for f in files if not f.exists()]
    if lost:
        sys.exit(f"{len(lost)} video(s) not rendered, e.g. {lost[0]}")
    todo, clash = [], []
    for n, f in enumerate(files, 1):
        name = job.conf.get("file_name", "{n:02d}_{title}").format(n=n + a.add, title=title(job, n)) + ".mp4"
        h = md5(f)
        for r in roots:
            g = r / a.name / name
            if g.exists() and md5(g) == h:
                continue
            if g.exists():
                clash.append(g)
            todo.append((f, g, h))
    if clash and not a.replace:
        print("\n".join(str(g) for g in clash[:10]))
        sys.exit(f"{len(clash)} delivered file(s) differ: nothing copied. --replace keeps the old ones in work/delivered_prev/ and replaces them")
    keep = job.root / "work/delivered_prev" / time.strftime("%Y%m%d-%H%M%S")
    for f, g, h in todo:
        g.parent.mkdir(exist_ok=True)
        if g.exists():
            old = keep / f"{roots.index(g.parent.parent) + 1}" / g.name
            old.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(g, old)
        shutil.copy2(f, g)
        if md5(g) != h:
            sys.exit(f"the copy differs from the file: {g}")
    print(f"{len(files)} video(s) in {len(roots)} folder(s), {len(todo)} copied, bytes compared" + (f"; the {len(clash)} replaced: {keep}" if clash else ""))
    for r in roots:
        print(f"  {r / a.name}: {len(list((r / a.name).glob('*.mp4')))} mp4")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Plan, render and deliver a batch of videos from one footage library.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn, items: str = "") -> argparse.ArgumentParser:
        p = sub.add_parser(name)
        p.add_argument("job", type=Path, help="the batch's folder")
        if items:
            p.add_argument("items", nargs="*", help=items)
        p.set_defaults(fn=fn)
        return p

    add("init", cmd_init).add_argument("--from", dest="source", type=Path, help="an earlier batch: its settings, voices, texts and reviewed clips are copied")
    add("voices", cmd_voices).add_argument("--force", action="store_true", help="align again (the script changed)")
    add("pool", cmd_pool)
    p = sub.add_parser("sheet")
    p.add_argument("job", type=Path)
    p.add_argument("what", choices=["pool", "plan", "scenes", "final"])
    p.add_argument("items", nargs="*", help="pool: one function; scenes: N.i ...; plan, final: video numbers")
    p.add_argument("--unused", action="store_true", help="pool: only clips no earlier video showed")
    p.add_argument("--unreviewed", action="store_true", help="pool: only clips nobody has kept yet")
    p.add_argument("--limit", type=int, default=224, help="pool: at most this many clips (default 224, four sheets)")
    p.set_defaults(fn=cmd_sheet)
    p = add("mark", cmd_mark)
    p.add_argument("func")
    p.add_argument("--keep"), p.add_argument("--drop"), p.add_argument("--move", help="clips that show something else: with --to"), p.add_argument("--to")
    add("assign", cmd_assign).add_argument("--apply", action="store_true")
    add("check", cmd_check, "video numbers")
    p = sub.add_parser("fix")
    p.add_argument("job", type=Path)
    p.add_argument("flags", nargs="+", help="N.i | N.i=FUNC | N.i=w")
    p.add_argument("--apply", action="store_true")
    p.set_defaults(fn=cmd_fix)
    add("text", cmd_text, "video numbers")
    p = add("render", cmd_render, "video numbers")
    p.add_argument("--jobs", type=int, default=2, help="videos at once (default 2: a third only slows the others on 16 threads)")
    p.add_argument("--keep-picture", action="store_true", help="keep the picture without text (work/base, about 50 MB a video): a change of the "
                   "text alone is then three times faster. Without it picture and text are encoded once, faster and one generation better")
    p.add_argument("--force", action="store_true")
    add("verify", cmd_verify, "video numbers")
    p = add("deliver", cmd_deliver)
    p.add_argument("name", help="folder name of this delivery")
    p.add_argument("--add", type=int, default=0, help="add this to every video number (a second batch in the same folder)")
    p.add_argument("--replace", action="store_true", help="replace delivered files that differ; the old ones are kept")
    a = ap.parse_args()
    if a.fn is cmd_init:
        return cmd_init(a)
    return a.fn(bp.Job(a.job), a)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
