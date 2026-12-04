#!/usr/bin/env python3
"""AI Video Workflow & Storyboard Hub: real-time state server, visual pipeline UI, and agent telemetry CLI.

Tracks every video editing job under `$SVK_DATA/jobs/` (or `--jobs-dir`), from initial source footage research and
reference deconstruction through playbook/concept, proxy grading, voice/caption alignment, edit plan, scene-by-scene
Storyboard review & approval gate, rendering, and final mastered MP4s.

Commands:
    # Start (or ensure) the live web UI & SSE server on http://127.0.0.1:8787
    python scripts/flow_hub.py serve [--jobs-dir DIR] [--port 8787] [--no-open]
    python scripts/flow_hub.py ensure [--jobs-dir DIR] [--port 8787]

    # Push a real-time step/state update from an AI agent (writes flow-state.json AND pushes to live server)
    python scripts/flow_hub.py update --job brand-v1 --step research --status running --message "Đang đo 24 clip thô"
    python scripts/flow_hub.py update --job brand-v1 --step storyboard --status waiting_approval --version v1 \
        --message "Đã xuất Storyboard 16 cảnh — chờ duyệt trước khi render"

    # Check current workflow status & human Storyboard approval / per-scene revision notes
    python scripts/flow_hub.py status [--job brand-v1] [--json]
    python scripts/flow_hub.py check-approval --job brand-v1 [--version v1] [--strict]

    # Fine-grained live activity and "needs attention" items inside a step
    python scripts/flow_hub.py log  --job brand-v1 --step research --message "Đo clip 3/10" --progress 30
    python scripts/flow_hub.py flag --job brand-v1 --step plan --message "Cảnh 4 dài 6 s" --scene 04 --action fix_scene

    # Campaigns holding several videos
    python scripts/flow_hub.py campaign create --title "Brand Q4" --brief "..." --platforms TikTok,Reels
    python scripts/flow_hub.py video create --campaign brand-q4 --title "Hook 1" --brief "..."

    # Agent tasks created by UI buttons (queue for chat agents, or sent to an Antigravity agent)
    python scripts/flow_hub.py task next            # take the oldest queued task and print its instructions
    python scripts/flow_hub.py task update --id T --status running|done|failed --message "..."
    python scripts/flow_hub.py bridge connect       # from an Antigravity agent shell: let the UI open agent conversations

Standard library only. Binds strictly to 127.0.0.1, checks Host/Origin against DNS rebinding, and serves job media
with HTTP Range support while refusing any path outside `jobs_dir`.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

HERE = Path(__file__).resolve().parent
ASSET_DIR = HERE.parent / "assets" / "flow-hub"
sys.path.insert(0, str(HERE))
import hub_store as HS  # noqa: E402
from _svk import svk_data  # noqa: E402

STAGES = [
    {"id": "research", "label": "Nghiên cứu Source", "short": "1. Nghiên cứu"},
    {"id": "concept", "label": "Ý tưởng & Playbook", "short": "2. Ý tưởng"},
    {"id": "footage", "label": "Xử lý Footage & Proxy", "short": "3. Proxy"},
    {"id": "audio", "label": "Giọng đọc & Phụ đề", "short": "4. Âm thanh"},
    {"id": "plan", "label": "Kịch bản Phân cảnh", "short": "5. Kịch bản"},
    {"id": "compile", "label": "Biên dịch Kỹ thuật", "short": "6. Biên dịch"},
    {"id": "storyboard", "label": "Duyệt Storyboard", "short": "7. Storyboard"},
    {"id": "render", "label": "Render & Thành phẩm", "short": "8. Xuất Video"},
]
STAGE_IDS = {s["id"] for s in STAGES}
STAGE_INDEX = {s["id"]: i for i, s in enumerate(STAGES)}
VALID_STATUS = {"idle", "running", "waiting_approval", "changes_requested", "approved", "done", "error"}
JOB_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac"}
MAX_BODY = 4 * 1024 * 1024
MAX_EVENTS = 120

mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/quicktime", ".mov")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("audio/mpeg", ".mp3")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("text/javascript", ".js")


class ApiError(Exception):
    def __init__(self, status: int, message: str, extra: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra or {}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def default_data_root() -> Path:
    env = svk_data()        # also the user-level variable: an agent's shell may have been started before it was set
    if env:
        return env.expanduser().resolve()
    if os.name == "nt" and Path("D:/data/short-video-kit").is_dir():
        return Path("D:/data/short-video-kit").resolve()
    return (Path.home() / ".local" / "share" / "short-video-kit").resolve()


def default_jobs_dir() -> Path:
    root = default_data_root()
    jobs = root / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    return jobs


def server_registry_file(jobs_dir: Path | None = None) -> Path:
    base = jobs_dir.parent if jobs_dir else default_data_root()
    share = base / "share"
    share.mkdir(parents=True, exist_ok=True)
    return share / "flow-hub-server.json"


def mtime_ms(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns // 1_000_000
    except OSError:
        return 0


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
        shutil.move(str(tmp), str(path))
    finally:
        tmp.unlink(missing_ok=True)


def read_text_safe(path: Path | None, limit: int = 40000) -> str:
    """Read text regardless of UTF-8 / UTF-8-BOM / PowerShell UTF-16LE BOM encoding."""
    if not path or not path.is_file():
        return ""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    for enc in (("utf-16",) if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "utf-16", "cp1252")):
        try:
            return raw.decode(enc)[:limit]
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")[:limit]


def read_json_safe(path: Path):
    try:
        if path.is_file():
            txt = read_text_safe(path, limit=20_000_000)
            return json.loads(txt) if txt.strip() else None
    except (OSError, ValueError):
        pass
    return None


def safe_join(base: Path, rel: str) -> Path | None:
    """Resolve `rel` strictly inside `base`, blocking traversal, drive prefixes, NULs, and dot-files."""
    if not rel or "\x00" in rel:
        return None
    rel = rel.replace("\\", "/")
    if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." or p.startswith(".") for p in parts):
        return None
    root = base.resolve()
    try:
        target = root.joinpath(*parts).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return None
    return target


def infer_job_from_path(any_path: Path | str) -> tuple[Path, str, str] | None:
    """Given any path inside `<jobs_dir>/<job_slug>/...`, return `(jobs_dir, job_slug, version)` or None."""
    try:
        p = Path(any_path).expanduser().resolve()
    except OSError:
        return None
    parts = list(p.parts)
    low = [x.lower() for x in parts]
    for i, seg in enumerate(low):
        if seg == "jobs" and i + 1 < len(parts):
            jobs_dir = Path(*parts[: i + 1])
            slug = parts[i + 1]
            tail = parts[i + 2 :]
            ver = "v1"
            for t in tail:
                if re.fullmatch(r"v\d+", t, re.I):
                    ver = t.lower()
                    break
                m = re.match(r"^(v\d+)[._-]", t, re.I)
                if m:
                    ver = m.group(1).lower()
                    break
            return jobs_dir, slug, ver
    return None


def infer_campaign_from_path(any_path: Path | str) -> tuple[Path, str] | None:
    """Given any path inside `<data>/campaigns/<slug>/...`, return `(jobs_dir, campaign_slug)` or None."""
    try:
        p = Path(any_path).expanduser().resolve()
    except OSError:
        return None
    parts = list(p.parts)
    for i, seg in enumerate(x.lower() for x in parts):
        if seg == "campaigns" and i + 1 < len(parts):
            jobs_dir = Path(*parts[:i]) / "jobs"
            if (Path(*parts[: i + 1]) / parts[i + 1] / "campaign.json").is_file():
                return jobs_dir, parts[i + 1]
    return None


# ----------------------------------------------------------------------------- state file mutations & auto-hooks
def state_file_for(job_dir: Path) -> Path:
    return job_dir / "work" / "flow-state.json"


def load_or_init_state(job_dir: Path) -> dict:
    sf = state_file_for(job_dir)
    st = read_json_safe(sf)
    if not isinstance(st, dict):
        st = {}
    st.setdefault("job", job_dir.name)
    st.setdefault("title", "")
    st.setdefault("active_version", "v1")
    st.setdefault("current_step", "research")
    st.setdefault("status", "idle")
    st.setdefault("message", "")
    st.setdefault("agent", "")
    st.setdefault("progress", 0)
    st.setdefault("updated_at", now_iso())
    st.setdefault("stages", {})
    st.setdefault("approvals", {})
    st.setdefault("events", [])
    return st


def record_update(
    jobs_dir: Path,
    job: str,
    step: str,
    status: str = "running",
    message: str = "",
    detail: str = "",
    version: str = "",
    title: str = "",
    agent: str = "",
    progress: int | None = None,
) -> dict:
    """Update `<jobs_dir>/<job>/work/flow-state.json` atomically and return the saved state."""
    if not JOB_SLUG_RE.match(job):
        raise ApiError(400, f"Invalid job slug: {job!r}")
    if step not in STAGE_IDS:
        raise ApiError(400, f"Unknown step {step!r}; choose from {', '.join(s['id'] for s in STAGES)}")
    if status not in VALID_STATUS:
        raise ApiError(400, f"Unknown status {status!r}; choose from {', '.join(sorted(VALID_STATUS))}")

    job_dir = (jobs_dir / job).resolve()
    job_dir.relative_to(jobs_dir.resolve())
    st = load_or_init_state(job_dir)
    ts = now_iso()

    if title:
        st["title"] = title
    if version:
        st["active_version"] = version
    ver = st.get("active_version") or "v1"
    if agent:
        st["agent"] = agent

    st["current_step"] = step
    st["status"] = status
    if message:
        st["message"] = message
    st["updated_at"] = ts

    idx = STAGE_INDEX[step]
    if progress is not None:
        st["progress"] = max(0, min(100, int(progress)))
    else:
        base_pct = round(((idx + (1.0 if status in ("done", "approved") else 0.55)) / len(STAGES)) * 100)
        st["progress"] = max(int(st.get("progress") or 0) if status != "running" else 0, min(100, base_pct))

    stages = st.setdefault("stages", {})
    for prior in STAGES[:idx]:
        pid = prior["id"]
        if stages.get(pid, {}).get("status") not in ("done", "approved"):
            stages[pid] = {
                "status": "done",
                "message": stages.get(pid, {}).get("message", "Hoàn tất"),
                "updated_at": stages.get(pid, {}).get("updated_at", ts),
            }
    stages[step] = {
        "status": status,
        "message": message or stages.get(step, {}).get("message", ""),
        "detail": detail or stages.get(step, {}).get("detail", ""),
        "updated_at": ts,
        "started_at": stages.get(step, {}).get("started_at") or ts,
    }
    if progress is not None:
        stages[step]["progress"] = max(0, min(100, int(progress)))
    elif status in ("done", "approved"):
        stages[step]["progress"] = 100
    st["activity"] = {"step": step, "message": message or f"{step} -> {status}", "progress": stages[step].get("progress"),
                      "level": "error" if status == "error" else "info", "time": ts, "agent": st.get("agent") or "agent", "status": status}

    if step == "storyboard" and status == "waiting_approval":
        app = st.setdefault("approvals", {}).setdefault(ver, {})
        if app.get("status") != "approved" or app.get("storyboard_mtime") != mtime_ms(job_dir / "work" / "sheets"):
            app["status"] = "waiting_approval"
            app["requested_at"] = ts
            app.setdefault("scene_notes", {})
            app.setdefault("general_note", "")

    ev = {
        "time": ts,
        "step": step,
        "status": status,
        "version": ver,
        "agent": st.get("agent") or "agent",
        "message": message or f"{step} -> {status}",
    }
    if detail:
        ev["detail"] = detail
    events = st.setdefault("events", [])
    # Deduplicate consecutive identical heartbeats
    if not events or (events[-1].get("step"), events[-1].get("status"), events[-1].get("message")) != (step, status, ev["message"]):
        events.append(ev)
        if len(events) > MAX_EVENTS:
            st["events"] = events[-MAX_EVENTS:]
    else:
        events[-1]["time"] = ts

    atomic_write_json(state_file_for(job_dir), st)
    return st


def record_approval(
    jobs_dir: Path,
    job: str,
    decision: str,
    version: str = "v1",
    general_note: str = "",
    scene_notes: dict[str, str] | None = None,
    reviewer: str = "user",
) -> dict:
    """Record human approval or revision requests on a job's Storyboard."""
    if not JOB_SLUG_RE.match(job):
        raise ApiError(400, f"Invalid job slug: {job!r}")
    if decision not in ("approved", "changes_requested", "waiting_approval"):
        raise ApiError(400, "decision must be 'approved', 'changes_requested', or 'waiting_approval'")
    job_dir = (jobs_dir / job).resolve()
    job_dir.relative_to(jobs_dir.resolve())
    st = load_or_init_state(job_dir)
    ts = now_iso()
    ver = version or st.get("active_version") or "v1"
    st["active_version"] = ver

    app = st.setdefault("approvals", {}).setdefault(ver, {})
    merged_notes = dict(app.get("scene_notes") or {})
    if scene_notes is not None:
        for k, v in scene_notes.items():
            txt = str(v or "").strip()
            if txt:
                merged_notes[str(k)] = txt
            else:
                merged_notes.pop(str(k), None)
    app["status"] = decision
    app["updated_at"] = ts
    app["reviewer"] = reviewer
    app["general_note"] = str(general_note or "").strip()
    app["scene_notes"] = merged_notes

    n_notes = len(merged_notes)
    if decision == "approved":
        msg = f"Người dùng ĐÃ DUYỆT Storyboard ({ver}) — Cho phép chạy Render xuất video!"
        st["status"] = "approved"
        st["current_step"] = "storyboard"
        st.setdefault("stages", {})["storyboard"] = {"status": "approved", "message": msg, "updated_at": ts}
    elif decision == "changes_requested":
        msg = f"Người dùng yêu cầu chỉnh sửa Storyboard ({ver}): {n_notes} ghi chú cảnh" + (f" — {app['general_note']}" if app["general_note"] else "")
        st["status"] = "changes_requested"
        st["current_step"] = "storyboard"
        st.setdefault("stages", {})["storyboard"] = {"status": "changes_requested", "message": msg, "updated_at": ts}
    else:
        msg = f"Đã lưu nháp ghi chú Storyboard ({ver}): {n_notes} cảnh"

    st["message"] = msg
    st["updated_at"] = ts
    st.setdefault("events", []).append({
        "time": ts,
        "step": "storyboard",
        "status": decision,
        "version": ver,
        "agent": reviewer,
        "message": msg,
    })
    if len(st["events"]) > MAX_EVENTS:
        st["events"] = st["events"][-MAX_EVENTS:]
    atomic_write_json(state_file_for(job_dir), st)
    return st


def ping_running_server(payload: dict, jobs_dir: Path | None = None, timeout: float = 0.8) -> bool:
    """If a live `flow_hub.py serve` instance is registered and reachable, POST `payload` so SSE tabs update instantly."""
    reg = read_json_safe(server_registry_file(jobs_dir))
    if not isinstance(reg, dict) or not reg.get("url"):
        return False
    url = str(reg["url"]).rstrip("/") + "/api/push"
    host = urlsplit(url).netloc
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Host": host, "Origin": str(reg["url"]).rstrip("/")},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (OSError, urllib.error.URLError):
        return False


_REGISTERED: dict[str, tuple[Path, str]] = {}


def hub_is_live(jobs_dir: Path) -> bool:
    reg = read_json_safe(server_registry_file(jobs_dir))
    return bool(isinstance(reg, dict) and reg.get("url") and _server_alive(str(reg["url"])))


def rough_campaign_for(work: Path | str, raw: Path | str | None = None, jobs_dir: Path | None = None) -> tuple[Path, str] | None:
    """The campaign that shows a rough cut. Inside `<data>/campaigns/<slug>/` it is that campaign. A cut asked for in a chat has none:
    when a Hub is running (and SVK_HUB is not `off`), the campaign tracking this source folder is found or opened (`origin: rough-chat`)."""
    found = infer_campaign_from_path(work)
    if found:
        return found
    if not raw or os.environ.get("SVK_HUB", "").lower() in ("off", "0", "no"):
        return None
    key = f"{Path(work).resolve()}|{Path(raw).resolve()}"
    if key in _REGISTERED:
        return _REGISTERED[key]
    jd = jobs_dir or default_jobs_dir()
    if not hub_is_live(jd):
        return None
    c = HS.rough_register(jd, raw, work)
    _REGISTERED[key] = (jd, c["slug"])
    return _REGISTERED[key]


def hub_url_for(jobs_dir: Path, slug: str) -> str:
    reg = read_json_safe(server_registry_file(jobs_dir))
    base = str(reg.get("url") or "").rstrip("/") if isinstance(reg, dict) else ""
    return f"{base}/#/campaign/{slug}" if base else ""


def auto_rough(target_path: Path | str, phase: str, status: str, message: str, progress=None, source_path: str = "", out_dir: str = "",
               raw: Path | str | None = None, jobs_dir: Path | None = None) -> str:
    """Hook for `rough_cut.py` / `inspect_footage.py`: report a rough-cut phase on the campaign that owns `target_path` (the work folder),
    or on the campaign opened for a source folder asked for in a chat. Returns the campaign slug ('' when nothing is tracked)."""
    try:
        found = rough_campaign_for(target_path, raw, jobs_dir)
        if not found:
            return ""
        jd, slug = found
        HS.rough_update(jd, slug, phase, status, message, progress, agent="kit-script", source_path=source_path, out_dir=out_dir)
        ping_running_server({"job": "", "kind": "rough", "state": {"message": message, "campaign": slug, "phase": phase}}, jobs_dir=jd, timeout=0.45)
        return slug
    except Exception:
        return ""


def auto_hook(target_path: Path | str, step: str, status: str, message: str, detail: str = "") -> None:
    """Lightweight non-failing hook called by kit scripts (`plan_to_project.py`, `storyboard_overview.py`, etc.).

    Automatically detects if `target_path` lives under `<jobs_dir>/<job_slug>/...`; if so, updates `flow-state.json`
    and notifies the running Flow Hub server. Never raises or slows down CLI execution when outside a job folder.
    """
    try:
        found = infer_job_from_path(target_path)
        if not found:
            if step == "research":
                auto_rough(target_path, "inventory", status, message)      # measuring a campaign's raw source folder
            return
        jobs_dir, slug, ver = found
        st = record_update(jobs_dir, slug, step=step, status=status, message=message, detail=detail, version=ver, agent="kit-script")
        ping_running_server({"job": slug, "state": st}, jobs_dir=jobs_dir, timeout=0.45)
    except Exception:
        pass


# ----------------------------------------------------------------------------- rich artifact discovery per job
def _rel_file_url(job_dir: Path, path: Path) -> str:
    rel = path.resolve().relative_to(job_dir.resolve()).as_posix()
    return f"/files/{job_dir.name}/{rel}"


def _discover_versions(job_dir: Path) -> list[str]:
    vers: set[str] = set()
    work = job_dir / "work"
    if work.is_dir():
        for d in work.iterdir():
            if d.is_dir() and re.fullmatch(r"v\d+", d.name, re.I):
                vers.add(d.name.lower())
    render = job_dir / "render"
    if render.is_dir():
        for f in render.glob("v*.json"):
            m = re.match(r"^(v\d+)\.json$", f.name, re.I)
            if m:
                vers.add(m.group(1).lower())
    return sorted(vers, key=lambda v: int(v[1:])) or ["v1"]


def _parse_plan_brief(plan_path: Path) -> dict:
    info: dict[str, str] = {}
    text = read_text_safe(plan_path, limit=12000)
    if not text:
        return info
    for line in text.splitlines()[:25]:
        s = line.strip()
        if s.startswith("# ") and "title" not in info:
            info["title"] = re.sub(r"^#\s*(?:Edit Plan\s*[—:-]\s*)?", "", s, flags=re.I).strip()
        m = re.match(r"^\*\*([^*:]+):\*\*\s*(.+)$", s)
        if m:
            info[m.group(1).strip().lower()] = m.group(2).strip()
    return info


ARCHIVE_EXT = {".zip", ".rar", ".7z"}
RAW_EXT = VIDEO_EXT | {".mxf", ".mts"}
_SRC_CACHE: dict[str, tuple[float, dict]] = {}


def _count_source(src: str) -> dict:
    """Clips, archives and groups (sub-folders) in the user's source folder. Cached for a few seconds: footage folders are large."""
    out: dict = {"exists": False, "videos": 0, "archives": 0, "groups": [], "truncated": False}
    if not src:
        return out
    hit = _SRC_CACHE.get(src)
    if hit and time.time() - hit[0] < 8:
        return hit[1]
    d = Path(src)
    try:
        if d.is_dir():
            out["exists"] = True
            groups: dict[str, int] = {}
            for n, f in enumerate(d.rglob("*")):
                if n > 8000:
                    out["truncated"] = True
                    break
                if not f.is_file():
                    continue
                ext = f.suffix.lower()
                if ext in RAW_EXT:
                    out["videos"] += 1
                    rel = f.relative_to(d).parts
                    g = rel[0] if len(rel) > 1 else "(clip rời)"
                    groups[g] = groups.get(g, 0) + 1
                elif ext in ARCHIVE_EXT:
                    out["archives"] += 1
            out["groups"] = [{"name": k, "clips": v} for k, v in sorted(groups.items())]
    except OSError:
        pass
    _SRC_CACHE[src] = (time.time(), out)
    return out


def _count_files(d: Path, pattern: str = "*") -> int:
    try:
        return sum(1 for f in d.rglob(pattern) if f.is_file()) if d.is_dir() else 0
    except OSError:
        return 0


def build_rough(jobs_dir: Path, c: dict, detail: bool = False) -> dict:
    """The campaign's rough cut (skill cattho) as blocks: each phase with its status from what the agent reported and from the files
    rough_cut.py actually left (analysis.json, look/, plan.json, review.md, the export log). The detail adds texts, sheets, commands, log."""
    slug = c["slug"]
    rc = HS.rough_of(c)
    src, work, out = HS.rough_paths(jobs_dir, c)
    outp = Path(out) if out else None
    kind = rc.get("kind", "auto")
    cfile = lambda name: f"/cfiles/{slug}/rough-cut/{name}"  # noqa: E731

    look_n, tr_n = _count_files(work / "look"), _count_files(work / "transcript")
    has_plan, has_review = (work / "plan.json").is_file(), (work / "review.md").is_file()
    cut_log = (outp / "_log" / "cut-log.md") if outp else None
    doc = (outp / "DOC-TRUOC.md") if outp else None
    decision = (rc.get("review") or {}).get("decision") or ""
    inferred = {
        "inventory": "done" if ((work / "analysis.json").is_file() or (work / "clips.png").is_file()) else "idle",
        "kind": "done" if (look_n or has_plan) else "idle",
        "measure": "done" if (look_n and (kind == "silent" or tr_n)) else "idle",
        "plan": "done" if has_plan else "idle",
        "review": (decision if decision in ("approved", "changes_requested") else "waiting_approval") if has_review else "idle",
        "export": "done" if (cut_log and cut_log.is_file()) else "idle",
        "report": "done" if (doc and doc.is_file()) else "idle",
    }
    skipped = bool(rc.get("skipped"))
    phases = []
    for ph in HS.ROUGH_PHASES:
        exp = rc["phases"].get(ph["id"]) or {}
        status = "skipped" if skipped else (exp.get("status") or inferred.get(ph["id"]) or "idle")
        if status == "idle" and inferred.get(ph["id"]):
            status = inferred[ph["id"]]
        phases.append({"id": ph["id"], "label": ph["label"], "short": ph["short"], "tools": ph["tools"], "hint": ph["hint"],
                       "status": status, "message": exp.get("message", ""), "progress": exp.get("progress"),
                       "updated_at": exp.get("updated_at", ""), "started_at": exp.get("started_at", "")})
    by = {x["id"]: x["status"] for x in phases}
    live = next((x for x in phases if x["status"] in ("running", "waiting_approval", "changes_requested", "error")), None)
    if skipped:
        status, current = "skipped", ""
    elif live:
        status, current = live["status"], live["id"]
    elif by["export"] in ("done", "approved") and by["report"] in ("done", "approved"):
        status, current = "done", "report"
    else:
        done_ix = [i for i, x in enumerate(phases) if x["status"] in ("done", "approved")]
        nxt = min((done_ix[-1] + 1) if done_ix else 0, len(phases) - 1)
        status, current = "idle", phases[nxt]["id"]
    finished = sum(1 for x in phases if x["status"] in ("done", "approved", "skipped"))
    res: dict = {
        "slug": slug,
        "source_dir": src, "out_dir": out, "work_dir": work.as_posix(), "kind": kind, "names": rc.get("names", "vi"),
        "skipped": skipped, "configured": bool(src) or skipped,
        "source": _count_source(src),
        "cut_source_dir": rc.get("cut_source_dir", ""), "effective_source": HS.effective_source(c),
        "phases": phases, "current": current, "status": status, "progress": round(100 * finished / len(phases)),
        "review": rc.get("review") or {},
        "loops": HS.ROUGH_LOOPS,
        "updated_at": max([x["updated_at"] for x in phases if x["updated_at"]] or [""]),
    }
    if not detail:
        return res

    groups = []
    plan = read_json_safe(work / "plan.json") if has_plan else None
    for group, entries in (plan.items() if isinstance(plan, dict) else []):
        picks = alts = broll = voice_only = 0
        kept = 0.0
        for e in entries if isinstance(entries, list) else []:
            for seg in e.get("segments") or []:
                if seg.get("role") == "pick":
                    picks += 1
                    voice_only += 1 if seg.get("voice_only") else 0
                    kept += sum(max(0.0, float(b) - float(a)) for a, b in seg.get("ranges") or [])
                else:
                    alts += 1
            for a, b in e.get("broll") or []:
                broll += 1
                kept += max(0.0, float(b) - float(a))
        groups.append({"name": group, "clips": len(entries or []), "picks": picks, "alternates": alts, "broll": broll,
                       "voice_only": voice_only, "kept_s": round(kept, 1)})
    sheets = []
    for img in sorted(list(work.glob("review_*.png")) + list(work.glob("clips*.png"))) if work.is_dir() else []:
        sheets.append({"name": img.name, "url": cfile(img.name), "mtime": mtime_ms(img)})
    outputs = []
    if outp and outp.is_dir():
        for f in sorted(outp.glob("00_ROUGH-CUT_*.mp4"))[:20]:
            outputs.append({"name": f.name, "size_mb": round(f.stat().st_size / (1024 * 1024), 1)})
    res["detail"] = {
        "artifacts": {"analysis": (work / "analysis.json").is_file(), "look": look_n, "transcripts": tr_n, "plan": has_plan,
                      "review": has_review, "edits": (work / "edits.json").is_file(), "export_log": bool(cut_log and cut_log.is_file()),
                      "doc": bool(doc and doc.is_file())},
        "groups": groups, "sheets": sheets, "outputs": outputs,
        "review_md": read_text_safe(work / "review.md", 30000),
        "plan_md": read_text_safe(work / "plan.md", 30000),
        "cut_log": read_text_safe(cut_log, 30000) if cut_log else "",
        "doc_md": read_text_safe(doc, 30000) if doc else "",
        "commands": HS.rough_commands(jobs_dir, c),
        "log": (rc.get("log") or [])[-80:],
        "videos": [{"slug": v} for v in (c.get("videos") or [])],
    }
    return res


BAD_LABEL = {"D": "tối", "B": "cháy sáng", "S": "mờ / mất nét", "W": "quét máy nhanh", "J": "rung tay", "E": "đầu / đuôi clip"}


def _bad_runs(bad: str, fps: float) -> list[dict]:
    out, i = [], 0
    while i < len(bad):
        ch = bad[i]
        if ch == ".":
            i += 1
            continue
        j = i
        while j < len(bad) and bad[j] == ch:
            j += 1
        out.append({"a": round(i / fps, 2), "b": round(j / fps, 2), "code": ch})
        i = j
    return out


def build_rough_clips(jobs_dir: Path, c: dict) -> dict:
    """The storyboard of the raw footage, clip by clip: the frames `rough_cut.py look` grabbed, what the picture measure found (usable and
    bad stretches), what was said (Whisper) and what the plan kept (picks, other takes, b-roll). Everything the cut is decided on."""
    from urllib.parse import quote
    slug = c["slug"]
    src, work, _out = HS.rough_paths(jobs_dir, c)
    cfile = lambda rel: f"/cfiles/{slug}/rough-cut/{quote(rel)}"  # noqa: E731
    clips: dict[tuple[str, str], dict] = {}

    def ent(g: str, n: str) -> dict:
        return clips.setdefault((g, n), {"group": g, "name": n, "duration": 0.0, "frames": [], "step": 0, "look": None, "speech": [], "plan": None})

    for idx in sorted(work.glob("frames/*/*/index.json")) if work.is_dir() else []:
        d = read_json_safe(idx)
        if not isinstance(d, dict):
            continue
        g, n = idx.parent.parent.name, idx.parent.name
        e = ent(g, n)
        e["duration"] = float(d.get("duration") or 0)
        e["step"] = d.get("step") or 0
        e["frames"] = [{"t": f["t"], "url": cfile(f"frames/{g}/{n}/{f['f']}")} for f in d.get("frames") or [] if f.get("f")]
    for lf in sorted(work.glob("look/*/*.json")) if work.is_dir() else []:
        lk = read_json_safe(lf)
        if not isinstance(lk, dict):
            continue
        fps = float(lk.get("fps") or 10)
        e = ent(lf.parent.name, lf.name[:-5])
        dur = (lk.get("frames") or 0) / fps
        e["duration"] = e["duration"] or dur
        e["look"] = {"usable": lk.get("ranges") or [], "bad": _bad_runs(lk.get("bad") or "", fps), "why": lk.get("why") or {},
                     "usable_s": round(sum(b - a for a, b in lk.get("ranges") or []), 1), "luma": lk.get("luma")}
    for tf in sorted(work.glob("transcript/*/*.json")) if work.is_dir() else []:
        d = read_json_safe(tf)
        if not isinstance(d, dict):
            continue
        e = ent(tf.parent.name, tf.name[:-5])
        e["duration"] = e["duration"] or float(d.get("duration") or 0)
        e["speech"] = [{"s": round(x.get("start", 0), 2), "e": round(x.get("end", 0), 2), "text": x.get("text", "")} for x in d.get("segments") or []][:60]
    plan = read_json_safe(work / "plan.json") if (work / "plan.json").is_file() else None
    for g, entries in (plan.items() if isinstance(plan, dict) else []):
        for pe in entries if isinstance(entries, list) else []:
            e = ent(g, pe.get("clip", ""))
            e["duration"] = e["duration"] or float(pe.get("duration") or 0)
            segs = pe.get("segments") or []
            e["plan"] = {
                "picks": [{"ranges": s.get("ranges") or [], "text": s.get("text", ""), "voice_only": bool(s.get("voice_only"))} for s in segs if s.get("role") == "pick"],
                "alts": [{"ranges": s.get("ranges") or [], "text": s.get("text", "")} for s in segs if s.get("role") != "pick"],
                "broll": pe.get("broll") or [], "note": pe.get("note", ""),
                "dropped": [{"s": round(x["s"], 2), "e": round(x["e"], 2), "status": x.get("status", ""), "text": x.get("text", "")}
                            for x in pe.get("chunks") or [] if x.get("status") not in (None, "keep")][:20],
            }
            kept = sum(b - a for s in segs if s.get("role") == "pick" for a, b in s.get("ranges") or []) + sum(b - a for a, b in pe.get("broll") or [])
            e["plan"]["kept_s"] = round(kept, 1)
    srcd = Path(src) if src else None
    seen = set(clips)
    pending = []
    if srcd and srcd.is_dir():
        try:
            for sub in sorted(srcd.iterdir()):
                if sub.is_dir() and not sub.name.startswith((".", "_")):
                    for f in sorted(sub.iterdir()):
                        if f.suffix.lower() in RAW_EXT and (sub.name, f.name) not in seen:
                            pending.append({"group": sub.name, "name": f.name})
                elif sub.is_file() and sub.suffix.lower() in RAW_EXT and (srcd.name, sub.name) not in seen:
                    pending.append({"group": srcd.name, "name": sub.name})
        except OSError:
            pass
    groups: dict[str, list[dict]] = {}
    for (g, n), e in sorted(clips.items()):
        if n:
            e["duration"] = round(e["duration"], 1)
            groups.setdefault(g, []).append(e)
    return {"slug": slug, "groups": [{"name": g, "clips": v} for g, v in groups.items()], "pending": pending[:400],
            "legend": BAD_LABEL, "clips": sum(len(v) for v in groups.values()), "frames": sum(len(e["frames"]) for v in groups.values() for e in v)}


def build_job_summary(job_dir: Path, include_details: bool = False) -> dict:
    """Inspect `<job_dir>` on disk + `work/flow-state.json` to build a complete live view of the workflow."""
    slug = job_dir.name
    st = read_json_safe(state_file_for(job_dir))
    has_state_file = isinstance(st, dict)
    st = st if isinstance(st, dict) else {}

    versions = _discover_versions(job_dir)
    active_ver = st.get("active_version") if st.get("active_version") in versions else versions[-1]

    work_dir = job_dir / "work"
    ver_dir = work_dir / active_ver
    render_dir = job_dir / "render"
    final_dir = job_dir / "final"
    sheets_dir = work_dir / "sheets"

    # 1. Research / Raw clips / Analysis / Reference docs
    raw_count = 0
    raw_dir = job_dir / "raw"
    if raw_dir.is_dir():
        try:
            raw_count = sum(1 for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXT)
        except OSError:
            pass
    elif (job_dir / "clips").is_dir():
        raw_count = sum(1 for p in (job_dir / "clips").glob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXT)
    source_dir = str(st.get("source_dir") or "")
    if source_dir and not raw_count:
        raw_count = _count_source(source_dir)["videos"]

    analysis_path = next((p for p in [work_dir / "analysis.json", work_dir / "inspect.json", job_dir / "analysis.json"] if p.is_file()), None)
    analysis_data = read_json_safe(analysis_path) if analysis_path else None

    research_docs: list[dict] = []
    for cand in sorted(job_dir.glob("*.md")) + sorted((work_dir / "ref").glob("*.md") if (work_dir / "ref").is_dir() else []):
        if cand.is_file():
            research_docs.append({"name": cand.name, "url": _rel_file_url(job_dir, cand), "size": cand.stat().st_size})

    # 2. Proxies & corrections
    proxies_dir = render_dir / "public" / "clips"
    proxy_files = sorted(p for p in proxies_dir.glob("*.mp4")) if proxies_dir.is_dir() else []
    corrections = read_json_safe(proxies_dir / "corrections.json") if proxies_dir.is_dir() else None

    # 3. Voice, music, script, captions
    script_path = next((p for p in [ver_dir / "script.txt", work_dir / "script.txt", job_dir / "script.txt"] if p.is_file()), None)
    words_path = next((p for p in [ver_dir / "words.json", work_dir / "words.json"] if p.is_file()), None)
    srt_path = next((p for p in [ver_dir / "captions.srt", work_dir / "captions.srt"] if p.is_file()), None)
    audio_pub = render_dir / "public" / "audio"
    audio_files = sorted(p for p in audio_pub.glob("*") if p.suffix.lower() in AUDIO_EXT) if audio_pub.is_dir() else []

    # 4. Concept & Edit Plan
    concept_path = next((p for p in [ver_dir / "concept.json", work_dir / "concept.json"] if p.is_file()), None)
    plan_path = next((p for p in [ver_dir / "edit-plan.md", work_dir / "edit-plan.md", job_dir / "edit-plan.md"] if p.is_file()), None)
    plan_meta = _parse_plan_brief(plan_path) if plan_path else {}

    # 5. Compiled project.json
    proj_path = next((p for p in [render_dir / f"{active_ver}.json", ver_dir / "project.json", render_dir / "project.json"] if p.is_file()), None)
    proj_data = read_json_safe(proj_path) if proj_path else None

    # 6. Storyboard Overview (.json, .jpg, .md, .html)
    sb_candidates = []
    if sheets_dir.is_dir():
        sb_candidates += sorted(sheets_dir.glob(f"storyboard_overview*{active_ver}*.json")) + sorted(sheets_dir.glob("storyboard_overview*.json"))
    if (render_dir / "out").is_dir():
        sb_candidates += sorted((render_dir / "out").glob(f"storyboard_overview*{active_ver}*.json")) + sorted((render_dir / "out").glob("storyboard_overview*.json"))
    sb_json_path = sb_candidates[0] if sb_candidates else None
    sb_manifest = read_json_safe(sb_json_path) if sb_json_path else None

    sb_jpg = sb_json_path.with_suffix(".jpg") if sb_json_path and sb_json_path.with_suffix(".jpg").is_file() else (
        sb_json_path.with_suffix(".png") if sb_json_path and sb_json_path.with_suffix(".png").is_file() else None
    )
    sb_md = sb_json_path.with_suffix(".md") if sb_json_path and sb_json_path.with_suffix(".md").is_file() else None
    sb_html = sb_json_path.with_suffix(".html") if sb_json_path and sb_json_path.with_suffix(".html").is_file() else None

    # Sheets (contact sheets, final sheets, reference sheets)
    sheet_images: list[dict] = []
    for folder in [sheets_dir, render_dir / "out", job_dir]:
        if folder.is_dir():
            for img in sorted(folder.glob("*")):
                if img.is_file() and img.suffix.lower() in IMAGE_EXT and not img.name.startswith("card_"):
                    sheet_images.append({"name": img.name, "url": _rel_file_url(job_dir, img), "mtime": mtime_ms(img)})

    # 7. Final videos & mix report
    finals: list[dict] = []
    if final_dir.is_dir():
        for f in sorted(final_dir.glob("*")):
            if f.is_file() and f.suffix.lower() in (VIDEO_EXT | IMAGE_EXT):
                finals.append({
                    "name": f.name,
                    "kind": "video" if f.suffix.lower() in VIDEO_EXT else "image",
                    "size_mb": round(f.stat().st_size / (1024 * 1024), 2),
                    "url": _rel_file_url(job_dir, f),
                    "mtime": mtime_ms(f),
                })
    mix_report_path = next((p for p in [ver_dir / "mix_report.txt", work_dir / "mix_report.txt"] if p.is_file()), None)

    # Infer stage completion from real artifacts + explicit state
    inferred_stages: dict[str, str] = {
        "research": "done" if (raw_count > 0 or analysis_path or research_docs) else "idle",
        "concept": "done" if (concept_path or plan_meta.get("playbook")) else "idle",
        "footage": "done" if proxy_files else "idle",
        "audio": "done" if (audio_files or words_path or srt_path) else "idle",
        "plan": "done" if plan_path else "idle",
        "compile": "done" if proj_path else "idle",
        "storyboard": "done" if sb_json_path else "idle",
        "render": "done" if any(x["kind"] == "video" for x in finals) else "idle",
    }

    explicit_stages = st.get("stages") if isinstance(st.get("stages"), dict) else {}
    approvals = st.get("approvals", {}) if isinstance(st.get("approvals"), dict) else {}
    ver_approval = approvals.get(active_ver) if isinstance(approvals.get(active_ver), dict) else {}

    merged_stages: dict[str, dict] = {}
    for s in STAGES:
        sid = s["id"]
        exp = explicit_stages.get(sid) if isinstance(explicit_stages.get(sid), dict) else {}
        s_status = exp.get("status") or inferred_stages[sid]
        if sid == "storyboard" and ver_approval.get("status") in ("approved", "changes_requested", "waiting_approval"):
            s_status = ver_approval["status"]
        merged_stages[sid] = {
            "id": sid,
            "label": s["label"],
            "short": s["short"],
            "status": s_status,
            "message": exp.get("message", ""),
            "detail": exp.get("detail", ""),
            "updated_at": exp.get("updated_at", ""),
            "started_at": exp.get("started_at", ""),
            "progress": exp.get("progress"),
            "tools": HS.STAGE_META.get(sid, {}).get("tools", ""),
        }

    # Overall status & current step
    if has_state_file and st.get("status"):
        overall_status = st["status"]
        current_step = st.get("current_step") or "research"
    else:
        done_ids = [s["id"] for s in STAGES if merged_stages[s["id"]]["status"] in ("done", "approved")]
        if merged_stages["render"]["status"] == "done":
            overall_status, current_step = "done", "render"
        elif merged_stages["storyboard"]["status"] == "done":
            overall_status, current_step = "waiting_approval", "storyboard"
            merged_stages["storyboard"]["status"] = "waiting_approval"
        elif done_ids:
            last_idx = STAGE_INDEX[done_ids[-1]]
            nxt = STAGES[min(last_idx + 1, len(STAGES) - 1)]["id"]
            overall_status, current_step = "idle", nxt
        else:
            overall_status, current_step = "idle", "research"

    done_count = sum(1 for s in STAGES if merged_stages[s["id"]]["status"] in ("done", "approved"))
    progress = int(st.get("progress") or round((done_count / len(STAGES)) * 100))
    if overall_status == "done":
        progress = 100

    title = (
        st.get("title")
        or (sb_manifest.get("title") if isinstance(sb_manifest, dict) else "")
        or plan_meta.get("title")
        or slug
    )
    playbook = plan_meta.get("playbook") or ""
    grade = plan_meta.get("grade") or ""
    duration = float(proj_data.get("duration", 0)) if isinstance(proj_data, dict) else 0.0
    scene_count = len(proj_data.get("scenes") or []) if isinstance(proj_data, dict) else (
        len(sb_manifest.get("cards") or []) if isinstance(sb_manifest, dict) else 0
    )
    overlay_count = len(proj_data.get("overlays") or []) if isinstance(proj_data, dict) else 0

    # Pick cover thumbnail for the All-Jobs dashboard
    cover_url = ""
    for f in finals:
        if f["kind"] == "image":
            cover_url = f["url"]
            break
    if not cover_url and isinstance(sb_manifest, dict) and sb_manifest.get("cards"):
        first_still = Path(sb_manifest["cards"][0].get("still", ""))
        if first_still.is_file():
            try:
                cover_url = _rel_file_url(job_dir, first_still)
            except ValueError:
                pass
    if not cover_url and sheet_images:
        cover_url = sheet_images[0]["url"]

    latest_mtime = max(
        [mtime_ms(job_dir)]
        + ([mtime_ms(state_file_for(job_dir))] if has_state_file else [])
        + ([mtime_ms(proj_path)] if proj_path else [])
        + ([mtime_ms(sb_json_path)] if sb_json_path else [])
        + [f["mtime"] for f in finals]
    )
    updated_at = st.get("updated_at") or (
        datetime.fromtimestamp(latest_mtime / 1000, tz=timezone.utc).astimezone().isoformat(timespec="seconds") if latest_mtime else ""
    )

    default_msg = {
        "done": f"Đã hoàn tất xuất video ({len([x for x in finals if x['kind'] == 'video'])} bản MP4)",
        "waiting_approval": f"Đang chờ duyệt Storyboard ({scene_count} cảnh) trước khi render",
        "changes_requested": "Cần chỉnh sửa theo ghi chú duyệt Storyboard",
        "approved": "Đã duyệt Storyboard — sẵn sàng xuất video",
        "running": f"Đang thực hiện bước: {merged_stages.get(current_step, {}).get('label', current_step)}",
        "idle": f"Sẵn sàng tại bước: {merged_stages.get(current_step, {}).get('label', current_step)}",
        "error": "Gặp lỗi cần kiểm tra",
    }.get(overall_status, "")

    summary = {
        "slug": slug,
        "title": title,
        "versions": versions,
        "active_version": active_ver,
        "status": overall_status,
        "current_step": current_step,
        "progress": progress,
        "message": st.get("message") or default_msg,
        "agent": st.get("agent") or "",
        "updated_at": updated_at,
        "mtime": latest_mtime,
        "playbook": playbook,
        "grade": grade,
        "duration": duration,
        "scene_count": scene_count,
        "overlay_count": overlay_count,
        "raw_count": raw_count,
        "source_dir": source_dir,
        "proxy_count": len(proxy_files),
        "final_count": sum(1 for x in finals if x["kind"] == "video"),
        "has_storyboard": bool(sb_json_path or proj_data),
        "can_open_capcut": bool(proj_path or (work_dir / "capcut").is_dir()),
        "cover_url": cover_url,
        "stages": [merged_stages[s["id"]] for s in STAGES],
        "approval": {
            "status": ver_approval.get("status") or ("waiting_approval" if sb_json_path and not finals else ("approved" if finals else "none")),
            "general_note": ver_approval.get("general_note", ""),
            "scene_notes": ver_approval.get("scene_notes") or {},
            "updated_at": ver_approval.get("updated_at", ""),
        },
        "campaign": st.get("campaign") or "",
        "activity": st.get("activity") if isinstance(st.get("activity"), dict) else None,
        "brief": st.get("brief") or "",
        "created_at": st.get("created_at") or "",
        "flags_count": len(st.get("flags") or []),
    }
    summary["hints"] = HS.compute_hints(summary, st)

    if not include_details:
        return summary

    # Build rich scene-by-scene Storyboard cards (from storyboard_overview.json if present, else synthesized live from project.json!)
    cards: list[dict] = []
    if isinstance(sb_manifest, dict) and isinstance(sb_manifest.get("cards"), list):
        for c in sb_manifest["cards"]:
            item = dict(c)
            sp = Path(str(c.get("still", "")))
            if sp.is_file():
                try:
                    item["still_url"] = f"{_rel_file_url(job_dir, sp)}?v={mtime_ms(sp)}"
                except ValueError:
                    item["still_url"] = ""
            else:
                item["still_url"] = ""
            cards.append(item)
    elif isinstance(proj_data, dict) and isinstance(proj_data.get("scenes"), list):
        try:
            sys.path.insert(0, str(HERE))
            import storyboard_overview as SBO  # noqa: E402
            _, p_shots = SBO.parse_plan_meta(plan_path)
            cards = SBO.build_cards(proj_data, p_shots, split_multi=True)
            for item in cards:
                item["still_url"] = ""
                clip_stem = item.get("clip") or ""
                cp = proxies_dir / f"{clip_stem}.mp4"
                if cp.is_file():
                    item["proxy_url"] = _rel_file_url(job_dir, cp)
        except Exception:
            cards = []

    # Attach proxy video URLs + editable `overlay_indices` (from project.json) to every Storyboard card
    proj_overlays = proj_data.get("overlays") if isinstance(proj_data, dict) and isinstance(proj_data.get("overlays"), list) else []
    overlays_full: list[dict] = []
    for oi, ov in enumerate(proj_overlays):
        if isinstance(ov, dict):
            overlays_full.append({
                "ov_index": oi,
                "ov_code": f"OV{oi + 1:02d}",
                "component": ov.get("component", "title"),
                "start": float(ov.get("start", 0.0)),
                "end": float(ov.get("end", 0.0)),
                "zone": ov.get("zone") or "top",
                "tone": ov.get("tone") or "neutral",
                "props": ov.get("props") if isinstance(ov.get("props"), dict) else {},
            })

    for item in cards:
        clip_stem = item.get("clip") or ""
        cp = proxies_dir / f"{clip_stem}.mp4"
        if cp.is_file() and "proxy_url" not in item:
            item["proxy_url"] = _rel_file_url(job_dir, cp)
        c_s = float(item.get("start", 0.0))
        c_e = float(item.get("end", 0.0))
        c_t = float(item.get("time", (c_s + c_e) / 2.0))
        # Prefer overlays active right at the card's settled timestamp `c_t`, else any overlapping `[c_s, c_e]`
        at_time = [o["ov_index"] for o in overlays_full if o["start"] - 0.04 <= c_t <= o["end"] + 0.04]
        in_win = [o["ov_index"] for o in overlays_full if min(c_e, o["end"]) - max(c_s, o["start"]) > 0.12]
        item["overlay_indices"] = at_time if at_time else in_win

    # Read analysis summary clips
    analysis_clips: list[dict] = []
    if isinstance(analysis_data, dict):
        raw_map = analysis_data.get("clips") if isinstance(analysis_data.get("clips"), dict) else analysis_data
        if isinstance(raw_map, dict):
            for k, v in list(raw_map.items())[:80]:
                if isinstance(v, dict) and ("duration_s" in v or "width" in v or "brightness" in v):
                    analysis_clips.append({
                        "name": k,
                        "width": v.get("width"),
                        "height": v.get("height"),
                        "fps": v.get("fps"),
                        "duration": v.get("duration_s") or v.get("duration"),
                        "hdr": bool(v.get("hdr")),
                        "brightness": v.get("brightness"),
                        "noise": v.get("noise"),
                        "shake": v.get("shake"),
                    })
    elif isinstance(analysis_data, list):
        for v in analysis_data[:80]:
            if isinstance(v, dict):
                analysis_clips.append({
                    "name": Path(str(v.get("path") or v.get("file") or v.get("name") or "")).name,
                    "width": v.get("width"),
                    "height": v.get("height"),
                    "fps": v.get("fps"),
                    "duration": v.get("duration_s") or v.get("duration"),
                    "hdr": bool(v.get("hdr")),
                    "brightness": v.get("brightness"),
                    "noise": v.get("noise"),
                    "shake": v.get("shake"),
                })

    script_text = read_text_safe(script_path, 12000)
    srt_text = read_text_safe(srt_path, 20000)
    plan_text = read_text_safe(plan_path, 30000)
    sb_md_text = read_text_safe(sb_md, 40000)
    mix_text = read_text_safe(mix_report_path, 12000)
    concept_obj = read_json_safe(concept_path) if concept_path else None
    words_list = read_json_safe(words_path) if words_path else []
    word_count = len(words_list) if isinstance(words_list, list) else len(script_text.split())

    summary["details"] = {
        "research": {
            "raw_count": raw_count,
            "analysis_file": analysis_path.name if analysis_path else "",
            "clips": analysis_clips,
            "docs": research_docs,
            "corrections": corrections.get("clips") if isinstance(corrections, dict) else None,
        },
        "concept": concept_obj,
        "plan_meta": plan_meta,
        "plan_markdown": plan_text,
        "audio": {
            "script": script_text,
            "word_count": word_count,
            "wpm": round(word_count / (duration / 60.0)) if duration > 1 and word_count else 0,
            "srt": srt_text,
            "files": [{"name": p.name, "url": _rel_file_url(job_dir, p)} for p in audio_files],
        },
        "proxies": [{"name": p.name, "url": _rel_file_url(job_dir, p)} for p in proxy_files[:40]],
        "storyboard": {
            "overview_img": f"{_rel_file_url(job_dir, sb_jpg)}?v={mtime_ms(sb_jpg)}" if sb_jpg else "",
            "overview_html": _rel_file_url(job_dir, sb_html) if sb_html else "",
            "overview_md_url": _rel_file_url(job_dir, sb_md) if sb_md else "",
            "overview_md": sb_md_text,
            "cards": cards,
        },
        "overlays_full": overlays_full,
        "can_hot_render_alpha": bool(proj_path and (render_dir / "node_modules" / "@remotion" / "renderer").is_dir()),
        "sheets": sheet_images,
        "finals": finals,
        "mix_report": mix_text,
        "project_stats": {
            "file": proj_path.name if proj_path else "",
            "render_dir": str(render_dir) if render_dir.is_dir() else "",
            "sfx_count": len(proj_data.get("sfx") or []) if isinstance(proj_data, dict) else 0,
            "punch_count": len(proj_data.get("punches") or []) if isinstance(proj_data, dict) else 0,
            "caption_style": proj_data.get("captionStyle", "") if isinstance(proj_data, dict) else "",
        },
        "events": list(reversed(st.get("events") or []))[:120],
        "flags": list(reversed(st.get("flags") or [])),
    }
    return summary


def export_and_open_capcut(
    jobs_dir: Path,
    slug: str,
    version: str = "v1",
    source_mode: str = "proxy",
    graphics_mode: str = "auto",
    launch_only: bool = False,
    drafts_override: Path | None = None,
    no_launch: bool = False,
    progress_cb=None,
) -> dict:
    """Export `<slug>` (`<version>`) as a frame-locked multi-track CapCut Desktop draft (with ProRes 4444 alpha overlays) and launch CapCut."""
    if not JOB_SLUG_RE.match(slug):
        raise ApiError(400, "Invalid job slug.")
    job_dir = (jobs_dir / slug).resolve()
    try:
        job_dir.relative_to(jobs_dir.resolve())
    except ValueError:
        raise ApiError(403, "Path not allowed.")
    if not job_dir.is_dir():
        raise ApiError(404, f"Job {slug!r} not found.")

    sys.path.insert(0, str(HERE))
    import capcut_draft as CC  # noqa: E402

    if launch_only:
        ok, exe_msg = CC.launch_capcut()
        if not ok:
            raise ApiError(404, f"Không tìm thấy CapCut trên máy: {exe_msg}")
        return {"ok": True, "launched": True, "exe": exe_msg, "message": "Đã bật cửa sổ CapCut."}

    root = CC.drafts_dir(str(drafts_override) if drafts_override else None)
    if not root.exists():
        raise ApiError(404, f"Không tìm thấy thư mục dự án CapCut ({root}). Hãy mở CapCut trên máy ít nhất 1 lần trước.")

    ver = version or "v1"
    render_dir = job_dir / "render"
    work_dir = job_dir / "work"
    ver_dir = work_dir / ver
    proj_path = next((p for p in [render_dir / f"{ver}.json", ver_dir / "project.json", render_dir / "project.json"] if p.is_file()), None)

    capcut_work = work_dir / "capcut"
    capcut_work.mkdir(parents=True, exist_ok=True)
    eff_gfx = graphics_mode if graphics_mode in ("auto", "alpha", "text", "both", "none") else "auto"

    if proj_path:
        draft_title = f"SVK {slug} {ver}"
        try:
            tl = CC.project_to_timeline(
                proj_path,
                name=draft_title,
                source_mode="raw" if source_mode == "raw" else "proxy",
                graphics_mode=eff_gfx,
                progress_cb=progress_cb,
            )
        except SystemExit as e:
            raise ApiError(400, str(e))
        tl_file = capcut_work / f"{slug}_{ver}_{source_mode}_{eff_gfx}_timeline.json"
        tl_file.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        existing_tls = sorted(capcut_work.glob("*.json"))
        if not existing_tls:
            raise ApiError(400, f"Luồng {slug!r} ({ver}) chưa có file project.json để xuất sang CapCut.")
        tl = read_json_safe(existing_tls[0])
        if not isinstance(tl, dict) or not tl.get("tracks"):
            raise ApiError(400, "File timeline CapCut không hợp lệ.")

    srt_src = next((p for p in [ver_dir / "captions.srt", work_dir / "captions.srt"] if p.is_file()), None)
    srt_copy = None
    if srt_src:
        srt_copy = capcut_work / f"{slug}_{ver}_captions.srt"
        shutil.copyfile(srt_src, srt_copy)

    # Check if CapCut is running AFTER pre-rendering/caching the alpha clips, so closing CapCut + retrying is instant (<1s)
    if drafts_override is None and CC.capcut_running():
        raise ApiError(
            409,
            "Đã chuẩn bị xong toàn bộ lớp đồ họa Alpha & Timeline! CapCut hiện đang mở trên máy — hãy đóng cửa sổ CapCut trước rồi bấm nút bên dưới để ghi dự án ngay tức thì.",
            {"capcut_running": True, "alpha_ready": True},
        )

    try:
        dest = CC.write(tl, root, replace=True, dry_run=False)
    except SystemExit as e:
        raise ApiError(400, str(e))

    track_summary = [f"{t.get('name', 'Video')} ({len(t.get('clips', []))})" for t in tl.get("tracks", [])]
    track_summary += [f"{t.get('name', 'Audio')} ({len(t.get('clips', []))})" for t in tl.get("audio_tracks", [])]
    track_summary += [f"{t.get('name', 'Text')} ({len(t.get('items', []))})" for t in tl.get("text_tracks", [])]

    launched, exe_msg = (False, "skipped") if no_launch else CC.launch_capcut()
    msg = f"Đã xuất dự án CapCut '{dest.name}' ({', '.join(track_summary)})" + (" & đang mở CapCut!" if launched else "")
    st = load_or_init_state(job_dir)
    ts = now_iso()
    st.setdefault("events", []).append({
        "time": ts,
        "step": st.get("current_step") or "storyboard",
        "status": st.get("status") or "done",
        "version": ver,
        "agent": "capcut-bridge",
        "message": msg,
    })
    st["updated_at"] = ts
    atomic_write_json(state_file_for(job_dir), st)

    return {
        "ok": True,
        "draft_name": dest.name,
        "draft_path": str(dest),
        "tracks": track_summary,
        "srt_path": str(srt_copy) if srt_copy else "",
        "launched": launched,
        "exe": exe_msg,
        "message": msg,
    }


def update_overlay_and_rerender(
    jobs_dir: Path,
    slug: str,
    version: str,
    ov_index: int,
    overlay_payload: dict,
    progress_cb=None,
) -> dict:
    """Edit one overlay in `project.json` and hot-render ONLY its ProRes 4444 `.mov` clip + Storyboard card still (~4-5s)."""
    if not JOB_SLUG_RE.match(slug):
        raise ApiError(400, "Invalid job slug.")
    job_dir = (jobs_dir / slug).resolve()
    try:
        job_dir.relative_to(jobs_dir.resolve())
    except ValueError:
        raise ApiError(403, "Path not allowed.")
    if not job_dir.is_dir():
        raise ApiError(404, f"Job {slug!r} not found.")

    ver = version or "v1"
    render_dir = job_dir / "render"
    work_dir = job_dir / "work"
    ver_dir = work_dir / ver
    proj_path = next((p for p in [render_dir / f"{ver}.json", ver_dir / "project.json", render_dir / "project.json"] if p.is_file()), None)
    if not proj_path:
        raise ApiError(400, f"Không tìm thấy project.json ({ver}) cho luồng {slug!r}.")

    proj_data = read_json_safe(proj_path)
    if not isinstance(proj_data, dict) or not isinstance(proj_data.get("overlays"), list):
        raise ApiError(400, "File project.json không có danh sách overlays hợp lệ.")
    if ov_index < 0 or ov_index >= len(proj_data["overlays"]):
        raise ApiError(400, f"Chỉ số hiệu ứng #{ov_index + 1} không tồn tại.")

    old_ov = proj_data["overlays"][ov_index]
    new_start = round(max(0.0, float(overlay_payload.get("start", old_ov.get("start", 0.0)))), 3)
    new_end = round(max(new_start + 0.2, float(overlay_payload.get("end", old_ov.get("end", new_start + 1.5)))), 3)
    new_comp = str(overlay_payload.get("component") or old_ov.get("component") or "title").strip()
    new_zone = str(overlay_payload.get("zone") or old_ov.get("zone") or "top").strip()
    new_tone = str(overlay_payload.get("tone") or old_ov.get("tone") or "neutral").strip()
    new_props = overlay_payload.get("props") if isinstance(overlay_payload.get("props"), dict) else (old_ov.get("props") or {})

    clean_ov: dict = {
        "component": new_comp,
        "start": new_start,
        "end": new_end,
        "props": new_props,
    }
    if new_comp != "cart":
        clean_ov["zone"] = new_zone
    if new_tone:
        clean_ov["tone"] = new_tone

    # Locate matching Storyboard card(s) so their 9:16 JPEG stills & card overlay labels update live in the same pass
    sheets_dir = work_dir / "sheets"
    sb_candidates: list[Path] = []
    if sheets_dir.is_dir():
        sb_candidates += sorted(sheets_dir.glob(f"storyboard_overview*{ver}*.json")) + sorted(sheets_dir.glob("storyboard_overview*.json"))
    if (render_dir / "out").is_dir():
        sb_candidates += sorted((render_dir / "out").glob(f"storyboard_overview*{ver}*.json")) + sorted((render_dir / "out").glob("storyboard_overview*.json"))
    sb_json_path = sb_candidates[0] if sb_candidates else None
    sb_manifest = read_json_safe(sb_json_path) if sb_json_path else None

    stills_to_update: list[dict] = []
    if isinstance(sb_manifest, dict) and isinstance(sb_manifest.get("cards"), list):
        for c in sb_manifest["cards"]:
            c_s, c_e = float(c.get("start", 0.0)), float(c.get("end", 0.0))
            if min(c_e, new_end) - max(c_s, new_start) > 0.08:
                sp = Path(str(c.get("still") or ""))
                if sp.parent.is_dir() and sp.name:
                    clips_ref = [str(c["clip"])] if c.get("clip") and c.get("clip") != "–" else []
                    stills_to_update.append({
                        "out": str(sp),
                        "time": float(c.get("time", (max(c_s, new_start) + min(c_e, new_end)) / 2.0)),
                        "clips": clips_ref,
                    })

    sys.path.insert(0, str(HERE))
    import capcut_draft as CC  # noqa: E402

    if progress_cb:
        progress_cb(f"⚡ Đang kết xuất nóng OV{ov_index + 1:02d} ({new_comp}) sang ProRes 4444 Alpha cho CapCut...")

    try:
        res = CC.rerender_single_overlay(
            proj_path,
            ov_index=ov_index,
            new_ov=clean_ov,
            stills_to_update=stills_to_update,
        )
    except PermissionError as e:
        raise ApiError(409, str(e), {"locked_by_capcut": True})
    except (ValueError, RuntimeError, SystemExit) as e:
        raise ApiError(400, str(e))

    # Refresh card text labels inside `storyboard_overview_*.json` so Storyboard cards reflect the new copy immediately
    if sb_json_path and isinstance(sb_manifest, dict) and isinstance(sb_manifest.get("cards"), list):
        try:
            import storyboard_overview as SBO  # noqa: E402
            updated_proj = read_json_safe(proj_path)
            all_ovs = updated_proj.get("overlays") or []
            for c in sb_manifest["cards"]:
                c_s, c_e = float(c.get("start", 0.0)), float(c.get("end", 0.0))
                c_t = float(c.get("time", (c_s + c_e) / 2.0))
                active_at_t = [o for o in all_ovs if float(o["start"]) - 0.04 <= c_t <= float(o["end"]) + 0.04]
                if not active_at_t:
                    active_at_t = [o for o in all_ovs if min(c_e, float(o["end"])) - max(c_s, float(o["start"])) > 0.12]
                c["overlays"] = [SBO.overlay_summary(o) for o in active_at_t]
            atomic_write_json(sb_json_path, sb_manifest)
        except Exception:
            pass

    # If CapCut is currently closed and the draft already exists in CapCut's drafts folder (and start/end changed), sync draft_content.json too
    draft_refreshed = False
    if res.get("timing_changed") and not res.get("capcut_open"):
        try:
            root = CC.drafts_dir(None)
            dname = CC.folder_name(f"SVK {slug} {ver}")
            if (root / dname).is_dir():
                tl = CC.project_to_timeline(proj_path, name=f"SVK {slug} {ver}", graphics_mode="alpha")
                CC.write(tl, root, replace=True, dry_run=False)
                draft_refreshed = True
        except Exception:
            pass

    msg = f"Đã sửa & kết xuất nóng {res['ov_code']} ({res['mov_name']}) trong {res['elapsed_s']}s!"
    st = load_or_init_state(job_dir)
    ts = now_iso()
    st.setdefault("events", []).append({
        "time": ts,
        "step": st.get("current_step") or "storyboard",
        "status": st.get("status") or "done",
        "version": ver,
        "agent": "hot-alpha-editor",
        "message": msg,
    })
    st["updated_at"] = ts
    atomic_write_json(state_file_for(job_dir), st)

    return {
        **res,
        "draft_refreshed": draft_refreshed,
        "overlay": clean_ov,
        "message": msg,
    }


# ----------------------------------------------------------------------------- SSE Hub & Filesystem Watcher
class HubState:
    def __init__(self, jobs_dir: Path):
        self.jobs_dir = jobs_dir.resolve()
        self.lock = threading.RLock()
        self.clients: set[queue.Queue[str]] = set()
        self._stop = threading.Event()
        self._snapshot_sig = ""
        self._watcher = threading.Thread(target=self._watch_loop, name="flow-hub-watcher", daemon=True)
        self.bridge = HS.AgentBridge()
        self._seen_running: set[str] = set()
        self._poll_tick = 0

    def start(self) -> None:
        self._snapshot_sig = self._compute_sig()
        self._watcher.start()
        threading.Thread(target=self._poll_loop, name="flow-hub-agent-poller", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.broadcast("shutdown", {"ok": True})

    def notify(self, event: str = "jobs_changed", payload: dict | None = None) -> None:
        self._snapshot_sig = self._compute_sig()
        self.broadcast(event, dict(payload or {}, time=now_iso()))

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=64)
        with self.lock:
            self.clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self.lock:
            self.clients.discard(q)

    def broadcast(self, event: str, payload: dict) -> None:
        msg = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        with self.lock:
            dead = []
            for q in self.clients:
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self.clients.discard(q)

    def list_jobs(self) -> list[dict]:
        if not self.jobs_dir.is_dir():
            return []
        cmap = HS.job_campaign_map(self.jobs_dir)
        items = []
        for d in sorted(self.jobs_dir.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                s = build_job_summary(d, include_details=False)
                s["campaign"] = cmap.get(d.name, s.get("campaign") or "")
                items.append(s)
        # Active / waiting_approval first, then newest mtime
        priority = {"running": 0, "waiting_approval": 1, "changes_requested": 2, "error": 3, "approved": 4, "done": 5, "idle": 6}
        items.sort(key=lambda x: (priority.get(x["status"], 9), -int(x.get("mtime") or 0), x["slug"]))
        return items

    def campaign_summaries(self, jobs: list[dict], tasks: list[dict]) -> list[dict]:
        by_slug = {j["slug"]: j for j in jobs}
        out = []
        for c in HS.list_campaigns(self.jobs_dir):
            vids = [by_slug[v] for v in c.get("videos") or [] if v in by_slug]
            counts: dict[str, int] = {}
            for v in vids:
                counts[v["status"]] = counts.get(v["status"], 0) + 1
            acts = [v["activity"] for v in vids if v.get("activity")]
            latest = max(acts, key=lambda a: a.get("time") or "", default=None)
            ctasks = [t for t in tasks if t.get("campaign") == c["slug"]]
            out.append({
                **{k: c.get(k) for k in ("slug", "title", "brief", "product", "goal", "platforms", "created_at", "updated_at")},
                "videos": [v["slug"] for v in vids],
                "video_count": len(vids),
                "progress": round(sum(v.get("progress") or 0 for v in vids) / len(vids)) if vids else 0,
                "status_counts": counts,
                "running": counts.get("running", 0),
                "review": counts.get("waiting_approval", 0) + counts.get("changes_requested", 0),
                "done": counts.get("done", 0),
                "attention": sum(1 for v in vids if any(h.get("severity") in ("warn", "error") for h in v.get("hints") or [])),
                "tasks_active": sum(1 for t in ctasks if t.get("status") in HS.TASK_ACTIVE),
                "rough": build_rough(self.jobs_dir, c),
                "origin": c.get("origin", ""),
                "latest_activity": latest,
                "cover_url": next((v["cover_url"] for v in vids if v.get("cover_url")), ""),
                "mtime": max([v.get("mtime") or 0 for v in vids] or [0]),
            })
        return out

    def snapshot(self) -> dict:
        jobs = self.list_jobs()
        tasks = HS.load_tasks(self.jobs_dir)
        for j in jobs:
            jt = [t for t in tasks if t.get("job") == j["slug"]]
            j["tasks_active"] = sum(1 for t in jt if t.get("status") in HS.TASK_ACTIVE)
        return {
            "jobs": jobs,
            "campaigns": self.campaign_summaries(jobs, tasks),
            "tasks": [HS.public_task(t) for t in reversed(tasks[-200:])],
            "bridge": self.bridge.info(),
            "stages": STAGES,
            "time": now_iso(),
        }

    def get_job(self, slug: str, version: str = "") -> dict:
        if not JOB_SLUG_RE.match(slug):
            raise ApiError(400, "Invalid job slug.")
        job_dir = (self.jobs_dir / slug).resolve()
        try:
            job_dir.relative_to(self.jobs_dir)
        except ValueError:
            raise ApiError(403, "Path not allowed.")
        if not job_dir.is_dir():
            raise ApiError(404, f"Job {slug!r} not found.")
        if version and re.fullmatch(r"v\d+", version, re.I):
            st = load_or_init_state(job_dir)
            if st.get("active_version") != version.lower():
                st["active_version"] = version.lower()
                atomic_write_json(state_file_for(job_dir), st)
        data = build_job_summary(job_dir, include_details=True)
        data["campaign"] = HS.job_campaign_map(self.jobs_dir).get(slug, data.get("campaign") or "")
        if data["campaign"]:
            try:
                c = HS.load_campaign(self.jobs_dir, data["campaign"])
                data["campaign_info"] = {k: c.get(k) for k in ("slug", "title", "brief", "product", "goal", "platforms", "videos")}
            except (LookupError, ValueError):
                data["campaign_info"] = None
        tasks = HS.load_tasks(self.jobs_dir)
        data["details"]["tasks"] = [HS.public_task(t) for t in reversed(tasks) if t.get("job") == slug][:60]
        return data

    def _compute_sig(self) -> str:
        if not self.jobs_dir.is_dir():
            return ""
        parts: list[str] = []
        for d in sorted(self.jobs_dir.iterdir()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            probe_paths = [
                d / "work" / "flow-state.json",
                d / "work" / "analysis.json",
                d / "work" / "sheets",
                d / "render",
                d / "final",
            ]
            m = max((mtime_ms(p) for p in probe_paths if p.exists()), default=mtime_ms(d))
            parts.append(f"{d.name}:{m}")
        cdir = HS.campaigns_dir(self.jobs_dir)
        if cdir.is_dir():
            for c in sorted(cdir.iterdir()):
                parts.append(f"c:{c.name}:{mtime_ms(c / 'campaign.json')}:{mtime_ms(c / 'rough-cut') if (c / 'rough-cut').exists() else 0}:{mtime_ms(c / 'rough-cut' / 'frames') if (c / 'rough-cut' / 'frames').exists() else 0}")
        parts.append(f"tasks:{mtime_ms(HS.tasks_file(self.jobs_dir))}")
        return "|".join(parts)

    def _watch_loop(self) -> None:
        while not self._stop.wait(1.5):
            try:
                sig = self._compute_sig()
                if sig != self._snapshot_sig:
                    self._snapshot_sig = sig
                    self.broadcast("jobs_changed", {"time": now_iso()})
            except Exception:
                pass

    def _poll_loop(self) -> None:
        # Mirror Antigravity conversation run state onto dispatched tasks (own thread: network calls never stall the watcher)
        while not self._stop.wait(4.0):
            try:
                HS.poll_conversations(self.jobs_dir, self.bridge, self._seen_running)
            except Exception:
                pass


# ----------------------------------------------------------------------------- HTTP Handler
class FlowHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    @property
    def hub(self) -> HubState:
        return self.server.hub  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):
        pass

    def guard(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        origin = (self.headers.get("Origin") or "").lower()
        if host not in self.server.allowed_hosts or (origin and origin not in self.server.allowed_origins):  # type: ignore[attr-defined]
            self.send_json({"error": "Forbidden host or origin."}, 403)
            return False
        return True

    def send_json(self, obj, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            raise ApiError(413 if length > 0 else 400, "Invalid or oversized body.")
        raw = self.rfile.read(length)
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise ApiError(415, "Content-Type: application/json required.")
        try:
            obj = json.loads(raw.decode("utf-8")) if raw.strip() else {}
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Malformed JSON.")
        if not isinstance(obj, dict):
            raise ApiError(400, "JSON body must be an object.")
        return obj

    def send_file(self, path: Path) -> None:
        try:
            st = path.stat()
            size = st.st_size
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix.lower() in (".md", ".txt", ".srt", ".log"):
                ctype = "text/plain; charset=utf-8"
            etag = f'"{st.st_mtime_ns:x}-{size:x}"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return
            start, end, status = 0, max(0, size - 1), 200
            rng = self.headers.get("Range")
            if rng and size > 0:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):
                        start = int(m.group(1))
                        end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                    else:
                        start, end = max(0, size - int(m.group(2))), size - 1
                    if start >= size or start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    status = 206
            length = (end - start + 1) if size > 0 else 0
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if self.command == "HEAD" or not length:
                return
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(1 << 16, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def serve_sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = self.hub.subscribe()
        try:
            self.wfile.write(f"event: hello\ndata: {json.dumps({'time': now_iso()})}\n\n".encode("utf-8"))
            self.wfile.flush()
            while not self.hub._stop.is_set():
                try:
                    msg = q.get(timeout=15.0)
                    self.wfile.write(msg.encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.hub.unsubscribe(q)
            self.close_connection = True

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self.guard():
            return
        url = urlsplit(self.path)
        path = unquote(url.path)
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if path == "/api/events":
                return self.serve_sse()
            if path == "/api/info":
                return self.send_json({"ok": True, "jobs_dir": str(self.hub.jobs_dir), "stages": STAGES, "time": now_iso()})
            if path == "/api/meta":
                return self.send_json({
                    "stages": STAGES,
                    "stage_meta": HS.STAGE_META,
                    "loops": HS.LOOPS,
                    "rough_phases": HS.ROUGH_PHASES,
                    "rough_loops": HS.ROUGH_LOOPS,
                    "playbooks": HS.playbook_ids(),
                    "task_kinds": HS.TASK_KINDS,
                    "jobs_dir": str(self.hub.jobs_dir),
                    "data_root": str(HS.data_root(self.hub.jobs_dir)),
                    "bridge": self.hub.bridge.info(),
                })
            if path == "/api/state":
                return self.send_json(self.hub.snapshot())
            m_rc = re.fullmatch(r"/api/campaigns/([^/]+)/rough/clips", path)
            if m_rc:
                try:
                    return self.send_json(build_rough_clips(self.hub.jobs_dir, HS.load_campaign(self.hub.jobs_dir, m_rc.group(1))))
                except ValueError as e:
                    raise ApiError(400, str(e))
                except LookupError as e:
                    raise ApiError(404, str(e))
            m_rg = re.fullmatch(r"/api/campaigns/([^/]+)/rough", path)
            if m_rg:
                try:
                    return self.send_json(build_rough(self.hub.jobs_dir, HS.load_campaign(self.hub.jobs_dir, m_rg.group(1)), detail=True))
                except ValueError as e:
                    raise ApiError(400, str(e))
                except LookupError as e:
                    raise ApiError(404, str(e))
            if path.startswith("/cfiles/"):
                target = None
                rel = path[len("/cfiles/"):]
                m_cf = re.fullmatch(r"([^/]+)/rough-cut/(.+)", rel)
                if m_cf:        # the work folder of a rough cut asked for in a chat can be anywhere
                    try:
                        _s, wd, _o = HS.rough_paths(self.hub.jobs_dir, HS.load_campaign(self.hub.jobs_dir, m_cf.group(1)))
                        target = safe_join(wd, m_cf.group(2))
                    except (ValueError, LookupError):
                        target = None
                else:
                    target = safe_join(HS.campaigns_dir(self.hub.jobs_dir), rel)
                if target is None:
                    return self.send_json({"error": "Path not allowed."}, 403)
                if not target.is_file():
                    return self.send_json({"error": "File not found."}, 404)
                return self.send_file(target)
            if path.startswith("/api/campaigns/"):
                cslug = path[len("/api/campaigns/"):].strip("/")
                try:
                    c = HS.load_campaign(self.hub.jobs_dir, cslug)
                except ValueError as e:
                    raise ApiError(400, str(e))
                except LookupError as e:
                    raise ApiError(404, str(e))
                return self.send_json(c)
            if path.startswith("/api/tasks/"):
                tid = path[len("/api/tasks/"):].strip("/")
                try:
                    return self.send_json(HS.public_task(HS.get_task(self.hub.jobs_dir, tid), with_prompt=True))
                except LookupError as e:
                    raise ApiError(404, str(e))
            if path == "/api/jobs":
                return self.send_json({"jobs": self.hub.list_jobs(), "stages": STAGES, "time": now_iso()})
            if path.startswith("/api/jobs/"):
                slug = path[len("/api/jobs/"):].strip("/")
                return self.send_json(self.hub.get_job(slug, version=query.get("version", "")))
            if path.startswith("/files/"):
                target = safe_join(self.hub.jobs_dir, path[len("/files/"):])
                if target is None:
                    return self.send_json({"error": "Path not allowed."}, 403)
                if not target.is_file():
                    return self.send_json({"error": "File not found."}, 404)
                return self.send_file(target)

            name = "index.html" if path == "/" else path.lstrip("/")
            allowed_assets = {p.name for p in ASSET_DIR.iterdir() if p.is_file()} if ASSET_DIR.is_dir() else set()
            if "/" in name or name.startswith(".") or name not in allowed_assets:
                return self.send_json({"error": "Page not found."}, 404)
            self.send_file(ASSET_DIR / name)
        except ApiError as e:
            self.send_json({"error": e.message, **e.extra}, e.status)
        except Exception as e:
            self.send_json({"error": f"Internal error: {e}"}, 500)

    def do_POST(self) -> None:
        if not self.guard():
            return
        url = urlsplit(self.path)
        path = unquote(url.path)
        try:
            body = self.read_json_body()
            if path == "/api/push":
                # Direct notification from CLI `flow_hub.py update` or `auto_hook`
                self.hub._snapshot_sig = self.hub._compute_sig()
                self.hub.broadcast("agent_push", {"job": body.get("job", ""), "kind": body.get("kind", ""), "state": body.get("state"), "time": now_iso()})
                return self.send_json({"ok": True})

            m_upd = re.fullmatch(r"/api/jobs/([^/]+)/update", path)
            if m_upd:
                slug = m_upd.group(1)
                st = record_update(
                    self.hub.jobs_dir,
                    slug,
                    step=str(body.get("step") or "research"),
                    status=str(body.get("status") or "running"),
                    message=str(body.get("message") or ""),
                    detail=str(body.get("detail") or ""),
                    version=str(body.get("version") or ""),
                    title=str(body.get("title") or ""),
                    agent=str(body.get("agent") or "agent"),
                    progress=body.get("progress"),
                )
                self.hub._snapshot_sig = self.hub._compute_sig()
                self.hub.broadcast("agent_push", {"job": slug, "state": st, "time": now_iso()})
                return self.send_json({"ok": True, "state": st})

            m_app = re.fullmatch(r"/api/jobs/([^/]+)/approve", path)
            if m_app:
                slug = m_app.group(1)
                st = record_approval(
                    self.hub.jobs_dir,
                    slug,
                    decision=str(body.get("decision") or "approved"),
                    version=str(body.get("version") or ""),
                    general_note=str(body.get("general_note") or ""),
                    scene_notes=body.get("scene_notes") if isinstance(body.get("scene_notes"), dict) else None,
                    reviewer=str(body.get("reviewer") or "user"),
                )
                self.hub._snapshot_sig = self.hub._compute_sig()
                self.hub.broadcast("approval_changed", {"job": slug, "state": st, "time": now_iso()})
                return self.send_json({"ok": True, "state": st})

            m_cc = re.fullmatch(r"/api/jobs/([^/]+)/open-capcut", path)
            if m_cc:
                slug = m_cc.group(1)
                res = export_and_open_capcut(
                    self.hub.jobs_dir,
                    slug,
                    version=str(body.get("version") or ""),
                    source_mode=str(body.get("source") or "proxy"),
                    graphics_mode=str(body.get("graphics") or "auto"),
                    launch_only=bool(body.get("launch_only")),
                    no_launch=bool(body.get("no_launch")),
                    progress_cb=lambda m: self.hub.broadcast("agent_push", {"job": slug, "state": {"message": m}, "time": now_iso()}),
                )
                self.hub._snapshot_sig = self.hub._compute_sig()
                self.hub.broadcast("agent_push", {"job": slug, "state": {"message": res["message"]}, "time": now_iso()})
                return self.send_json(res)

            m_ov = re.fullmatch(r"/api/jobs/([^/]+)/overlay", path)
            if m_ov:
                slug = m_ov.group(1)
                if "ov_index" not in body or not isinstance(body.get("overlay"), dict):
                    raise ApiError(400, "Missing ov_index or overlay object.")
                res = update_overlay_and_rerender(
                    self.hub.jobs_dir,
                    slug,
                    version=str(body.get("version") or ""),
                    ov_index=int(body["ov_index"]),
                    overlay_payload=body["overlay"],
                    progress_cb=lambda m: self.hub.broadcast("agent_push", {"job": slug, "state": {"message": m}, "time": now_iso()}),
                )
                self.hub._snapshot_sig = self.hub._compute_sig()
                self.hub.broadcast("agent_push", {"job": slug, "state": {"message": res["message"]}, "time": now_iso()})
                return self.send_json(res)

            res = self._post_studio(path, body)
            if res is not None:
                return self.send_json(res)

            raise ApiError(404, "Unknown API endpoint.")
        except ApiError as e:
            self.send_json({"error": e.message, **e.extra}, e.status)
        except Exception as e:
            self.send_json({"error": f"Internal error: {e}"}, 500)

    def _post_studio(self, path: str, body: dict):
        """Campaign / video / agent-task / flag / bridge endpoints. Returns a JSON-able dict, or None if `path` is not ours."""
        jd = self.hub.jobs_dir
        stage_labels = {s["id"]: s["label"] for s in STAGES}
        try:
            if path == "/api/campaigns":
                c = HS.create_campaign(jd, body.get("title", ""), body.get("brief", ""), body.get("product", ""), body.get("goal", ""),
                                       body.get("platforms") if isinstance(body.get("platforms"), list) else None)
                res: dict = {"ok": True, "campaign": c}
                if body.get("plan_with_agent"):
                    t = HS.create_task(jd, "plan_campaign", campaign=c["slug"], instruction=str(body.get("instruction") or ""),
                                       model=str(body.get("model") or "pro"), mode=str(body.get("mode") or "antigravity"), stage_labels=stage_labels)
                    res["task"] = self._try_dispatch(t)
                self.hub.notify()
                return res

            m = re.fullmatch(r"/api/campaigns/([^/]+)", path)
            if m:
                c = HS.update_campaign(jd, m.group(1), **{k: body.get(k) for k in ("title", "brief", "product", "goal", "platforms")})
                self.hub.notify()
                return {"ok": True, "campaign": c}

            m = re.fullmatch(r"/api/campaigns/([^/]+)/rough", path)
            if m:
                cs, action = m.group(1), str(body.get("action") or "")
                if action == "config":
                    HS.rough_configure(jd, cs, source_dir=body.get("source_dir"), out_dir=body.get("out_dir"), kind=body.get("kind"),
                                       names=body.get("names"), skipped=body.get("skipped"))
                elif action == "skip":
                    HS.rough_configure(jd, cs, skipped=bool(body.get("skipped", True)))
                elif action == "decide":
                    HS.rough_decide(jd, cs, str(body.get("decision") or ""), str(body.get("note") or ""))
                elif action == "source":
                    HS.rough_set_cut_source(jd, cs, str(body.get("path") or ""))
                elif action == "update":
                    HS.rough_update(jd, cs, str(body.get("phase") or ""), str(body.get("status") or "running"), str(body.get("message") or ""),
                                    body.get("progress"), agent="user-ui")
                else:
                    raise ApiError(400, "action phải là config, skip, decide, source hoặc update.")
                self.hub.notify()
                return {"ok": True, "rough": build_rough(jd, HS.load_campaign(jd, cs), detail=True)}

            m = re.fullmatch(r"/api/campaigns/([^/]+)/videos", path)
            if m:
                cslug = m.group(1)
                if body.get("job"):
                    HS.assign_job(jd, str(body["job"]), cslug)
                    self.hub.notify()
                    return {"ok": True, "job": body["job"], "campaign": cslug}
                v = HS.create_video(jd, body.get("title", ""), campaign=cslug, brief=body.get("brief", ""),
                                    platform=body.get("platform", ""), duration=body.get("duration", ""), playbook=str(body.get("playbook") or ""))
                res = {"ok": True, "video": v}
                if body.get("build_with_agent"):
                    t = HS.create_task(jd, "build_video", job=v["slug"], campaign=cslug, instruction=str(body.get("instruction") or ""),
                                       model=str(body.get("model") or "pro"), mode=str(body.get("mode") or "antigravity"), stage_labels=stage_labels)
                    res["task"] = self._try_dispatch(t)
                self.hub.notify()
                return res

            if path == "/api/videos":
                v = HS.create_video(jd, body.get("title", ""), campaign=str(body.get("campaign") or ""), brief=body.get("brief", ""),
                                    platform=body.get("platform", ""), duration=body.get("duration", ""), playbook=str(body.get("playbook") or ""))
                self.hub.notify()
                return {"ok": True, "video": v}

            m = re.fullmatch(r"/api/jobs/([^/]+)/campaign", path)
            if m:
                HS.assign_job(jd, m.group(1), str(body.get("campaign") or ""))
                self.hub.notify()
                return {"ok": True}

            m = re.fullmatch(r"/api/jobs/([^/]+)/flags", path)
            if m:
                HS.clear_flags(jd, m.group(1), str(body.get("id") or ""))
                self.hub.notify()
                return {"ok": True}

            if path == "/api/tasks":
                t = HS.create_task(
                    jd, str(body.get("kind") or "custom"), job=str(body.get("job") or ""), campaign=str(body.get("campaign") or ""),
                    version=str(body.get("version") or ""), step=str(body.get("step") or ""), scene=str(body.get("scene") or ""),
                    instruction=str(body.get("instruction") or ""), model=str(body.get("model") or "pro"),
                    mode=str(body.get("mode") or "antigravity"), stage_labels=stage_labels,
                )
                t = self._try_dispatch(t)
                self.hub.notify("task_changed", {"task": t["id"]})
                return {"ok": True, "task": t}

            m = re.fullmatch(r"/api/tasks/([^/]+)", path)
            if m:
                tid, action = m.group(1), str(body.get("action") or "status")
                if action == "dispatch":
                    t = HS.public_task(HS.dispatch_task(jd, self.hub.bridge, tid))
                elif action == "cancel":
                    t = HS.public_task(HS.update_task(jd, tid, status="cancelled", message="Người dùng đã hủy"))
                else:
                    t = HS.public_task(HS.update_task(jd, tid, status=str(body.get("status") or ""), message=str(body.get("message") or ""),
                                                      agent=str(body.get("agent") or "")))
                self.hub.notify("task_changed", {"task": tid})
                return {"ok": True, "task": t}

            if path == "/api/bridge":
                # Only the CLI (`flow_hub.py bridge connect`, run inside an agent shell) may hand over the agent session; browsers send Origin.
                if self.headers.get("Origin"):
                    raise ApiError(403, "Bridge credentials can only be registered from the local CLI.")
                self.hub.bridge.configure(str(body.get("address") or ""), str(body.get("token") or ""), str(body.get("project") or ""))
                ok = self.hub.bridge.ping()
                self.hub.notify()
                return {"ok": ok, "bridge": self.hub.bridge.info()}
        except ApiError:
            raise
        except ValueError as e:
            raise ApiError(400, str(e))
        except LookupError as e:
            raise ApiError(404, str(e))
        except RuntimeError as e:
            raise ApiError(503, str(e))
        return None

    def _try_dispatch(self, t: dict) -> dict:
        """Send to Antigravity when asked and connected; otherwise the task waits in the queue for any agent chat."""
        if t.get("mode") != "antigravity":
            return HS.public_task(t)
        if not self.hub.bridge.available:
            t = HS.update_task(self.hub.jobs_dir, t["id"], message="Chưa kết nối Antigravity — đang chờ agent trong chat nhận việc")
            return dict(HS.public_task(t), dispatch_error="Chưa kết nối Antigravity")
        try:
            return HS.public_task(HS.dispatch_task(self.hub.jobs_dir, self.hub.bridge, t["id"]))
        except (RuntimeError, ValueError) as e:
            t = HS.update_task(self.hub.jobs_dir, t["id"], message=f"Chưa giao được cho Antigravity: {e}")
            return dict(HS.public_task(t), dispatch_error=str(e))


class HubHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


# ----------------------------------------------------------------------------- CLI subcommands
def cmd_serve(a: argparse.Namespace) -> int:
    jobs_dir = (a.jobs_dir or default_jobs_dir()).expanduser().resolve()
    jobs_dir.mkdir(parents=True, exist_ok=True)
    hub = HubState(jobs_dir)
    srv = HubHTTPServer(("127.0.0.1", a.port), FlowHandler)
    port = srv.server_address[1]
    srv.hub = hub  # type: ignore[attr-defined]
    srv.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}  # type: ignore[attr-defined]
    srv.allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}  # type: ignore[attr-defined]

    url = f"http://127.0.0.1:{port}/"
    reg_file = server_registry_file(jobs_dir)
    atomic_write_json(reg_file, {"url": url.rstrip("/"), "port": port, "pid": os.getpid(), "jobs_dir": str(jobs_dir), "started_at": now_iso()})
    hub.start()
    print(f"Flow Hub running at {url}  (jobs: {jobs_dir})", flush=True)
    if not a.no_open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.stop()
        srv.server_close()
    return 0


def _server_alive(url: str) -> bool:
    host = urlsplit(url).netloc
    req = urllib.request.Request(url.rstrip("/") + "/api/info", headers={"Host": host})
    try:
        with urllib.request.urlopen(req, timeout=0.8) as r:
            return r.status == 200
    except Exception:
        return False


def cmd_ensure(a: argparse.Namespace) -> int:
    jobs_dir = (a.jobs_dir or default_jobs_dir()).expanduser().resolve()
    jobs_dir.mkdir(parents=True, exist_ok=True)
    reg = read_json_safe(server_registry_file(jobs_dir))
    if isinstance(reg, dict) and reg.get("url") and _server_alive(str(reg["url"])):
        print(f"Flow Hub already live at {reg['url']}/")
        return 0

    port = a.port or 8787
    # If port 8787 is busy with another process, pick a free port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            port = 0

    log_path = Path(tempfile.gettempdir()) / "svk-flow-hub.log"
    kwargs: dict = {"stdout": open(log_path, "a", encoding="utf-8"), "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True

    subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "serve", "--jobs-dir", str(jobs_dir), "--port", str(port), "--no-open"], **kwargs)
    for _ in range(30):
        time.sleep(0.15)
        reg = read_json_safe(server_registry_file(jobs_dir))
        if isinstance(reg, dict) and reg.get("url") and _server_alive(str(reg["url"])):
            print(f"Started Flow Hub at {reg['url']}/")
            if a.open:
                try:
                    webbrowser.open(str(reg["url"]) + "/")
                except Exception:
                    pass
            return 0
    print(f"warning: Flow Hub did not respond within 4.5s (see {log_path})", file=sys.stderr)
    return 1


def cmd_update(a: argparse.Namespace) -> int:
    jobs_dir = (a.jobs_dir or default_jobs_dir()).expanduser().resolve()
    st = record_update(
        jobs_dir,
        a.job,
        step=a.step,
        status=a.status,
        message=a.message or "",
        detail=a.detail or "",
        version=a.version or "",
        title=a.title or "",
        agent=a.agent or "ai-agent",
        progress=a.progress,
    )
    pushed = ping_running_server({"job": a.job, "state": st}, jobs_dir=jobs_dir)
    live_tag = "pushed to live server" if pushed else "saved to flow-state.json (server offline)"
    print(f"[{a.job}] {a.step} -> {a.status} ({st['progress']}%) — {live_tag}")
    return 0


def cmd_status(a: argparse.Namespace) -> int:
    jobs_dir = (a.jobs_dir or default_jobs_dir()).expanduser().resolve()
    hub = HubState(jobs_dir)
    if a.job:
        data = hub.get_job(a.job, version=a.version or "")
        if a.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"Job: {data['slug']} ({data['title']}) — version {data['active_version']}")
            print(f"Status: {data['status']} · Step: {data['current_step']} · Progress: {data['progress']}%")
            print(f"Message: {data['message']}")
            app = data["approval"]
            print(f"Storyboard approval: {app['status']}")
            if app.get("general_note"):
                print(f"  Note: {app['general_note']}")
            for sc, note in sorted((app.get("scene_notes") or {}).items()):
                print(f"  Scene #{sc}: {note}")
        return 0

    jobs = hub.list_jobs()
    if a.json:
        print(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2))
    else:
        for j in jobs:
            print(f"  {j['slug']:28} {j['status']:18} step={j['current_step']:11} {j['progress']:3}%  {j['message'][:60]}")
    return 0


def cmd_check_approval(a: argparse.Namespace) -> int:
    jobs_dir = (a.jobs_dir or default_jobs_dir()).expanduser().resolve()
    hub = HubState(jobs_dir)
    data = hub.get_job(a.job, version=a.version or "")
    app = data["approval"]
    status = app["status"]
    print(f"Storyboard approval ({data['slug']} {data['active_version']}): {status}")
    if app.get("general_note"):
        print(f"  General note: {app['general_note']}")
    for sc, note in sorted((app.get("scene_notes") or {}).items()):
        print(f"  Scene #{sc}: {note}")
    if a.strict and status != "approved":
        return 1
    return 0


def _jobs(a: argparse.Namespace) -> Path:
    return (a.jobs_dir or default_jobs_dir()).expanduser().resolve()


def _push(jobs_dir: Path, payload: dict) -> bool:
    return ping_running_server(payload, jobs_dir=jobs_dir, timeout=0.6)


def cmd_log(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    st = HS.record_log(jd, a.job, a.step, a.message, progress=a.progress, level=a.level, agent=a.agent, stage_ids=STAGE_IDS)
    pushed = _push(jd, {"job": a.job, "kind": "log", "state": {"message": a.message, "step": a.step, "activity": st.get("activity")}})
    print(f"[{a.job}] {a.step}: {a.message}" + (f" ({a.progress}%)" if a.progress is not None else "") + (" — live" if pushed else ""))
    return 0


def cmd_flag(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    if a.clear is not None:
        HS.clear_flags(jd, a.job, a.clear)
        _push(jd, {"job": a.job, "kind": "flag", "state": {}})
        print(f"[{a.job}] cleared {'flag ' + a.clear if a.clear else 'all flags'}")
        return 0
    if not a.message:
        print("error: --message is required (or --clear [ID])", file=sys.stderr)
        return 2
    st = HS.record_flag(jd, a.job, a.message, severity=a.severity, step=a.step or "", scene=a.scene or "", action=a.action or "", agent=a.agent)
    _push(jd, {"job": a.job, "kind": "flag", "state": {"message": f"Cần chú ý: {a.message}"}})
    print(f"[{a.job}] flag {st['flags'][-1]['id']}: {a.message}")
    return 0


def cmd_task(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    if a.action == "list":
        tasks = HS.load_tasks(jd)
        if a.status:
            tasks = [t for t in tasks if t.get("status") == a.status]
        if a.job:
            tasks = [t for t in tasks if t.get("job") == a.job]
        if a.json:
            print(json.dumps([HS.public_task(t) for t in tasks], ensure_ascii=False, indent=2))
        elif not tasks:
            print("(no tasks)")
        for t in tasks if not a.json else []:
            scope = t.get("job") or t.get("campaign") or "-"
            print(f"  {t['id']}  {t['status']:10} {t['kind']:14} {scope:30} {t.get('message', '')[:60]}")
        return 0
    if a.action == "wait":
        # Chat agent on duty: block until the user queues a task from the UI, take it, print its instructions, exit.
        # The agent runs this as a background command; when it ends the agent is woken in the SAME conversation.
        agent = a.agent or "chat-agent"
        deadline = time.time() + a.timeout if a.timeout else None
        try:
            while True:
                pending = [t for t in HS.load_tasks(jd) if t.get("status") == "queued" and t.get("mode") != "antigravity" and (not a.job or t.get("job") == a.job)]
                if pending:
                    t = HS.update_task(jd, pending[0]["id"], status="running", message="Agent trong chat đang mở đã nhận việc", agent=agent)
                    HS.write_listener(jd, "busy", t["id"], agent)
                    _push(jd, {"job": t.get("job", ""), "kind": "task", "state": {"message": f"Agent trong chat đã nhận: {t['label']}"}})
                    print(t["prompt"])
                    return 0
                HS.write_listener(jd, "waiting", agent=agent)
                if deadline and time.time() > deadline:
                    HS.write_listener(jd, "off", agent=agent)
                    print("Hết thời gian chờ: chưa có nhiệm vụ mới.")
                    return 3
                time.sleep(1.5)
        except KeyboardInterrupt:
            HS.write_listener(jd, "off", agent=agent)
            return 130
    if a.action in ("show", "next"):
        if a.action == "next":
            pending = [t for t in HS.load_tasks(jd) if t.get("status") == "queued" and (not a.job or t.get("job") == a.job)]
            if not pending:
                print("Không có nhiệm vụ nào đang chờ trong Workflow Hub.")
                return 0
            t = HS.update_task(jd, pending[0]["id"], status="running", message="Agent trong chat đã nhận việc", agent=a.agent or "chat-agent")
            _push(jd, {"job": t.get("job", ""), "kind": "task", "state": {"message": f"Agent đã nhận nhiệm vụ: {t['label']}"}})
        else:
            if not a.id:
                print("error: --id is required", file=sys.stderr)
                return 2
            t = HS.get_task(jd, a.id)
        print(t["prompt"])
        return 0
    if a.action == "update":
        if not a.id:
            print("error: --id is required", file=sys.stderr)
            return 2
        t = HS.update_task(jd, a.id, status=a.status or "", message=a.message or "", agent=a.agent or "")
        _push(jd, {"job": t.get("job", ""), "kind": "task", "state": {"message": f"{t['label']}: {a.message or t['status']}"}})
        print(f"{t['id']} -> {t['status']} {('— ' + a.message) if a.message else ''}")
        return 0
    if a.action == "create":
        t = HS.create_task(jd, a.kind, job=a.job or "", campaign=a.campaign or "", step=a.step or "", scene=a.scene or "",
                           instruction=a.message or "", mode="queue", by=a.agent or "cli",
                           stage_labels={s["id"]: s["label"] for s in STAGES})
        _push(jd, {"job": t.get("job", ""), "kind": "task", "state": {"message": f"Nhiệm vụ mới: {t['label']}"}})
        print(t["id"])
        return 0
    return 2


def cmd_campaign(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    if a.action == "list":
        for c in HS.list_campaigns(jd):
            print(f"  {c['slug']:32} {len(c.get('videos') or []):3} video  {c.get('title', '')}")
        return 0
    if a.action == "create":
        c = HS.create_campaign(jd, a.title or "", a.brief or "", a.product or "", a.goal or "", a.platforms.split(",") if a.platforms else None)
        _push(jd, {"job": "", "kind": "campaign", "state": {"message": f"Chiến dịch mới: {c['title']}"}})
        print(c["slug"])
        return 0
    if a.action == "add":
        if not (a.campaign and a.job):
            print("error: --campaign and --job are required", file=sys.stderr)
            return 2
        HS.assign_job(jd, a.job, a.campaign)
        _push(jd, {"job": a.job, "kind": "campaign", "state": {}})
        print(f"{a.job} -> {a.campaign}")
        return 0
    return 2


def cmd_rough(a: argparse.Namespace) -> int:
    """Campaign rough cut (skill cattho): report a phase, configure, set the cut source, read the review decision."""
    jd = _jobs(a)
    if a.action == "start":
        # a rough cut asked for in a chat: open (or find) the campaign that shows it on the Hub and say where to work
        if not a.source:
            print("error: --source (the raw footage folder) is required", file=sys.stderr)
            return 2
        try:
            c = HS.rough_register(jd, a.source, a.work or None, a.title)
            HS.rough_configure(jd, c["slug"], kind=a.kind, names=a.names, out_dir=a.out)
            c = HS.load_campaign(jd, c["slug"])
        except (ValueError, LookupError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        _push(jd, {"job": "", "kind": "rough", "state": {"message": f"Cắt thô mới: {c['title']}", "campaign": c["slug"]}})
        print(json.dumps({"campaign": c["slug"], "work": HS.rough_paths(jd, c)[1].as_posix(), "out": HS.rough_paths(jd, c)[2],
                          "url": hub_url_for(jd, c["slug"])}, ensure_ascii=False))
        return 0
    if not a.campaign:
        print("error: --campaign is required", file=sys.stderr)
        return 2
    try:
        if a.action == "update":
            if not a.phase:
                print("error: --phase is required (" + ", ".join(HS.ROUGH_IDS) + ")", file=sys.stderr)
                return 2
            HS.rough_update(jd, a.campaign, a.phase, a.status or "running", a.message or "", a.progress, agent=a.agent or "", source_path=a.path or "", out_dir=a.out or "")
            msg = f"[{a.campaign}] cắt thô · {a.phase}: {a.status or 'running'}" + (f" — {a.message}" if a.message else "")
        elif a.action == "config":
            HS.rough_configure(jd, a.campaign, source_dir=a.source, out_dir=a.out, kind=a.kind, names=a.names,
                               skipped=True if a.skip else (False if a.no_skip else None))
            msg = f"[{a.campaign}] đã lưu cấu hình cắt thô"
        elif a.action == "source":
            HS.rough_set_cut_source(jd, a.campaign, a.path or "")
            msg = f"[{a.campaign}] source sau khi cắt: {a.path}"
        elif a.action == "status":
            print(json.dumps(build_rough(jd, HS.load_campaign(jd, a.campaign)), ensure_ascii=False, indent=1))
            return 0
        else:  # check-approval
            rc = HS.rough_of(HS.load_campaign(jd, a.campaign))
            rev = rc.get("review") or {}
            print(f"review: {rev.get('decision') or 'chưa có quyết định'}" + (f" — {rev['note']}" if rev.get("note") else ""))
            return 0 if (rev.get("decision") == "approved" or not a.strict) else 1
    except (ValueError, LookupError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    _push(jd, {"job": "", "kind": "rough", "state": {"message": msg, "campaign": a.campaign}})
    print(msg)
    return 0


def cmd_video(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    v = HS.create_video(jd, a.title, campaign=a.campaign or "", brief=a.brief or "", platform=a.platform or "", duration=a.duration or "", playbook=a.playbook or "")
    _push(jd, {"job": v["slug"], "kind": "video", "state": {"message": f"Video mới: {v['title']}"}})
    print(v["slug"])
    return 0


def cmd_bridge(a: argparse.Namespace) -> int:
    jd = _jobs(a)
    reg = read_json_safe(server_registry_file(jd))
    if not (isinstance(reg, dict) and reg.get("url") and _server_alive(str(reg["url"]))):
        print("Flow Hub is not running: start it with `flow_hub.py ensure` from an agent shell.", file=sys.stderr)
        return 1
    url = str(reg["url"]).rstrip("/")
    if a.action == "status":
        with urllib.request.urlopen(urllib.request.Request(url + "/api/meta", headers={"Host": urlsplit(url).netloc}), timeout=3) as r:
            info = json.loads(r.read().decode("utf-8")).get("bridge", {})
        print("Antigravity: " + ("connected" if info.get("antigravity") else "not connected") + (f" (last error: {info['last_error']})" if info.get("last_error") else ""))
        return 0 if info.get("antigravity") else 1
    address, token = os.environ.get("ANTIGRAVITY_LS_ADDRESS", ""), os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    if not (address and token):
        print("This shell has no Antigravity session (ANTIGRAVITY_LS_ADDRESS / ANTIGRAVITY_CSRF_TOKEN). Run this from an Antigravity agent.", file=sys.stderr)
        return 1
    body = json.dumps({"address": address, "token": token, "project": os.environ.get("ANTIGRAVITY_PROJECT_ID", "")}).encode("utf-8")
    req = urllib.request.Request(url + "/api/bridge", data=body, method="POST", headers={"Content-Type": "application/json", "Host": urlsplit(url).netloc})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            res = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"error: {e.read().decode('utf-8', 'replace')[:200]}", file=sys.stderr)
        return 1
    print("Antigravity bridge " + ("connected" if res.get("ok") else "registered but not reachable"))
    return 0 if res.get("ok") else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Real-time AI Video Workflow & Storyboard Hub server and CLI.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve", help="run the live Flow Hub HTTP + SSE server on 127.0.0.1")
    p_srv.add_argument("--jobs-dir", type=Path, help="jobs root folder (default: $SVK_DATA/jobs)")
    p_srv.add_argument("--port", type=int, default=8787)
    p_srv.add_argument("--no-open", action="store_true", help="do not open a browser window automatically")

    p_ens = sub.add_parser("ensure", help="ensure Flow Hub server is running in the background; start it if not")
    p_ens.add_argument("--jobs-dir", type=Path)
    p_ens.add_argument("--port", type=int, default=8787)
    p_ens.add_argument("--open", action="store_true", help="open browser if newly started")

    p_upd = sub.add_parser("update", help="push a real-time workflow step update from an AI agent")
    p_upd.add_argument("--jobs-dir", type=Path)
    p_upd.add_argument("--job", required=True, help="job slug under jobs/")
    p_upd.add_argument("--step", required=True, choices=[s["id"] for s in STAGES])
    p_upd.add_argument("--status", default="running", choices=sorted(VALID_STATUS))
    p_upd.add_argument("--message", default="", help="live status summary shown in the UI")
    p_upd.add_argument("--detail", default="", help="optional technical details")
    p_upd.add_argument("--version", default="", help="version tag e.g. v1, v2")
    p_upd.add_argument("--title", default="", help="human-friendly video title")
    p_upd.add_argument("--agent", default="ai-agent", help="agent identifier")
    p_upd.add_argument("--progress", type=int, help="optional explicit 0..100 progress")

    p_st = sub.add_parser("status", help="inspect all jobs or one job's live workflow state")
    p_st.add_argument("--jobs-dir", type=Path)
    p_st.add_argument("--job", help="optional job slug")
    p_st.add_argument("--version", default="")
    p_st.add_argument("--json", action="store_true")

    p_chk = sub.add_parser("check-approval", help="read human Storyboard approval and per-scene notes")
    p_chk.add_argument("--jobs-dir", type=Path)
    p_chk.add_argument("--job", required=True)
    p_chk.add_argument("--version", default="")
    p_chk.add_argument("--strict", action="store_true", help="exit 1 unless status == approved")

    p_log = sub.add_parser("log", help="push a fine-grained 'what the agent is doing now' line for a step")
    p_log.add_argument("--jobs-dir", type=Path)
    p_log.add_argument("--job", required=True)
    p_log.add_argument("--step", required=True, choices=[s["id"] for s in STAGES])
    p_log.add_argument("--message", required=True)
    p_log.add_argument("--progress", type=int, help="0..100 progress within the step")
    p_log.add_argument("--level", default="info", choices=["info", "warn", "error"])
    p_log.add_argument("--agent", default="ai-agent")

    p_flag = sub.add_parser("flag", help="raise (or clear) a 'needs attention / optimise' item shown to the user")
    p_flag.add_argument("--jobs-dir", type=Path)
    p_flag.add_argument("--job", required=True)
    p_flag.add_argument("--message", default="")
    p_flag.add_argument("--severity", default="warn", choices=["info", "warn", "error"])
    p_flag.add_argument("--step", default="", choices=[""] + [s["id"] for s in STAGES])
    p_flag.add_argument("--scene", default="", help="scene/card number, e.g. 04")
    p_flag.add_argument("--action", default="", choices=[""] + list(HS.TASK_KINDS), help="one-click agent task the UI offers for it")
    p_flag.add_argument("--clear", nargs="?", const="", default=None, metavar="ID", help="clear one flag by id, or all flags")
    p_flag.add_argument("--agent", default="ai-agent")

    p_task = sub.add_parser("task", help="agent task queue: list | next | wait | show | update | create")
    p_task.add_argument("action", choices=["list", "next", "wait", "show", "update", "create"])
    p_task.add_argument("--timeout", type=float, default=0, help="wait: give up after N seconds (default: wait forever)")
    p_task.add_argument("--jobs-dir", type=Path)
    p_task.add_argument("--id", default="")
    p_task.add_argument("--status", default="", choices=[""] + sorted(HS.TASK_STATUSES))
    p_task.add_argument("--message", default="", help="update: progress/result note; create: the instruction")
    p_task.add_argument("--job", default="")
    p_task.add_argument("--campaign", default="")
    p_task.add_argument("--kind", default="custom", choices=list(HS.TASK_KINDS))
    p_task.add_argument("--step", default="")
    p_task.add_argument("--scene", default="")
    p_task.add_argument("--agent", default="")
    p_task.add_argument("--json", action="store_true")

    p_camp = sub.add_parser("campaign", help="campaigns that group several videos: list | create | add")
    p_camp.add_argument("action", choices=["list", "create", "add"])
    p_camp.add_argument("--jobs-dir", type=Path)
    p_camp.add_argument("--title", default="")
    p_camp.add_argument("--brief", default="")
    p_camp.add_argument("--product", default="")
    p_camp.add_argument("--goal", default="")
    p_camp.add_argument("--platforms", default="", help="comma separated, e.g. TikTok,Reels")
    p_camp.add_argument("--campaign", default="")
    p_camp.add_argument("--job", default="")

    p_rough = sub.add_parser("rough", help="campaign rough cut (skill cattho): update | config | source | status | check-approval")
    p_rough.add_argument("action", choices=["start", "update", "config", "source", "status", "check-approval"])
    p_rough.add_argument("--jobs-dir", type=Path)
    p_rough.add_argument("--campaign", default="")
    p_rough.add_argument("--phase", default="", choices=[""] + HS.ROUGH_IDS)
    p_rough.add_argument("--status", default="", choices=[""] + sorted(HS.ROUGH_STATUSES))
    p_rough.add_argument("--message", default="")
    p_rough.add_argument("--progress", type=int, default=None)
    p_rough.add_argument("--agent", default="")
    p_rough.add_argument("--source", default=None, help="config: the user's raw footage folder")
    p_rough.add_argument("--out", default=None, help="config/update: the rough-cut output folder")
    p_rough.add_argument("--kind", default=None, choices=["auto", "silent"])
    p_rough.add_argument("--names", default=None, choices=["vi", "en"])
    p_rough.add_argument("--path", default="", help="source: the folder the cut produced (videos take their footage from it)")
    p_rough.add_argument("--skip", action="store_true", help="config: skip the rough cut, the source folder is already curated")
    p_rough.add_argument("--no-skip", action="store_true")
    p_rough.add_argument("--title", default="", help="start: name of the campaign opened for this cut")
    p_rough.add_argument("--work", default="", help="start: the work folder the agent will use (default: inside the campaign folder)")
    p_rough.add_argument("--strict", action="store_true", help="check-approval: exit 1 unless the review was approved")

    p_vid = sub.add_parser("video", help="create a new video job (optionally inside a campaign)")
    p_vid.add_argument("action", choices=["create"])
    p_vid.add_argument("--jobs-dir", type=Path)
    p_vid.add_argument("--title", required=True)
    p_vid.add_argument("--campaign", default="")
    p_vid.add_argument("--brief", default="")
    p_vid.add_argument("--platform", default="")
    p_vid.add_argument("--duration", default="")
    p_vid.add_argument("--playbook", default="", help="video type: a playbook id (playbook.py list)")

    p_br = sub.add_parser("bridge", help="connect the running Hub to this Antigravity agent session (connect | status)")
    p_br.add_argument("action", choices=["connect", "status"])
    p_br.add_argument("--jobs-dir", type=Path)

    a = ap.parse_args()
    try:
        if a.cmd == "serve":
            return cmd_serve(a)
        if a.cmd == "ensure":
            return cmd_ensure(a)
        if a.cmd == "update":
            return cmd_update(a)
        if a.cmd == "status":
            return cmd_status(a)
        if a.cmd == "check-approval":
            return cmd_check_approval(a)
        handlers = {"log": cmd_log, "flag": cmd_flag, "task": cmd_task, "campaign": cmd_campaign, "rough": cmd_rough, "video": cmd_video, "bridge": cmd_bridge}
        if a.cmd in handlers:
            return handlers[a.cmd](a)
    except ApiError as e:
        print(f"error: {e.message}", file=sys.stderr)
        return 1
    except (ValueError, LookupError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
