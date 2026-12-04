#!/usr/bin/env python3
"""Rough cut of a folder that holds SEVERAL projects: split it by shooting session, name the projects, move the clips, then cut all
projects with one queue of CPU instead of one project at a time. The per-project steps are rough_cut.py's own (look, transcribe, plan, refine,
review, export); this adds the three things around them. Method and the numbers: references/rough-cut.md section 1b.

    python scripts/rough_cut.py sessions ROOT --work-root WR [--gap-min 40] [--listen 3]
        clips of ROOT grouped by shooting session (a gap in the modification times of more than --gap-min minutes starts a new one);
        WR/sessions.json + sessions.md + sessions/session_NN.png (one labelled frame per clip, to LOOK at); --listen N also has Whisper
        listen to the first 50 s of N clips per session, to name the project of a session whose picture says nothing.
    python scripts/rough_cut.py assign ROOT --work-root WR --map projects.json [--apply]
        projects.json: {"<project>": ["session:1", "session:3", "CLIP_X.MP4"]}; a dry run until --apply: then the clips are MOVED (never copied)
        into ROOT/<project>/ and ROOT/_projects.csv records clip -> project.
    python scripts/rough_cut.py batch ROOT --work-root WR [--kind auto|silent] [--silent A,B] [--jobs auto] [--only A,B]
        every project folder of ROOT: its campaign on the Workflow Hub, look + transcribe of ALL projects through one queue (Whisper
        workers, memory permitting), and as soon as a project has its transcripts and its picture measure: plan -> refine -> review --sheets,
        without waiting for the others. Ends with every project at the human gate (review.md, sheets, Hub "Chờ duyệt").
    python scripts/rough_cut.py batch ROOT --work-root WR --export --out-root OR [--approve A,B] [--jobs 2] [--names vi]
        exports the projects whose review was approved (on the Hub, or named in --approve: the human said so in the chat), all through ONE
        pool of encoder sessions (--jobs counts over the whole group: a hardware encoder has a session limit).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rough_cut as rc  # noqa: E402
from _svk import auto_jobs  # noqa: E402
from _venv import ensure_venv  # noqa: E402

SESSION_GAP_MIN = 40
LISTEN_S = 50


# ---------------------------------------------------------------- sessions
def root_clips(root: Path) -> list[Path]:
    """The clips lying directly in ROOT (what a folder of several projects looks like before it is sorted), oldest first."""
    return sorted((p for p in root.iterdir() if p.is_file() and p.suffix.lower() in rc.VIDEO_EXT), key=lambda p: (p.stat().st_mtime, p.name))


def split_sessions(clips: list[Path], gap_min: float = SESSION_GAP_MIN) -> list[list[Path]]:
    """Clips (oldest first) cut into sessions wherever two neighbours are more than gap_min minutes apart."""
    out: list[list[Path]] = []
    for c in clips:
        if out and c.stat().st_mtime - out[-1][-1].stat().st_mtime <= gap_min * 60:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def session_sheet(clips: list[Path], out: Path, cols: int = 8, width: int = 150) -> None:
    """One frame per clip, the clip's name burnt in (when this ffmpeg has drawtext), tiled into one PNG."""
    import contact_sheet as cs
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        def grab(item):
            i, c = item
            cs.grab(c, 0.35 * max(0.2, cs.duration(c)), width, Path(td) / f"{i:04d}.png", label=c.stem[-14:])
        with ThreadPoolExecutor(max_workers=auto_jobs("picture")) as ex:
            list(ex.map(grab, enumerate(clips)))
        rows = -(-len(clips) // cols)
        cs.tile(str(Path(td) / "%04d.png"), cols, rows, out)


def cmd_sessions(a) -> int:
    root, wr = a.root.resolve(), a.work_root
    clips = root_clips(root)
    if not clips:
        print(f"no clips directly in {root}", file=sys.stderr)
        return 1
    wr.mkdir(parents=True, exist_ok=True)
    (wr / "sessions").mkdir(exist_ok=True)
    durs = {}
    with ThreadPoolExecutor(max_workers=auto_jobs("picture")) as ex:
        for c, d in zip(clips, ex.map(rc.ffprobe_duration, clips)):
            durs[c] = d
    sessions = []
    for n, grp in enumerate(split_sessions(clips, a.gap_min), 1):
        sessions.append({"id": n, "start": datetime.fromtimestamp(grp[0].stat().st_mtime).isoformat(timespec="minutes"),
                         "end": datetime.fromtimestamp(grp[-1].stat().st_mtime).isoformat(timespec="minutes"),
                         "minutes": round(sum(durs[c] for c in grp) / 60, 1), "heard": [],
                         "clips": [{"name": c.name, "size_mb": round(c.stat().st_size / 2**20, 1), "duration": round(durs[c], 1)} for c in grp]})
        session_sheet(grp, wr / "sessions" / f"session_{n:02d}.png")
    if a.listen:
        ensure_venv("faster_whisper", "numpy")
        tasks, owner = [], {}
        for s in sessions:
            names = [c["name"] for c in s["clips"]]
            pick = sorted({names[round(i * (len(names) - 1) / max(1, a.listen - 1))] for i in range(min(a.listen, len(names)))})
            for nm in pick:
                dst = wr / "sessions" / "listen" / f"{Path(nm).stem}.json"
                owner[str(dst)] = (s, nm)
                if not dst.exists():
                    tasks.append({"clip": str(root / nm), "ss": 0.0, "to": min(LISTEN_S, durs[root / nm]), "dst": str(dst), "lang": a.lang, "prompt": None,
                                  "weight": (root / nm).stat().st_size, "label": nm, "meta": {"clip": nm, "in": 0.0, "duration": None}})
        ns = argparse.Namespace(model=a.model, model_dir=None, jobs=a.jobs)
        rc.run_whisper_tasks(tasks, ns, lambda i, n, r: print(f"listen {i}/{n} {r['label']}: {r['text'][:80]}", flush=True))
        for dst, (s, nm) in owner.items():
            d = json.loads(Path(dst).read_text(encoding="utf-8"))
            s["heard"].append({"clip": nm, "text": " ".join(x["text"] for x in d["segments"])[:240]})
    (wr / "sessions.json").write_text(json.dumps({"root": str(root), "gap_min": a.gap_min, "sessions": sessions}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = [f"# Sessions of {root.name}\n", f"A new session starts after a gap of more than {a.gap_min:g} min between modification times. "
          "LOOK at each `sessions/session_NN.png`, name the projects, then write projects.json for `assign`.\n",
          "| # | From | To | Clips | Min | First clips | Heard |", "|---|---|---|---|---|---|---|"]
    for s in sessions:
        md.append(f"| {s['id']} | {s['start']} | {s['end']} | {len(s['clips'])} | {s['minutes']} | "
                  f"{', '.join(Path(c['name']).stem for c in s['clips'][:3])} … | {' / '.join(h['text'][:70] for h in s['heard'])} |")
    (wr / "sessions.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nwrote {wr / 'sessions.json'} and {len(sessions)} sheet(s) in {wr / 'sessions'}: look at them, name the projects, then `assign`")
    return 0


# ---------------------------------------------------------------- assign
def safe_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "-", s).strip(" .") or "project"


def cmd_assign(a) -> int:
    root = a.root.resolve()
    info = json.loads((a.work_root / "sessions.json").read_text(encoding="utf-8"))
    by_session = {s["id"]: [c["name"] for c in s["clips"]] for s in info["sessions"]}
    mapping = json.loads(a.map.read_text(encoding="utf-8"))
    moves: dict[str, str] = {}      # clip name -> project
    for proj, items in mapping.items():
        for it in items:
            m = re.fullmatch(r"session:(\d+)", str(it))
            names = by_session.get(int(m.group(1)), []) if m else [str(it)]
            if m and not names:
                print(f"no session {m.group(1)} in sessions.json", file=sys.stderr)
                return 1
            for nm in names:
                if nm in moves and moves[nm] != safe_name(proj):
                    print(f"{nm} is in two projects: {moves[nm]} and {proj}", file=sys.stderr)
                    return 1
                if not (root / nm).is_file():
                    print(f"{nm}: not in {root} (already moved?)", file=sys.stderr)
                    return 1
                moves[nm] = safe_name(proj)
    per: dict[str, int] = {}
    for nm, proj in moves.items():
        per[proj] = per.get(proj, 0) + 1
    rest = [c.name for c in root_clips(root) if c.name not in moves]
    print("\n".join(f"  {proj}: {n} clip(s)" for proj, n in per.items()))
    print(f"  left where they are: {len(rest)} clip(s)" + (f" ({', '.join(rest[:5])}{' …' if len(rest) > 5 else ''})" if rest else ""))
    if not a.apply:
        print("dry run: nothing moved. Run again with --apply to MOVE the clips (a rename inside ROOT: no copy, no extra space).")
        return 0
    log = root / "_projects.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["clip", "project", "moved_at"])
        for nm, proj in moves.items():
            (root / proj).mkdir(exist_ok=True)
            os.replace(root / nm, root / proj / nm)
            w.writerow([nm, proj, datetime.now().isoformat(timespec="seconds")])
    print(f"moved {len(moves)} clip(s); table: {log}")
    return 0


# ---------------------------------------------------------------- batch
def project_dirs(root: Path, only: set[str] | None) -> list[Path]:
    out = []
    for d in sorted(root.iterdir()):
        if d.is_dir() and not d.name.startswith(("_", ".")) and (not only or d.name in only) and \
                any(p.suffix.lower() in rc.VIDEO_EXT for p in d.rglob("*") if p.is_file()):
            out.append(d)
    return out


def register(a, proj: Path, work: Path, silent: bool) -> str:
    """The project's campaign on the Workflow Hub (found again when it exists); '' when the Hub is switched off."""
    if a.hub == "off" or os.environ.get("SVK_HUB", "").lower() in ("off", "0", "no"):
        return ""
    import flow_hub
    import hub_store as HS
    jd = flow_hub.default_jobs_dir()
    c = HS.rough_register(jd, proj, work, title=f"{a.root.resolve().name} — {proj.name}")
    HS.rough_configure(jd, c["slug"], kind="silent" if silent else "auto", names=a.names,
                       out_dir=str(a.out_root / proj.name) if a.out_root else None)
    return c["slug"]


def ns_for(a, proj: Path, work: Path, **kw) -> argparse.Namespace:
    base = dict(raw=proj, work=work, jobs=a.jobs, model=a.model, model_dir=a.model_dir, lang=a.lang, prompt=None, force=False, edits=None,
                kind="auto", sheets=True, person="auto" if a.person else None, frames=True, step=None, pool=None)
    base.update(kw)
    return argparse.Namespace(**base)


def run_phase(cmdname: str, fn, ns, silent: bool = False) -> None:
    """What run_with_hub does for one command, for a project of the batch (no global state: several projects run at once)."""
    phase, doing, done, end_status = rc.HUB_PHASE[cmdname]
    rc.hub_step(ns.work, phase, "running", doing, raw=ns.raw)
    try:
        fn(ns)
    except BaseException as e:
        rc.hub_step(ns.work, phase, "error", f"Lỗi ở {cmdname}: {e if not isinstance(e, SystemExit) else e.code}", raw=ns.raw)
        raise
    if done:
        rc.hub_step(ns.work, phase, "done" if (silent and cmdname == "plan") else end_status,
                    "Đã lập kế hoạch (footage không lời)" if (silent and cmdname == "plan") else done, raw=ns.raw)


def cmd_batch(a) -> int:
    root, wr = a.root.resolve(), a.work_root.resolve()
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    projects = project_dirs(root, only)
    if not projects:
        print(f"no project folder with clips in {root}: run `sessions` and `assign` first", file=sys.stderr)
        return 1
    silent_set = {x.strip() for x in a.silent.split(",")} if a.silent else set()
    silent = {p.name: (a.kind == "silent" or p.name in silent_set) for p in projects}
    if a.export:
        return export_batch(a, projects, wr, silent)
    ensure_venv("faster_whisper", "numpy")
    works = {p.name: wr / safe_name(p.name) for p in projects}
    for p in projects:
        works[p.name].mkdir(parents=True, exist_ok=True)
        rc.HUB_RAW_BY_WORK[str(works[p.name])] = p
        slug = register(a, p, works[p.name], silent[p.name])
        print(f"{p.name}: {sum(len(c) for c in rc.clips_of(p).values())} clip(s), {'silent' if silent[p.name] else 'talk'}" + (f", campaign {slug}" if slug else ""), flush=True)
    jobs = rc.parse_jobs(a.jobs)
    need_tx = any(not s for s in silent.values())
    pool = rc.WhisperPool(a.model, a.model_dir, jobs) if need_tx else None
    ready: "queue.Queue[str | None]" = queue.Queue()
    state = {p.name: {"look": False, "tx": silent[p.name]} for p in projects}      # a silent project needs no transcript
    lock = threading.Lock()
    report: dict[str, str] = {}

    def mark(name: str, what: str) -> None:
        with lock:
            state[name][what] = True
            if state[name]["look"] and state[name]["tx"]:
                ready.put(name)

    def look_all() -> None:
        for p in projects:
            try:
                rc.cmd_look(ns_for(a, p, works[p.name], jobs=a.look_jobs))
            except BaseException as e:      # one project failing must not stop the others
                report[p.name] = f"look failed: {e}"
                rc.hub_step(works[p.name], "measure", "error", f"Lỗi ở look: {e}", raw=p)
            mark(p.name, "look")

    def transcribe_all() -> None:
        owner, left, total = {}, {}, {}
        try:
            tasks = []
            for p in projects:
                if silent[p.name]:
                    continue
                ts = rc.clip_tasks(ns_for(a, p, works[p.name]), False)
                total[p.name] = left[p.name] = len(ts)
                owner.update({t["dst"]: p for t in ts})
                tasks += ts
                if not ts:
                    mark(p.name, "tx")

            def done(i, n, r):
                p = owner[r["dst"]]
                print(f"transcribe {i}/{n} {r['label']}: {r['text'][:60]}", flush=True)
                left[p.name] -= 1
                k = total[p.name] - left[p.name]
                rc.hub_step(works[p.name], "measure", "running", f"Phiên âm {k}/{total[p.name]}: {r['label']}", raw=p, progress=round(100 * k / total[p.name]))
                if left[p.name] == 0:
                    mark(p.name, "tx")

            pool.run(tasks, done)
        except BaseException as e:
            for p in projects:
                if not silent[p.name] and left.get(p.name, 1):
                    report[p.name] = f"transcribe failed: {e}"
                    mark(p.name, "tx")

    def post() -> None:
        for _ in projects:
            name = ready.get()
            p, w = next(x for x in projects if x.name == name), works[name]
            if name in report and "failed" in report[name]:
                continue
            try:
                kind = "silent" if silent[name] else "auto"
                if not silent[name]:
                    rc.hub_step(w, "measure", "done", "Đã đo hình và phiên âm", raw=p)
                run_phase("plan", rc.cmd_plan, ns_for(a, p, w, kind=kind), silent[name])
                if not silent[name]:
                    run_phase("refine", rc.cmd_refine, ns_for(a, p, w, pool=pool))
                run_phase("review", rc.cmd_review, ns_for(a, p, w))
                report[name] = "waiting for approval"
            except BaseException as e:
                report[name] = f"failed: {e}"

    t0 = time.time()
    threads = [threading.Thread(target=look_all, name="look"), threading.Thread(target=post, name="post")]
    if need_tx:
        threads.append(threading.Thread(target=transcribe_all, name="transcribe"))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if pool:
        pool.close()
    print(f"\n{len(projects)} project(s) in {time.time() - t0:.0f} s:")
    for p in projects:
        print(f"  {p.name}: {report.get(p.name, '?')}  -> {works[p.name] / 'review.md'}")
    print("Every project waits at its own review gate: read review.md, look at the sheets, approve on the Hub (or say so in the chat), then `batch --export`.")
    return 0 if all(v == "waiting for approval" for v in report.values()) else 1


def approved_on_hub(work: Path, proj: Path) -> bool:
    try:
        import flow_hub
        import hub_store as HS
        jd = flow_hub.default_jobs_dir()
        for c in HS.list_campaigns(jd):
            rcut = HS.rough_of(c)
            if rcut.get("work_dir") and Path(rcut["work_dir"]).resolve() == work.resolve():
                return (rcut.get("review") or {}).get("decision") == "approved"
    except Exception:
        pass
    return False


def export_batch(a, projects: list[Path], wr: Path, silent: dict[str, bool]) -> int:
    if not a.out_root:
        print("--export needs --out-root", file=sys.stderr)
        return 2
    chat = {x.strip() for x in a.approve.split(",")} if a.approve else set()
    todo = []
    for p in projects:
        w = wr / safe_name(p.name)
        ok = p.name in chat or approved_on_hub(w, p)
        print(f"  {p.name}: {'approved' if ok else 'NOT approved: skipped (approve it on the Hub, or name it in --approve when the human said so)'}")
        if ok and (w / "plan.json").exists():
            todo.append((p, w))
    if not todo:
        print("nothing approved to export", file=sys.stderr)
        return 1
    rc.set_encode_slots(a.jobs_export)          # one pool of encoder sessions for the whole group
    fails = []

    def one(item):
        p, w = item
        out = a.out_root / f"{safe_name(p.name)}-cattho"
        ns = argparse.Namespace(raw=p, work=w, out=out, encoder=a.encoder, names=a.names, jobs=a.jobs_export, force=False)
        rc.hub_step(w, "export", "running", "Đang mã hoá bản cắt thô (nhiều dự án chung một hàng đợi mã hoá)", raw=p)
        try:
            rc.cmd_export(ns)
        except BaseException as e:
            fails.append(p.name)
            rc.hub_step(w, "export", "error", f"Lỗi ở export: {e}", raw=p)
            return
        rc.hub_step(w, "export", "done", "Đã export bản cắt thô", raw=p, source_path=str(out.resolve()), out_dir=str(out.resolve()))
        print(f"{p.name}: exported to {out}", flush=True)

    for p, w in todo:
        rc.HUB_RAW_BY_WORK[str(w)] = p
    with ThreadPoolExecutor(max_workers=max(1, min(len(todo), 3))) as ex:       # projects side by side; the encodes share the slots
        list(ex.map(one, todo))
    return 1 if fails else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("sessions", "assign", "batch"):
        p = sub.add_parser(name)
        p.add_argument("root", type=Path, help="the folder holding the clips of several projects")
        p.add_argument("--work-root", type=Path, required=True, help="where each project's work folder (transcripts, plan, review) goes: outside the repo")
        if name == "sessions":
            p.add_argument("--gap-min", type=float, default=SESSION_GAP_MIN, help="a gap longer than this between two clips starts a new session (default 40)")
            p.add_argument("--listen", type=int, default=0, metavar="N", help="have Whisper listen to the first 50 s of N clips per session")
            p.add_argument("--model", default="small")
            p.add_argument("--lang", default="vi")
            p.add_argument("--jobs", default="auto")
        if name == "assign":
            p.add_argument("--map", type=Path, required=True, help='{"project": ["session:1", "CLIP.MP4"]}')
            p.add_argument("--apply", action="store_true", help="really move the clips (default: a dry run)")
        if name == "batch":
            p.add_argument("--kind", default="auto", choices=["auto", "silent"])
            p.add_argument("--silent", help="project folders that are silent footage (comma list), the rest follow --kind")
            p.add_argument("--only", help="only these project folders (comma list)")
            p.add_argument("--jobs", default="auto", help="Whisper worker processes (default auto: min(4, cpus // 4, free GB))")
            p.add_argument("--look-jobs", type=int, default=max(2, min(6, auto_jobs("picture"))), help="clips measured at once (default about half the CPUs, at most 6)")
            p.add_argument("--model", default="small")
            p.add_argument("--model-dir")
            p.add_argument("--lang", default="vi")
            p.add_argument("--person", action="store_true", help="review --person on every project (needs the person model)")
            p.add_argument("--names", default="vi", choices=sorted(rc.NAMES))
            p.add_argument("--hub", default="auto", choices=["auto", "off"], help="off: no campaigns on the Workflow Hub")
            p.add_argument("--export", action="store_true", help="export the approved projects instead of measuring")
            p.add_argument("--out-root", type=Path, help="--export: each project goes to OUT_ROOT/<project>-cattho")
            p.add_argument("--approve", help="--export: projects the human approved in the chat (comma list)")
            p.add_argument("--jobs-export", type=int, default=2, help="--export: encodes at once over the WHOLE group (default 2)")
            p.add_argument("--encoder", default="auto", choices=["auto", "qsv", "nvenc", "amf", "x264"])
    a = ap.parse_args(argv)
    return {"sessions": cmd_sessions, "assign": cmd_assign, "batch": cmd_batch}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
