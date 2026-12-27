#!/usr/bin/env python3
"""Write a CapCut desktop draft (a timeline the editor opens in CapCut) that points at the original files: nothing is re-encoded.

    python scripts/capcut_draft.py write TIMELINE.json [--drafts DIR] [--replace] [--dry-run] [--launch]
    python scripts/capcut_draft.py from-project RENDER/v1.json [--name "BRAND V1"] [--source proxy|raw] [--replace] [--launch]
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
import hashlib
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _svk import svk_data  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "capcut" / "draft_template.json"
REMOTION_TPL = Path(__file__).resolve().parent.parent / "assets" / "remotion-template"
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


def find_capcut_exe() -> Path | None:
    """Locate the installed CapCut desktop executable on Windows or macOS."""
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "CapCut"
        for cand in (local / "Apps" / "CapCut.exe", local / "CapCut.exe"):
            if cand.is_file():
                return cand
        apps = local / "Apps"
        if apps.is_dir():
            exes = sorted(apps.glob("*/CapCut.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
            if exes:
                return exes[0]
        w = shutil.which("CapCut")
        return Path(w) if w else None
    if sys.platform == "darwin":
        app = Path("/Applications/CapCut.app")
        return app if app.exists() else None
    w = shutil.which("capcut")
    return Path(w) if w else None


def _on_interactive_desktop() -> bool:
    """On Windows, check whether this process is attached to the visible `Default` desktop (not an agent sandbox desktop)."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        hdk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(256)
        n = ctypes.c_ulong()
        if u32.GetUserObjectInformationW(hdk, 2, buf, 512, ctypes.byref(n)):
            return buf.value.lower() == "default"
    except Exception:
        pass
    return True


def launch_capcut() -> tuple[bool, str]:
    """Start CapCut desktop when attached to the user's visible desktop; otherwise defer to `capcut://` in the browser."""
    exe = find_capcut_exe()
    if not exe:
        return False, "CapCut desktop executable not found on this machine."
    if not _on_interactive_desktop():
        return False, "server is running inside a background sandbox desktop; trigger capcut:// from the browser instead"
    try:
        if sys.platform == "darwin" and exe.suffix == ".app":
            subprocess.Popen(["open", "-a", str(exe)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif os.name == "nt":
            os.startfile(str(exe))  # type: ignore[attr-defined]
        else:
            subprocess.Popen([str(exe)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True, str(exe)
    except OSError as e:
        return False, str(e)


def probe_audio(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        sys.exit(f"cannot read audio {path}: {r.stderr.strip()[:200]}")
    d = json.loads(r.stdout)
    return {"w": 0, "h": 0, "fps": 0.0, "duration": float(d["format"]["duration"]), "audio": True, "size": path.stat().st_size, "kind": "audio"}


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


def find_capcut_font() -> str:
    """Best Vietnamese-capable bold font path for CapCut text materials on this machine."""
    exe = find_capcut_exe()
    if exe and os.name == "nt":
        base = exe.parent if exe.parent.name != "Apps" else next(iter(sorted(exe.parent.glob("*/Resources"), reverse=True)), exe.parent)
        res_dir = base if base.name == "Resources" else (exe.parent / "Resources")
        cand = res_dir / "Font" / "SystemFont" / "CapCutSansText-Bold.otf"
        if cand.is_file():
            return cand.as_posix()
    for win_f in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(win_f).is_file():
            return win_f
    return ""


def _u16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _hex_to_rgb01(hex_col: str) -> list[float]:
    h = hex_col.lstrip("#")
    if len(h) == 6:
        return [round(int(h[0:2], 16) / 255.0, 4), round(int(h[2:4], 16) / 255.0, 4), round(int(h[4:6], 16) / 255.0, 4)]
    return [1.0, 1.0, 1.0]


def _make_kf_track(prop: str, pairs: list[tuple[int, float]]) -> dict:
    return {
        "id": uid(),
        "material_id": "",
        "property_type": prop,
        "keyframe_list": [
            {
                "id": uid(),
                "curveType": "Line",
                "time_offset": max(0, int(t_us)),
                "left_control": {"x": 0.0, "y": 0.0},
                "right_control": {"x": 0.0, "y": 0.0},
                "values": [round(float(val), 5)],
                "string_value": "",
                "graphID": "",
            }
            for t_us, val in pairs
        ],
    }


def _text_anim_keyframes(fx: str, dur_us: int, base_y: float) -> list[dict]:
    """Build native CapCut `common_keyframes` matching the overlay's entry/exit feel."""
    if dur_us < 300_000:
        return []
    in_a = min(180_000, dur_us // 4)
    in_b = min(280_000, dur_us // 3)
    out_start = max(in_b + 60_000, dur_us - min(200_000, dur_us // 5))
    fx_low = (fx or "").lower()
    kfs = [_make_kf_track("KFTypeAlpha", [(0, 0.0), (in_a, 1.0), (out_start, 1.0), (dur_us, 0.0)])]
    if fx_low in ("slam", "stamp", "zoomslam"):
        kfs.append(_make_kf_track("KFTypeScaleX", [(0, 1.38), (in_a, 0.97), (in_b, 1.0)]))
        kfs.append(_make_kf_track("KFTypeScaleY", [(0, 1.38), (in_a, 0.97), (in_b, 1.0)]))
    elif fx_low in ("softwipe", "rise", "maskwipe", "archdrop"):
        kfs.append(_make_kf_track("KFTypePositionY", [(0, base_y - 0.055), (in_b, base_y)]))
        kfs.append(_make_kf_track("KFTypeScaleX", [(0, 0.94), (in_b, 1.0)]))
        kfs.append(_make_kf_track("KFTypeScaleY", [(0, 0.94), (in_b, 1.0)]))
    else:
        kfs.append(_make_kf_track("KFTypeScaleX", [(0, 0.76), (in_a, 1.06), (in_b, 1.0), (out_start, 1.0), (dur_us, 0.94)]))
        kfs.append(_make_kf_track("KFTypeScaleY", [(0, 0.76), (in_a, 1.06), (in_b, 1.0), (out_start, 1.0), (dur_us, 0.94)]))
    return kfs


def _camera_keyframes(cam: dict | None, dur_us: int) -> list[dict]:
    """Convert `scene.camera` (push/pull/pan/keys) into CapCut clip `common_keyframes`."""
    if not isinstance(cam, dict) or dur_us < 200_000:
        return []
    mv = cam.get("move", "hold")
    if mv == "keys" and isinstance(cam.get("keys"), list) and len(cam["keys"]) >= 2:
        dur_s = max(0.1, dur_us / US)
        pts_z, pts_x, pts_y = [], [], []
        for k in cam["keys"]:
            t_us = min(dur_us, max(0, round(float(k.get("ts", 0.0)) / dur_s * dur_us))) if k.get("ts", 0) > 1.0 else round(float(k.get("ts", 0.0)) * dur_us)
            # In project.json `ts` is seconds from scene start
            t_us = min(dur_us, max(0, round(float(k.get("ts", 0.0)) * US)))
            z = float(k.get("zoom", 1.0))
            at = k.get("at") or [0.5, 0.5]
            pts_z.append((t_us, z))
            pts_x.append((t_us, (0.5 - float(at[0])) * (z - 1.0)))
            pts_y.append((t_us, (float(at[1]) - 0.5) * (z - 1.0)))
        out = [_make_kf_track("KFTypeScaleX", pts_z), _make_kf_track("KFTypeScaleY", pts_z)]
        if any(abs(v) > 0.005 for _, v in pts_x):
            out.append(_make_kf_track("KFTypePositionX", pts_x))
        if any(abs(v) > 0.005 for _, v in pts_y):
            out.append(_make_kf_track("KFTypePositionY", pts_y))
        return out
    z0 = float(cam.get("from", cam.get("zoom", 1.0)))
    z1 = float(cam.get("to", z0))
    pan = cam.get("pan") or [0.0, 0.0]
    out: list[dict] = []
    if abs(z0 - 1.0) > 0.01 or abs(z1 - 1.0) > 0.01:
        z_max = max(z0, z1)
        out.append(_make_kf_track("KFTypeScaleX", [(0, z0), (dur_us, z1)]))
        out.append(_make_kf_track("KFTypeScaleY", [(0, z0), (dur_us, z1)]))
        if isinstance(pan, list) and len(pan) == 2 and (abs(float(pan[0])) > 0.005 or abs(float(pan[1])) > 0.005):
            px, py = float(pan[0]) * 0.5, float(pan[1]) * 0.5
            out.append(_make_kf_track("KFTypePositionX", [(0, -px), (dur_us, px)]))
            if abs(py) > 0.005:
                out.append(_make_kf_track("KFTypePositionY", [(0, py), (dur_us, -py)]))
        elif z_max > 1.02 and isinstance(cam.get("focus"), list) and len(cam["focus"]) == 2:
            fx, fy = float(cam["focus"][0]), float(cam["focus"][1])
            if abs(fx - 0.5) > 0.02:
                out.append(_make_kf_track("KFTypePositionX", [(0, (0.5 - fx) * (z0 - 1.0)), (dur_us, (0.5 - fx) * (z1 - 1.0))]))
    return out


def _make_text_material(text: str, styles: list[dict], font_size: float = 11.0, bg_alpha: float = 0.0, bg_color: str = "#000000") -> dict:
    has_bg = bg_alpha > 0.01
    return {
        "id": uid(),
        "name": "",
        "type": "text",
        "recognize_task_id": "",
        "recognize_text": "",
        "recognize_model": "",
        "punc_model": "",
        "content": json.dumps({"text": text, "styles": styles}, ensure_ascii=False, separators=(",", ":")),
        "base_content": "",
        "words": {"start_time": [], "end_time": [], "text": []},
        "current_words": {"start_time": [], "end_time": [], "text": []},
        "global_alpha": 1.0,
        "combo_info": {"text_templates": []},
        "caption_template_info": {"resource_id": "", "third_resource_id": "", "resource_name": "", "category_id": "", "category_name": "", "effect_id": "", "request_id": "", "path": "", "is_new": False, "source_platform": 0},
        "layer_weight": 0,
        "letter_spacing": 0.0,
        "text_curve": None,
        "text_loop_on_path": False,
        "offset_on_path": 0.0,
        "enable_path_typesetting": False,
        "text_exceeds_path_process_type": 0,
        "text_typesetting_paths": None,
        "text_typesetting_paths_file": "",
        "text_typesetting_path_index": 0,
        "line_spacing": 0.04,
        "has_shadow": True,
        "shadow_color": "#000000",
        "shadow_alpha": 0.82,
        "shadow_smoothing": 0.45,
        "shadow_distance": 5.0,
        "shadow_point": {"x": 0.636, "y": -0.636},
        "shadow_angle": -45.0,
        "shadow_thickness_projection_enable": False,
        "shadow_thickness_projection_angle": 0.0,
        "shadow_thickness_projection_distance": 0.0,
        "border_alpha": 1.0,
        "border_color": "#101218",
        "border_width": 0.08,
        "border_mode": 0,
        "style_name": "",
        "text_color": "#FFFFFF",
        "text_alpha": 1.0,
        "font_name": "",
        "font_title": "none",
        "font_size": font_size,
        "font_path": "",
        "font_id": "",
        "font_resource_id": "",
        "initial_scale": 1.0,
        "font_url": "",
        "typesetting": 0,
        "alignment": 1,
        "line_feed": 1,
        "use_effect_default_color": True,
        "is_rich_text": True,
        "shape_clip_x": False,
        "shape_clip_y": False,
        "ktv_color": "",
        "text_to_audio_ids": [],
        "bold_width": 0.0,
        "italic_degree": 0,
        "underline": False,
        "underline_width": 0.05,
        "underline_offset": 0.22,
        "sub_type": 0,
        "check_flag": 7 + (16 if has_bg else 0),
        "text_size": 30,
        "font_category_name": "",
        "font_source_platform": 0,
        "font_third_resource_id": "",
        "font_category_id": "",
        "add_type": 0,
        "operation_type": 0,
        "recognize_type": 0,
        "fonts": [],
        "background_color": bg_color if has_bg else "",
        "background_alpha": bg_alpha if has_bg else 1.0,
        "background_style": 1 if has_bg else 0,
        "background_round_radius": 0.24 if has_bg else 0.0,
        "background_width": 0.14,
        "background_height": 0.14,
        "background_vertical_offset": 0.0,
        "background_horizontal_offset": 0.0,
        "background_fill": "",
        "single_char_bg_enable": False,
        "single_char_bg_color": "",
        "single_char_bg_alpha": 1.0,
        "single_char_bg_round_radius": 0.3,
        "single_char_bg_width": 0.0,
        "single_char_bg_height": 0.0,
        "single_char_bg_vertical_offset": 0.0,
        "single_char_bg_horizontal_offset": 0.0,
        "font_team_id": "",
        "tts_auto_update": False,
        "text_preset_resource_id": "",
        "group_id": "",
        "preset_id": "",
        "preset_name": "",
        "preset_category": "",
        "preset_category_id": "",
        "preset_index": 0,
        "preset_has_set_alignment": False,
        "force_apply_line_max_width": False,
        "language": "",
        "relevance_segment": [],
        "original_size": [],
        "fixed_width": -1.0,
        "fixed_height": -1.0,
        "autoAdaptCanvasEnabled": False,
        "line_max_width": 0.90,
        "oneline_cutoff": False,
        "cutoff_postfix": "",
        "subtitle_template_original_fontsize": 0.0,
        "subtitle_keywords": None,
        "inner_padding": -1.0,
        "multi_language_current": "none",
        "source_from": "",
        "is_lyric_effect": False,
        "lyric_group_id": "",
        "lyrics_template": {"resource_id": "", "resource_name": "", "panel": "", "effect_id": "", "path": "", "category_id": "", "category_name": "", "request_id": ""},
        "is_batch_replace": False,
        "is_words_linear": False,
        "ssml_content": "",
        "subtitle_keywords_config": None,
        "sub_template_id": -1,
        "translate_original_text": "",
        "adjust_params": [],
    }


def _style_span(a: int, b: int, color_hex: str, size: float, font_path: str, bold: bool = True, stroke_hex: str = "#101218", stroke_w: float = 0.08) -> dict:
    return {
        "fill": {"content": {"solid": {"color": _hex_to_rgb01(color_hex)}}},
        "size": round(size, 2),
        "bold": bold,
        "italic": False,
        "underline": False,
        "strokes": [{"content": {"solid": {"color": _hex_to_rgb01(stroke_hex)}}, "width": stroke_w}],
        "font": {"id": "", "path": font_path},
        "range": [a, b],
    }


def _make_audio_material(path: str, dur_us: int) -> dict:
    return {
        "id": uid(),
        "unique_id": uuid.uuid4().hex,
        "type": "extract_music",
        "name": Path(path).name,
        "duration": dur_us,
        "path": Path(path).as_posix(),
        "category_name": "local",
        "wave_points": [],
        "music_id": "",
        "app_id": 0,
        "text_id": "",
        "tone_type": "",
        "source_platform": 0,
        "video_id": "",
        "effect_id": "",
        "resource_id": "",
        "third_resource_id": "",
        "category_id": "",
        "intensifies_path": "",
        "formula_id": "",
        "check_flag": 1,
        "team_id": "",
        "local_material_id": "",
        "tone_speaker": "",
        "mock_tone_speaker": "",
        "tone_effect_id": "",
        "tone_effect_name": "",
        "tone_platform": "",
        "cloned_model_type": "",
        "tone_category_id": "",
        "tone_category_name": "",
        "tone_second_category_id": "",
        "tone_second_category_name": "",
        "tone_emotion_name_key": "",
        "tone_emotion_style": "",
        "tone_emotion_role": "",
        "tone_emotion_selection": "",
        "tone_emotion_scale": 0.0,
        "moyin_emotion": "",
        "request_id": "",
        "query": "",
        "search_id": "",
        "sound_separate_type": "",
        "is_text_edit_overdub": False,
        "is_ugc": False,
        "is_ai_clone_tone": False,
        "is_ai_clone_tone_post": False,
        "source_from": "",
        "copyright_limit_type": "none",
        "aigc_history_id": "",
        "aigc_item_id": "",
        "music_source": "",
        "pgc_id": "",
        "pgc_name": "",
        "similiar_music_info": {"original_song_id": "", "original_song_name": ""},
        "ai_music_type": 0,
        "ai_music_enter_from": "",
        "lyric_type": 0,
        "tts_task_id": "",
        "tts_generate_scene": "",
        "ai_music_generate_scene": 0,
        "tts_benefit_info": {"benefit_type": "none", "benefit_log_id": "", "benefit_log_extra": "", "benefit_amount": -1},
        "tts_language_info": None,
        "is_ai_generate_content": False,
        "aigc_audio_type": "none",
        "aigc_audio_generate_info": None,
    }


def build(tl: dict, tpl: dict, root: Path) -> tuple[str, dict]:
    """The files of one draft folder, as {relative path: JSON object or text}."""
    now_us = int(time.time() * US)
    infos: dict[str, dict] = {}
    for t in tl["tracks"]:
        for c_item in t["clips"]:
            p = str(Path(c_item["path"]).resolve())
            if p not in infos:
                if not Path(p).exists():
                    sys.exit(f"missing file: {p}")
                infos[p] = probe(Path(p))
    for at in tl.get("audio_tracks", []):
        for ac in at.get("clips", []):
            p = str(Path(ac["path"]).resolve())
            if p not in infos:
                if not Path(p).exists():
                    sys.exit(f"missing audio file: {p}")
                infos[p] = probe_audio(Path(p))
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
    max_dur_us = round(round(float(tl["duration"]) * fps) * US / fps) if tl.get("duration") else 0
    end_all = 0
    for ti, t in enumerate(tl["tracks"]):
        track = copy.deepcopy(tpl["track"])
        track.update(id=uid(), name=t.get("name", ""), is_default_name=not t.get("name"), flag=0 if ti == 0 else 2, attribute=0)
        segs, cursor = [], 0                       # frames on the timeline
        for clip in t["clips"]:
            p = str(Path(clip["path"]).resolve())
            info = infos[p]
            spd = max(0.1, float(clip.get("speed") or 1.0))
            if clip.get("tl_start") is not None and clip.get("tl_end") is not None:
                f_tl0 = max(cursor, round(float(clip["tl_start"]) * fps))
                f_tl1 = round(float(clip["tl_end"]) * fps)
                tl_frames = f_tl1 - f_tl0
                if tl_frames < 1:
                    continue
                f_in = max(0, round(float(clip.get("in", 0.0)) * fps))
                t0, t1 = round(f_tl0 * US / fps), round(f_tl1 * US / fps)
                src_start_us = min(max(0, int(info["duration"] * US) - 1000), round(f_in * US / fps))
                avail_src_us = max(1, int(info["duration"] * US) - src_start_us)
                want_src_us = max(1, round((t1 - t0) * spd))
                if want_src_us > avail_src_us:
                    src_dur_us = avail_src_us
                    spd = max(0.1, src_dur_us / max(1, t1 - t0))
                else:
                    src_dur_us = want_src_us
                next_cursor = f_tl1
            else:
                f_in = round(float(clip["in"]) * fps)
                f_out = min(round(float(clip["out"]) * fps), int(info["duration"] * fps))
                src_frames = f_out - f_in
                tl_frames = max(1, round(src_frames / spd)) if src_frames >= 1 else 0
                if tl_frames < 1:
                    continue
                if clip.get("at") is not None:
                    cursor = max(cursor, round(float(clip["at"]) * fps))
                t0, t1 = round(cursor * US / fps), round((cursor + tl_frames) * US / fps)
                src_start_us = round(f_in * US / fps)
                src_dur_us = min(int(info["duration"] * US) - src_start_us, round(src_frames * US / fps))
                next_cursor = cursor + tl_frames
            v = copy.deepcopy(tpl["video"])
            v.update(id=uid(), unique_id=uuid.uuid4().hex, path=Path(p).as_posix(), material_name=Path(p).name,
                     duration=int(info["duration"] * US), width=info["w"], height=info["h"], has_audio=info["audio"])
            mats["videos"].append(v)
            refs = []
            for kind, r in tpl["refs"].items():
                r = copy.deepcopy(r)
                r["id"] = uid()
                if kind == "speeds":
                    r["speed"] = round(spd, 4)
                mats.setdefault(kind, []).append(r)
                refs.append(r["id"])
            s = copy.deepcopy(tpl["segment"])
            cam_kfs = _camera_keyframes(clip.get("camera"), t1 - t0)
            s.update(id=uid(), material_id=v["id"], extra_material_refs=refs, render_index=0, track_render_index=ti,
                     speed=round(spd, 4),
                     common_keyframes=cam_kfs,
                     source_timerange={"start": src_start_us, "duration": max(1, src_dur_us)},
                     target_timerange={"start": t0, "duration": t1 - t0},
                     volume=0.0 if clip.get("mute") or not info["audio"] else float(clip.get("volume", 1.0)),
                     last_nonzero_volume=1.0, visible=bool(clip.get("visible", True)))
            if cam_kfs:
                s["uniform_scale"] = {"on": False, "value": 1.0}
            segs.append(s)
            cursor = next_cursor
            meta_ids.setdefault(p, uid())
        if segs or ti == 0:
            track["segments"] = segs
            c["tracks"].append(track)
            end_all = max(end_all, round(cursor * US / fps))

    # Optional audio tracks (Voiceover, Music, SFX)
    base_ti = len(c["tracks"])
    for ai, at in enumerate(tl.get("audio_tracks", [])):
        atrack = {"id": uid(), "type": "audio", "flag": 0, "attribute": 0, "name": at.get("name", ""), "is_default_name": not at.get("name"), "segments": []}
        acursor_us = 0
        for aclip in at.get("clips", []):
            p = str(Path(aclip["path"]).resolve())
            info = infos[p]
            in_s = max(0.0, float(aclip.get("in", 0.0)))
            out_s = min(float(aclip.get("out", info["duration"])), info["duration"])
            if out_s - in_s <= 0.02:
                continue
            start_us = round(float(aclip["at"]) * US) if aclip.get("at") is not None else acursor_us
            dur_us = round((out_s - in_s) * US)
            if max_dur_us > 0:
                if start_us >= max_dur_us - 20_000:
                    continue
                dur_us = min(dur_us, max_dur_us - start_us)
            if dur_us <= 20_000:
                continue
            amat = _make_audio_material(p, int(info["duration"] * US))
            mats.setdefault("audios", []).append(amat)
            arefs = []
            for kind in ("speeds", "placeholder_infos", "sound_channel_mappings", "vocal_separations"):
                if kind in tpl["refs"]:
                    r = copy.deepcopy(tpl["refs"][kind])
                    r["id"] = uid()
                    mats.setdefault(kind, []).append(r)
                    arefs.append(r["id"])
            aseg = copy.deepcopy(tpl["segment"])
            vol = max(0.0, min(2.0, float(aclip.get("volume", 1.0))))
            aseg.update(
                id=uid(),
                material_id=amat["id"],
                extra_material_refs=arefs,
                render_index=0,
                track_render_index=base_ti + ai,
                clip=None,
                uniform_scale=None,
                hdr_settings=None,
                hdr_vivid_settings=None,
                source_timerange={"start": round(in_s * US), "duration": dur_us},
                target_timerange={"start": start_us, "duration": dur_us},
                volume=vol,
                last_nonzero_volume=vol if vol > 0 else 1.0,
                visible=True,
            )
            atrack["segments"].append(aseg)
            acursor_us = max(acursor_us, start_us + dur_us)
            meta_ids.setdefault(p, uid())
        if atrack["segments"]:
            c["tracks"].append(atrack)
            end_all = max(end_all, acursor_us)

    # Optional text tracks (Captions & Animated Text Overlays — editable native CapCut text boxes)
    font_path = find_capcut_font()
    t_base = len(c["tracks"])
    for tx_i, tt in enumerate(tl.get("text_tracks", [])):
        ttrack = {"id": uid(), "type": "text", "flag": 0, "attribute": 0, "name": tt.get("name", ""), "is_default_name": not tt.get("name"), "segments": []}
        for si, item in enumerate(tt.get("items", [])):
            start_us = max(0, round(float(item["start"]) * US))
            end_us = round(float(item["end"]) * US)
            if max_dur_us > 0:
                end_us = min(end_us, max_dur_us)
            dur_us = end_us - start_us
            if dur_us < 60_000:
                continue
            lines_spec = item.get("lines") or []
            if not lines_spec:
                raw_txt = str(item.get("text") or "").strip()
                if not raw_txt:
                    continue
                lines_spec = [{"text": raw_txt, "color": item.get("color", "#FFFFFF"), "size": float(item.get("size", 10.5))}]
            full_parts: list[str] = []
            styles: list[dict] = []
            u16_pos = 0
            for li, ln_spec in enumerate(lines_spec):
                ltxt = str(ln_spec.get("text") or "").strip()
                if not ltxt:
                    continue
                if full_parts:
                    full_parts.append("\n")
                    u16_pos += 1
                u_len = _u16_len(ltxt)
                base_col = ln_spec.get("color", "#FFFFFF")
                fsize = float(ln_spec.get("size", 11.0))
                # Optional keyword highlight spans inside a line (for karaoke/keyword captions)
                kw_spans = ln_spec.get("highlights") or []
                if not kw_spans:
                    styles.append(_style_span(u16_pos, u16_pos + u_len, base_col, fsize, font_path))
                else:
                    cur = 0
                    for ka, kb, kcol in kw_spans:
                        if ka > cur:
                            styles.append(_style_span(u16_pos + cur, u16_pos + ka, base_col, fsize, font_path))
                        styles.append(_style_span(u16_pos + ka, u16_pos + kb, kcol, fsize, font_path))
                        cur = kb
                    if cur < u_len:
                        styles.append(_style_span(u16_pos + cur, u16_pos + u_len, base_col, fsize, font_path))
                full_parts.append(ltxt)
                u16_pos += u_len
            full_text = "".join(full_parts)
            if not full_text:
                continue
            max_sz = max((float(x.get("size", 10.5)) for x in lines_spec), default=10.5)
            tmat = _make_text_material(
                full_text,
                styles,
                font_size=max_sz,
                bg_alpha=float(item.get("bg_alpha", 0.0)),
                bg_color=str(item.get("bg_color", "#000000")),
            )
            mats.setdefault("texts", []).append(tmat)
            pos_x = float(item.get("x", 0.0))
            pos_y = float(item.get("y", 0.58))
            anim_kfs = _text_anim_keyframes(str(item.get("fx") or "pop"), dur_us, pos_y) if item.get("animate", True) else []
            tseg = copy.deepcopy(tpl["segment"])
            tseg.update(
                id=uid(),
                material_id=tmat["id"],
                extra_material_refs=[],
                render_index=14000 + tx_i * 200 + si,
                track_render_index=t_base + tx_i,
                common_keyframes=anim_kfs,
                clip={
                    "scale": {"x": 1.0, "y": 1.0},
                    "rotation": 0.0,
                    "rotation3d": [],
                    "transform": {"x": round(pos_x, 4), "y": round(pos_y, 4)},
                    "flip": {"vertical": False, "horizontal": False},
                    "alpha": 1.0,
                },
                uniform_scale={"on": False, "value": 1.0},
                hdr_settings=None,
                hdr_vivid_settings=None,
                source_timerange={"start": 0, "duration": dur_us},
                target_timerange={"start": start_us, "duration": dur_us},
                volume=1.0,
                visible=bool(item.get("visible", not tt.get("hidden", False))),
            )
            ttrack["segments"].append(tseg)
            end_all = max(end_all, end_us)
        if ttrack["segments"]:
            c["tracks"].append(ttrack)

    if max_dur_us > 0:
        end_all = max_dur_us
    c["duration"] = end_all

    meta = copy.deepcopy(tpl["meta"])
    group = next(g for g in meta["draft_materials"] if g["type"] == 0)
    for p, mid in meta_ids.items():
        e = copy.deepcopy(tpl["meta_material"])
        info = infos[p]
        is_aud = info.get("kind") == "audio"
        e.update(id=mid, file_Path=Path(p).as_posix(), extra_info=Path(p).name, duration=int(info["duration"] * US),
                 width=0 if is_aud else info["w"], height=0 if is_aud else info["h"],
                 metetype="music" if is_aud else e.get("metetype", "video"),
                 roughcut_time_range={"start": 0, "duration": int(info["duration"] * US)})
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
                  "summary": {"canvas": f"{cw}x{ch} ({ratio})", "fps": fps, "duration_s": round(end_all / US, 2),
                              "tracks": [(tr.get("name") or tr.get("type", ""), len(tr["segments"])) for tr in c["tracks"]],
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
    cover_src = tl.get("cover")
    if cover_src and Path(cover_src).is_file():
        shutil.copyfile(cover_src, tmp / "draft_cover.jpg")
    shutil.move(str(tmp), str(dest))
    rm = root / "root_meta_info.json"
    if rm.exists():
        bak = root / "root_meta_info.json.svk-bak"
        if not bak.exists():
            shutil.copy2(rm, bak)
        r = json.loads(rm.read_text(encoding="utf-8-sig"))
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


VIDEO_EXT = (".mp4", ".mov", ".MP4", ".MOV", ".m4v", ".mkv")


def _resolve_clip_file(stem: str, public_clips: Path, raw_dir: Path | None, source_mode: str) -> Path | None:
    proxy_cand = public_clips / f"{stem}.mp4"
    raw_cand = None
    if raw_dir and raw_dir.is_dir():
        for ext in VIDEO_EXT:
            p = raw_dir / f"{stem}{ext}"
            if p.is_file():
                raw_cand = p
                break
        if not raw_cand:
            low = stem.lower()
            raw_cand = next((p for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".m4v", ".mkv"} and p.stem.lower() == low), None)
    order = (raw_cand, proxy_cand) if source_mode == "raw" else (proxy_cand, raw_cand)
    return next((c for c in order if c and c.is_file()), None)


ACCENT_HEX = {
    "yellow": "#FFD23F",
    "red": "#FF4D6D",
    "coral": "#FF6B6B",
    "orange": "#FF9F2E",
    "green": "#38D97A",
    "sky": "#6BC2FF",
    "white": "#FFFFFF",
}


def _overlay_to_capcut_item(ov: dict) -> dict | None:
    """Convert any Remotion overlay from `project.json` into a styled, animated CapCut text item."""
    comp = ov.get("component", "")
    if comp in ("sweep", "flare", "streak", "impact", "objectDrop", "image"):
        return None
    p = ov.get("props") or {}
    col_name = str(p.get("color") or p.get("noteColor") or ("red" if ov.get("tone") == "before" else "green" if ov.get("tone") == "after" else "yellow")).lower()
    accent = ACCENT_HEX.get(col_name, col_name if col_name.startswith("#") else "#FFD23F")
    fx = str(p.get("fx") or p.get("in") or ("slam" if comp in ("tripleStack", "stickyNote") else "softwipe" if comp in ("kickerBar", "checklist") else "pop"))

    lines: list[dict] = []
    pos_x, pos_y = 0.0, 0.58
    bg_alpha, bg_color = 0.0, "#141622"

    if comp == "cart":
        txt = str(p.get("text") or "Xem giỏ hàng góc trái").strip()
        lines.append({"text": f"🛒 {txt}", "color": "#FFD23F", "size": 9.8})
        pos_x, pos_y, bg_alpha, bg_color = -0.22, -0.62, 0.72, "#1A1206"
    elif comp == "thumbs":
        cards = [str(c.get("caption") or c.get("label") or "").strip() for c in (p.get("cards") or []) if isinstance(c, dict)]
        cards = [x for x in cards if x]
        if cards:
            lines.append({"text": " · ".join(f"✓ {x}" for x in cards), "color": "#FFD23F", "size": 10.5})
            bg_alpha = 0.55
    elif comp == "compare":
        b_lbl = str(p.get("beforeLabel") or "TRƯỚC")
        a_lbl = str(p.get("afterLabel") or "SAU")
        lines.append({"text": f"{b_lbl}  ➔  {a_lbl}", "color": "#38D97A", "size": 12.5})
        if p.get("note"):
            lines.append({"text": str(p["note"]), "color": "#FFFFFF", "size": 8.6})
        bg_alpha = 0.55
    elif comp in ("checklist", "specs"):
        if p.get("title"):
            lines.append({"text": str(p["title"]), "color": accent, "size": 11.5})
        for it in (p.get("items") or [])[:4]:
            s_it = f"{it.get('value', '')} {it.get('label', '')}".strip() if isinstance(it, dict) else f"✓ {it}"
            lines.append({"text": s_it, "color": "#FFFFFF", "size": 9.5})
        bg_alpha = 0.52
    else:
        top = str(p.get("kicker") or p.get("topArc") or p.get("lead") or p.get("prefix") or "").strip()
        if p.get("num") not in (None, ""):
            top = f"#{p['num']} · {top}".strip(" ·")
        if top:
            lines.append({"text": top, "color": "#FFFFFF", "size": 9.0})

        mid_parts: list[str] = []
        for k in ("title", "label", "main", "text", "emph"):
            v = p.get(k)
            if v:
                s_v = " / ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                if s_v.strip() and s_v.strip() not in mid_parts:
                    mid_parts.append(s_v.strip())
        for k in ("words", "steps", "banners", "lines"):
            v = p.get(k)
            if v:
                s_v = " / ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                if s_v.strip() and s_v.strip() not in mid_parts:
                    mid_parts.append(s_v.strip())
        if p.get("value") not in (None, ""):
            mid_parts.append(f"{p['value']} {p.get('unit', '')}".strip())
        if p.get("price") not in (None, ""):
            mid_parts.append(str(p["price"]))
        if mid_parts:
            headline = "\n".join(mid_parts)
            sz = 12.2 if max(len(x) for x in headline.splitlines()) <= 22 else 10.4
            lines.append({"text": headline, "color": accent, "size": sz})

        bot = str(p.get("sub") or p.get("note") or p.get("bottomText") or "").strip()
        if bot:
            lines.append({"text": bot, "color": "#E2E8F0", "size": 8.8})

        if comp in ("stickyNote", "kickerBar"):
            bg_alpha = 0.58

    if not lines:
        return None

    zone = str(ov.get("zone") or "top").lower()
    if comp != "cart":
        pos_y = 0.05 if zone in ("center", "middle") else (-0.28 if zone == "lower" else 0.58)
        if isinstance(p.get("at"), list) and len(p["at"]) == 2:
            pos_x = (float(p["at"][0]) - 0.5) * 1.6
            pos_y = (0.5 - float(p["at"][1])) * 1.7

    return {
        "start": round(float(ov["start"]), 3),
        "end": round(float(ov["end"]), 3),
        "x": pos_x,
        "y": pos_y,
        "fx": fx,
        "animate": True,
        "bg_alpha": bg_alpha,
        "bg_color": bg_color,
        "lines": lines,
    }


def _caption_keyword_spans(text: str, keywords: list[str]) -> list[tuple[int, int, str]]:
    if not keywords:
        return []
    spans: list[tuple[int, int, str]] = []
    low = text.lower()
    for kw in sorted({k.strip() for k in keywords if k and k.strip()}, key=len, reverse=True):
        k_low = kw.lower()
        pos = 0
        while True:
            idx = low.find(k_low, pos)
            if idx < 0:
                break
            u_a = _u16_len(text[:idx])
            u_b = u_a + _u16_len(text[idx : idx + len(kw)])
            if not any(not (u_b <= sa or u_a >= sb) for sa, sb, _ in spans):
                spans.append((u_a, u_b, "#FFD23F"))
            pos = idx + len(kw)
    return sorted(spans, key=lambda x: x[0])


def _pack_non_overlapping(items: list[dict], start_key: str, end_key: str) -> list[list[dict]]:
    lanes: list[list[dict]] = []
    for it in sorted(items, key=lambda x: (float(x[start_key]), float(x[end_key]))):
        placed = False
        for lane in lanes:
            if float(it[start_key]) >= float(lane[-1][end_key]) + 0.01:
                lane.append(it)
                placed = True
                break
        if not placed:
            lanes.append([it])
    return lanes


def _slug_token(text: str, max_len: int = 24) -> str:
    s = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return (s[:max_len].rstrip("_") or "CLIP")


def _overlay_label_hint(ov: dict) -> str:
    p = ov.get("props") or {}
    for k in ("main", "title", "text", "label", "emph", "kicker", "beforeLabel"):
        v = p.get(k)
        if v:
            s = " ".join(str(x) for x in v) if isinstance(v, list) else str(v)
            if s.strip():
                return _slug_token(s, 22)
    if ov.get("component") == "thumbs" and isinstance(p.get("cards"), list) and p["cards"]:
        return _slug_token(str(p["cards"][0].get("caption") or "THUMBS"), 22)
    return _slug_token(str(ov.get("component") or "OV"), 22)


def _ensure_alpha_template(render_dir: Path) -> None:
    src_alpha = REMOTION_TPL / "alpha.mjs"
    dst_alpha = render_dir / "alpha.mjs"
    if src_alpha.is_file():
        if not dst_alpha.is_file() or dst_alpha.read_bytes() != src_alpha.read_bytes():
            shutil.copyfile(src_alpha, dst_alpha)
    short_dst = render_dir / "src" / "engine" / "Short.tsx"
    short_src = REMOTION_TPL / "src" / "engine" / "Short.tsx"
    proj_dst = render_dir / "src" / "project.ts"
    proj_src = REMOTION_TPL / "src" / "project.ts"
    if short_dst.is_file() and short_src.is_file():
        txt = short_dst.read_text(encoding="utf-8", errors="ignore")
        if 'overlaysOnly !== "captions"' not in txt:
            shutil.copyfile(short_src, short_dst)
            if proj_dst.is_file() and proj_src.is_file():
                shutil.copyfile(proj_src, proj_dst)


def _slice_prores_frames(master_mov: Path, rel_f0: int, n_frames: int, fps: int, out_mov: Path) -> None:
    out_mov.parent.mkdir(parents=True, exist_ok=True)
    ss = f"{max(0.0, (rel_f0 - 0.1) / float(fps)):.6f}"
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(master_mov), "-ss", ss, "-frames:v", str(max(1, n_frames)), "-c", "copy", str(out_mov)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0 or not out_mov.is_file():
        sys.exit(f"failed to slice alpha clip {out_mov.name}: {r.stderr.strip()[:240]}")


def _alpha_cache_key(proj: dict, overlays: list[dict]) -> str:
    fps = int(proj.get("fps") or 30)
    total_dur = float(proj.get("duration") or (proj["scenes"][-1]["end"] if proj.get("scenes") else 60.0))
    sig_payload = json.dumps(
        {
            "ver": "prores4444-v1",
            "fps": fps,
            "width": int(proj.get("width") or 1080),
            "height": int(proj.get("height") or 1920),
            "duration": round(total_dur, 4),
            "layout": proj.get("layout", "feed"),
            "overlays": overlays,
            "captionStyle": proj.get("captionStyle", "karaoke"),
            "captionHighlight": proj.get("captionHighlight"),
            "captionKeywords": proj.get("captionKeywords"),
            "captionBands": proj.get("captionBands"),
            "captions": proj.get("captions"),
            "words": proj.get("words"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:24]


def render_project_alpha_layers(project_path: Path, proj: dict, progress_cb=None) -> list[dict]:
    """Render (or reuse cached) frame-accurate ProRes 4444 alpha `.mov` tracks for Remotion overlays and karaoke captions."""
    render_dir = project_path.resolve().parent
    fps = int(proj.get("fps") or 30)
    total_dur = float(proj.get("duration") or (proj["scenes"][-1]["end"] if proj.get("scenes") else 60.0))
    total_frames = max(1, round(total_dur * fps))

    overlays = [ov for ov in (proj.get("overlays") or []) if round(float(ov["end"]) * fps) - round(float(ov["start"]) * fps) >= 2]
    has_caps = bool((proj.get("captions") or []) and proj.get("captionStyle", "karaoke") != "none")
    if not overlays and not has_caps:
        return []

    alpha_dir = render_dir / "out" / "capcut_alpha" / project_path.stem
    alpha_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = alpha_dir / "manifest.json"
    cache_key = _alpha_cache_key(proj, overlays)

    if manifest_file.is_file():
        try:
            cached = json.loads(manifest_file.read_text(encoding="utf-8"))
            if cached.get("cache_key") == cache_key and isinstance(cached.get("tracks"), list):
                all_exist = all(Path(c["path"]).is_file() for tr in cached["tracks"] for c in tr.get("clips", []))
                if all_exist:
                    return cached["tracks"]
        except Exception:
            pass

    if not (render_dir / "node_modules" / "@remotion" / "renderer").is_dir():
        sys.exit(f"Remotion node_modules not found in {render_dir}; install dependencies or pass --graphics text")

    _ensure_alpha_template(render_dir)

    # 1. Pack overlays into non-overlapping frame lanes so even overlapping overlays (e.g. laurelCrest + cart) stay independent
    ov_indexed = []
    for idx, ov in enumerate(overlays, 1):
        f0 = max(0, min(total_frames - 1, round(float(ov["start"]) * fps)))
        f1 = max(f0 + 1, min(total_frames, round(float(ov["end"]) * fps)))
        ov_indexed.append({"idx": idx, "f0": f0, "f1": f1, "ov": ov})

    ov_lanes: list[list[dict]] = []
    for item in sorted(ov_indexed, key=lambda x: (x["f0"], x["f1"])):
        placed = False
        for lane in ov_lanes:
            if item["f0"] >= lane[-1]["f1"]:
                lane.append(item)
                placed = True
                break
        if not placed:
            ov_lanes.append([item])

    # 2. Group contiguous captions into clean ~3-4.2s phrase blocks (respecting Captions.tsx's +0.25s tail hold)
    cap_blocks: list[dict] = []
    if has_caps:
        raw_caps = sorted(proj.get("captions") or [], key=lambda x: float(x["start"]))
        vis_spans: list[tuple[int, int, str]] = []
        for i, cp in enumerate(raw_caps):
            txt = str(cp.get("text") or "").strip()
            if not txt:
                continue
            nxt_s = float(raw_caps[i + 1]["start"]) if i + 1 < len(raw_caps) else total_dur
            v_start = max(0.0, float(cp["start"]))
            v_end = min(total_dur, max(float(cp["end"]), min(nxt_s, float(cp["end"]) + 0.25)))
            cf0 = max(0, min(total_frames - 1, round(v_start * fps)))
            cf1 = max(cf0 + 1, min(total_frames, round(v_end * fps)))
            if vis_spans and cf0 < vis_spans[-1][1]:
                cf0 = vis_spans[-1][1]
            if cf1 > cf0:
                vis_spans.append((cf0, cf1, txt))

        max_gap_f = max(2, round(0.18 * fps))
        max_len_f = round(4.2 * fps)
        for cf0, cf1, txt in vis_spans:
            if cap_blocks and (cf0 - cap_blocks[-1]["f1"]) <= max_gap_f and (cf1 - cap_blocks[-1]["f0"]) <= max_len_f:
                cap_blocks[-1]["f1"] = cf1
            else:
                cap_blocks.append({"f0": cf0, "f1": cf1, "label": txt})

    tasks: list[dict] = []
    lane_masters: list[tuple[int, Path, int, list[dict]]] = []
    for li, lane in enumerate(ov_lanes, 1):
        base_f0 = min(x["f0"] for x in lane)
        base_f1 = max(x["f1"] for x in lane) - 1
        m_out = alpha_dir / f"_master_ov_lane_{li}.mov"
        lane_props = dict(proj, overlaysOnly="overlays", captionStyle="none", overlays=[x["ov"] for x in lane])
        tasks.append({"id": f"ov_lane_{li}", "out": str(m_out), "frameRange": [base_f0, base_f1], "props": lane_props})
        lane_masters.append((li, m_out, base_f0, lane))

    cap_master = alpha_dir / "_master_captions.mov"
    cap_base_f0 = 0
    if cap_blocks:
        cap_base_f0 = cap_blocks[0]["f0"]
        cap_base_f1 = cap_blocks[-1]["f1"] - 1
        cap_props = dict(proj, overlaysOnly="captions")
        tasks.append({"id": "captions", "out": str(cap_master), "frameRange": [cap_base_f0, cap_base_f1], "props": cap_props})

    if progress_cb:
        progress_cb(f"Đang kết xuất {len(overlays)} lớp đồ họa Alpha + phụ đề Karaoke gốc từ Remotion (chỉ chạy 1 lần đầu, các lần sau mở tức thì)...")

    tasks_file = alpha_dir / "_alpha_tasks.json"
    tasks_file.write_text(json.dumps({"tasks": tasks}, ensure_ascii=False), encoding="utf-8")

    env = os.environ.copy()
    if data := svk_data():
        tmp_d = data / "tmp"
        tmp_d.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(tmp_d)
        env["TMP"] = str(tmp_d)

    r_node = subprocess.run(["node", "alpha.mjs", str(tasks_file)], cwd=str(render_dir), env=env, capture_output=True, text=True)
    tasks_file.unlink(missing_ok=True)
    if r_node.returncode != 0:
        sys.exit(f"alpha.mjs failed ({r_node.returncode}): {(r_node.stderr or r_node.stdout).strip()[-400:]}")

    out_tracks: list[dict] = []
    for li, m_out, base_f0, lane in lane_masters:
        lane_clips: list[dict] = []
        for item in lane:
            ov = item["ov"]
            comp = _slug_token(str(ov.get("component") or "ov"), 14)
            hint = _overlay_label_hint(ov)
            fname = f"OV{item['idx']:02d}_{comp}_{hint}.mov"
            clip_out = alpha_dir / fname
            _slice_prores_frames(m_out, item["f0"] - base_f0, item["f1"] - item["f0"], fps, clip_out)
            lane_clips.append({
                "path": str(clip_out.resolve()),
                "in": 0.0,
                "tl_start": round(item["f0"] / fps, 4),
                "tl_end": round(item["f1"] / fps, 4),
                "speed": 1.0,
                "mute": True,
            })
        m_out.unlink(missing_ok=True)
        if lane_clips:
            tname = "Text Anim Alpha" if len(lane_masters) == 1 else f"Text Anim Alpha {li}"
            out_tracks.append({"name": tname, "clips": lane_clips})

    if cap_blocks and cap_master.is_file():
        cap_clips: list[dict] = []
        for bi, blk in enumerate(cap_blocks, 1):
            fname = f"CAP{bi:02d}_{_slug_token(blk['label'], 22)}.mov"
            clip_out = alpha_dir / fname
            _slice_prores_frames(cap_master, blk["f0"] - cap_base_f0, blk["f1"] - blk["f0"], fps, clip_out)
            cap_clips.append({
                "path": str(clip_out.resolve()),
                "in": 0.0,
                "tl_start": round(blk["f0"] / fps, 4),
                "tl_end": round(blk["f1"] / fps, 4),
                "speed": 1.0,
                "mute": True,
            })
        cap_master.unlink(missing_ok=True)
        if cap_clips:
            out_tracks.append({"name": "Captions Karaoke Alpha", "clips": cap_clips})

    manifest_file.write_text(json.dumps({"cache_key": cache_key, "tracks": out_tracks}, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_tracks


def rerender_single_overlay(
    project_path: Path,
    ov_index: int,
    new_ov: dict | None = None,
    stills_to_update: list[dict] | None = None,
) -> dict:
    """Hot-edit a single overlay in `project.json` and re-render ONLY its ProRes 4444 `.mov` clip in-place (~4-5s) + optional Storyboard still(s)."""
    t0_wall = time.time()
    raw_text = project_path.read_text(encoding="utf-8-sig")
    proj = json.loads(raw_text)
    all_ovs = proj.get("overlays") or []
    if ov_index < 0 or ov_index >= len(all_ovs):
        raise ValueError(f"Overlay index {ov_index} out of range (0..{len(all_ovs) - 1})")

    render_dir = project_path.resolve().parent
    if not (render_dir / "node_modules" / "@remotion" / "renderer").is_dir():
        raise RuntimeError(f"Remotion dependencies not installed in {render_dir}")

    if new_ov is not None:
        hist_dir = render_dir / ".editor-history"
        hist_dir.mkdir(parents=True, exist_ok=True)
        snap = hist_dir / f"{project_path.stem}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        if not snap.exists():
            snap.write_text(raw_text, encoding="utf-8")
        all_ovs[ov_index] = new_ov
        proj["overlays"] = all_ovs
        tmp_proj = project_path.with_suffix(".json.tmp")
        tmp_proj.write_text(json.dumps(proj, ensure_ascii=False, indent=2), encoding="utf-8")
        shutil.move(str(tmp_proj), str(project_path))

    fps = int(proj.get("fps") or 30)
    total_dur = float(proj.get("duration") or (proj["scenes"][-1]["end"] if proj.get("scenes") else 60.0))
    total_frames = max(1, round(total_dur * fps))

    # Map `ov_index` into the filtered 1-based `OV{valid_idx:02d}_` numbering used in `render_project_alpha_layers`
    valid_pairs = [(orig_i, o) for orig_i, o in enumerate(all_ovs) if round(float(o["end"]) * fps) - round(float(o["start"]) * fps) >= 2]
    valid_slot = next(((vi, o) for vi, (orig_i, o) in enumerate(valid_pairs, 1) if orig_i == ov_index), None)
    if valid_slot is None:
        raise ValueError("Overlay duration must be at least 2 frames.")
    valid_idx, ov = valid_slot

    f0 = max(0, min(total_frames - 1, round(float(ov["start"]) * fps)))
    f1 = max(f0 + 1, min(total_frames, round(float(ov["end"]) * fps)))

    alpha_dir = render_dir / "out" / "capcut_alpha" / project_path.stem
    alpha_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = alpha_dir / "manifest.json"

    # Find existing `OV{valid_idx:02d}_*.mov` so an already-open CapCut project keeps the exact file link!
    prefix = f"OV{valid_idx:02d}_"
    target_mov: Path | None = None
    manifest_data: dict | None = None
    if manifest_file.is_file():
        try:
            manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
            for tr in manifest_data.get("tracks", []):
                for cl in tr.get("clips", []):
                    cp = Path(cl["path"])
                    if cp.name.startswith(prefix):
                        target_mov = cp
                        break
        except Exception:
            manifest_data = None
    if target_mov is None:
        existing = sorted(alpha_dir.glob(f"{prefix}*.mov"))
        if existing:
            target_mov = existing[0]
        else:
            comp = _slug_token(str(ov.get("component") or "ov"), 14)
            hint = _overlay_label_hint(ov)
            target_mov = alpha_dir / f"{prefix}{comp}_{hint}.mov"

    _ensure_alpha_template(render_dir)
    tmp_mov = alpha_dir / f"_hot_ov_{valid_idx:02d}_{os.getpid()}.mov"
    ov_props = dict(proj, overlaysOnly="overlays", captionStyle="none", overlays=[ov])
    still_tasks = []
    for st in stills_to_update or []:
        still_tasks.append({
            "out": str(st["out"]),
            "time": float(st["time"]),
            "clips": list(st.get("clips") or []),
            "props": proj,
        })

    spec_file = alpha_dir / f"_hot_spec_{os.getpid()}.json"
    spec_file.write_text(
        json.dumps(
            {
                "tasks": [{"id": f"hot_ov_{valid_idx:02d}", "out": str(tmp_mov), "frameRange": [f0, f1 - 1], "props": ov_props}],
                "stills": still_tasks,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    env = os.environ.copy()
    if data := svk_data():
        tmp_d = data / "tmp"
        tmp_d.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = str(tmp_d)
        env["TMP"] = str(tmp_d)

    r_node = subprocess.run(["node", "alpha.mjs", str(spec_file)], cwd=str(render_dir), env=env, capture_output=True, text=True)
    spec_file.unlink(missing_ok=True)
    if r_node.returncode != 0 or not tmp_mov.is_file():
        tmp_mov.unlink(missing_ok=True)
        raise RuntimeError(f"alpha.mjs failed ({r_node.returncode}): {(r_node.stderr or r_node.stdout).strip()[-400:]}")

    # Overwrite target_mov in-place (with short retries in case CapCut's playhead is decoding that exact frame)
    wrote_inplace = False
    last_err = ""
    for _ in range(6):
        try:
            shutil.copyfile(tmp_mov, target_mov)
            wrote_inplace = True
            break
        except PermissionError as e:
            last_err = str(e)
            time.sleep(0.25)
    tmp_mov.unlink(missing_ok=True)
    if not wrote_inplace:
        raise PermissionError(
            f"CapCut đang đọc trực tiếp khung hình {target_mov.name}. Hãy kéo thanh thời gian (Playhead) trong CapCut ra khỏi cảnh này rồi bấm Lưu lại! ({last_err})"
        )

    # Keep manifest.json cache_key and clip timing fresh so future full exports stay instant
    timing_changed = False
    if isinstance(manifest_data, dict) and isinstance(manifest_data.get("tracks"), list):
        new_s, new_e = round(f0 / fps, 4), round(f1 / fps, 4)
        for tr in manifest_data["tracks"]:
            for cl in tr.get("clips", []):
                if Path(cl["path"]).name == target_mov.name:
                    if abs(float(cl.get("tl_start", new_s)) - new_s) > 0.002 or abs(float(cl.get("tl_end", new_e)) - new_e) > 0.002:
                        timing_changed = True
                    cl["tl_start"] = new_s
                    cl["tl_end"] = new_e
        manifest_data["cache_key"] = _alpha_cache_key(proj, [o for _, o in valid_pairs])
        manifest_file.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "ov_index": ov_index,
        "ov_code": f"OV{valid_idx:02d}",
        "mov_path": str(target_mov),
        "mov_name": target_mov.name,
        "frames": f1 - f0,
        "elapsed_s": round(time.time() - t0_wall, 2),
        "timing_changed": timing_changed,
        "capcut_open": capcut_running(),
        "stills_updated": [str(st["out"]) for st in (stills_to_update or [])],
    }


def project_to_timeline(
    project_path: Path,
    name: str = "",
    source_mode: str = "proxy",
    graphics_mode: str = "auto",
    cover: Path | None = None,
    progress_cb=None,
) -> dict:
    """Convert a compiled `project.json` into a frame-locked CapCut timeline (scenes + camera zoom + voice + music + SFX + 100% Remotion alpha overlays & karaoke captions)."""
    proj = json.loads(project_path.read_text(encoding="utf-8-sig"))
    render_dir = project_path.resolve().parent
    job_dir = render_dir.parent if render_dir.name == "render" else render_dir
    public_dir = render_dir / "public"
    public_clips = public_dir / "clips"
    raw_dir = job_dir / "raw"

    draft_title = name or f"SVK {job_dir.name} {project_path.stem}"
    has_voice = bool(proj.get("voice") and (public_dir / str(proj["voice"])).is_file())
    v_clips: list[dict] = []
    for sc in proj.get("scenes") or []:
        stem = sc.get("clip") or ""
        if not stem or stem == "–":
            continue
        cfile = _resolve_clip_file(stem, public_clips, raw_dir, source_mode)
        if not cfile:
            sys.exit(f"clip {stem!r} not found in {public_clips} or {raw_dir}")
        sc_start, sc_end = float(sc["start"]), float(sc["end"])
        tl_dur = max(0.04, sc_end - sc_start)
        ramp = sc.get("ramp")
        spd = (sum(float(x) for x in ramp) / len(ramp)) if isinstance(ramp, list) and ramp else float(sc.get("speed") or 1.0)
        spd = max(0.2, round(spd, 4))
        in_s = max(0.0, float(sc.get("in") or 0.0))
        out_s = in_s + tl_dur * spd
        v_clips.append({
            "path": str(cfile.resolve()),
            "in": round(in_s, 4),
            "out": round(out_s, 4),
            "tl_start": round(sc_start, 4),
            "tl_end": round(sc_end, 4),
            "speed": spd,
            "camera": sc.get("camera"),
            "mute": True if has_voice else False,
        })

    if not v_clips:
        sys.exit(f"{project_path} has no playable video scenes to export to CapCut")

    audio_tracks: list[dict] = []
    total_dur = float(proj.get("duration") or (proj["scenes"][-1]["end"] if proj.get("scenes") else 60.0))
    if has_voice:
        vf = (public_dir / str(proj["voice"])).resolve()
        audio_tracks.append({"name": "Voiceover", "clips": [{"path": str(vf), "in": 0.0, "out": round(total_dur, 4), "at": 0.0, "volume": 1.0}]})

    music = proj.get("music")
    if music:
        m_src = music.get("src", "") if isinstance(music, dict) else str(music)
        vol_db = float(music.get("volumeDb", -12.0)) if isinstance(music, dict) else -12.0
        vol_lin = round(min(1.0, max(0.02, 10 ** (vol_db / 20.0))), 3)
        mf = (public_dir / m_src).resolve() if m_src else None
        if mf and mf.is_file():
            audio_tracks.append({"name": "Music", "clips": [{"path": str(mf), "in": 0.0, "out": round(total_dur, 4), "at": 0.0, "volume": vol_lin}]})

    # Pack all SFX cues from `project.sfx` onto non-overlapping SFX tracks
    sfx_items: list[dict] = []
    sfx_dur_cache: dict[str, float] = {}
    for cue in proj.get("sfx") or []:
        s_rel = cue.get("src") or ""
        sf = (public_dir / s_rel).resolve() if s_rel else None
        if not sf or not sf.is_file():
            continue
        sp = str(sf)
        if sp not in sfx_dur_cache:
            sfx_dur_cache[sp] = probe_audio(sf)["duration"]
        at_s = max(0.0, float(cue.get("at", 0.0)))
        sdur = min(sfx_dur_cache[sp], max(0.0, total_dur - at_s))
        if sdur <= 0.04:
            continue
        v_db = float(cue.get("volumeDb", -14.0))
        v_lin = round(min(1.5, max(0.03, 10 ** (v_db / 20.0))), 3)
        sfx_items.append({"path": sp, "in": 0.0, "out": round(sdur, 4), "at": round(at_s, 4), "end_at": round(at_s + sdur, 4), "volume": v_lin})

    for li, lane in enumerate(_pack_non_overlapping(sfx_items, "at", "end_at"), 1):
        audio_tracks.append({"name": f"SFX {li}", "clips": lane})

    # Resolve graphics mode: `auto` renders pixel-exact Remotion ProRes 4444 alpha overlays whenever Remotion is installed in `render_dir`
    can_alpha = (render_dir / "node_modules" / "@remotion" / "renderer").is_dir() and (render_dir / "src" / "index.ts").is_file()
    eff_graphics = ("alpha" if can_alpha else "text") if graphics_mode == "auto" else graphics_mode

    video_tracks: list[dict] = [{"name": "Scenes", "clips": v_clips}]
    if eff_graphics in ("alpha", "both"):
        alpha_tracks = render_project_alpha_layers(project_path, proj, progress_cb=progress_cb)
        video_tracks.extend(alpha_tracks)

    # Native CapCut text boxes (used in `text` mode, or hidden as copy-paste reference in `both` mode)
    text_tracks: list[dict] = []
    if eff_graphics in ("text", "both"):
        hide_txt = eff_graphics == "both"
        caps = proj.get("captions") or []
        kw_list = proj.get("captionKeywords") or []
        if caps and proj.get("captionStyle", "karaoke") != "none":
            cap_items: list[dict] = []
            for cp in caps:
                ctxt = str(cp.get("text") or "").strip()
                if not ctxt:
                    continue
                c_start, c_end = float(cp["start"]), min(total_dur, float(cp["end"]))
                if cap_items and c_start < cap_items[-1]["end"]:
                    cap_items[-1]["end"] = round(max(cap_items[-1]["start"] + 0.08, c_start - 0.01), 3)
                hl = _caption_keyword_spans(ctxt, kw_list)
                cap_items.append({
                    "start": round(c_start, 3),
                    "end": round(c_end, 3),
                    "x": 0.0,
                    "y": -0.44,
                    "animate": False,
                    "bg_alpha": 0.58,
                    "bg_color": "#0D1017",
                    "lines": [{"text": ctxt, "color": "#FFFFFF", "size": 9.8, "highlights": hl}],
                })
            if cap_items:
                text_tracks.append({"name": "Captions Ref" if hide_txt else "Captions", "hidden": hide_txt, "items": cap_items})

        ov_items = [x for ov in (proj.get("overlays") or []) if (x := _overlay_to_capcut_item(ov)) is not None]
        for li, lane in enumerate(_pack_non_overlapping(ov_items, "start", "end"), 1):
            text_tracks.append({"name": f"Text Ref {li}" if hide_txt else f"Text Anim {li}", "hidden": hide_txt, "items": lane})

    picked_cover = cover if (cover and cover.is_file()) else None
    if not picked_cover:
        cands = list((job_dir / "final").glob("*_cover.jpg")) if (job_dir / "final").is_dir() else []
        if not cands and (render_dir / "out").is_dir():
            cands = sorted((render_dir / "out").glob("sb_*/card_*.jpg"))
        if cands:
            picked_cover = cands[0]

    tl = {
        "name": draft_title,
        "canvas": [int(proj.get("width") or 1080), int(proj.get("height") or 1920)],
        "fps": int(proj.get("fps") or 30),
        "duration": round(total_dur, 4),
        "tracks": video_tracks,
        "audio_tracks": audio_tracks,
        "text_tracks": text_tracks,
    }
    if picked_cover:
        tl["cover"] = str(picked_cover.resolve())
    return tl


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write", help="write a draft from a timeline JSON")
    w.add_argument("timeline", type=Path)
    w.add_argument("--replace", action="store_true", help="a draft of the same name is moved aside, not refused")
    w.add_argument("--dry-run", action="store_true", help="print what would be written, write nothing")
    w.add_argument("--launch", action="store_true", help="launch CapCut desktop after writing the draft")

    fp = sub.add_parser("from-project", help="write a CapCut draft directly from a compiled project.json (scenes + alpha graphics + voice + music + SFX)")
    fp.add_argument("project", type=Path, help="compiled project.json")
    fp.add_argument("--name", default="", help="draft title in CapCut (default: SVK <job> <version>)")
    fp.add_argument("--source", choices=["proxy", "raw"], default="proxy", help="point clips at graded 9:16 proxies (default) or raw originals")
    fp.add_argument("--graphics", choices=["auto", "alpha", "text", "both", "none"], default="auto",
                    help="graphics export mode: alpha (100%% pixel-exact ProRes 4444 overlays & karaoke), text (CapCut text boxes), both, or auto (default)")
    fp.add_argument("--cover", type=Path, help="optional cover thumbnail")
    fp.add_argument("--timeline-out", type=Path, help="also save the intermediate timeline JSON")
    fp.add_argument("--replace", action="store_true", help="replace an existing draft of the same name (moves old aside)")
    fp.add_argument("--dry-run", action="store_true")
    fp.add_argument("--launch", action="store_true", help="launch CapCut desktop after writing the draft")

    t = sub.add_parser("template", help="rebuild the kit's template from a draft CapCut wrote (after a CapCut update)")
    t.add_argument("--from", dest="src", required=True, help="name of a draft (in the drafts folder) with a video clip on its main track")
    for p in (w, fp, t, sub.add_parser("check", help="compare the template with this machine's CapCut"),
              sub.add_parser("list", help="the drafts CapCut has")):
        p.add_argument("--drafts", help="CapCut's drafts folder (default: found per OS, or $SVK_CAPCUT_DRAFTS)")
    a = ap.parse_args()
    root = drafts_dir(a.drafts)
    if a.cmd == "write":
        write(json.loads(a.timeline.read_text(encoding="utf-8")), root, a.replace, a.dry_run)
        if a.launch and not a.dry_run:
            ok, msg = launch_capcut()
            print(f"launched {msg}" if ok else f"note: could not launch CapCut ({msg})")
        return 0
    if a.cmd == "from-project":
        tl = project_to_timeline(a.project, name=a.name, source_mode=a.source, graphics_mode=a.graphics, cover=a.cover, progress_cb=print)
        if a.timeline_out:
            a.timeline_out.parent.mkdir(parents=True, exist_ok=True)
            a.timeline_out.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
        write(tl, root, a.replace, a.dry_run)
        if a.launch and not a.dry_run:
            ok, msg = launch_capcut()
            print(f"launched {msg}" if ok else f"note: could not launch CapCut ({msg})")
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
