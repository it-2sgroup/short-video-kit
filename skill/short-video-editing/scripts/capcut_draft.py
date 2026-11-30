#!/usr/bin/env python3
"""Write a CapCut desktop draft (a timeline the editor opens in CapCut) that points at the original files: nothing is re-encoded.

    python scripts/capcut_draft.py write TIMELINE.json [--drafts DIR] [--replace] [--dry-run]
    python scripts/capcut_draft.py check [--drafts DIR]      # does this machine's CapCut still match the kit's template?
    python scripts/capcut_draft.py list  [--drafts DIR]
    python scripts/capcut_draft.py template --from DRAFT_NAME   # rebuild the template from a draft this CapCut wrote

TIMELINE.json (seconds; `at` is optional, clips without it follow the previous clip on their track):

    {"name": "PROJECT A", "canvas": [1080, 1920], "fps": 30,
     "tracks": [{"name": "Selects", "clips": [{"path": "D:/raw/CLIP_A.MP4", "in": 3.2, "out": 7.9, "mute": false}, ...]}, ...]}

The first track is CapCut's main track; the others are video tracks above it. `canvas` defaults to the first clip's picture turned upright
(a phone or a camera shooting tall stores 1920x1080 with a rotation flag: CapCut stores the upright size, so does this script).
The drafts folder is CapCut's own: Windows `%LOCALAPPDATA%/CapCut/User Data/Projects/com.lveditor.draft`, macOS
`~/Movies/CapCut/User Data/Projects/com.lveditor.draft`, or `$SVK_CAPCUT_DRAFTS`. CapCut must be closed while a draft is written
(it rewrites its draft list on exit); the script refuses while it runs. The draft list `root_meta_info.json` is backed up once
(`root_meta_info.json.svk-bak`) before the new draft is added to it. The template (`assets/capcut/draft_template.json`) was taken from
drafts CapCut 9.9.0 wrote; `check` compares it with the newest draft on this machine. Details: references/capcut-timeline.md.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import uuid
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "capcut" / "draft_template.json"
US = 1_000_000
MARK = ".svk-draft"   # in every draft this script writes: `check` and `template` learn only from drafts CapCut wrote itself


def drafts_dir(arg: str | None) -> Path:
    if arg or os.environ.get("SVK_CAPCUT_DRAFTS"):
        return Path(arg or os.environ["SVK_CAPCUT_DRAFTS"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
    return Path.home() / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"


def capcut_running() -> bool:
    try:
        if os.name == "nt":
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq CapCut.exe", "/NH"], capture_output=True, text=True)
            return "capcut.exe" in r.stdout.lower()
        return subprocess.run(["pgrep", "-x", "CapCut"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def uid() -> str:
    return str(uuid.uuid4()).upper()


def folder_name(name: str) -> str:
    """CapCut's own folders are plain names: fold Vietnamese marks, drop characters Windows refuses."""
    s = unicodedata.normalize("NFD", name.replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    return re.sub(r'[\\/:*?"<>|]+', "-", s).strip(" .") or "draft"


def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height,r_frame_rate:stream_tags=rotate:stream_side_data=rotation",
                        "-of", "json", str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"cannot read {path}: {r.stderr.strip()[:200]}")
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        sys.exit(f"{path}: no video stream")
    rot = int(float(v.get("tags", {}).get("rotate", 0) or 0))
    for sd in v.get("side_data_list", []):
        rot = int(float(sd.get("rotation", rot) or rot))
    w, h = int(v["width"]), int(v["height"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    a, b = (v.get("r_frame_rate") or "30/1").split("/")
    return {"w": w, "h": h, "fps": float(a) / float(b or 1), "duration": float(d["format"]["duration"]),
            "audio": any(s.get("codec_type") == "audio" for s in d["streams"]), "size": path.stat().st_size}


def canvas_of(w: int, h: int) -> tuple[int, int, str]:
    r = w / h
    for name, (cw, ch) in {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350),
                           "3:4": (1080, 1440), "4:3": (1440, 1080)}.items():
        if abs(r - cw / ch) < 0.01:
            return cw, ch, name
    cw, ch = (1080, round(1080 / r)) if h > w else (round(1080 * r), 1080)
    return cw, ch, "original"


def build(tl: dict, tpl: dict, root: Path) -> tuple[str, dict]:
    """The files of one draft folder, as {relative path: JSON object or text}."""
    now_us = int(time.time() * US)
    infos: dict[str, dict] = {}
    for t in tl["tracks"]:
        for c in t["clips"]:
            p = str(Path(c["path"]).resolve())
            if p not in infos:
                if not Path(p).exists():
                    sys.exit(f"missing file: {p}")
                infos[p] = probe(Path(p))
    if not infos:
        sys.exit("the timeline has no clips")
    first = infos[str(Path(tl["tracks"][0]["clips"][0]["path"]).resolve())]
    if tl.get("canvas"):
        cw, ch = tl["canvas"]
        ratio = next((n for n, (a, b) in {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1)}.items() if cw * b == ch * a), "original")
    else:
        cw, ch, ratio = canvas_of(first["w"], first["h"])
    fps = float(tl.get("fps") or next((f for f in (24, 25, 30, 50, 60) if abs(first["fps"] - f) < 0.6), 30))

    c = copy.deepcopy(tpl["content"])
    tid = uid()
    c.update(id=tid, fps=fps, name="")
    c["config"]["video_mute"] = False
    c["canvas_config"].update(width=cw, height=ch, ratio=ratio)
    mats = c["materials"]
    meta_ids: dict[str, str] = {}
    end_all = 0
    for ti, t in enumerate(tl["tracks"]):
        track = copy.deepcopy(tpl["track"])
        track.update(id=uid(), name=t.get("name", ""), is_default_name=not t.get("name"), flag=0 if ti == 0 else 2, attribute=0)
        segs, cursor = [], 0                       # frames on the timeline
        for clip in t["clips"]:
            p = str(Path(clip["path"]).resolve())
            info = infos[p]
            f_in = round(float(clip["in"]) * fps)
            f_out = min(round(float(clip["out"]) * fps), int(info["duration"] * fps))
            if f_out - f_in < 1:
                continue
            if clip.get("at") is not None:
                cursor = max(cursor, round(float(clip["at"]) * fps))
            v = copy.deepcopy(tpl["video"])
            v.update(id=uid(), unique_id=uuid.uuid4().hex, path=Path(p).as_posix(), material_name=Path(p).name,
                     duration=int(info["duration"] * US), width=info["w"], height=info["h"], has_audio=info["audio"])
            mats["videos"].append(v)
            refs = []
            for kind, r in tpl["refs"].items():
                r = copy.deepcopy(r)
                r["id"] = uid()
                mats.setdefault(kind, []).append(r)
                refs.append(r["id"])
            s = copy.deepcopy(tpl["segment"])
            t0, t1 = round(cursor * US / fps), round((cursor + f_out - f_in) * US / fps)
            s.update(id=uid(), material_id=v["id"], extra_material_refs=refs, render_index=0, track_render_index=ti,
                     source_timerange={"start": round(f_in * US / fps), "duration": t1 - t0},
                     target_timerange={"start": t0, "duration": t1 - t0},
                     volume=0.0 if clip.get("mute") or not info["audio"] else 1.0, last_nonzero_volume=1.0, visible=True)
            segs.append(s)
            cursor += f_out - f_in
            meta_ids.setdefault(p, uid())
        track["segments"] = segs
        c["tracks"].append(track)
        end_all = max(end_all, round(cursor * US / fps))
    c["duration"] = end_all

    meta = copy.deepcopy(tpl["meta"])
    group = next(g for g in meta["draft_materials"] if g["type"] == 0)
    for p, mid in meta_ids.items():
        e = copy.deepcopy(tpl["meta_material"])
        info = infos[p]
        e.update(id=mid, file_Path=Path(p).as_posix(), extra_info=Path(p).name, duration=int(info["duration"] * US),
                 width=info["w"], height=info["h"], roughcut_time_range={"start": 0, "duration": int(info["duration"] * US)})
        group["value"].append(e)
    name = folder_name(tl["name"])
    fold = (root / name).as_posix()
    draft_id = uid()
    meta.update(draft_fold_path=fold, draft_root_path=root.as_posix(), draft_name=name, draft_id=draft_id,
                tm_draft_create=now_us, tm_draft_modified=now_us, tm_duration=end_all,
                draft_timeline_materials_size_=sum(i["size"] for p, i in infos.items() if p in meta_ids))
    proj = copy.deepcopy(tpl["project"])
    proj.update(id=uid(), main_timeline_id=tid, create_time=now_us, update_time=now_us)
    proj["timelines"][0].update(id=tid, create_time=now_us, update_time=now_us)
    layout = copy.deepcopy(tpl["layout"])
    layout["dockItems"][0]["timelineIds"] = [tid]
    store = {"draft_materials": [], "draft_virtual_store": [
        {"type": 0, "value": [{"creation_time": 0, "display_name": "", "filter_type": 0, "id": "", "import_time": 0, "import_time_us": 0,
                               "material_color_tag": "", "sort_sub_type": 0, "sort_type": 0, "subdraft_filter_type": 0}]},
        {"type": 1, "value": [{"child_id": i, "parent_id": ""} for i in meta_ids.values()]},
        {"type": 2, "value": []}]}
    secs = now_us // US
    settings = (f"[General]\ndraft_create_time={secs}\ndraft_last_edit_time={secs}\nreal_edit_seconds=0\nreal_edit_keys=0\n"
                f"cloud_last_modify_platform={'windows' if os.name == 'nt' else 'mac'}\n")
    files = {"draft_content.json": c, "template-2.tmp": c, f"Timelines/{tid}/draft_content.json": c, f"Timelines/{tid}/template-2.tmp": c,
             "Timelines/project.json": proj, "draft_meta_info.json": meta, "timeline_layout.json": layout,
             "draft_virtual_store.json": store, "draft_settings": settings, MARK: "written by short-video-kit capcut_draft.py\n",
             **tpl["files"]}
    entry = copy.deepcopy(tpl["root_entry"])
    entry.update(draft_fold_path=fold, draft_root_path=root.as_posix(), draft_id=draft_id, draft_name=name,
                 draft_json_file=f"{fold}/draft_content.json", draft_cover=f"{fold}/draft_cover.jpg",
                 tm_draft_create=now_us, tm_draft_modified=now_us, tm_duration=end_all,
                 draft_timeline_materials_size=meta["draft_timeline_materials_size_"])
    return name, {"files": files, "root_entry": entry,
                  "summary": {"canvas": f"{cw}x{ch} ({ratio})", "fps": fps, "duration_s": end_all / US,
                              "tracks": [(t.get("name", ""), len(tr["segments"])) for t, tr in zip(tl["tracks"], c["tracks"])],
                              "files": len(meta_ids)}}


def write(tl: dict, root: Path, replace: bool = False, dry_run: bool = False) -> Path:
    tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    name, out = build(tl, tpl, root)
    dest = root / name
    print(f"{name}: {out['summary']}")
    if dry_run:
        return dest
    if not root.exists():
        sys.exit(f"no CapCut drafts folder at {root}: open CapCut once, or pass --drafts")
    if (root / "root_meta_info.json").exists() and root.resolve() == drafts_dir(None).resolve() and capcut_running():
        sys.exit("CapCut is running: close it (it rewrites its draft list on exit), then run this again")
    if dest.exists():
        if not replace:
            sys.exit(f"a draft named {name!r} already exists: choose another name, or --replace (the old one is moved aside)")
        aside = root.parent / "com.lveditor.draft.svk-replaced" / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
        aside.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dest), str(aside))
        print(f"old draft moved to {aside}")
    tmp = root / f".{name}.svk-tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, obj in out["files"].items():
        f = tmp / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.rename(dest)
    rm = root / "root_meta_info.json"
    if rm.exists():
        bak = root / "root_meta_info.json.svk-bak"
        if not bak.exists():
            shutil.copy2(rm, bak)
        r = json.loads(rm.read_text(encoding="utf-8"))
        r["all_draft_store"] = [e for e in r.get("all_draft_store", []) if e.get("draft_fold_path") != out["root_entry"]["draft_fold_path"]]
        r["all_draft_store"].insert(0, out["root_entry"])
        rm.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {dest}")
    return dest


def newest_with_video(root: Path) -> Path | None:
    for d in sorted((p for p in root.iterdir() if (p / "draft_content.json").exists() and not (p / MARK).exists()), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            c = json.loads((d / "draft_content.json").read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if any(t["type"] == "video" and t["segments"] for t in c.get("tracks", [])):
            return d
    return None


def cmd_check(root: Path) -> int:
    tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    d = newest_with_video(root) if root.exists() else None
    if not d:
        print(f"no draft with a video clip in {root}: make one in CapCut, then run check again")
        return 1
    c = json.loads((d / "draft_content.json").read_text(encoding="utf-8"))
    track = next(t for t in c["tracks"] if t["type"] == "video" and t["segments"])
    seg = track["segments"][0]
    vid = next(v for v in c["materials"]["videos"] if v["id"] == seg["material_id"])
    ref_kinds = [k for i in seg["extra_material_refs"] for k, lst in c["materials"].items()
                 if isinstance(lst, list) and any(isinstance(x, dict) and x.get("id") == i for x in lst)]
    ver = c.get("platform", {}).get("app_version", "?")
    print(f"newest draft with video: {d.name} (CapCut {ver}); template from CapCut {tpl['app_version']}")
    bad = 0
    for what, mine, theirs in (("draft", tpl["content"], c), ("segment", tpl["segment"], seg), ("video material", tpl["video"], vid)):
        miss, extra = sorted(set(theirs) - set(mine)), sorted(set(mine) - set(theirs))
        bad += bool(miss or extra)
        print(f"  {what}: " + ("same fields" if not (miss or extra) else f"CapCut has new {miss}; template has old {extra}"))
    if sorted(ref_kinds) != sorted(tpl["refs"]):
        bad += 1
        print(f"  a clip's linked materials: CapCut {ref_kinds}, template {list(tpl['refs'])}")
    print("template matches" if not bad else "template differs: rebuild it (references/capcut-timeline.md, 'When CapCut updates')")
    return 1 if bad else 0


def strings(o, path: str = ""):
    """Every non-empty string in a JSON value, with where it is."""
    if isinstance(o, dict):
        for k, v in o.items():
            yield from strings(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from strings(v, f"{path}[{i}]")
    elif isinstance(o, str) and o:
        yield path, o


def cmd_template(src: Path, root: Path) -> int:
    """Rebuild the kit's template from one draft CapCut wrote (a video clip on its main track), every id, path and name removed."""
    if (src / MARK).exists():
        sys.exit(f"{src.name} was written by this script: rebuild the template from a draft CapCut made itself")
    L = lambda p: json.loads((src / p).read_text(encoding="utf-8"))  # noqa: E731
    c = L("draft_content.json")
    track = next((t for t in c["tracks"] if t["type"] == "video" and t["segments"]), None)
    if not track:
        sys.exit(f"{src} has no video clip: open it in CapCut, put one clip on the timeline, close CapCut, run this again")
    seg = copy.deepcopy(track["segments"][0])
    vid = copy.deepcopy(next(v for v in c["materials"]["videos"] if v["id"] == seg["material_id"]))
    refs = {}
    for i in seg["extra_material_refs"]:
        for k, lst in c["materials"].items():
            x = next((x for x in lst or [] if isinstance(x, dict) and x.get("id") == i), None) if isinstance(lst, list) else None
            if x:
                refs[k] = dict(copy.deepcopy(x), id="")
    content = copy.deepcopy(c)
    content.update(id="", duration=0, tracks=[])
    content["materials"] = {k: ([] if isinstance(v, list) else v) for k, v in c["materials"].items()}
    for p in ("platform", "last_modified_platform"):
        content[p].update(device_id="", mac_address="", os_version="", hard_disk_id="")
    content["config"]["video_mute"] = False   # the source draft's "mute the main track" switch must not reach every new draft
    meta = L("draft_meta_info.json")
    entry = copy.deepcopy(next((x for g in meta["draft_materials"] for x in g["value"] if g["type"] == 0), None) or {})
    for g in meta["draft_materials"]:
        g["value"] = []
    for k in ("draft_fold_path", "draft_id", "draft_name", "draft_root_path"):
        meta[k] = ""
    entry.update(extra_info="", file_Path="", id="")
    root_entry = copy.deepcopy(json.loads((root / "root_meta_info.json").read_text(encoding="utf-8"))["all_draft_store"][0])
    for k in ("draft_cover", "draft_fold_path", "draft_id", "draft_json_file", "draft_name", "draft_root_path"):
        root_entry[k] = ""
    for k in ("id", "unique_id", "path", "material_name", "local_material_id", "media_path"):
        vid[k] = ""
    for k in ("id", "material_id", "group_id", "raw_segment_id"):
        seg[k] = ""
    seg["extra_material_refs"] = []
    tr = {k: v for k, v in track.items() if k != "segments"}
    tr.update(id="", name="", is_default_name=True)
    layout = L("timeline_layout.json")
    layout["dockItems"][0].update(timelineIds=[""], timelineNames=["Timeline 01"])
    old = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    out = dict(old, app_version=c["platform"]["app_version"], content=content, track=tr, segment=seg, video=vid, refs=refs,
               meta=meta, meta_material=entry, root_entry=root_entry, layout=layout,
               files={n: L(n) for n in ("attachment_pc_common.json", "draft_agency_config.json", "performance_opt_info.json")
                      if (src / n).exists()})
    if "draft_agency_config.json" in out["files"]:
        out["files"]["draft_agency_config.json"]["marterials"] = []   # CapCut's proxy list: the source draft's files
    leaks = [f"{k} = {v[:60]}" for k, v in strings(out) if re.match(r"^([A-Za-z]:[\\/]|/|~)", v) or "@" in v]
    if leaks:
        sys.exit("the template would keep a path or an address of the source draft, not written:\n  " + "\n  ".join(leaks[:10]))
    TEMPLATE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {TEMPLATE} from {src.name} (CapCut {out['app_version']}): run `check`, write a test draft, open it in CapCut")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write", help="write a draft from a timeline JSON")
    w.add_argument("timeline", type=Path)
    w.add_argument("--replace", action="store_true", help="a draft of the same name is moved aside, not refused")
    w.add_argument("--dry-run", action="store_true", help="print what would be written, write nothing")
    t = sub.add_parser("template", help="rebuild the kit's template from a draft CapCut wrote (after a CapCut update)")
    t.add_argument("--from", dest="src", required=True, help="name of a draft (in the drafts folder) with a video clip on its main track")
    for p in (w, t, sub.add_parser("check", help="compare the template with this machine's CapCut"),
              sub.add_parser("list", help="the drafts CapCut has")):
        p.add_argument("--drafts", help="CapCut's drafts folder (default: found per OS, or $SVK_CAPCUT_DRAFTS)")
    a = ap.parse_args()
    root = drafts_dir(a.drafts)
    if a.cmd == "write":
        write(json.loads(a.timeline.read_text(encoding="utf-8")), root, a.replace, a.dry_run)
        return 0
    if a.cmd == "check":
        return cmd_check(root)
    if a.cmd == "template":
        return cmd_template(root / a.src, root)
    for d in sorted((p for p in root.iterdir() if (p / "draft_meta_info.json").exists()), key=lambda p: p.stat().st_mtime, reverse=True):
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(d.stat().st_mtime))}  {d.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
