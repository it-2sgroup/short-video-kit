#!/usr/bin/env python3
"""Shared store behind the Workflow Hub: campaigns that hold one or more videos, the AI agent task queue, the bridge that
hands a task to a local Antigravity agent conversation, fine-grained agent activity logs and "needs attention" flags.

Imported by `flow_hub.py` (server + CLI). Standard library only. Everything lives under the data root (`$SVK_DATA`),
never in the repo:

    <data>/campaigns/<campaign-slug>/campaign.json     campaign brief + the job slugs of its videos
    <data>/jobs/<job-slug>/work/flow-state.json        per-video live state (stages, events, activity, flags)
    <data>/share/agent-tasks.json                      the agent task queue (UI buttons -> agent)

The Antigravity bridge uses the documented local `ConversationService` (HTTP+JSON on `ANTIGRAVITY_LS_ADDRESS` with the
`ANTIGRAVITY_CSRF_TOKEN` header). Those values exist only in shells started by an Antigravity agent; they are kept in
memory and never written to disk or sent to the browser.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
TASK_ACTIVE = {"queued", "dispatched", "running"}
TASK_STATUSES = {"queued", "dispatched", "running", "review", "done", "failed", "cancelled"}
MAX_TASKS = 400
MAX_EVENTS = 160
_lock = threading.RLock()

# Per-stage tooling (sub-label of each node in the flow graph) and the loops an edit can take back.
STAGE_META = {
    "research": {"tools": "inspect_footage · analyze_reference", "hint": "Đo footage, phân tích video mẫu"},
    "concept": {"tools": "playbook · concept · directions", "hint": "Chọn playbook, ý tưởng, hướng sáng tạo"},
    "footage": {"tools": "prepare_footage · grade", "hint": "Chỉnh màu, chống rung, proxy 9:16"},
    "audio": {"tools": "voiceover · align_captions", "hint": "Giọng đọc, nhạc, căn phụ đề từng từ"},
    "plan": {"tools": "edit-plan · pacing_checker", "hint": "Kịch bản phân cảnh, kiểm nhịp"},
    "compile": {"tools": "plan_to_project", "hint": "Biên dịch project.json, đồng bộ thời gian"},
    "storyboard": {"tools": "storyboard_overview · duyệt", "hint": "Khung hình từng cảnh, chờ người duyệt"},
    "render": {"tools": "remotion · finish_video", "hint": "Render, chuẩn âm lượng, xuất MP4"},
}
LOOPS = [
    {"from": "storyboard", "to": "plan", "label": "Yêu cầu chỉnh sửa → sửa kịch bản", "when": "changes_requested"},
    {"from": "render", "to": "compile", "label": "Lỗi render → biên dịch lại", "when": "error"},
]

# Campaign-level rough cut of raw footage (the /cattho skill): one block per step of skill/cattho/SKILL.md, the human gate at "review".
ROUGH_PHASES = [
    {"id": "check", "label": "Kiểm tra máy", "short": "0. Kiểm tra", "tools": "doctor",
     "hint": "ffmpeg, mô hình Whisper, ổ đĩa. Cần tải gì thì nói rõ tên và dung lượng rồi hỏi trước."},
    {"id": "inventory", "label": "Giải nén & kiểm kê", "short": "1. Kiểm kê", "tools": "inspect_footage · contact_sheet",
     "hint": "Giải nén file nén (chỉ xoá sau khi kiểm từng file), đo footage, bảng soi khung hình để nhìn."},
    {"id": "kind", "label": "Chọn loại footage", "short": "2. Loại", "tools": "speech đo được",
     "hint": "Có người nói trước ống kính (auto) hay không ai nói: sản phẩm, đồ ăn, bất động sản, sự kiện (silent, không cần Whisper)."},
    {"id": "measure", "label": "Đo hình & tiếng", "short": "3. Đo", "tools": "rough_cut look · transcribe",
     "hint": "Hình của mọi clip (look) và lời nói (Whisper; bỏ qua khi silent). Chạy song song."},
    {"id": "plan", "label": "Lên kế hoạch cắt", "short": "4. Kế hoạch", "tools": "rough_cut plan · refine",
     "hint": "Bỏ clapper, retake, nói vấp, tạp âm; giữ take tốt nhất và mọi cảnh câm dùng được; refine từng đoạn."},
    {"id": "review", "label": "Duyệt review", "short": "5. Duyệt", "tools": "rough_cut review · edits.json",
     "hint": "CỔNG DUYỆT. Đọc review.md, nhìn từng sheet, sửa edits.json tới khi sạch; chưa duyệt thì chưa được export."},
    {"id": "export", "label": "Xuất một lần", "short": "6. Xuất", "tools": "rough_cut export · capcut",
     "hint": "Mã hoá đúng một lần (hoặc bản nháp CapCut trên file gốc, không mã hoá). Cập nhật đường dẫn source đã cắt."},
    {"id": "verify", "label": "Kiểm tra kết quả", "short": "7. Kiểm tra", "tools": "ffprobe · transcribe lại",
     "hint": "Độ dài hình và tiếng khớp, không trùng tên file, bản ghép không còn đếm ngược hay tạp âm."},
    {"id": "report", "label": "Báo cáo & DOC-TRUOC.md", "short": "8. Báo cáo", "tools": "DOC-TRUOC.md",
     "hint": "Cấu trúc thư mục, quy tắc đã dùng, đã loại gì và vì sao, phần chưa kiểm chứng."},
]
ROUGH_IDS = [p["id"] for p in ROUGH_PHASES]
ROUGH_LOOPS = [{"from": "review", "to": "plan", "label": "Còn lỗi → sửa edits.json, plan + refine lại", "when": "changes_requested"}]
ROUGH_STATUSES = {"idle", "running", "waiting_approval", "changes_requested", "approved", "done", "error", "skipped"}
MAX_ROUGH_LOG = 150

# What a UI button can ask an agent to do. `scope` says whether it needs a video (job) or a campaign.
TASK_KINDS = {
    "build_video": {
        "label": "Dựng video từ brief",
        "scope": "job",
        "desc": "Chạy toàn bộ quy trình từ nghiên cứu tới Storyboard, rồi dừng chờ duyệt.",
    },
    "rough_cut": {
        "label": "Cắt thô source video",
        "scope": "campaign",
        "desc": "Theo skill cattho: từ thư mục source thô tới bản cắt thô, báo từng giai đoạn lên Hub, dừng ở cổng duyệt review trước khi xuất.",
    },
    "apply_notes": {
        "label": "Sửa theo ghi chú Storyboard",
        "scope": "job",
        "desc": "Đọc ghi chú duyệt từng cảnh, sửa kế hoạch, biên dịch lại và gửi Storyboard mới.",
    },
    "render_final": {
        "label": "Render video cuối",
        "scope": "job",
        "desc": "Kiểm tra Storyboard đã duyệt, render, chuẩn âm lượng và xuất MP4.",
    },
    "redo_step": {
        "label": "Làm lại một bước",
        "scope": "job",
        "desc": "Chạy lại bước đã chọn và các bước phụ thuộc phía sau.",
    },
    "fix_scene": {
        "label": "Sửa một cảnh",
        "scope": "job",
        "desc": "Chỉnh riêng một cảnh theo yêu cầu, giữ nguyên các cảnh khác.",
    },
    "optimize": {
        "label": "Rà soát và đề xuất tối ưu",
        "scope": "job",
        "desc": "Kiểm tra nhịp, chữ, âm thanh, màu; ghi các điểm cần tối ưu lên hệ thống.",
    },
    "variant": {
        "label": "Tạo phiên bản mới",
        "scope": "job",
        "desc": "Làm phiên bản tiếp theo (v2, v3…) theo hướng mới, giữ bản cũ.",
    },
    "plan_campaign": {
        "label": "Lên kế hoạch chiến dịch",
        "scope": "campaign",
        "desc": "Đề xuất danh sách video cho chiến dịch và tạo sẵn từng video kèm brief.",
    },
    "build_campaign": {
        "label": "Dựng toàn bộ video trong chiến dịch",
        "scope": "campaign",
        "desc": "Lần lượt dựng các video chưa bắt đầu của chiến dịch tới bước duyệt Storyboard.",
    },
    "custom": {
        "label": "Yêu cầu tự do",
        "scope": "any",
        "desc": "Viết yêu cầu bằng lời, agent tự chọn công cụ phù hợp.",
    },
}


def playbook_ids() -> list[str]:
    """The genres the kit has a playbook for (skill/short-video-editing/playbooks/<id>.json)."""
    d = HERE.parent / "playbooks"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _read_json(path: Path):
    try:
        if path.is_file():
            raw = path.read_bytes()
            text = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else raw.decode("utf-8-sig")
            return json.loads(text) if text.strip() else None
    except (OSError, ValueError, UnicodeDecodeError):
        pass
    return None


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        shutil.move(str(tmp), str(path))
    finally:
        tmp.unlink(missing_ok=True)


def slugify(text: str, max_len: int = 48) -> str:
    s = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    s = s.encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:max_len].strip("-")) or "item"


def data_root(jobs_dir: Path) -> Path:
    return jobs_dir.resolve().parent


def campaigns_dir(jobs_dir: Path) -> Path:
    return data_root(jobs_dir) / "campaigns"


def tasks_file(jobs_dir: Path) -> Path:
    return data_root(jobs_dir) / "share" / "agent-tasks.json"


def listener_file(jobs_dir: Path) -> Path:
    return data_root(jobs_dir) / "share" / "chat-listener.json"


def write_listener(jobs_dir: Path, state: str, task_id: str = "", agent: str = "") -> None:
    """Heartbeat of a chat agent that is on duty (`flow_hub.py task wait`): state waiting | busy | off."""
    _write_json(listener_file(jobs_dir), {"state": state, "task": task_id, "agent": agent or "chat-agent", "pid": os.getpid(), "time": now_iso(), "epoch": datetime.now().timestamp()})


def listener_info(jobs_dir: Path) -> dict:
    """Is a chat agent on duty right now? `listening`: waiting for a task (heartbeat < 15 s); `busy`: working on one it took."""
    d = _read_json(listener_file(jobs_dir))
    if not isinstance(d, dict):
        return {"listening": False, "busy": False}
    age = datetime.now().timestamp() - float(d.get("epoch") or 0)
    listening = d.get("state") == "waiting" and age < 15
    busy = False
    if d.get("state") == "busy" and d.get("task"):
        t = next((x for x in load_tasks(jobs_dir) if x.get("id") == d["task"]), None)
        busy = bool(t and t.get("status") in TASK_ACTIVE)
    return {"listening": listening, "busy": busy, "task": d.get("task", "") if busy else "", "agent": d.get("agent", ""), "since": d.get("time", "")}


def _state_file(jobs_dir: Path, job: str) -> Path:
    return jobs_dir / job / "work" / "flow-state.json"


def _load_state(jobs_dir: Path, job: str) -> dict:
    st = _read_json(_state_file(jobs_dir, job))
    if not isinstance(st, dict):
        st = {}
    st.setdefault("job", job)
    st.setdefault("title", "")
    st.setdefault("active_version", "v1")
    st.setdefault("current_step", "research")
    st.setdefault("status", "idle")
    st.setdefault("message", "")
    st.setdefault("progress", 0)
    st.setdefault("updated_at", now_iso())
    st.setdefault("stages", {})
    st.setdefault("approvals", {})
    st.setdefault("events", [])
    return st


def _check_job(jobs_dir: Path, job: str) -> Path:
    if not SLUG_RE.match(job or ""):
        raise ValueError(f"Mã video không hợp lệ: {job!r}")
    d = (jobs_dir / job).resolve()
    d.relative_to(jobs_dir.resolve())
    return d


# ----------------------------------------------------------------------------- campaigns
def list_campaigns(jobs_dir: Path) -> list[dict]:
    root = campaigns_dir(jobs_dir)
    out: list[dict] = []
    if root.is_dir():
        for d in sorted(root.iterdir()):
            c = _read_json(d / "campaign.json") if d.is_dir() else None
            if isinstance(c, dict):
                c.setdefault("slug", d.name)
                c.setdefault("videos", [])
                out.append(c)
    out.sort(key=lambda c: c.get("updated_at") or c.get("created_at") or "", reverse=True)
    return out


def load_campaign(jobs_dir: Path, slug: str) -> dict:
    if not SLUG_RE.match(slug or ""):
        raise ValueError(f"Mã chiến dịch không hợp lệ: {slug!r}")
    c = _read_json(campaigns_dir(jobs_dir) / slug / "campaign.json")
    if not isinstance(c, dict):
        raise LookupError(f"Không tìm thấy chiến dịch {slug!r}")
    c.setdefault("slug", slug)
    c.setdefault("videos", [])
    return c


def _save_campaign(jobs_dir: Path, c: dict) -> dict:
    c["updated_at"] = now_iso()
    _write_json(campaigns_dir(jobs_dir) / c["slug"] / "campaign.json", c)
    return c


def create_campaign(jobs_dir: Path, title: str, brief: str = "", product: str = "", goal: str = "", platforms: list[str] | None = None, slug: str = "") -> dict:
    title = (title or "").strip()
    if not title:
        raise ValueError("Chiến dịch cần có tên.")
    with _lock:
        base = slugify(slug or title)
        s, n = base, 2
        while (campaigns_dir(jobs_dir) / s).exists():
            s, n = f"{base}-{n}", n + 1
        ts = now_iso()
        c = {
            "slug": s,
            "title": title,
            "brief": (brief or "").strip(),
            "product": (product or "").strip(),
            "goal": (goal or "").strip(),
            "platforms": [p for p in (platforms or []) if p],
            "videos": [],
            "created_at": ts,
            "updated_at": ts,
        }
        (campaigns_dir(jobs_dir) / s / "assets").mkdir(parents=True, exist_ok=True)
        return _save_campaign(jobs_dir, c)


def update_campaign(jobs_dir: Path, slug: str, **fields) -> dict:
    with _lock:
        c = load_campaign(jobs_dir, slug)
        for k in ("title", "brief", "product", "goal"):
            if k in fields and fields[k] is not None:
                c[k] = str(fields[k]).strip()
        if isinstance(fields.get("platforms"), list):
            c["platforms"] = [str(p) for p in fields["platforms"] if p]
        if not c.get("title"):
            raise ValueError("Chiến dịch cần có tên.")
        return _save_campaign(jobs_dir, c)


def job_campaign_map(jobs_dir: Path, campaigns: list[dict] | None = None) -> dict[str, str]:
    m: dict[str, str] = {}
    for c in campaigns if campaigns is not None else list_campaigns(jobs_dir):
        for j in c.get("videos") or []:
            m.setdefault(j, c["slug"])
    return m


def assign_job(jobs_dir: Path, job: str, campaign: str) -> dict:
    """Put a video in a campaign (or take it out with campaign="")."""
    job_dir = _check_job(jobs_dir, job)
    if not job_dir.is_dir():
        raise LookupError(f"Không tìm thấy video {job!r}")
    with _lock:
        for c in list_campaigns(jobs_dir):
            if job in (c.get("videos") or []) and c["slug"] != campaign:
                c["videos"] = [x for x in c["videos"] if x != job]
                _save_campaign(jobs_dir, c)
        target = None
        if campaign:
            target = load_campaign(jobs_dir, campaign)
            if job not in target["videos"]:
                target["videos"].append(job)
                _save_campaign(jobs_dir, target)
        st = _load_state(jobs_dir, job)
        st["campaign"] = campaign or ""
        st["source_dir"] = effective_source(target) if target else ""
        _write_json(_state_file(jobs_dir, job), st)
        return target or {"slug": "", "videos": []}


def create_video(jobs_dir: Path, title: str, campaign: str = "", brief: str = "", slug: str = "", platform: str = "", duration: str = "", playbook: str = "") -> dict:
    """Create a new video job folder (raw/, work/, render/, final/), its brief and initial live state."""
    title = (title or "").strip()
    if not title:
        raise ValueError("Video cần có tên.")
    with _lock:
        camp = load_campaign(jobs_dir, campaign) if campaign else None
        base = slugify(slug or (f"{camp['slug']}-{title}" if camp and not slug else title), 60)
        s, n = base, 2
        while (jobs_dir / s).exists():
            s, n = f"{base}-{n}", n + 1
        job_dir = jobs_dir / s
        for sub in ("raw", "work", "render", "final"):
            (job_dir / sub).mkdir(parents=True, exist_ok=True)
        lines = [f"# {title}", ""]
        if camp:
            lines += [f"**Chiến dịch:** {camp['title']}", ""]
            if camp.get("product"):
                lines += [f"**Sản phẩm:** {camp['product']}", ""]
        if platform:
            lines += [f"**Nền tảng:** {platform}", ""]
        if duration:
            lines += [f"**Thời lượng mong muốn:** {duration}", ""]
        if playbook:
            lines += [f"**Dạng video (playbook):** {playbook}", ""]
        lines += ["## Brief", "", (brief or "").strip() or "(chưa có brief)", ""]
        if camp and camp.get("brief"):
            lines += ["## Brief chiến dịch", "", camp["brief"], ""]
        src = effective_source(camp) if camp else ""
        lines += ["## Footage", "", (f"Dùng footage của chiến dịch: `{src}`." if src else f"Đặt footage gốc vào `{(job_dir / 'raw').as_posix()}`."), ""]
        (job_dir / "work" / "brief.md").write_text("\n".join(lines), encoding="utf-8")
        ts = now_iso()
        st = {
            "job": s,
            "title": title,
            "campaign": camp["slug"] if camp else "",
            "source_dir": effective_source(camp) if camp else "",
            "active_version": "v1",
            "current_step": "research",
            "status": "idle",
            "message": "Đã tạo video — chờ đưa footage và giao agent bắt đầu",
            "progress": 0,
            "updated_at": ts,
            "created_at": ts,
            "stages": {},
            "approvals": {},
            "brief": (brief or "").strip(),
            "platform": platform,
            "target_duration": duration,
            "events": [{"time": ts, "step": "research", "status": "idle", "version": "v1", "agent": "user-ui", "message": "Tạo video mới"}],
        }
        _write_json(_state_file(jobs_dir, s), st)
        if camp:
            camp["videos"].append(s)
            _save_campaign(jobs_dir, camp)
        return {"slug": s, "title": title, "campaign": st["campaign"], "path": str(job_dir)}


# ----------------------------------------------------------------------------- activity log & attention flags
def record_log(jobs_dir: Path, job: str, step: str, message: str, progress: int | None = None, level: str = "info", agent: str = "", stage_ids: set[str] | None = None) -> dict:
    """Fine-grained "what the agent is doing right now" line. Marks the step as running if it had not started."""
    _check_job(jobs_dir, job)
    if stage_ids and step not in stage_ids:
        raise ValueError(f"Bước không hợp lệ: {step!r}")
    level = level if level in ("info", "warn", "error") else "info"
    with _lock:
        st = _load_state(jobs_dir, job)
        ts = now_iso()
        stg = st["stages"].setdefault(step, {})
        if stg.get("status") in (None, "", "idle"):
            stg["status"] = "running"
            stg.setdefault("started_at", ts)
        stg["updated_at"] = ts
        if progress is not None:
            stg["progress"] = max(0, min(100, int(progress)))
        if st.get("status") in ("idle", "done", "approved") and stg.get("status") == "running":
            st["status"] = "running"
            st["current_step"] = step
        st["activity"] = {"step": step, "message": message, "progress": stg.get("progress"), "level": level, "time": ts, "agent": agent or st.get("agent") or "agent"}
        st["updated_at"] = ts
        ev = {"time": ts, "kind": "log", "step": step, "status": "running" if level == "info" else level, "level": level,
              "version": st.get("active_version") or "v1", "agent": agent or st.get("agent") or "agent", "message": message}
        if progress is not None:
            ev["progress"] = stg["progress"]
        st["events"].append(ev)
        st["events"] = st["events"][-MAX_EVENTS:]
        _write_json(_state_file(jobs_dir, job), st)
        return st


def record_flag(jobs_dir: Path, job: str, message: str, severity: str = "warn", step: str = "", scene: str = "", action: str = "", agent: str = "") -> dict:
    """Something the user should look at or optimise (shown under "Cần chú ý" with an optional one-click agent action)."""
    _check_job(jobs_dir, job)
    if not (message or "").strip():
        raise ValueError("Cảnh báo cần có nội dung.")
    with _lock:
        st = _load_state(jobs_dir, job)
        flags = st.setdefault("flags", [])
        fid = f"f{secrets.token_hex(3)}"
        flags.append({
            "id": fid,
            "time": now_iso(),
            "severity": severity if severity in ("info", "warn", "error") else "warn",
            "step": step,
            "scene": str(scene or ""),
            "message": message.strip(),
            "action": action if action in TASK_KINDS else "",
            "agent": agent or "agent",
        })
        st["flags"] = flags[-60:]
        st["updated_at"] = now_iso()
        _write_json(_state_file(jobs_dir, job), st)
        return st


def clear_flags(jobs_dir: Path, job: str, flag_id: str = "") -> dict:
    _check_job(jobs_dir, job)
    with _lock:
        st = _load_state(jobs_dir, job)
        st["flags"] = [f for f in st.get("flags") or [] if flag_id and f.get("id") != flag_id]
        st["updated_at"] = now_iso()
        _write_json(_state_file(jobs_dir, job), st)
        return st


def compute_hints(summary: dict, st: dict) -> list[dict]:
    """Derive "what needs attention next" for a video from its live state."""
    hints: list[dict] = []
    status = summary.get("status")
    app = summary.get("approval") or {}
    n_notes = len(app.get("scene_notes") or {})
    finals = summary.get("final_count") or 0
    if summary.get("raw_count", 0) == 0 and summary.get("scene_count", 0) == 0 and status in ("idle", ""):
        hints.append({"severity": "info", "step": "research", "title": "Chưa có footage",
                      "text": f"Đặt footage gốc vào thư mục raw của video rồi giao agent bắt đầu.", "action": "build_video"})
    elif summary.get("scene_count", 0) == 0 and status in ("idle", ""):
        hints.append({"severity": "info", "step": "research", "title": "Sẵn sàng dựng", "text": "Đã có footage. Giao agent dựng tới bước duyệt Storyboard.", "action": "build_video"})
    if app.get("status") == "waiting_approval" and summary.get("has_storyboard"):
        hints.append({"severity": "warn", "step": "storyboard", "title": "Chờ bạn duyệt Storyboard",
                      "text": "Agent đã dừng ở cổng duyệt. Xem từng cảnh, ghi chú nếu cần, rồi duyệt hoặc yêu cầu sửa.", "action": ""})
    if app.get("status") == "changes_requested":
        hints.append({"severity": "warn", "step": "storyboard", "title": f"Có {n_notes} ghi chú cảnh cần sửa" if n_notes else "Bạn đã yêu cầu chỉnh sửa",
                      "text": "Giao agent xử lý các ghi chú và gửi lại Storyboard để duyệt." + (f" Ghi chú chung: {app.get('general_note')}" if app.get("general_note") else ""), "action": "apply_notes"})
    if app.get("status") == "approved" and not finals:
        hints.append({"severity": "info", "step": "render", "title": "Đã duyệt, chưa render",
                      "text": "Storyboard đã được duyệt. Giao agent render và xuất MP4.", "action": "render_final"})
    for s in summary.get("stages") or []:
        if s.get("status") == "error":
            hints.append({"severity": "error", "step": s["id"], "title": f"Lỗi ở bước {s.get('label', s['id'])}",
                          "text": s.get("message") or "Bước này báo lỗi.", "action": "redo_step"})
    for f in st.get("flags") or []:
        hints.append({"severity": f.get("severity", "warn"), "step": f.get("step", ""), "title": "Agent đề xuất tối ưu" if f.get("severity") != "error" else "Agent báo lỗi",
                      "text": f.get("message", ""), "action": f.get("action", ""), "flag_id": f.get("id"), "scene": f.get("scene", ""), "time": f.get("time")})
    return hints


# ----------------------------------------------------------------------------- rough cut (campaign level)
def _rough_default() -> dict:
    return {"source_dir": "", "out_dir": "", "work_dir": "", "kind": "auto", "names": "vi", "skipped": False, "cut_source_dir": "",
            "phases": {}, "review": {}, "log": []}


def rough_of(c: dict) -> dict:
    rc = c.get("rough_cut")
    base = _rough_default()
    if isinstance(rc, dict):
        base.update(rc)
    return base


def rough_paths(jobs_dir: Path, c: dict) -> tuple[str, Path, str]:
    """(source folder as the user gave it, work folder, output folder). The work folder lives in the campaign folder, never in the repo,
    unless a rough cut started from a chat registered the folder its agent chose (`work_dir`)."""
    rc = rough_of(c)
    work = Path(rc["work_dir"]) if rc.get("work_dir") else campaigns_dir(jobs_dir) / c["slug"] / "rough-cut"
    out = rc.get("out_dir") or ""
    if not out and rc.get("source_dir"):
        src = Path(rc["source_dir"])
        out = str(src.parent / f"{src.name}-cattho")
    return rc.get("source_dir") or "", work, out


def effective_source(c: dict) -> str:
    """The folder a campaign's videos take their footage from: the rough-cut result once it exists, the user's own folder when the cut is skipped."""
    rc = rough_of(c)
    return rc.get("cut_source_dir") or (rc.get("source_dir") if rc.get("skipped") else "") or ""


def _push_source_to_videos(jobs_dir: Path, c: dict) -> None:
    src = effective_source(c)
    for job in c.get("videos") or []:
        try:
            st = _load_state(jobs_dir, job)
        except Exception:
            continue
        if st.get("source_dir", "") != src:
            st["source_dir"] = src
            _write_json(_state_file(jobs_dir, job), st)


def rough_configure(jobs_dir: Path, slug: str, source_dir: str | None = None, out_dir: str | None = None, kind: str | None = None,
                    names: str | None = None, skipped: bool | None = None) -> dict:
    with _lock:
        c = load_campaign(jobs_dir, slug)
        rc = rough_of(c)
        if source_dir is not None:
            source_dir = source_dir.strip().strip('"')
            if source_dir and not Path(source_dir).is_dir():
                raise ValueError(f"Không thấy thư mục source: {source_dir}")
            if source_dir != rc["source_dir"]:
                rc["cut_source_dir"] = ""          # a new source means the old cut no longer describes it
            rc["source_dir"] = source_dir
        if out_dir is not None:
            rc["out_dir"] = out_dir.strip().strip('"')
        if kind is not None:
            if kind not in ("auto", "silent"):
                raise ValueError("Loại footage phải là auto hoặc silent.")
            rc["kind"] = kind
            rc["phases"]["kind"] = {"status": "done", "updated_at": now_iso(), "progress": 100,
                                    "message": "Footage có người nói trước ống kính (auto)" if kind == "auto" else "Không ai nói (silent): bỏ Whisper"}
        if names is not None:
            if names not in ("vi", "en"):
                raise ValueError("Tên thư mục phải là vi hoặc en.")
            rc["names"] = names
        if skipped is not None:
            rc["skipped"] = bool(skipped)
        c["rough_cut"] = rc
        _save_campaign(jobs_dir, c)
        _push_source_to_videos(jobs_dir, c)
        return c


def _rough_event(rc: dict, phase: str, status: str, message: str, progress=None, level: str = "info", agent: str = "") -> None:
    rc["log"] = (rc.get("log") or [])[-(MAX_ROUGH_LOG - 1):] + [
        {"time": now_iso(), "phase": phase, "status": status, "level": level, "message": message, "progress": progress, "agent": agent}]


def rough_update(jobs_dir: Path, slug: str, phase: str, status: str = "running", message: str = "", progress=None,
                 agent: str = "", source_path: str = "", out_dir: str = "") -> dict:
    """An agent (or rough_cut.py through a hook) reports a phase of the campaign's rough cut."""
    if phase not in ROUGH_IDS:
        raise ValueError(f"Giai đoạn cắt thô không hợp lệ: {phase!r} (một trong {', '.join(ROUGH_IDS)})")
    if status not in ROUGH_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {status!r}")
    with _lock:
        c = load_campaign(jobs_dir, slug)
        rc = rough_of(c)
        ts = now_iso()
        ph = dict(rc["phases"].get(phase) or {})
        if status == "running" and ph.get("status") != "running":
            ph["started_at"] = ts
        ph.update({"status": status, "updated_at": ts})
        if message:
            ph["message"] = message
        if progress is not None:
            ph["progress"] = max(0, min(100, int(progress)))
        elif status in ("done", "approved", "skipped"):
            ph["progress"] = 100
        rc["phases"][phase] = ph
        if phase == "review" and status in ("waiting_approval", "running"):
            rc["review"] = {}                      # a new review asks for a new decision
        if out_dir:
            rc["out_dir"] = out_dir
        _rough_event(rc, phase, status, message or status, progress, "error" if status == "error" else "info", agent)
        c["rough_cut"] = rc
        if phase == "export" and status == "done":
            path = source_path or rough_paths(jobs_dir, c)[2]
            if path and Path(path).is_dir():          # a CapCut-only export leaves no folder: the source stays as it was
                rc["cut_source_dir"] = path
        _save_campaign(jobs_dir, c)
        _push_source_to_videos(jobs_dir, c)
        return c


def rough_decide(jobs_dir: Path, slug: str, decision: str, note: str = "", by: str = "user-ui") -> dict:
    """The human's call at the review gate: approved (export may run) or changes_requested (fix edits.json, plan + refine again)."""
    if decision not in ("approved", "changes_requested"):
        raise ValueError("Quyết định phải là approved hoặc changes_requested.")
    with _lock:
        c = load_campaign(jobs_dir, slug)
        rc = rough_of(c)
        rc["review"] = {"decision": decision, "note": (note or "").strip(), "by": by, "time": now_iso()}
        c["rough_cut"] = rc
        _save_campaign(jobs_dir, c)
    msg = "Đã duyệt review: được phép export" if decision == "approved" else (f"Yêu cầu sửa: {note.strip()}" if (note or "").strip() else "Yêu cầu sửa lại")
    res = rough_update(jobs_dir, slug, "review", decision, msg, agent=by)
    rc = rough_of(res)
    rc["review"] = {"decision": decision, "note": (note or "").strip(), "by": by, "time": now_iso()}   # rough_update clears it for new reviews
    res["rough_cut"] = rc
    return _save_campaign(jobs_dir, res)


def rough_set_cut_source(jobs_dir: Path, slug: str, path: str) -> dict:
    """Point the campaign (and every video in it) at the folder the rough cut produced."""
    path = (path or "").strip().strip('"')
    if path and not Path(path).is_dir():
        raise ValueError(f"Không thấy thư mục: {path}")
    with _lock:
        c = load_campaign(jobs_dir, slug)
        rc = rough_of(c)
        rc["cut_source_dir"] = path
        _rough_event(rc, "export", rc["phases"].get("export", {}).get("status", "idle"), f"Cập nhật source sau khi cắt: {path or '(xoá)'}")
        c["rough_cut"] = rc
        _save_campaign(jobs_dir, c)
        _push_source_to_videos(jobs_dir, c)
        return c


def _same_path(a: str | Path, b: str | Path) -> bool:
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except OSError:
        return False


def rough_register(jobs_dir: Path, source_dir: str | Path, work_dir: str | Path | None = None, title: str = "") -> dict:
    """A rough cut asked for in a chat (no campaign yet): find the campaign that already tracks this source or work folder, or open a new one
    (`origin: rough-chat`) so the Hub shows the cut as it runs. The work folder is the agent's own unless it sits in the campaign folder."""
    source_dir = str(Path(source_dir).expanduser().resolve())
    wd = str(Path(work_dir).expanduser().resolve()) if work_dir else ""
    with _lock:
        for c in list_campaigns(jobs_dir):
            rc = rough_of(c)
            if (wd and rc.get("work_dir") and _same_path(rc["work_dir"], wd)) or (rc.get("source_dir") and _same_path(rc["source_dir"], source_dir)):
                if wd and not rc.get("work_dir") and not _same_path(campaigns_dir(jobs_dir) / c["slug"] / "rough-cut", wd):
                    rc["work_dir"] = wd
                    c["rough_cut"] = rc
                    _save_campaign(jobs_dir, c)
                return c
        name = Path(source_dir).name or "source"
        c = create_campaign(jobs_dir, (title or "").strip() or f"Cắt thô — {name}", brief=f"Cắt thô thư mục {source_dir} (yêu cầu từ chat).")
        c["origin"] = "rough-chat"
        rc = rough_of(c)
        rc["source_dir"] = source_dir
        default_work = campaigns_dir(jobs_dir) / c["slug"] / "rough-cut"
        if wd and not _same_path(default_work, wd):
            rc["work_dir"] = wd
        _rough_event(rc, "check", "idle", "Phiên cắt thô mở từ yêu cầu trong chat", agent="chat-agent")
        c["rough_cut"] = rc
        return _save_campaign(jobs_dir, c)


def rough_commands(jobs_dir: Path, c: dict) -> dict[str, list[str]]:
    """The command lines of each phase with the campaign's real paths, for the Hub's step panel and the agent's prompt."""
    src, work, out = rough_paths(jobs_dir, c)
    rc = rough_of(c)
    rcut = f'python -X utf8 "{_script("rough_cut.py")}"'
    S, W, O = f'"{src or "<SOURCE>"}"', f'"{work.as_posix()}"', f'"{out or "<OUT>"}"'
    silent = rc.get("kind") == "silent"
    return {
        "check": [f'python -X utf8 "{_script("doctor.py")}"'],
        "inventory": [f'python -X utf8 "{_script("inspect_footage.py")}" {S} --measure --json "{(work / "analysis.json").as_posix()}"',
                      f'python -X utf8 "{_script("contact_sheet.py")}" {S} --out "{(work / "clips.png").as_posix()}"'],
        "kind": [f'python -X utf8 "{_script("flow_hub.py")}" rough config --campaign {c.get("slug", "")} --kind {"silent" if silent else "auto"}'],
        "measure": [f"{rcut} look {S} --work {W}"] + ([] if silent else [f"{rcut} transcribe {S} --work {W}"]),
        "plan": [f"{rcut} plan {S} --work {W}{' --kind silent' if silent else ''}"] + ([] if silent else [f"{rcut} refine {S} --work {W}"]),
        "review": [f"{rcut} review {S} --work {W} --sheets --person"],
        "export": [f'{rcut} export {S} --work {W} --out {O} --names {rc.get("names", "vi")}', f'{rcut} capcut {S} --work {W} --name "{c.get("title", "")}" --names {rc.get("names", "vi")}'],
        "verify": ["ffprobe: độ dài hình = tiếng ở mọi file; transcribe lại bản ghép của nhóm có lời"],
        "report": [f'viết {(out or "<OUT>")}/DOC-TRUOC.md (tiếng Việt)'],
    }


# ----------------------------------------------------------------------------- agent task queue
def load_tasks(jobs_dir: Path) -> list[dict]:
    data = _read_json(tasks_file(jobs_dir))
    return data.get("tasks", []) if isinstance(data, dict) else []


def _save_tasks(jobs_dir: Path, tasks: list[dict]) -> None:
    _write_json(tasks_file(jobs_dir), {"tasks": tasks[-MAX_TASKS:]})


def get_task(jobs_dir: Path, task_id: str) -> dict:
    t = next((x for x in load_tasks(jobs_dir) if x.get("id") == task_id), None)
    if not t:
        raise LookupError(f"Không tìm thấy nhiệm vụ {task_id!r}")
    return t


def _script(name: str) -> str:
    return (HERE / name).as_posix()


def build_prompt(jobs_dir: Path, task: dict, stage_labels: dict[str, str] | None = None) -> str:
    """The instruction handed to the agent: context, the request, and how to report back to the Hub."""
    kind = task["kind"]
    meta = TASK_KINDS.get(kind, TASK_KINDS["custom"])
    hub = _script("flow_hub.py")
    job, camp_slug = task.get("job") or "", task.get("campaign") or ""
    camp = None
    if camp_slug:
        try:
            camp = load_campaign(jobs_dir, camp_slug)
        except (LookupError, ValueError):
            camp = None
    L: list[str] = [f"[SVK Workflow Hub · nhiệm vụ {task['id']}] {meta['label']}", ""]
    L.append("Bối cảnh:")
    repo = HERE.parent.parent.parent
    if (repo / "AGENTS.md").is_file():
        L.append(f"- Kho kit: {repo.as_posix()} (đọc AGENTS.md, CLAUDE.md và skill/short-video-editing/SKILL.md trước khi làm).")
    else:
        L.append(f"- Skill dựng video: {(HERE.parent / 'SKILL.md').as_posix()} (đọc trước khi làm).")
    L.append(f"- Thư mục dữ liệu: {data_root(jobs_dir).as_posix()} (mọi file công việc đặt ở đây, không đặt trong repo).")
    if camp:
        L.append(f"- Chiến dịch: {camp['title']} (mã {camp['slug']}, thư mục {(campaigns_dir(jobs_dir) / camp['slug']).as_posix()}).")
        if camp.get("product"):
            L.append(f"- Sản phẩm: {camp['product']}")
        if camp.get("goal"):
            L.append(f"- Mục tiêu: {camp['goal']}")
        if camp.get("platforms"):
            L.append(f"- Nền tảng: {', '.join(camp['platforms'])}")
        if camp.get("brief"):
            L.append(f"- Brief chiến dịch: {camp['brief']}")
        if camp.get("videos"):
            L.append(f"- Video hiện có trong chiến dịch: {', '.join(camp['videos'])}")
    if job:
        jd = jobs_dir / job
        st = _load_state(jobs_dir, job)
        L.append(f"- Video: {st.get('title') or job} (mã {job}, thư mục {jd.as_posix()}, phiên bản {task.get('version') or st.get('active_version') or 'v1'}).")
        L.append(f"- Trạng thái hiện tại: bước {st.get('current_step')} · {st.get('status')} — {st.get('message') or ''}".rstrip(" —"))
        if (jd / "work" / "brief.md").is_file():
            L.append(f"- Brief video: {(jd / 'work' / 'brief.md').as_posix()}")
    L.append("")
    L.append("Yêu cầu:")
    step_label = (stage_labels or {}).get(task.get("step") or "", task.get("step") or "")
    if kind == "build_video":
        L.append("- Dựng video này theo đúng quy trình của kit: nghiên cứu footage, chọn playbook và ý tưởng, proxy, âm thanh, edit-plan, biên dịch, rồi xuất Storyboard chi tiết và DỪNG ở trạng thái chờ duyệt. Không render MP4.")
    elif kind == "rough_cut":
        src, work, out = rough_paths(jobs_dir, camp or {"slug": camp_slug})
        rc = rough_of(camp or {})
        cmds = rough_commands(jobs_dir, camp or {"slug": camp_slug})
        L.append("- Cắt thô source video của chiến dịch theo skill cattho (skill/cattho/SKILL.md; đọc references/rough-cut.md trước). Các bước, thứ tự và cổng duyệt đúng như skill; Hub hiển thị mỗi bước thành một khối.")
        L.append(f"- Thư mục source (người dùng cung cấp): {src or '(CHƯA CÓ: hỏi người dùng thư mục source, đó là câu hỏi duy nhất được hỏi trước)'}")
        L.append(f"- Thư mục làm việc: {work.as_posix()} (transcript, look, plan.json, review.md, review_*.png; Hub đọc ở đây). Thư mục kết quả: {out or '<cha của source>/<tên source>-cattho'}. Loại footage: {rc.get('kind', 'auto')}; tên thư mục kết quả: --names {rc.get('names', 'vi')}.")
        for ph in ROUGH_PHASES:
            if cmds.get(ph["id"]):
                L.append(f"  · Bước {ph['short']} ({ph['label']}): " + " ; ".join(cmds[ph["id"]]))
        L.append("- Báo từng giai đoạn lên Hub, ĐÚNG lúc bắt đầu và kết thúc mỗi bước (rough_cut.py tự báo look/transcribe/plan/refine/review/export khi thư mục làm việc nằm trong thư mục chiến dịch; các bước còn lại báo bằng tay):")
        L.append(f"  python \"{hub}\" rough update --campaign {camp_slug} --phase <{'|'.join(ROUGH_IDS)}> --status <running|done|error|waiting_approval> --message \"...\" [--progress 0-100]")
        L.append(f"- Chọn xong loại footage (bước kind) thì ghi: python \"{hub}\" rough config --campaign {camp_slug} --kind <auto|silent>")
        L.append("- Sau `review`, DỪNG ở waiting_approval; người dùng duyệt trên Hub. Chỉ export khi lệnh sau trả về 0 (nếu bị yêu cầu sửa: đọc ghi chú, sửa edits.json, plan + refine + review lại):")
        L.append(f"  python \"{hub}\" rough check-approval --campaign {camp_slug} --strict")
        L.append(f"- Export xong thì Hub tự cập nhật đường dẫn source đã cắt cho cả chiến dịch; nếu kết quả ở thư mục khác: python \"{hub}\" rough source --campaign {camp_slug} --path \"<thư mục kết quả>\"")
        L.append("- Không xoá file nén hay mã hoá lại cả buổi quay để sửa lỗi mà review đã thấy được. Nhờ cattho: ghi cả DOC-TRUOC.md và báo cáo ngắn bằng tiếng Việt, nói rõ phần chưa kiểm chứng.")
    elif kind == "apply_notes":
        L.append(f"- Đọc quyết định và ghi chú duyệt: python \"{hub}\" check-approval --job {job}")
        L.append("- Sửa edit-plan / project theo từng ghi chú, biên dịch lại, xuất lại Storyboard và đặt bước storyboard về waiting_approval. Không render MP4.")
    elif kind == "render_final":
        L.append(f"- Chỉ khi lệnh sau trả về 0 mới được render: python \"{hub}\" check-approval --job {job} --strict")
        L.append("- Render video, chuẩn âm lượng (finish_video.py), kiểm tra mix_report, rồi cập nhật bước render là done.")
    elif kind == "redo_step":
        L.append(f"- Làm lại bước \"{step_label or 'đã chọn'}\" và cập nhật các bước phụ thuộc phía sau. Vẫn dừng ở cổng duyệt Storyboard trước khi render.")
    elif kind == "fix_scene":
        L.append(f"- Chỉ sửa cảnh #{task.get('scene') or '?'}; giữ nguyên các cảnh khác. Biên dịch lại và xuất Storyboard mới để duyệt.")
    elif kind == "optimize":
        L.append("- Rà soát video: nhịp cắt (pacing_checker), chữ chồng lấn (layout_check), âm lượng (mix_report), màu và độ khớp phụ đề.")
        L.append(f"- Ghi mỗi điểm cần tối ưu lên Hub: python \"{hub}\" flag --job {job} --step <bước> --message \"...\" [--scene NN] [--action fix_scene|apply_notes|redo_step]")
        L.append("- Không tự sửa khi chưa được yêu cầu; chỉ đề xuất.")
    elif kind == "variant":
        L.append("- Tạo phiên bản tiếp theo của video (thư mục work/vN và render/vN.json mới), giữ nguyên bản cũ, theo hướng mô tả bên dưới. Dừng ở cổng duyệt Storyboard.")
    elif kind == "plan_campaign":
        L.append("- Đề xuất danh sách video cho chiến dịch (mỗi video một góc tiếp cận / hook / playbook khác nhau).")
        L.append(f"- Tạo từng video trên Hub: python \"{hub}\" video create --campaign {camp_slug} --title \"...\" --brief \"...\" [--platform ...] [--duration ...]")
        L.append("- Chưa dựng video nào; chỉ lập kế hoạch và tạo sẵn video kèm brief.")
    elif kind == "build_campaign":
        L.append("- Lần lượt dựng các video chưa bắt đầu trong chiến dịch, mỗi video tới bước chờ duyệt Storyboard. Báo trạng thái riêng cho từng video.")
    if task.get("instruction"):
        L.append(f"- Yêu cầu thêm của người dùng: {task['instruction']}")
    L.append("")
    L.append("Báo cáo về Workflow Hub (bắt buộc, người dùng đang xem trực tiếp):")
    L.append(f"- Bắt đầu: python \"{hub}\" task update --id {task['id']} --status running --message \"Đã nhận việc\"")
    if job:
        L.append(f"- Mỗi bước: python \"{hub}\" update --job {job} --step <research|concept|footage|audio|plan|compile|storyboard|render> --status <running|waiting_approval|done|error> --message \"...\"")
        L.append(f"- Việc chi tiết đang làm (nhiều lần trong một bước): python \"{hub}\" log --job {job} --step <bước> --message \"...\" [--progress 0-100]")
        L.append(f"- Điểm cần người dùng chú ý / tối ưu: python \"{hub}\" flag --job {job} --step <bước> --message \"...\"")
    else:
        L.append(f"- Với từng video: python \"{hub}\" update/log --job <mã video> ... như trên.")
    L.append(f"- Kết thúc: python \"{hub}\" task update --id {task['id']} --status done --message \"<tóm tắt kết quả>\" (lỗi thì --status failed).")
    L.append("- Tuyệt đối không render MP4 khi Storyboard chưa được duyệt. Trả lời người dùng bằng tiếng Việt.")
    return "\n".join(L)


def create_task(jobs_dir: Path, kind: str, job: str = "", campaign: str = "", version: str = "", step: str = "", scene: str = "",
                instruction: str = "", model: str = "pro", mode: str = "antigravity", stage_labels: dict[str, str] | None = None, by: str = "user-ui") -> dict:
    if kind not in TASK_KINDS:
        raise ValueError(f"Loại nhiệm vụ không hợp lệ: {kind!r}")
    scope = TASK_KINDS[kind]["scope"]
    if job:
        if not (_check_job(jobs_dir, job)).is_dir():
            raise LookupError(f"Không tìm thấy video {job!r}")
        if not campaign:
            campaign = job_campaign_map(jobs_dir).get(job, "")
    if campaign:
        load_campaign(jobs_dir, campaign)
    if scope == "job" and not job:
        raise ValueError("Nhiệm vụ này cần chọn một video.")
    if scope == "campaign" and not campaign:
        raise ValueError("Nhiệm vụ này cần chọn một chiến dịch.")
    if kind == "custom" and not (instruction or "").strip():
        raise ValueError("Hãy viết yêu cầu cho agent.")
    if kind == "fix_scene" and not str(scene or "").strip():
        raise ValueError("Hãy chọn cảnh cần sửa.")
    ts = now_iso()
    t = {
        "id": f"t{datetime.now().strftime('%m%d%H%M%S')}{secrets.token_hex(2)}",
        "kind": kind,
        "label": TASK_KINDS[kind]["label"],
        "job": job,
        "campaign": campaign,
        "version": version,
        "step": step,
        "scene": str(scene or ""),
        "instruction": (instruction or "").strip(),
        "model": model if model in ("flash_lite", "flash", "pro") else "pro",
        "mode": mode if mode in ("antigravity", "queue") else "queue",
        "status": "queued",
        "message": "Đang chờ agent nhận việc",
        "conversation_id": "",
        "created_at": ts,
        "updated_at": ts,
        "by": by,
        "events": [{"time": ts, "status": "queued", "message": "Tạo nhiệm vụ"}],
    }
    t["prompt"] = build_prompt(jobs_dir, t, stage_labels)
    with _lock:
        tasks = load_tasks(jobs_dir)
        tasks.append(t)
        _save_tasks(jobs_dir, tasks)
    return t


def update_task(jobs_dir: Path, task_id: str, status: str = "", message: str = "", conversation_id: str | None = None, agent: str = "") -> dict:
    if status and status not in TASK_STATUSES:
        raise ValueError(f"Trạng thái không hợp lệ: {status!r}; chọn {', '.join(sorted(TASK_STATUSES))}")
    with _lock:
        tasks = load_tasks(jobs_dir)
        t = next((x for x in tasks if x.get("id") == task_id), None)
        if not t:
            raise LookupError(f"Không tìm thấy nhiệm vụ {task_id!r}")
        ts = now_iso()
        changed = False
        if status and status != t.get("status"):
            t["status"] = status
            changed = True
        if message and message != t.get("message"):
            t["message"] = message
            changed = True
        if conversation_id is not None and conversation_id != t.get("conversation_id"):
            t["conversation_id"] = conversation_id
            changed = True
        if agent:
            t["agent"] = agent
        if changed:
            t["updated_at"] = ts
            if status in ("done", "failed", "cancelled", "review"):
                t["finished_at"] = ts
            t.setdefault("events", []).append({"time": ts, "status": t["status"], "message": message or t["status"]})
            t["events"] = t["events"][-40:]
            _save_tasks(jobs_dir, tasks)
        return t


def tasks_for(tasks: list[dict], job: str = "", campaign: str = "") -> list[dict]:
    return [t for t in tasks if (job and t.get("job") == job) or (campaign and t.get("campaign") == campaign and not job)]


def public_task(t: dict, with_prompt: bool = False) -> dict:
    out = {k: v for k, v in t.items() if k != "prompt"}
    if with_prompt:
        out["prompt"] = t.get("prompt", "")
    return out


# ----------------------------------------------------------------------------- Antigravity bridge
class AgentBridge:
    """Hands a task to a new local Antigravity agent conversation and reads its run state.

    The address and CSRF token come from the environment of an agent shell (or from `flow_hub.py bridge connect`
    run inside one). They are held in memory only.
    """

    def __init__(self) -> None:
        self.address = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
        self.token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
        self.project = os.environ.get("ANTIGRAVITY_PROJECT_ID", "")
        self.last_error = ""
        self.last_ok = ""

    def configure(self, address: str, token: str, project: str = "") -> None:
        if not re.fullmatch(r"(localhost|127\.0\.0\.1):\d{2,5}", address or ""):
            raise ValueError("Địa chỉ Antigravity phải là localhost:<cổng>.")
        if not token:
            raise ValueError("Thiếu mã CSRF của Antigravity.")
        self.address, self.token, self.project = address, token, project or self.project
        self.last_error = ""

    @property
    def available(self) -> bool:
        return bool(self.address and self.token)

    def _call(self, method: str, body: dict, timeout: float = 8.0) -> dict:
        if not self.available:
            raise RuntimeError("Chưa kết nối Antigravity.")
        req = urllib.request.Request(
            f"http://{self.address}/product.v1.ConversationService/{method}",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json", "Connect-Protocol-Version": "1", "x-antigravity-csrf-token": self.token},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8") or "{}")
                self.last_ok, self.last_error = now_iso(), ""
                return data
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            self.last_error = f"HTTP {e.code}: {detail}"
            raise RuntimeError(self.last_error) from e
        except (OSError, ValueError) as e:
            self.last_error = str(e)
            raise RuntimeError(f"Không gọi được Antigravity: {e}") from e

    def ping(self) -> bool:
        try:
            self._call("ListConversations", {"pageSize": 1}, timeout=3.0)
            return True
        except RuntimeError:
            return False

    def create_conversation(self, title: str, prompt: str, model: str = "pro", tags: list[str] | None = None) -> str:
        body: dict = {"title": title[:120], "model": model or "pro", "tags": tags or ["svk-hub"], "prompt": [{"text": prompt}]}
        if self.project:
            body["projectId"] = self.project
        data = self._call("CreateConversation", body)
        conv = data.get("conversation") or {}
        cid = conv.get("id") or ""
        if not cid:
            raise RuntimeError("Antigravity không trả về mã cuộc trò chuyện.")
        return cid

    def run_state(self, conversation_id: str) -> str:
        data = self._call("GetConversation", {"conversationId": conversation_id}, timeout=4.0)
        return ((data.get("conversation") or data).get("state") or {}).get("runState", "")

    def info(self) -> dict:
        return {"antigravity": self.available, "project": bool(self.project), "last_ok": self.last_ok, "last_error": self.last_error}


def dispatch_task(jobs_dir: Path, bridge: AgentBridge, task_id: str) -> dict:
    """Send a queued task to a new Antigravity agent conversation."""
    t = get_task(jobs_dir, task_id)
    if t.get("status") not in ("queued", "failed", "review", "cancelled"):
        raise ValueError("Nhiệm vụ này đang được agent xử lý.")
    if not bridge.available:
        raise RuntimeError("Chưa kết nối Antigravity. Nhiệm vụ vẫn nằm trong hàng đợi; hãy nhắn agent trong chat: “làm nhiệm vụ trong Workflow Hub”.")
    scope = t.get("job") or t.get("campaign") or "svk"
    cid = bridge.create_conversation(f"SVK · {t['label']} · {scope}", t["prompt"], t.get("model") or "pro", ["svk-hub", t["kind"]])
    return update_task(jobs_dir, task_id, status="dispatched", message="Đã giao cho agent Antigravity", conversation_id=cid)


def poll_conversations(jobs_dir: Path, bridge: AgentBridge, seen_running: set[str]) -> bool:
    """Mirror Antigravity run state onto dispatched tasks. Returns True when any task changed."""
    if not bridge.available:
        return False
    changed = False
    for t in load_tasks(jobs_dir):
        cid = t.get("conversation_id")
        if not cid or t.get("status") not in ("dispatched", "running"):
            continue
        try:
            rs = bridge.run_state(cid)
        except RuntimeError:
            continue
        if rs == "RUN_STATE_RUNNING":
            seen_running.add(t["id"])
            if t["status"] == "dispatched":
                update_task(jobs_dir, t["id"], status="running", message="Agent đang xử lý")
                changed = True
        elif rs == "RUN_STATE_IDLE" and (t["id"] in seen_running or t["status"] == "running"):
            seen_running.discard(t["id"])
            cur = get_task(jobs_dir, t["id"])
            if cur.get("status") in ("dispatched", "running"):
                update_task(jobs_dir, t["id"], status="review", message="Agent đã dừng — kiểm tra kết quả hoặc trả lời agent trong Antigravity")
                changed = True
    return changed
