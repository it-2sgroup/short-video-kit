#!/usr/bin/env python3
"""Pre-render panoramic Overview Storyboard & detailed scene-by-scene breakdown: review every frame before rendering.

Before running a full `npx remotion render` (or `npx hyperframes render`), generate one high-resolution overview board
(`.jpg`/`.png` + interactive `.html`) AND a detailed scene-by-scene Markdown document (`.md` + `.json`) containing
every scene's real 9:16 composited keyframe (settled text animation + graded footage + captions) paired with its
scene #, timestamp, beat type, text/graphic preset + copy, clip + camera + transition, shot note and spoken voice line.
Every agent MUST stop and get human approval on this storyboard before encoding the full video.

    python scripts/storyboard_overview.py RENDER/v1.json --plan work/v1/edit-plan.md --out work/sheets/overview.jpg
    python scripts/storyboard_overview.py RENDER/v1.json --out RENDER/out/overview.jpg --cols 4 --html RENDER/out/overview.html
    python scripts/storyboard_overview.py RENDER/v1.json --out overview.jpg --no-remotion   # offline proxy/slate fallback

How keyframe moments are chosen:
  - Each scene's safe window stays clear of transition mid-blends at both cuts.
  - Content overlays inside a scene are grouped into simultaneous clusters: overlapping overlays (e.g. a headline +
    a cart arrow) share one keyframe at their settled overlap; sequential non-overlapping overlays inside one scene
    emit separate cards (`03a`, `03b`) so no text animation is ever hidden.
  - Component-aware settle offsets wait for `thumbs` (`+@"word"` card delays), `compare` sweeps, `checklist`/`specs`
    staggered rows, and `emphAt` beats, while staying clear of the 8-frame exit fade.

Needs Python 3 and ffmpeg; uses `node stills.mjs` in `--render-dir` (inferred from `project.json` when omitted) when
Remotion's `node_modules` is present, and falls back cleanly to ffmpeg proxy frames + `montage.py` when offline.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import montage  # noqa: E402
import plan_to_project as P  # noqa: E402

DECORATIVE = {"sweep", "flare", "streak", "impact", "objectDrop"}

TYPE_BADGE = {
    "HOOK": ("#FF5A6E", "#2D0E16"),
    "PROBLEM": ("#FF8C42", "#2B170A"),
    "TOOLS": ("#5CC8FF", "#0C2233"),
    "STEP": ("#5CC8FF", "#0C2233"),
    "DEMO": ("#4CE0B3", "#0B2922"),
    "PROOF": ("#38D97A", "#0B2918"),
    "RESULT": ("#38D97A", "#0B2918"),
    "AFTER": ("#38D97A", "#0B2918"),
    "CTA": ("#FFD23F", "#2B2208"),
}


def parse_plan_meta(plan_path: Path | None) -> tuple[dict[str, str], dict[int, dict[str, str]]]:
    """Read header metadata and per-scene Shot/Speed/Transition notes from an optional edit-plan.md."""
    meta: dict[str, str] = {}
    shots: dict[int, dict[str, str]] = {}
    if not plan_path or not plan_path.is_file():
        return meta, shots
    text = plan_path.read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# ") and "title" not in meta:
            t = re.sub(r"^#\s*(?:Edit Plan\s*[—:-]\s*)?", "", s, flags=re.I).strip()
            if t:
                meta["title"] = t
        m = re.match(r"^\*\*([^*:]+):\*\*\s*(.+)$", s)
        if m:
            meta[m.group(1).strip().lower()] = m.group(2).strip()
    tabs = P.tables(text)
    sh, rows = P.pick(tabs, "start", "end", "source")
    if sh:
        for idx, r in enumerate(rows, 1):
            shots[idx] = {
                "shot": P.cell(sh, r, "shot"),
                "camera": P.cell(sh, r, "camera"),
                "transition": P.cell(sh, r, "transition"),
                "speed": P.cell(sh, r, "speed"),
                "type": P.cell(sh, r, "type"),
            }
    return meta, shots


def settled_time_for_cluster(cluster: list[dict], lo: float, hi: float) -> float:
    """Pick a timestamp in [lo, hi] where all overlays in `cluster` have finished entering and not begun exiting."""
    c_start = max(float(o["start"]) for o in cluster)
    c_end = min(float(o["end"]) for o in cluster)
    a = max(lo, c_start)
    b = min(hi, c_end)
    if a >= b:
        return round((lo + hi) / 2, 2)

    min_ready = c_start + 0.65
    has_thumbs = False
    for o in cluster:
        comp = o.get("component", "")
        p = o.get("props") or {}
        ost = float(o["start"])
        if comp == "thumbs":
            has_thumbs = True
            cards = p.get("cards") or []
            max_delay = max((float(c.get("delay", 0.0)) for c in cards if isinstance(c, dict)), default=0.0)
            min_ready = max(min_ready, ost + max_delay + 0.26)
        elif comp == "compare":
            min_ready = max(min_ready, ost + 1.15)
        elif comp in ("checklist", "specs", "chart"):
            items = p.get("items") or p.get("bars") or []
            min_ready = max(min_ready, ost + 0.35 + 0.18 * len(items))
        elif comp == "kickerBar" and p.get("banners"):
            banners = p["banners"] if isinstance(p["banners"], list) else str(p["banners"]).split(" / ")
            min_ready = max(min_ready, ost + 0.35 + 0.22 * len(banners))
        if isinstance(p.get("emphAt"), (int, float)):
            ea = float(p["emphAt"])
            if ost <= ea <= float(o["end"]):
                min_ready = max(min_ready, ea + 0.28)

    exit_pad = 0.14 if has_thumbs else 0.28
    max_ready = max(a, (min(hi + 0.10, float(cluster[0]["end"])) if has_thumbs else b) - exit_pad)
    target = max(min_ready, c_start + 0.52 * (c_end - c_start))
    return round(min(max_ready, max(a, target)), 2)


def cluster_overlays(overlays: list[dict]) -> list[list[dict]]:
    """Group simultaneously visible overlays together; keep sequential non-overlapping overlays as separate beats."""
    if not overlays:
        return []
    ordered = sorted(overlays, key=lambda o: (float(o["start"]), float(o["end"])))
    clusters: list[list[dict]] = [[ordered[0]]]
    for o in ordered[1:]:
        cur = clusters[-1]
        overlap_end = min(float(x["end"]) for x in cur)
        if float(o["start"]) < overlap_end - 0.20:
            cur.append(o)
        else:
            clusters.append([o])
    return clusters


def format_camera(cam: dict | None, raw_cell: str = "") -> str:
    if raw_cell:
        s = re.sub(r"\s*focus\s+[\d.,]+", "", raw_cell).strip()
        if len(s) <= 34:
            return s
    if not cam:
        return "hold"
    mv = cam.get("move", "hold")
    parts = [mv]
    if cam.get("direction"):
        parts.append(str(cam["direction"]))
    if mv == "keys" and isinstance(cam.get("keys"), list) and cam["keys"]:
        z0 = cam["keys"][0].get("zoom", 1)
        z1 = cam["keys"][-1].get("zoom", 1)
        parts.append(f"{z0:g}>{z1:g}")
    elif "from" in cam and "to" in cam:
        parts.append(f"{cam['from']:g}>{cam['to']:g}")
    elif "zoom" in cam:
        parts.append(f"{cam['zoom']:g}x")
    if cam.get("shake"):
        parts.append("shake")
    return " ".join(parts)


def format_transition(tr: dict | None) -> str:
    if not tr:
        return "–"
    t = tr.get("type", "cut")
    if t == "cut":
        return "cut"
    out = [t]
    if tr.get("direction"):
        out.append(str(tr["direction"]))
    if tr.get("frames"):
        out.append(f"{tr['frames']}f")
    return " ".join(out)


def _flat_str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return " / ".join(str(x).strip() for x in val if str(x).strip())
    return str(val).strip()


def describe_overlay(ov: dict) -> tuple[str, str]:
    """Return `(preset_tag, copy_summary)` for any overlay component in the kit."""
    comp = ov.get("component", "overlay")
    p = ov.get("props") or {}
    mods: list[str] = []
    for k in ("style", "fx", "in", "variant", "subStyle", "prop", "noteColor", "mode", "color"):
        v = p.get(k)
        if v not in (None, "", False):
            mods.append(f"{k}={v}" if k in ("fx", "prop", "style", "mode") else str(v))
    tag = f"{comp} ({', '.join(mods[:3])})" if mods else comp

    pieces: list[str] = []
    if comp == "thumbs":
        cards = p.get("cards") or []
        pieces.append(" | ".join(str(c.get("caption") or c.get("label") or c.get("clip") or "") for c in cards if isinstance(c, dict)))
    elif comp == "compare":
        b_lbl = p.get("beforeLabel", "BEFORE")
        a_lbl = p.get("afterLabel", "AFTER")
        pieces.append(f"{b_lbl} vs {a_lbl}")
        if p.get("note"):
            pieces.append(str(p["note"]))
    elif comp == "specs":
        items = p.get("items") or []
        pieces.append(" · ".join(f"{i.get('value', '')} {i.get('label', '')}".strip() for i in items if isinstance(i, dict)))
    elif comp == "chart":
        bars = p.get("bars") or []
        if p.get("title"):
            pieces.append(str(p["title"]))
        pieces.append(" · ".join(f"{b.get('label', '')}: {b.get('value', '')}" for b in bars if isinstance(b, dict)))
    elif comp == "dualSplit":
        for side in ("left", "right"):
            v = _flat_str(p.get(side))
            if v:
                pieces.append(v)
    else:
        if p.get("num") not in (None, ""):
            pieces.append(f"#{p['num']}")
        for key in ("kicker", "topArc", "prefix", "lead", "title", "label", "main", "text", "emph"):
            v = _flat_str(p.get(key))
            if v and v not in pieces:
                pieces.append(v)
        if p.get("value") not in (None, ""):
            unit = f" {p['unit']}".rstrip() if p.get("unit") else ""
            pieces.append(f"{p['value']}{unit}")
        if p.get("price") not in (None, ""):
            was = f" (was {p['was']})" if p.get("was") else ""
            pieces.append(f"{p['price']}{was}")
        for key in ("words", "steps", "banners", "lines", "items", "sub", "note", "bottomText"):
            v = _flat_str(p.get(key))
            if v and v not in pieces:
                pieces.append(v)

    summary = " · ".join(x.replace("\n", " / ") for x in pieces if x)
    return tag, summary


def voice_in_span(project: dict, start: float, end: float) -> str:
    words = project.get("words") or []
    if words:
        picked = [str(w.get("text", "")).strip() for w in words
                  if start - 0.04 <= (float(w.get("start", 0)) + float(w.get("end", 0))) / 2 < end + 0.04]
        txt = " ".join(x for x in picked if x)
        if txt:
            return txt
    caps = project.get("captions") or []
    picked_c = [str(c.get("text", "")).replace("\n", " ").strip() for c in caps
                if min(end, float(c.get("end", 0))) - max(start, float(c.get("start", 0))) > 0.15]
    return " ".join(x for x in picked_c if x)


def build_cards(project: dict, plan_shots: dict[int, dict[str, str]], split_multi: bool = True) -> list[dict]:
    scenes = project.get("scenes") or []
    all_overlays = project.get("overlays") or []
    duration = float(project.get("duration") or (scenes[-1]["end"] if scenes else 0.0))
    cards: list[dict] = []

    for si, sc in enumerate(scenes, 1):
        s_start = float(sc.get("start", 0.0))
        s_end = float(sc.get("end", s_start + 1.0))
        dur = max(0.1, s_end - s_start)
        margin = min(0.28, 0.22 * dur)
        lo = s_start + (margin if si > 1 else min(0.15, 0.12 * dur))
        hi = min(duration - 0.04, s_end - margin)
        if lo > hi:
            lo = hi = round((s_start + s_end) / 2, 2)

        overlapping = [o for o in all_overlays if min(s_end, float(o.get("end", 0))) - max(s_start, float(o.get("start", 0))) >= 0.18]
        content_ovs = [o for o in overlapping if o.get("component") not in DECORATIVE]
        deco_ovs = [o for o in overlapping if o.get("component") in DECORATIVE]

        clusters = cluster_overlays(content_ovs) if split_multi else ([content_ovs] if content_ovs else [])
        if not clusters:
            clusters = [[]]

        ps = plan_shots.get(si, {})
        s_type = (sc.get("type") or ps.get("type") or "SCENE").upper()
        cam_txt = format_camera(sc.get("camera"), ps.get("camera", ""))
        tr_txt = format_transition(sc.get("transition"))
        spd = ps.get("speed", "")
        if not spd:
            if sc.get("ramp"):
                spd = "ramp " + ">".join(f"{x:g}" for x in sc["ramp"])
            elif sc.get("speed") and float(sc["speed"]) != 1.0:
                spd = f"{float(sc['speed']):g}x"

        for ci, cl in enumerate(clusters):
            suffix = chr(ord("a") + ci) if len(clusters) > 1 else ""
            scene_code = f"{si:02d}{suffix}"
            t = settled_time_for_cluster(cl, lo, hi) if cl else round((lo + hi) / 2, 2)
            ov_lines = [describe_overlay(o) for o in (cl + deco_ovs)]
            span_a = max(s_start, min((float(o["start"]) for o in cl), default=s_start)) if len(clusters) > 1 and cl else s_start
            span_b = min(s_end, max((float(o["end"]) for o in cl), default=s_end)) if len(clusters) > 1 and cl else s_end
            cards.append({
                "card_index": len(cards) + 1,
                "scene_index": si,
                "scene_total": len(scenes),
                "scene_code": scene_code,
                "start": round(s_start, 2),
                "end": round(s_end, 2),
                "duration": round(dur, 2),
                "time": t,
                "type": s_type,
                "clip": sc.get("clip") or "–",
                "clip_in": round(float(sc.get("in", 0.0)), 2),
                "camera": cam_txt,
                "transition": tr_txt,
                "speed": spd,
                "shot": re.sub(r"\s*\[(motif|signature)\]\s*", " ", ps.get("shot", "")).strip(),
                "tags": re.findall(r"\[(motif|signature)\]", ps.get("shot", "")),
                "overlays": [{"preset": tag, "text": txt} for tag, txt in ov_lines],
                "voice": voice_in_span(project, span_a, span_b),
            })
    return cards


def render_stills_remotion(render_dir: Path, project_path: Path, prefix: Path, times: list[float], reuse: bool) -> bool:
    """Render stills at `times` via `node stills.mjs` in `render_dir`. Returns True if all stills exist."""
    expected = [prefix.parent / f"{prefix.name}_{t:07.2f}.jpg" for t in times]
    todo = [t for t, p in zip(times, expected) if not (reuse and p.is_file() and p.stat().st_size > 1000)]
    if not todo:
        return True
    stills_mjs = render_dir / "stills.mjs"
    remotion_pkg = render_dir / "node_modules" / "@remotion" / "renderer"
    if not stills_mjs.is_file() or not remotion_pkg.exists() or not shutil.which("node"):
        return False
    proj_arg = os.path.relpath(project_path.resolve(), render_dir.resolve()) if project_path.drive.lower() == render_dir.drive.lower() else str(project_path.resolve())
    pref_arg = os.path.relpath(prefix.resolve(), render_dir.resolve()) if prefix.drive.lower() == render_dir.drive.lower() else str(prefix.resolve())
    cmd = ["node", "stills.mjs", proj_arg, pref_arg, *[f"{t:.2f}" for t in todo]]
    r = subprocess.run(cmd, cwd=render_dir, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"warning: stills.mjs exited {r.returncode}: {(r.stderr or r.stdout).strip()[-400:]}", file=sys.stderr)
        return False
    return all(p.is_file() for p in expected)


def render_stills_fallback(render_dir: Path, project: dict, cards: list[dict], prefix: Path) -> None:
    """Fallback when Remotion/Chromium is absent: grab proxy clip frames at the scene's source offset (or draw a dark slate)."""
    prefix.parent.mkdir(parents=True, exist_ok=True)
    w = int(project.get("width") or 1080)
    h = int(project.get("height") or 1920)
    ft = montage.font()
    for c in cards:
        t = float(c["time"])
        dest = prefix.parent / f"{prefix.name}_{t:07.2f}.jpg"
        clip_stem = c["clip"]
        clip_file = render_dir / "public" / "clips" / f"{clip_stem}.mp4" if clip_stem and clip_stem != "–" else None
        if clip_file and clip_file.is_file():
            spd_m = re.match(r"^([\d.]+)x$", c["speed"] or "")
            spd = float(spd_m.group(1)) if spd_m else 1.0
            src_t = max(0.0, float(c["clip_in"]) + max(0.0, t - float(c["start"])) * spd)
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{src_t:.3f}", "-i", str(clip_file),
                 "-frames:v", "1", "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-q:v", "3", str(dest)],
                check=True,
            )
        else:
            vf = f"color=c=0x1C1018:s={w}x{h}"
            if ft:
                lbl = re.sub(r"[^\w .:+/-]", "", f"Scene {c['scene_code']}  {t:.2f}s")
                vf += f",drawtext=fontfile='{ft}':text='{lbl}':x=(w-text_w)/2:y=(h-text_h)/2:fontsize=54:fontcolor=white"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", vf, "-frames:v", "1", "-q:v", "3", str(dest)],
                check=True,
            )


def _img_href(html_path: Path, img_path: Path) -> str:
    try:
        rel = os.path.relpath(img_path.resolve(), html_path.resolve().parent)
        if not rel.startswith("..\\..\\..\\.."):
            return Path(rel).as_posix()
    except ValueError:
        pass
    return img_path.resolve().as_uri()


def build_html(title: str, meta: dict[str, str], project: dict, cards: list[dict], html_path: Path, cols: int, card_width: int) -> tuple[str, int]:
    gap = 18
    pad = 28
    board_width = pad * 2 + cols * card_width + (cols - 1) * gap
    esc = html.escape

    dur = float(project.get("duration") or (cards[-1]["end"] if cards else 0.0))
    n_scenes = len(project.get("scenes") or [])
    n_overlays = len(project.get("overlays") or [])
    n_sfx = len(project.get("sfx") or [])
    cap_style = project.get("captionStyle") or "none"
    playbook = meta.get("playbook", "–")
    grade = meta.get("grade", "")
    w = int(project.get("width") or 1080)
    h = int(project.get("height") or 1920)
    fps = int(project.get("fps") or 30)

    chips = [
        f"Playbook: <b>{esc(playbook)}</b>" + (f" · Grade: <b>{esc(grade)}</b>" if grade else ""),
        f"Duration: <b>{dur:.2f}s</b> ({w}×{h} @ {fps}fps)",
        f"Scenes: <b>{n_scenes}</b> · Cards: <b>{len(cards)}</b>",
        f"Overlays: <b>{n_overlays}</b> · Captions: <b>{esc(cap_style)}</b> · SFX: <b>{n_sfx}</b>",
    ]
    chips_html = "".join(f'<span class="chip">{c}</span>' for c in chips)

    card_blocks: list[str] = []
    for c in cards:
        fg, bg = TYPE_BADGE.get(c["type"], ("#D8DEE9", "#1E2430"))
        img_src = esc(_img_href(html_path, Path(c["still"])))
        sig_badges = "".join(
            f'<span class="tag-sig">{esc(tg.upper())}</span>' for tg in c.get("tags", [])
        )
        if c["overlays"]:
            ov_items = []
            for ov in c["overlays"]:
                p_txt = esc(ov["preset"])
                b_txt = esc(ov["text"])
                ov_items.append(
                    f'<div class="ov-row"><span class="ov-preset">{p_txt}</span>'
                    + (f' <span class="ov-copy">{b_txt}</span>' if b_txt else "")
                    + "</div>"
                )
            ov_html = "".join(ov_items)
        else:
            ov_html = '<div class="ov-row muted">No overlay in this beat</div>'

        tech_bits = [f"{c['clip']}" + (f" @{c['clip_in']:g}s" if c["clip"] != "–" else "")]
        if c["speed"]:
            tech_bits.append(c["speed"])
        tech_bits.append(c["camera"])
        if c["scene_index"] > 1 and c["transition"] != "–":
            tech_bits.append(f"in: {c['transition']}")
        tech_line = " · ".join(tech_bits)

        shot_html = f'<div class="shot-line">{esc(c["shot"])}</div>' if c["shot"] else ""
        voice_html = (
            f'<div class="voice-line"><span class="v-ico">VO</span> “{esc(c["voice"])}”</div>'
            if c["voice"]
            else '<div class="voice-line muted"><span class="v-ico">VO</span> (music / action beat)</div>'
        )

        card_blocks.append(f"""
      <article class="card">
        <div class="frame-wrap">
          <img src="{img_src}" alt="Scene {esc(c['scene_code'])}" />
          <div class="pill-corner">#{c['card_index']:02d} · {c['time']:.2f}s</div>
        </div>
        <div class="meta">
          <div class="meta-top">
            <span class="sc-num">SCENE {esc(c['scene_code'])}/{c['scene_total']:02d}</span>
            <span class="sc-time">{c['start']:.2f}–{c['end']:.2f}s ({c['duration']:.1f}s)</span>
            <span class="sc-type" style="color:{fg};background:{bg};border-color:{fg}55">{esc(c['type'])}</span>
            {sig_badges}
          </div>
          <div class="ov-box">{ov_html}</div>
          <div class="tech-line">{esc(tech_line)}</div>
          {shot_html}
          {voice_html}
        </div>
      </article>""")

    doc = f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<title>{esc(title)} — Overview Storyboard</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #12070B;
    color: #F6F7FB;
    font-family: "Be Vietnam Pro", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  #board {{
    width: {board_width}px;
    padding: {pad}px;
    background-color: #16080D;
    background-image:
      radial-gradient(circle at 18% 12%, rgba(185, 28, 58, 0.26), transparent 45%),
      radial-gradient(circle at 84% 82%, rgba(140, 20, 48, 0.22), transparent 48%),
      linear-gradient(rgba(255, 255, 255, 0.035) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.035) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
  }}
  .masthead {{
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 20px 24px;
    margin-bottom: 22px;
    border-radius: 16px;
    background: linear-gradient(135deg, rgba(38, 14, 23, 0.95), rgba(20, 12, 22, 0.95));
    border: 1px solid rgba(255, 110, 140, 0.24);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.42);
  }}
  .mast-top {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .eyebrow {{
    font-size: 12px;
    font-weight: 800;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #FF6B88;
  }}
  h1 {{
    margin: 2px 0 0 0;
    font-size: 26px;
    font-weight: 800;
    letter-spacing: -0.01em;
    color: #FFFFFF;
  }}
  .hint {{
    font-size: 13px;
    color: #FFD27D;
    background: rgba(255, 200, 80, 0.10);
    border: 1px solid rgba(255, 200, 80, 0.28);
    padding: 6px 12px;
    border-radius: 999px;
    font-weight: 600;
  }}
  .chips {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }}
  .chip {{
    font-size: 13px;
    color: #CBD5E1;
    background: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.10);
    padding: 5px 12px;
    border-radius: 8px;
  }}
  .chip b {{ color: #FFFFFF; font-weight: 700; }}
  .grid {{
    display: grid;
    grid-template-columns: repeat({cols}, {card_width}px);
    gap: {gap}px;
    align-items: stretch;
  }}
  .card {{
    display: flex;
    flex-direction: column;
    border-radius: 14px;
    overflow: hidden;
    background: #12141E;
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.45);
  }}
  .frame-wrap {{
    position: relative;
    width: 100%;
    aspect-ratio: 9 / 16;
    background: #090A10;
    border-bottom: 1px solid rgba(255, 255, 255, 0.10);
  }}
  .frame-wrap img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .pill-corner {{
    position: absolute;
    top: 8px;
    left: 8px;
    padding: 3px 9px;
    border-radius: 6px;
    background: rgba(10, 12, 18, 0.76);
    border: 1px solid rgba(255, 255, 255, 0.20);
    color: #F8FAFC;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.02em;
    backdrop-filter: blur(4px);
  }}
  .meta {{
    padding: 12px 13px 14px 13px;
    display: flex;
    flex-direction: column;
    gap: 7px;
    flex: 1;
    background: linear-gradient(180deg, #161926 0%, #10121B 100%);
  }}
  .meta-top {{
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }}
  .sc-num {{
    font-size: 12.5px;
    font-weight: 800;
    color: #FFFFFF;
    letter-spacing: 0.03em;
  }}
  .sc-time {{
    font-size: 12px;
    color: #94A3B8;
    font-weight: 600;
  }}
  .sc-type {{
    margin-left: auto;
    font-size: 10.5px;
    font-weight: 800;
    padding: 2px 7px;
    border-radius: 5px;
    border: 1px solid transparent;
    letter-spacing: 0.05em;
  }}
  .tag-sig {{
    font-size: 10px;
    font-weight: 800;
    padding: 2px 6px;
    border-radius: 4px;
    color: #FFD23F;
    background: rgba(255, 210, 63, 0.14);
    border: 1px solid rgba(255, 210, 63, 0.35);
  }}
  .ov-box {{
    background: rgba(255, 255, 255, 0.045);
    border-left: 3px solid #FF6B88;
    border-radius: 6px;
    padding: 6px 9px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .ov-row {{
    font-size: 12px;
    line-height: 1.38;
    color: #F1F5F9;
  }}
  .ov-preset {{
    color: #7DD3FC;
    font-weight: 700;
    margin-right: 4px;
  }}
  .ov-copy {{
    color: #FEF08A;
    font-weight: 600;
  }}
  .tech-line {{
    font-size: 11.5px;
    color: #94A3B8;
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .shot-line {{
    font-size: 11.5px;
    line-height: 1.35;
    color: #CBD5E1;
  }}
  .voice-line {{
    margin-top: auto;
    padding-top: 5px;
    border-top: 1px dashed rgba(255, 255, 255, 0.10);
    font-size: 12px;
    line-height: 1.4;
    color: #E2E8F0;
    font-style: italic;
  }}
  .v-ico {{
    display: inline-block;
    font-style: normal;
    font-size: 10px;
    font-weight: 800;
    color: #0F172A;
    background: #38BDF8;
    border-radius: 4px;
    padding: 1px 5px;
    margin-right: 4px;
    vertical-align: 1px;
  }}
  .muted {{ color: #64748B; font-style: normal; }}
</style>
</head>
<body>
  <div id="board">
    <header class="masthead">
      <div class="mast-top">
        <div>
          <div class="eyebrow">Pre-Render Overview Storyboard · Full Frame &amp; Text Audit</div>
          <h1>{esc(title)}</h1>
        </div>
        <div class="hint">Review before full render · Reference card #01–#{len(cards):02d} to edit text, preset, clip, or timing</div>
      </div>
      <div class="chips">{chips_html}</div>
    </header>
    <section class="grid">
      {"".join(card_blocks)}
    </section>
  </div>
</body>
</html>
"""
    return doc, board_width


def _md_cell(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("|", r"\|")).strip()


def build_markdown(title: str, meta: dict[str, str], project: dict, cards: list[dict], md_path: Path, out_path: Path, html_path: Path) -> str:
    """Write a complete scene-by-scene Storyboard Markdown document for human review before rendering."""
    dur = float(project.get("duration") or (cards[-1]["end"] if cards else 0.0))
    n_scenes = len(project.get("scenes") or [])
    n_overlays = len(project.get("overlays") or [])
    n_sfx = len(project.get("sfx") or [])
    cap_style = project.get("captionStyle") or "none"
    playbook = meta.get("playbook", "–")
    grade = meta.get("grade", "–")
    w = int(project.get("width") or 1080)
    h = int(project.get("height") or 1920)
    fps = int(project.get("fps") or 30)

    img_rel = _img_href(md_path, out_path)
    html_rel = _img_href(md_path, html_path)

    lines: list[str] = [
        f"# Storyboard Chi Tiết Từng Cảnh — {title}",
        "",
        "> [!IMPORTANT]",
        "> **CỔNG DUYỆT BẮT BUỘC TRƯỚC KHI RENDER VIDEO:** Tài liệu này và bảng ảnh tổng quan được tạo trước khi xuất video hoàn chỉnh. "
        "Kiểm tra kỹ từng cảnh (`#01`–`#" + f"{len(cards):02d}" + "`) về nội dung chữ, hiệu ứng text animation, cảnh gốc, góc máy và lời thoại; "
        "chỉ chạy lệnh render xuất MP4 sau khi đã chốt duyệt.",
        "",
        f"- **Playbook:** `{playbook}` · **Màu (Grade):** `{grade}` · **Thời lượng:** `{dur:.2f}s` (`{w}×{h} @ {fps}fps`)",
        f"- **Tổng quan:** `{n_scenes}` cảnh (`{len(cards)}` khung kiểm tra) · `{n_overlays}` lớp chữ/đồ họa · Phụ đề: `{cap_style}` · `{n_sfx}` hiệu ứng âm thanh (SFX)",
        f"- **Ảnh tổng quan toàn cảnh:** [{out_path.name}]({img_rel}) · **Bản phóng to tương tác:** [{html_path.name}]({html_rel})",
        "",
        f"![Overview Storyboard — {title}]({img_rel})",
        "",
        "## 1. Bảng tóm tắt toàn bộ các cảnh",
        "",
        "| Mã | Cảnh | Thời gian | Nhịp | File gốc (@In) | Máy quay & Chuyển cảnh | Chữ & Đồ họa trên hình | Lời thoại (VO) |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for c in cards:
        clip_str = f"`{c['clip']}`" + (f" (`@{c['clip_in']:g}s`)" if c["clip"] != "–" else "")
        if c["speed"]:
            clip_str += f" · `{c['speed']}`"
        cam_tr = f"`{c['camera']}`" + (f" · in `{c['transition']}`" if c["scene_index"] > 1 and c["transition"] != "–" else "")
        ov_str = "<br>".join(
            f"`{_md_cell(o['preset'])}`" + (f": **{_md_cell(o['text'])}**" if o["text"] else "")
            for o in c["overlays"]
        ) or "*(không có lớp chữ)*"
        vo_str = f"“{_md_cell(c['voice'])}”" if c["voice"] else "*(nhạc / hành động)*"
        lines.append(
            f"| **#{c['card_index']:02d}** | `S{c['scene_code']}/{c['scene_total']:02d}` | `{c['start']:.2f}–{c['end']:.2f}s` (`@{c['time']:.2f}s`) "
            f"| `{c['type']}` | {clip_str} | {cam_tr} | {ov_str} | {vo_str} |"
        )

    lines += ["", "## 2. Chi tiết từng cảnh để duyệt", ""]
    for c in cards:
        still_p = Path(c["still"])
        still_rel = _img_href(md_path, still_p)
        sig = (" · " + " ".join(f"`[{t.upper()}]`" for t in c.get("tags", []))) if c.get("tags") else ""
        lines.append(f"### Khung #{c['card_index']:02d} · Cảnh {c['scene_code']}/{c['scene_total']:02d} (`{c['start']:.2f}–{c['end']:.2f}s` · `{c['duration']:.1f}s` · `{c['type']}`){sig}")
        lines.append(f"- **Khung hình tĩnh (`@{c['time']:.2f}s`):** [{still_p.name}]({still_rel})")
        tech = f"`{c['clip']}`" + (f" (bắt đầu từ `{c['clip_in']:g}s`)" if c["clip"] != "–" else "")
        if c["speed"]:
            tech += f" · Tốc độ: `{c['speed']}`"
        tech += f" · Máy quay: `{c['camera']}`"
        if c["scene_index"] > 1 and c["transition"] != "–":
            tech += f" · Chuyển cảnh vào: `{c['transition']}`"
        lines.append(f"- **Nguồn & Kỹ thuật:** {tech}")
        if c["shot"]:
            lines.append(f"- **Mô tả cảnh quay:** {c['shot']}")
        if c["overlays"]:
            lines.append("- **Chữ & Hiệu ứng trên màn hình:**")
            for o in c["overlays"]:
                if o["text"]:
                    lines.append(f"  - `{o['preset']}` → **{o['text']}**")
                else:
                    lines.append(f"  - `{o['preset']}`")
        else:
            lines.append("- **Chữ & Hiệu ứng trên màn hình:** *(Không có lớp chữ)*")
        lines.append(
            f"- **Lời thoại khớp cảnh:** *“{c['voice']}”*"
            if c["voice"]
            else "- **Lời thoại khớp cảnh:** *(Nhịp nhạc / hành động không thoại)*"
        )
        lines.append("")

    lines += [
        "---",
        "",
        "## 3. Xác nhận trước khi xuất video",
        "",
        "- Nhắn **“Duyệt render”** để bắt đầu kết xuất video MP4 hoàn chỉnh.",
        f"- Hoặc nhắn mã khung **`#01` → `#{len(cards):02d}`** kèm nội dung muốn sửa (đổi chữ, đổi hiệu ứng text animation, đổi màu, đổi đoạn clip nguồn, góc zoom hoặc thời lượng).",
        "",
    ]
    return "\n".join(lines)


def render_sheet_chromium(render_dir: Path, html_path: Path, out_path: Path, board_width: int) -> bool:
    stills_mjs = render_dir / "stills.mjs"
    remotion_pkg = render_dir / "node_modules" / "@remotion" / "renderer"
    if not stills_mjs.is_file() or not remotion_pkg.exists() or not shutil.which("node"):
        return False
    cmd = ["node", "stills.mjs", "--html-shot", str(html_path.resolve()), str(out_path.resolve()), "--width", str(board_width)]
    r = subprocess.run(cmd, cwd=render_dir, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"warning: --html-shot exited {r.returncode}: {(r.stderr or r.stdout).strip()[-400:]}", file=sys.stderr)
        return False
    return out_path.is_file() and out_path.stat().st_size > 2000


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a panoramic pre-render Overview Storyboard sheet of every scene and graphic beat.")
    ap.add_argument("project", type=Path, help="compiled project.json")
    ap.add_argument("--plan", type=Path, help="optional edit-plan.md (adds title, playbook, and per-scene Shot notes)")
    ap.add_argument("--render-dir", type=Path, help="Remotion render folder (default: parent of project.json)")
    ap.add_argument("--out", type=Path, required=True, help="output panoramic overview image (.jpg or .png)")
    ap.add_argument("--md", type=Path, help="output detailed scene-by-scene Markdown storyboard (default: <out_stem>.md beside --out)")
    ap.add_argument("--html", type=Path, help="output interactive HTML board (default: <out_stem>.html beside --out)")
    ap.add_argument("--json", type=Path, help="output machine-readable card manifest (default: <out_stem>.json beside --out)")
    ap.add_argument("--stills-dir", type=Path, help="folder to store individual 9:16 scene stills (default: <render-dir>/out/storyboard)")
    ap.add_argument("--cols", type=int, default=0, help="cards per row (default: 4 up to 20 cards, 5 up to 35, else 6)")
    ap.add_argument("--card-width", type=int, default=420, help="pixel width of each card on the sheet (default: 420)")
    ap.add_argument("--title", help="override board title")
    ap.add_argument("--reuse-stills", action="store_true", help="reuse existing rendered stills at the same timestamps")
    ap.add_argument("--no-split", action="store_true", help="keep strictly one card per scene even if a scene has sequential overlays")
    ap.add_argument("--no-remotion", action="store_true", help="skip Remotion/Chromium and build stills + sheet via ffmpeg fallback")
    a = ap.parse_args()

    if not a.project.is_file():
        sys.exit(f"project not found: {a.project}")
    project = json.loads(a.project.read_text(encoding="utf-8-sig"))
    scenes = project.get("scenes") or []
    if not scenes:
        sys.exit(f"{a.project} has no scenes")

    render_dir = (a.render_dir or a.project.parent).resolve()
    meta, plan_shots = parse_plan_meta(a.plan)
    title = a.title or meta.get("title") or a.project.stem

    cards = build_cards(project, plan_shots, split_multi=not a.no_split)
    cols = a.cols if a.cols > 0 else (4 if len(cards) <= 20 else 5 if len(cards) <= 35 else 6)

    stills_dir = (a.stills_dir or (render_dir / "out" / f"sb_{a.project.stem}")).resolve()
    stills_dir.mkdir(parents=True, exist_ok=True)
    prefix = stills_dir / "card"
    unique_times = sorted({float(c["time"]) for c in cards})

    used_remotion = False
    if not a.no_remotion:
        used_remotion = render_stills_remotion(render_dir, a.project, prefix, unique_times, reuse=a.reuse_stills)
    if not used_remotion:
        render_stills_fallback(render_dir, project, cards, prefix)

    for c in cards:
        c["still"] = str((prefix.parent / f"{prefix.name}_{float(c['time']):07.2f}.jpg").resolve())

    out_path = a.out.resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    md_path = (a.md or out_path.with_suffix(".md")).resolve()
    html_path = (a.html or out_path.with_suffix(".html")).resolve()
    json_path = (a.json or out_path.with_suffix(".json")).resolve()

    html_doc, board_width = build_html(title, meta, project, cards, html_path, cols=cols, card_width=a.card_width)
    html_path.write_text(html_doc, encoding="utf-8", newline="\n")
    md_doc = build_markdown(title, meta, project, cards, md_path, out_path, html_path)
    md_path.write_text(md_doc, encoding="utf-8", newline="\n")
    json_path.write_text(
        json.dumps({"title": title, "mode": "remotion" if used_remotion else "ffmpeg-fallback", "cols": cols, "cards": cards}, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )

    sheet_ok = False
    if not a.no_remotion:
        sheet_ok = render_sheet_chromium(render_dir, html_path, out_path, board_width)
    if not sheet_ok:
        labels = [f"{c['scene_code']} {c['time']:.2f}s {c['type']}" for c in cards]
        montage.tile([c["still"] for c in cards], str(out_path), cols=cols, width=a.card_width, labels=labels)

    mode_str = "Remotion composited keyframes + Chromium board" if (used_remotion and sheet_ok) else "ffmpeg fallback"
    print(f"wrote {out_path} ({len(cards)} cards across {len(scenes)} scenes, {cols} per row; {mode_str})")
    print(f"md:   {md_path}")
    print(f"html: {html_path}")
    print(f"json: {json_path}")
    print("GATE: Present the Overview Storyboard (.jpg + .md) to the user and WAIT for approval before running a full video render.")
    try:
        import flow_hub  # noqa: E402
        flow_hub.auto_hook(
            out_path,
            "storyboard",
            "waiting_approval",
            f"Đã tạo Storyboard chi tiết ({len(cards)} khung / {len(scenes)} cảnh) — Tạm dừng chờ người dùng duyệt trước khi render!",
        )
    except Exception:
        pass
    for c in cards:
        ov_short = "; ".join(f"{o['preset']}: {o['text'][:38]}" if o["text"] else o["preset"] for o in c["overlays"]) or "(no overlay)"
        print(f"  #{c['card_index']:02d} [S{c['scene_code']}] {c['start']:5.2f}-{c['end']:5.2f}s @{c['time']:5.2f}s  {c['type']:7}  {ov_short}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
