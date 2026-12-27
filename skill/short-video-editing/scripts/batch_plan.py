"""The clip pool, the scene plans and their rules for a batch of videos (batch.py). Not a script. Formats and rules: references/batch.md.

A plan is `work/plans/vNN.json`: a list of scenes {i, role, t0, t1, F, kind, src, ss, speed?, crop?}. `F` is what the scene must show (your
own words: HOOK, PAIN, RUN...), `kind` which stock it comes from (your own words too: OWN / BOUGHT...), `ss` where the clip starts.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv"}
MARGIN = 0.08      # seconds of a clip never planned: the last frame of many files cannot be read


def load(p: Path, default=None):
    if not p.exists() and default is not None:
        return default
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(p: Path, data) -> None:
    """Written aside and moved: a stopped run never leaves half a file."""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def key(p) -> str:
    return str(p).replace("\\", "/").lower()


def probe(path: str) -> list[float] | None:
    """[seconds, width, height] with the rotation applied, or None when the file cannot be read."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", path], capture_output=True, text=True, encoding="utf-8")
    try:
        j = json.loads(r.stdout)
        s = j["streams"][0]
        w, h = s["width"], s["height"]
        if any(abs(int(float(d.get("rotation", 0)))) % 180 == 90 for d in s.get("side_data_list", [])):
            w, h = h, w
        return [round(float(j["format"]["duration"]), 3), w, h]
    except (ValueError, KeyError, IndexError):
        return None


class Job:
    """A batch job folder: batch.json (settings), voices.json, texts.json, voice/, meta/, work/, final/."""

    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()
        f = self.root / "batch.json"
        if not f.exists():
            sys.exit(f"{f} not found: make it with `batch.py init {root}`")
        self.conf = load(f)
        self.count, self.fps, self.rules = self.conf["videos"], self.conf.get("fps", 30), self.conf.get("rules", {})
        self.voices = load(self.root / "voices.json")
        self.library = [dict(e, _dir=key(self.path(e["dir"])).rstrip("/") + "/", _rx=re.compile(e.get("match", ""), re.I)) for e in self.conf["library"]]
        self.marks_file, self.probe_file = self.root / "work/marks.json", self.root / "work/probe.json"
        self.marks = {key(k): v for k, v in load(self.marks_file, {"_": 0}).items() if k != "_"}
        self.probes = load(self.probe_file, {"_": 0})
        self._sentences: dict[int, list] = {}
        self.source_rx = re.compile(self.conf.get("source_id") or r"(?!)", re.I)

    def path(self, p: str) -> Path:
        q = Path(p).expanduser()
        return q if q.is_absolute() else self.root / q

    def globs(self, patterns: list[str]) -> list[str]:
        return sorted({os.path.abspath(f) for p in patterns for f in glob.glob(str(self.path(p)))})

    def voice(self, n: int) -> tuple[int, dict]:
        """Voice number and entry of video n: with fewer voices than videos they are taken in turn."""
        v = (n - 1) % len(self.voices) + 1
        return v, self.voices[v - 1]

    def words(self, v: int) -> list[dict]:
        return load(self.root / f"voice/{v:02d}_words.json")

    def plan_file(self, n: int) -> Path:
        return self.root / f"work/plans/v{n:02d}.json"

    def plan(self, n: int) -> list[dict]:
        if not self.plan_file(n).exists():
            sys.exit(f"no plan for video {n}: run `batch.py assign --apply` first")
        return load(self.plan_file(n))

    # ---- clips
    def entry(self, src: str) -> dict:
        """The library entry a file belongs to (the first that matches), {} when none does."""
        k = key(src)
        return next((e for e in self.library if k.startswith(e["_dir"]) and e["_rx"].search(k[len(e["_dir"]):])), {})

    def tags(self, src: str) -> list[str]:
        return self.entry(src).get("tags", []) + self.marks.get(key(src), {}).get("tags", [])

    def source_id(self, src: str) -> str:
        """Clips cut from one original video share an id (`source_id`, a regex on the file name): one video never shows two of them."""
        name = Path(src).name
        m = self.source_rx.search(name)
        return m.group(1) if m else name

    def info(self, src: str) -> list[float] | None:
        k = key(src)
        if k not in self.probes:
            self.probes[k] = probe(src)
        return self.probes[k]

    def probe_all(self, files: list[str]) -> None:
        todo = [f for f in files if key(f) not in self.probes]
        if todo:
            print(f"reading {len(todo)} new clip(s)")
            with ThreadPoolExecutor(8) as ex:
                list(ex.map(self.info, todo))
            save(self.probe_file, self.probes)

    def used_before(self) -> collections.Counter:
        """How many earlier videos showed each clip: counted from the plans of the jobs in `used`, this job's own plans left out."""
        n, own = collections.Counter(), key(self.root / "work/plans") + "/"
        for f in self.globs(self.conf.get("used", [])):
            if not key(f).startswith(own):
                n.update({key(s["src"]) for s in load(Path(f))})
        return n

    def pool(self) -> list[dict]:
        """Every usable clip: {src, F, kind, tags, dur, used, kept, windows}. A mark (work/marks.json) can drop a clip, move it to
        another F, add tags, or limit it to windows [[from, to]...] of seconds."""
        reject = {line.strip().lower() for f in self.conf.get("reject", []) if self.path(f).exists()
                  for line in self.path(f).read_text(encoding="utf-8-sig").splitlines() if line.strip()}
        files, seen = [], set()
        for d in dict.fromkeys(e["dir"] for e in self.library):
            root = self.path(d)
            if not root.is_dir():
                sys.exit(f"library folder not found: {root}")
            for r, _, fs in os.walk(root):
                for f in sorted(fs):
                    p = os.path.join(r, f)
                    # IMG_1.mov beside IMG_1.mp4 is the same shot twice
                    if Path(f).suffix.lower() in VIDEO_EXT and f.lower() not in reject and key(os.path.splitext(p)[0]) not in seen:
                        seen.add(key(os.path.splitext(p)[0]))
                        files.append(p)
        allowed: dict[str, set] = {}
        out = []
        for p in files:
            e = self.entry(p)
            m = self.marks.get(key(p), {})
            if not e or m.get("drop") or not (m.get("F") or e.get("func")):
                continue
            if e.get("only") and not m.get("keep"):
                ok = allowed.setdefault(e["only"], {key(x) for x in load(self.path(e["only"]))})
                if key(p)[len(e["_dir"]):] not in ok:
                    continue
            out.append((p, e, m))
        self.probe_all([p for p, _, _ in out])
        used, clips = self.used_before(), []
        for p, e, m in out:
            i, (lo, hi) = self.info(p), e.get("aspect", [0.4, 0.75])
            if not i or i[0] < e.get("min_s", 1.0):
                continue
            # a clip someone looked at and kept is not judged again by its size, its shape or the `only` list
            if not m.get("keep") and (min(i[1:]) < e.get("min_px", 0) or not lo <= i[1] / i[2] <= hi):
                continue
            clips.append({"src": str(Path(p)), "F": m.get("F") or e["func"], "kind": e["kind"], "tags": self.tags(p), "dur": i[0],
                          "used": used[key(p)], "kept": bool(m.get("keep")), "windows": m.get("windows")})
        return clips

    # ---- what the voice says
    def sentences(self, v: int) -> list[tuple[str, str, float]]:
        """(role, text, start) of each sentence of voice v; the script and the aligned words hold the same words in the same order."""
        if v in self._sentences:
            return self._sentences[v]
        words, k, out = self.words(v), 0, []
        for role, text in self.voices[v - 1]["lines"]:
            out.append((role, text, words[min(k, len(words) - 1)]["start"]))
            k += len(text.split())
        self._sentences[v] = out
        return out

    def spoken(self, n: int, t: float) -> tuple[str, str]:
        s = self.sentences(self.voice(n)[0])
        role, text, _ = s[max([i for i, x in enumerate(s) if x[2] <= t + 0.01] or [0])]
        return role, text

    def clean(self, n: int, s: dict) -> bool:
        """True while the voice claims the good result (`rules.claim`): a scene tagged with one of `claim.ban` would contradict it."""
        c = self.rules.get("claim")
        if not c:
            return False
        role, text = self.spoken(n, (s["t0"] + s["t1"]) / 2)
        return role not in c.get("except_roles", []) and bool(re.search(c["words"], text, re.I))


# ---------------------------------------------------------------- the empty scenes
def slots(job: Job, n: int) -> list[dict]:
    """The scenes of video n without clips. `slots.from` (plans of earlier jobs with the same voices) keeps a rhythm that was already
    approved; without it every sentence is cut into scenes of about `slots.pace` seconds and `slots.funcs` says what each role shows."""
    v, _ = job.voice(n)
    conf, found = job.conf.get("slots", {}), []
    for f in job.globs(conf.get("from", [])):
        m = re.search(r"v(\d+)\.json$", f)
        if m and (int(m[1]) - 1) % len(job.voices) + 1 == v:
            found.append(f)
    if found:
        plan = load(Path(found[(n - 1) // len(job.voices) % len(found)]))
        out = []
        for s in plan:
            e = job.entry(s["src"])
            f = s.get("F") or job.marks.get(key(s["src"]), {}).get("F") or e.get("func")
            if not f:
                sys.exit(f"{found[0]}: {s['src']} is in no library entry, so the scene has no function: add an entry (batch.json, library)")
            out.append({"role": s.get("role", ""), "t0": s["t0"], "t1": s["t1"], "F": f, "kind": s.get("kind") or e["kind"]})
        return out
    rnd, sent, out = random.Random(f"{job.conf.get('seed', 1)}-{n}"), job.sentences(v), []
    end = job.words(v)[-1]["end"] + 0.3
    pace, first = conf.get("pace", 1.4), conf.get("hook", 3.0)
    for i, (role, _, a) in enumerate(sent):
        a, b = (0.0 if i == 0 else a), (sent[i + 1][2] if i + 1 < len(sent) else end)
        if i == 0:
            cut = [first] if b - a > first + 0.8 else []
            a2 = a + first if cut else b
        else:
            cut, a2 = [], a
        k = max(1, round((b - a2) / pace)) if b - a2 > 0.05 else 0
        w = [rnd.uniform(0.8, 1.25) for _ in range(k)]
        marks = [a] + [a + x for x in cut] + ([] if not k else [a2 + (b - a2) * sum(w[:j + 1]) / sum(w) for j in range(k)])
        if i == 0 and not cut:
            marks = [a, b]
        for t0, t1 in zip(marks[:-1], marks[1:]):
            funcs = conf["funcs"][role]
            f = conf.get("first", funcs[0]) if not out else funcs[len(out) % len(funcs)]
            out.append({"role": role, "t0": round(t0, 3), "t1": round(t1, 3), "F": f, "kind": conf.get("kind", {}).get(f, job.library[0]["kind"])})
    return out


def share(plan: list[dict], kind: str) -> float:
    return sum(s["t1"] - s["t0"] for s in plan if s["kind"] == kind) / plan[-1]["t1"]


# ---------------------------------------------------------------- clips into scenes
class Assigner:
    def __init__(self, job: Job, clips: list[dict]):
        self.job, self.rules = job, job.rules
        self.rnd = random.Random(job.conf.get("seed", 1))
        self.by: dict[tuple, list] = collections.defaultdict(list)
        self.clip = {key(c["src"]): c for c in clips}
        for c in clips:
            self.by[c["F"], c["kind"]].append(c)
        self.uses = collections.defaultdict(list)       # clip -> [(video, ss, length)]
        self.sources = collections.defaultdict(list)    # source id -> [video]
        self.tags = collections.Counter()               # (video, tag) -> scenes

    def put(self, n: int, s: dict) -> None:
        k = key(s["src"])
        self.uses[k].append((n, s["ss"], (s["t1"] - s["t0"]) * s.get("speed", 1)))
        self.sources[self.job.source_id(s["src"])].append(n)
        for t in self.job.tags(s["src"]):
            self.tags[n, t] += 1

    def window(self, c: dict, need: float) -> tuple[float, float] | None:
        """(start, speed): a stretch of the clip not shown yet; a clip a little short is slowed down, never below `min_speed`."""
        taken = [(ss, ln) for _, ss, ln in self.uses[key(c["src"])]]
        best = None
        for a, b in c["windows"] or [[0.0, c["dur"]]]:
            b = min(b, c["dur"] - MARGIN)
            t = a
            while t == a or t + need <= b:
                speed = min(1.0, (b - t) / need)
                free = all(t + need * speed <= ss + 0.2 * ln or t >= ss + 0.8 * ln for ss, ln in taken)
                if speed >= self.rules.get("min_speed", 0.72) and free and (best is None or speed > best[1]):
                    best = (round(t, 2), round(speed, 3))
                    if speed == 1:
                        return best
                t += 0.25
        return best

    def find(self, n: int, s: dict, func: str, kind: str, relax: int, video_sources: set) -> dict | None:
        r, need, claim, best = self.rules, s["t1"] - s["t0"], self.job.clean(n, s), None
        gap = r.get("repeat_gap", 40) / (1, 2, 5)[relax]
        ban = set(r.get("claim", {}).get("ban", [])) if claim else set()
        role = self.job.spoken(n, (s["t0"] + s["t1"]) / 2)[0]
        for c in self.by[func, kind]:
            k, sid, uses = key(c["src"]), self.job.source_id(c["src"]), self.uses[key(c["src"])]
            if sid in video_sources or any(abs(m - n) < gap for m, _, _ in uses):
                continue
            if func in r.get("unique", []) and (uses or (c["used"] and not relax)):
                continue
            if func in r.get("reviewed_only", []) and not c["kept"]:
                continue
            if ban & set(c["tags"]) or any(self.tags[n, t] >= r.get("per_video", {}).get(t, 99) or role not in r.get("only_roles", {}).get(t, [role])
                                           for t in c["tags"]):
                continue
            w = self.window(c, need)
            if not w:
                continue
            near = sum(abs(m - n) < 20 for m in self.sources[sid])
            cost = (min(c["used"], 4) - (1.5 if not c["used"] else 0) + 3 * len(uses) + 0.6 * near + 2 * (1 - w[1])
                    + (0 if c["kept"] else 1.2) + self.rnd.random() * 0.5)
            if best is None or cost < best[0]:
                best = (cost, c, w)
        if not best:
            return None
        _, c, (ss, speed) = best
        return {"src": c["src"], "ss": ss, "F": func, "kind": kind, **({"speed": speed} if speed < 0.995 else {})}

    def fill(self, n: int, plan: list[dict], s: dict) -> bool:
        """Put a clip into scene s: the rules first, then a shorter distance between repeats, then `fallback` functions."""
        taken = {self.job.source_id(q["src"]) for q in plan if "src" in q and q is not s}
        kinds = [s["kind"]] + [k for k in dict.fromkeys(e["kind"] for e in self.job.library) if k != s["kind"]]
        for func in [s["F"]] + self.rules.get("fallback", {}).get(s["F"], []):
            for relax in (0, 1, 2):
                for k in kinds:
                    limit = self.rules.get("max_share", {}).get(k)
                    if limit and k != s["kind"] and share(plan, k) + (s["t1"] - s["t0"]) / plan[-1]["t1"] > limit:
                        continue
                    got = self.find(n, s, func, k, relax, taken)
                    if got:
                        for old in ("speed", "crop"):
                            s.pop(old, None)
                        s.update(got)
                        self.put(n, s)
                        return True
        return False


def trim_share(job: Job, n: int, plan: list[dict]) -> None:
    """Bring each kind under `max_share`: the longest scenes change kind first; a `pinned` function (someone holding the product exists only
    in one kind) is shortened instead, and the piece cut off goes to its fallback."""
    r = job.rules
    pinned = set(r.get("pinned", []))
    for kind, limit in r.get("max_share", {}).items():
        other = next((e["kind"] for e in job.library if e["kind"] != kind), None)
        if not other:
            continue
        for s in sorted(plan[1:], key=lambda s: s["t0"] - s["t1"]):
            if share(plan, kind) > limit and s["kind"] == kind and s["F"] not in pinned:
                s["kind"] = other
        while share(plan, kind) > limit + 0.002:
            held = [s for s in plan[1:] if s["kind"] == kind and s["F"] in pinned and r.get("fallback", {}).get(s["F"]) and s["t1"] - s["t0"] > 1.6]
            if not held:
                break
            s = max(held, key=lambda s: s["t1"] - s["t0"])
            length, over = s["t1"] - s["t0"], (share(plan, kind) - limit) * plan[-1]["t1"]
            cut = min(max(over, 1.3), length - 1.6)
            rest = {**s, "F": r["fallback"][s["F"]][0], "kind": other}
            if cut < 1.25:
                if len(held) == 1:
                    break
                s.update(F=rest["F"], kind=other)
                continue
            mid = round(s["t0"] + cut, 3)
            plan.insert(plan.index(s), {**rest, "t1": mid})
            s["t0"] = mid


def split_long(job: Job, plan: list[dict]) -> None:
    limit, pinned, k = job.rules.get("max_scene", 5.2), set(job.rules.get("pinned", [])), 1
    while k < len(plan):
        s = plan[k]
        if s["t1"] - s["t0"] > limit and s["F"] not in pinned:
            mid = round((s["t0"] + s["t1"]) / 2, 3)
            plan.insert(k + 1, {**s, "t0": mid})
            s["t1"] = mid
            continue
        k += 1


def assign(job: Job) -> tuple[dict[int, list], list[str]]:
    clips = job.pool()
    a = Assigner(job, clips)
    plans = {n: slots(job, n) for n in range(1, job.count + 1)}
    fail = []
    lo, hi = job.rules.get("hook", [3.0, 4.0])
    supply = collections.Counter((c["F"], c["kind"]) for c in clips)
    # hooks first: a kind with a maximum share goes to the longest videos, where it weighs least, and only while the scenes that exist in no
    # other kind (`pinned`) leave room for it
    capped, pinned = job.rules.get("max_share", {}), set(job.rules.get("pinned", []))
    every = list(dict.fromkeys(e["kind"] for e in job.library))
    for n in sorted(plans, key=lambda n: -plans[n][-1]["t1"]):
        p, s = plans[n], plans[n][0]
        ok = False
        fixed = {k: sum(q["t1"] - q["t0"] for q in p[1:] if q["kind"] == k and q["F"] in pinned) for k in capped}
        fits = [k for k in capped if (fixed[k] + lo) / p[-1]["t1"] <= capped[k]]
        for kind in fits + [k for k in every if k not in capped] + [k for k in capped if k not in fits]:
            s["kind"], s["t1"] = kind, min(lo, p[1]["t1"] - 0.8) if len(p) > 1 else p[0]["t1"]
            if a.by[s["F"], kind] and a.fill(n, p, s):
                ok = True
                break
        if not ok:
            fail.append(f"v{n:02d}.1 {s['F']}")
            continue
        if len(p) > 1:      # a hook may run on to `hi` seconds while its clip does
            c = a.clip[key(s["src"])]
            room = (max([w[1] for w in c["windows"]] if c["windows"] else [c["dur"]]) - MARGIN - s["ss"]) if "speed" not in s else 0
            s["t1"] = round(max(s["t1"], min(hi, room, p[1]["t1"] - 0.8)), 3)
            p[1]["t0"] = s["t1"]
    todo = []
    for n, p in plans.items():
        split_long(job, p)
        trim_share(job, n, p)
        todo += [(n, s) for s in p[1:]]
    demand = collections.Counter(s["F"] for _, s in todo)
    room = {f: sum(v for (g, _), v in supply.items() if g == f) / d for f, d in demand.items()}
    todo.sort(key=lambda x: (room[x[1]["F"]] > 1.5 and room[x[1]["F"]], -(x[1]["t1"] - x[1]["t0"])))      # the scarcest function chooses first
    for n, s in todo:
        if not a.fill(n, plans[n], s):
            fail.append(f"v{n:02d} {s['t0']:.1f}-{s['t1']:.1f}s {s['F']}")
    for p in plans.values():
        for i, s in enumerate(p):
            s["i"] = i + 1
    return plans, fail


def fix(job: Job, flags: list[str]) -> tuple[dict[int, list], list[str], list[str], set]:
    """flags `N.i`, `N.i=FUNC` (show something else) or `N.i=w` (same clip, another stretch). A clip flagged without `=w` is dropped for good
    and replaced wherever the batch shows it. Returns plans, failures, changed scenes, dropped clips."""
    plans = {n: job.plan(n) for n in range(1, job.count + 1)}
    want: dict[tuple, str | None] = {}
    for f in flags:
        m = re.fullmatch(r"(\d+)\.(\d+)(?:=(\w+))?", f)
        if not m or int(m[1]) not in plans or not 1 <= int(m[2]) <= len(plans[int(m[1])]):
            sys.exit(f"cannot read '{f}': write VIDEO.SCENE, VIDEO.SCENE=FUNCTION or VIDEO.SCENE=w")
        want[int(m[1]), int(m[2])] = m[3]
    dropped = {key(plans[n][i - 1]["src"]) for (n, i), t in want.items() if t != "w"}
    for n, p in plans.items():
        for i, s in enumerate(p, 1):
            if key(s["src"]) in dropped:
                want.setdefault((n, i), None)
    clips = [c for c in job.pool() if key(c["src"]) not in dropped]
    a = Assigner(job, clips)
    for n, p in plans.items():
        for i, s in enumerate(p, 1):
            if (n, i) not in want:
                a.put(n, s)
    fail, changed = [], []
    for (n, i), t in sorted(want.items(), key=lambda x: plans[x[0][0]][x[0][1] - 1]["t0"] - plans[x[0][0]][x[0][1] - 1]["t1"]):
        s = plans[n][i - 1]
        if t == "w":
            k, need = key(s["src"]), s["t1"] - s["t0"]
            a.uses[k].append((n, s["ss"], need * s.get("speed", 1)))
            w = a.window(a.clip[k], need) if k in a.clip else None
            if not w:
                fail.append(f"{n}.{i}: no other stretch of {Path(s['src']).name}")
                continue
            s.pop("speed", None)
            s.update(ss=w[0], **({"speed": w[1]} if w[1] < 0.995 else {}))
            a.put(n, s)
        else:
            if t:
                s["F"] = t
            old = s["src"]
            if not a.fill(n, plans[n], s):
                s["src"] = old
                fail.append(f"{n}.{i}: nothing left for {s['F']} ({s['t1'] - s['t0']:.1f} s)")
                continue
        changed.append(f"{n}.{i}")
    return plans, fail, changed, dropped


# ---------------------------------------------------------------- the gate before a render
def check(job: Job, ns: list[int]) -> tuple[list[str], list[str]]:
    """(errors, notes). Errors stop a render: a hole between scenes, a clip that ends before its scene, a missing file. Notes are rules."""
    r, bad, note, seen = job.rules, [], [], collections.defaultdict(list)
    plans = {n: job.plan(n) for n in ns}
    job.probe_all([s["src"] for p in plans.values() for s in p if Path(s["src"]).exists()])
    for n, p in plans.items():
        if abs(p[0]["t0"]) > 0.01:
            bad.append(f"v{n:02d} starts at {p[0]['t0']} s, not 0")
        for a, b in zip(p, p[1:]):
            if abs(a["t1"] - b["t0"]) > 0.01:
                bad.append(f"v{n:02d}: hole or overlap between scenes {a['i']} and {b['i']}")
        tags = collections.Counter()
        for s in p:
            at, mine = f"v{n:02d}.{s['i']}", job.tags(s["src"])
            if not Path(s["src"]).exists():
                bad.append(f"{at}: file is gone: {s['src']}")
                continue
            i, need = job.info(s["src"]), (s["t1"] - s["t0"]) * s.get("speed", 1)
            if not i or s["ss"] + need > i[0] + 0.05:
                bad.append(f"{at}: the clip has {i[0] if i else 0:.1f} s, the scene needs {s['ss']} + {need:.1f} s ({Path(s['src']).name})")
            if job.marks.get(key(s["src"]), {}).get("drop"):
                note.append(f"{at}: this clip was dropped in the review ({Path(s['src']).name})")
            role = job.spoken(n, (s["t0"] + s["t1"]) / 2)[0]
            if job.clean(n, s) and set(mine) & set(r["claim"]["ban"]):
                note.append(f"{at}: the voice claims the result, the picture is '{', '.join(mine)}'")
            for t in mine:
                tags[t] += 1
                if role not in r.get("only_roles", {}).get(t, [role]):
                    note.append(f"{at}: '{t}' while the voice is in role {role}")
            seen[key(s["src"])].append(n)
        for t, m in r.get("per_video", {}).items():
            if tags[t] > m:
                note.append(f"v{n:02d}: {tags[t]} scenes '{t}' (at most {m})")
        for kind, m in r.get("max_share", {}).items():
            if share(p, kind) > m + 0.005:
                note.append(f"v{n:02d}: {share(p, kind):.0%} of the time is {kind} (at most {m:.0%})")
    for k, v in seen.items():
        near = min((b - a for a, b in zip(v, v[1:])), default=999)
        if near < r.get("repeat_gap", 40):
            note.append(f"{Path(k).name} in videos {', '.join(map(str, v))}: closer than {r.get('repeat_gap', 40)} videos")
    return bad, note
