#!/usr/bin/env python3
"""A library of edit recipes: one per analysed video, so a new video can be cut the same way from new footage.

An analysis (`phan-tich.json`, the human-checked reading of a finished video: the schema is in references/recipes.md) becomes a
recipe: the video's skeleton (real shots, transitions, camera, text slots, beats as shares of the runtime), its look and sound, the steps
to remake it, which kit techniques do each part and which are missing. A recipe drives a draft edit plan for YOUR footage and words
(`plan`), and the remake is scored against the recipe's measurements (`compare`). The kit never copies the original's on-screen words.

    python scripts/recipe.py build ANALYSIS... --library DIR      phan-tich.json files (or folders holding one) -> DIR/<id-slug>/ + DIR/recipes.json
    python scripts/recipe.py list [--client X] [--group X] [--search WORDS]
    python scripts/recipe.py suggest --intent "WORDS" [--duration 25] [--voice yes|no] [--top 5]
    python scripts/recipe.py show ID                                 the recipe card (CONG-THUC.md) of one video
    python scripts/recipe.py shotlist ID [--duration 30]             the shots the recipe needs, to pick from footage or to shoot
    python scripts/recipe.py plan ID --out edit-plan.md [--duration 30] [--texts texts.txt] [--words words.json] [--title NAME]
    python scripts/recipe.py compare ID REMAKE_REPORT.json [--out compare.md]
    python scripts/recipe.py check                                   every recipe of every library loads and names only techniques the kit has

ID: a video id (V001), the recipe folder name, or words of its name. Libraries: every `--library DIR`, else the folders in $SVK_RECIPES
(separated by the path separator), else every `$SVK_DATA/jobs/*/recipes/` holding a recipes.json.
`plan` writes the plan and, beside it, `reference.json` (the recipe's rhythm in the shape of analyze_reference.py's report) for
`pacing_checker.py edit-plan.md --reference reference.json`. `compare` takes the report.json of `analyze_reference.py REMAKE --out DIR`.
Needs only Python 3.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _svk import svk_data  # noqa: E402
import reference_to_plan as R  # noqa: E402

SCHEMA = "svk-recipe/1"
KIT = Path(__file__).resolve().parent.parent
FPS_STEPS = (23.976, 24.0, 25.0, 29.97, 30.0, 48.0, 50.0, 59.94, 60.0)
PLAN_FPS = 30
ID_RE = re.compile(r"\b(V\d{3,4})\b", re.I)


# ----------------------------------------------------------------------------- small helpers
def fold(s: str) -> str:
    """Lower case without Vietnamese marks: 'Chuyển cảnh' -> 'chuyen canh' (đ -> d)."""
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-")[:60] or "video"


def num(s) -> float | None:
    """A number written either way ('1,13', '−18.9')."""
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"[-−]?\d+(?:[.,]\d+)?", str(s or ""))
    return float(m.group(0).replace(",", ".").replace("−", "-")) if m else None


def frange(s) -> tuple[int, int] | None:
    m = re.search(r"(\d+)\s*[-–]\s*(\d+)", str(s or ""))
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"\d+", str(s or ""))
    return (int(m.group(0)), int(m.group(0))) if m else None


def short(s: str, n: int = 160) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def catalogue() -> dict[str, str]:
    """technique id -> kind, from assets/techniques.json."""
    cards = load_json(KIT / "assets" / "techniques.json")["techniques"]
    return {c["id"]: c["kind"] for c in cards}


# ----------------------------------------------------------------------------- reading an analysis
TRANSITIONS = [  # (pattern on the folded label, family as analyze_reference names it, plan cell, in the kit)
    (r"khong phai chuyen canh|not a transition", None, None, True),
    (r"vo (manh|kinh)|shatter|xe giay|torn", "other", "cut", False),
    (r"flash|chop trang|loe trang|nhay trang|dip.to.white", "dip-to-white", "cut +flash", True),
    (r"(tat dan|fade).{0,12}(den|black)|dip.to.black|ve den|toi den", "dip-to-black", "fade", True),
    (r"whip|lia (nhanh|vut)|vut", "slide", "whip", True),
    (r"zoom.{0,10}(xuyen|through|blur)|crosszoom|phong qua", "zoom", "zoomThrough", True),
    (r"zoom", "zoom", "crossZoom", True),
    (r"glitch|nhieu so|rgb", "other", "glitchSlice", True),
    (r"xoay|swirl|spin|xoan", "other", "spinZoom", True),
    (r"song|ripple|wave|gon", "other", "ripple", True),
    (r"lat|flip|gap trang", "other", "flip", True),
    (r"iris|vong tron|tron mo|circle", "mask-iris", "iris", True),
    (r"wipe|gat|quet|mask", "mask-wipe", "wipe", True),
    (r"truot|slide|day|push|keo sang|lia", "slide", "slide", True),
    (r"hoa tan|dissolve|crossfade|mix|chong mo|fade", "crossfade", "fade", True),
    (r"nhoe|blur", "crossfade", "blurDissolve", True),
    (r"cat (thang|cung|nhay)|hard.?cut|jump.?cut|match.?cut|\bcut\b|cat tren hanh dong|cat", "hard-cut", "cut", True),
]
DIRECTIONS = [(r"sang trai|ve trai|\bleft\b|tu phai", "left"), (r"sang phai|ve phai|\bright\b|tu trai", "right"),
              (r"len tren|\bup\b|tu duoi|di len|tu duoi len", "up"), (r"xuong|\bdown\b|tu tren", "down")]


def classify_transition(label: str, note: str = "") -> dict:
    lab = fold(label)
    both = lab + " " + fold(note)
    for pat, fam, cell, ok in TRANSITIONS:
        if re.search(pat, lab if fam is not None else both):
            if fam is None:
                return {"family": None}
            d = next((name for p, name in DIRECTIONS if re.search(p, both)), "")
            return {"family": fam, "cell": cell, "in_kit": ok, "direction": d if cell in ("slide", "wipe", "whip", "flip") else ""}
    return {"family": "other", "cell": "cut", "in_kit": False, "direction": ""}


def camera_of(text: str) -> dict:
    """A camera move from words: push / pull / pan / hold, with a zoom factor when the text gives one (x1,13 or z1.13)."""
    t = fold(text)
    z = None
    for m in re.finditer(r"(?:[x×]|z)\s?(\d[.,]\d{1,3})", text or ""):
        v = num(m.group(1))
        if v and 1.02 <= v <= 2.5:
            z = v
    ease = "out" if re.search(r"ease.?out|cham dan|giam toc", t) else "in" if re.search(r"ease.?in|nhanh dan|tang toc", t) else ""
    if re.search(r"(zoom|day|phong|push|dolly).{0,25}(vao|\bin\b|toi)|push.?in|punch", t) and not re.search(r"khong (thay|ro)", t):
        return {"move": "push", "zoom": z or 1.12, "ease": ease}
    if re.search(r"keo ra|zoom (ra|out)|thu nho|pull|lui ra", t):
        return {"move": "pull", "zoom": z or 1.12, "ease": ease}
    m = re.search(r"(lia|pan)\s*(sang|ve)?\s*(trai|phai|len|xuong|left|right|up|down)", t)
    if m:
        d = {"trai": "left", "phai": "right", "len": "up", "xuong": "down"}.get(m.group(3), m.group(3))
        return {"move": "pan", "direction": d}
    if re.search(r"tinh|co dinh|static|locked|chan may|tripod|khong doi", t):
        return {"move": "hold"}
    return {"move": ""}


COLOURS = [(r"trang|white", "#ffffff"), (r"vang|yellow", "#ffe600"), (r"do|red", "#ff2e63"), (r"den|black", "#111111"),
           (r"xanh duong|xanh lam|blue", "#2f6bff"), (r"xanh la|green", "#2ecc71"), (r"hong|pink", "#ff7eb6"), (r"cam|orange", "#ff8a00"),
           (r"nau|brown", "#6b3f1f"), (r"tim|purple", "#8e44ad")]
EDGE_WORDS = r"(vien|outline|stroke|bong|glow|shadow|do bong)[^,;.]{0,10}$"


def text_style(kind: str) -> dict:
    """Fill and outline from the description of a text: the earliest colour word is the fill; a colour right after
    'viền' / 'outline' / 'bóng' / 'glow' is the stroke ('bóng đổ' folds to 'bong do': that 'do' is a shadow, not red)."""
    t = fold(kind)
    found = []
    for p, c in COLOURS:
        for m in re.finditer(r"\b(?:" + p + r")\b", t):
            found.append((m.start(), c, t[max(0, m.start() - 14): m.start()]))
    found.sort()
    st = {}
    for pos, c, before in found:
        if c == "#ff2e63" and before.endswith("bong "):
            continue
        if re.search(EDGE_WORDS, before):
            st.setdefault("stroke", c)
        else:
            st.setdefault("fill", c)
    return st


def entry_family(effect: str) -> str:
    t = fold(effect)
    for pat, fam in ((r"typewriter|go tung|danh chu|go chu", "typewriter"), (r"pop|bat ra|nay|bung|phong to|scale|zoom", "pop"),
                     (r"truot|slide|bay vao|roi|tu (trai|phai|duoi|tren)", "slide"), (r"fade|mo dan|hien dan|blur|nhoe", "fade")):
        if re.search(pat, t):
            return fam
    return ""


def bbox_of(pos: str) -> list[float]:
    """[x, y, w, h] (fractions of the frame) from 'x≈21-80%, y≈19-21%'; a missing x is the middle 80 %, a missing y is the upper band."""
    def rng(axis: str):
        m = re.search(axis + r"\s*[≈~=]?\s*(\d+(?:[.,]\d+)?)\s*(?:%\s*)?(?:[-–]\s*(\d+(?:[.,]\d+)?))?\s*%", pos or "")
        if not m:
            return None
        a = num(m.group(1)) / 100
        b = num(m.group(2)) / 100 if m.group(2) else a
        return min(a, b), max(a, b)
    x, y = rng("x"), rng("y")
    f = fold(pos)
    if y is None:
        y = (0.72, 0.78) if re.search(r"duoi|lower|bottom", f) else (0.45, 0.52) if re.search(r"giua man|center|chinh giua", f) else (0.15, 0.2)
    if x is None:
        x = (0.1, 0.9)
    h = max(y[1] - y[0], 0.025)
    return [round(x[0], 3), round(y[0], 3), round(max(x[1] - x[0], 0.05), 3), round(h, 3)]


def kit_lines(lines: list[str], cat: dict[str, str]) -> list[dict]:
    """Each line of `ky_thuat_kit`: the ids in back-quotes the catalogue knows, and whether the line says the kit lacks something."""
    out = []
    for line in lines or []:
        ids = [i for i in re.findall(r"`([A-Za-z][A-Za-z0-9_-]*)`", line) if i in cat]
        missing = bool(re.search(r"chua co|khong co trong kit|chua tra|backlog|not in the kit|missing", fold(line)))
        times = [num(m) for m in re.findall(r"(\d+[.,]?\d*)\s?s\b", line)]
        out.append({"text": line, "ids": ids, "missing": missing, "times": [t for t in times if t is not None]})
    return out


def voice_absent(text: str) -> bool | None:
    """True when the text says nobody speaks, False when it describes speech, None when it says neither."""
    t = fold(text)
    if re.search(r"khong (co )?(giong|loi thoai|tieng noi)|khong loi\b|whisper.{0,60}\b0 cau|no (voice|speech)", t):
        return True
    if re.search(r"giong|loi thoai|voice|whisper|nguoi dan noi|thoai", t):
        return False
    return None


def guess_fps(canh: list[dict]) -> float:
    est = []
    for c in canh:
        r, e = frange(c.get("khung")), num(c.get("ket_thuc"))
        if r and e and e > 0.3:
            est.append((r[1] + 1) / e)
    if not est:
        return 30.0
    f = statistics.median(est)
    return min(FPS_STEPS, key=lambda s: abs(s - f))


def machine_stats(lengths: list[float], dur: float) -> dict:
    if not lengths:
        return {"count": 0}
    return {"count": len(lengths), "median": round(statistics.median(lengths), 2), "shortest": round(min(lengths), 2),
            "longest": round(max(lengths), 2), "cuts_per_minute": round((len(lengths) - 1) / dur * 60, 1) if dur else 0.0}


def build_recipe(a: dict, src: Path, cat: dict[str, str]) -> dict:
    canh = a.get("canh") or []
    fps = float(a.get("fps") or guess_fps(canh))
    dur = float(a.get("thoi_luong") or max((num(c.get("ket_thuc")) or 0 for c in canh), default=0.0))
    kit = kit_lines(a.get("ky_thuat_kit") or [], cat)

    # transitions as the person read them (not the machine's guesses): label, frames, family, the kit's cell
    trans = []
    for c in a.get("chuyen_canh") or []:
        k = classify_transition(c.get("loai", ""), c.get("mo_ta", ""))
        if k["family"] is None:
            continue
        r = frange(c.get("khung"))
        t = num(c.get("t"))
        if t is None and r:
            t = r[0] / fps
        n = (r[1] - r[0] + 1) if r else 0
        frames = 0 if k["family"] == "hard-cut" else max(3, min(45, round(n * PLAN_FPS / fps)))
        cell = k["cell"]
        for line in kit:                       # the analyst named a kit transition for this moment: take it
            tid = next((i for i in line["ids"] if cat.get(i) == "transition"), None)
            if tid and t is not None and any(abs(x - t) <= 0.35 for x in line["times"]):
                cell, k["in_kit"] = tid, True
                break
        trans.append({"t": round(t or 0.0, 3), "frames_src": list(r) if r else None, "frames": frames, "label": c.get("loai", ""),
                      "note": short(c.get("mo_ta", ""), 300), "family": k["family"], "kit": cell, "direction": k["direction"], "in_kit": k["in_kit"]})

    # real shots: the analyst's own list when there is one, else the machine's scenes
    shots = []
    real = a.get("shot_that") or []
    spans = []
    for s in real:
        r = frange(s.get("khung"))
        if r:
            spans.append((r[0] / fps, (r[1] + 1) / fps, s.get("mo_ta", "")))
    if not spans:
        spans = [(num(c.get("bat_dau")) or 0.0, num(c.get("ket_thuc")) or 0.0, c.get("noi_dung", "")) for c in canh]
    spans = [(round(x, 3), round(min(y, dur or y), 3), d) for x, y, d in sorted(spans) if y > x]
    for i, (s0, s1, desc) in enumerate(spans):
        inside = [c for c in canh if (num(c.get("bat_dau")) or 0) < s1 - 0.02 and (num(c.get("ket_thuc")) or 0) > s0 + 0.02]
        main = max(inside, key=lambda c: min(s1, num(c.get("ket_thuc")) or 0) - max(s0, num(c.get("bat_dau")) or 0), default={})
        enter = None
        if i > 0:
            near = [t for t in trans if abs(t["t"] - s0) <= 0.4 or (t["frames_src"] and t["frames_src"][0] - 3 <= s0 * fps <= t["frames_src"][1] + 3)]
            enter = min(near, key=lambda t: abs(t["t"] - s0)) if near else {"family": "hard-cut", "kit": "cut", "frames": 0, "label": "cut", "in_kit": True, "direction": ""}
        cams = [camera_of(c.get("chuyen_dong_may", "")) for c in inside]
        cam = next((c for c in cams if c["move"] in ("push", "pull", "pan")), None) or (cams[0] if cams else {"move": ""})
        shots.append({"start": s0, "end": s1, "description": short(desc, 400), "size": main.get("co_canh", ""), "angle": main.get("goc_may", ""),
                      "camera_text": main.get("chuyen_dong_may", ""), "camera": cam, "content": short(main.get("noi_dung", ""), 400),
                      "effects": [short(x, 200) for c in inside for x in (c.get("hieu_ung") or [])][:8],
                      "enter": None if enter is None else {k: enter.get(k) for k in ("family", "kit", "frames", "label", "in_kit", "direction")}})

    # beats: "0.00-2.37 Hook: ..." -> start, end, share of the runtime, role, what happens
    beats = []
    for line in a.get("cau_truc") or []:
        m = re.match(r"\s*(\d+[.,]?\d*)\s*[-–]\s*(\d+[.,]?\d*)\s*s?\s*(.*)", line)
        if not m:
            continue
        b0, b1, rest = num(m.group(1)), num(m.group(2)), m.group(3)
        role, _, what = rest.partition(":")
        beats.append({"start": b0, "end": b1, "share": round((b1 - b0) / dur, 3) if dur else 0, "role": short(role, 60), "what": short(what or rest, 300)})

    texts = []
    for j, c in enumerate(a.get("chu_tren_man_hinh") or [], 1):
        t0, t1 = num(c.get("t_vao")), num(c.get("t_ra"))
        if t0 is None:
            continue
        texts.append({"id": f"tx{j:02d}", "t_in": t0, "t_out": t1 if t1 and t1 > t0 else t0 + 1.5, "text": c.get("noi_dung", ""),
                      "position": c.get("vi_tri", ""), "bbox": bbox_of(c.get("vi_tri", "")), "style_text": c.get("kieu", ""),
                      "style": text_style(c.get("kieu", "")), "effect": c.get("hieu_ung", ""), "entry": entry_family(c.get("hieu_ung", ""))})

    mau, sound = a.get("mau", ""), a.get("am_thanh", "")
    lufs = re.search(r"([-−]\s?\d+[.,]\d)\s*LUFS", sound)
    warm = re.search(r"b\*\s*(-?\d+[.,]?\d*)", mau)
    chroma = re.search(r"chroma\s*(\d+[.,]?\d*)", mau)
    grades = [g for g, k in cat.items() if k == "grade" and re.search(r"\b" + re.escape(g) + r"\b", mau)]
    no_voice = voice_absent(sound) if voice_absent(sound) is not None else bool(voice_absent(a.get("tom_tat", "")))
    real_len = [s["end"] - s["start"] for s in shots]
    mach_len = [(num(c.get("ket_thuc")) or 0) - (num(c.get("bat_dau")) or 0) for c in canh]
    name = a.get("ten") or src.parent.name
    vid = a.get("id") or (ID_RE.search(name).group(1).upper() if ID_RE.search(name) else slug(name)[:8])
    return {
        "schema": SCHEMA, "id": vid, "name": name, "client": a.get("khach", ""), "group": a.get("nhom", ""),
        "genre": a.get("the_loai", ""), "summary": a.get("tom_tat", ""), "hook": a.get("hook", ""), "rhythm": a.get("nhip", ""),
        "format": {"duration": round(dur, 3), "fps": fps, "width": a.get("rong", 1080), "height": a.get("cao", 1920)},
        "voice": not bool(no_voice), "beats": beats, "shots": shots, "transitions": trans, "texts": texts,
        "graphics": a.get("do_hoa") or [], "captions": a.get("phu_de", ""), "colour": mau, "sound": sound,
        "style": a.get("phong_cach") or {}, "steps": a.get("cong_thuc_lam_lai") or [], "kit": kit,
        "gaps": [k["text"] for k in kit if k["missing"]], "unverified": a.get("chua_kiem_chung") or [],
        "measured": {"duration": round(dur, 3), "real_shots": machine_stats(real_len, dur), "machine_shots": machine_stats(mach_len, dur),
                     "transitions_not_cut": sum(1 for t in trans if t["family"] != "hard-cut"),
                     "lufs": num(lufs.group(1)) if lufs else None, "warmth_b": num(warm.group(1)) if warm else None,
                     "chroma": num(chroma.group(1)) if chroma else None, "text_events": len(texts), "grades": grades},
    }


# ----------------------------------------------------------------------------- the recipe card
def card_md(r: dict) -> str:
    m, f = r["measured"], r["format"]
    rs = m["real_shots"]
    title = r["name"] if r["name"].startswith(r["id"]) else f"{r['id']} — {r['name']}"
    L = [f"# Công thức dựng lại: {title}", "",
         f"Khách: {r['client'] or '?'} · Nhóm: {r['group'] or '?'} · {f['duration']:.1f} s · {f['fps']:g} fps · {f['width']}×{f['height']} · "
         f"{'có lời thoại' if r['voice'] else 'không lời thoại'}", "",
         f"**Thể loại:** {r['genre']}", "", r["summary"], "",
         "Dựng lại: `recipe.py plan " + r["id"] + " --out edit-plan.md --duration <giây> --texts texts.txt [--words words.json]`. Chữ trên màn hình "
         "của bản gốc chỉ để tham khảo: video mới dùng lời của mình.", "",
         "## Khung", "",
         f"- {rs.get('count', 0)} shot thật, trung vị {rs.get('median', '?')} s, ngắn nhất {rs.get('shortest', '?')} s, dài nhất {rs.get('longest', '?')} s, "
         f"{rs.get('cuts_per_minute', '?')} lần đổi/phút; {m['transitions_not_cut']} chuyển cảnh có hiệu ứng; {m['text_events']} lớp chữ.",
         f"- Nhịp: {r['rhythm']}", "", f"**Hook:** {r['hook']}", "", "## Cấu trúc (tỉ lệ theo thời lượng)", "",
         "| Từ | Đến | Tỉ lệ | Phần | Nội dung |", "|---|---|---|---|---|"]
    L += [f"| {b['start']:g} | {b['end']:g} | {b['share'] * 100:.0f}% | {b['role']} | {b['what']} |" for b in r["beats"]]
    L += ["", "## Shot list", "", "| # | Từ | Đến | Vào bằng | Cỡ, góc | Máy | Nội dung |", "|---|---|---|---|---|---|---|"]
    for i, s in enumerate(r["shots"], 1):
        e = s["enter"] or {}
        into = "mở đầu" if i == 1 else f"{e.get('label') or e.get('kit')} → `{e.get('kit')}`" + ("" if e.get("in_kit", True) else " (chưa có trong kit)")
        L.append(f"| {i} | {s['start']:.2f} | {s['end']:.2f} | {short(into, 70)} | {short(s['size'] + '; ' + s['angle'], 80)} | "
                 f"{short(s['camera_text'], 70)} | {short(s['description'] or s['content'], 160)} |")
    L += ["", "## Chuyển cảnh", "", "| t | Khung | Loại | Kit | Mô tả |", "|---|---|---|---|---|"]
    L += [f"| {t['t']:.2f} | {'-'.join(map(str, t['frames_src'])) if t['frames_src'] else ''} | {short(t['label'], 60)} | `{t['kit']}`"
          f"{'' if t['in_kit'] else ' (gần nhất, chưa có)'} | {short(t['note'], 160)} |" for t in r["transitions"]]
    L += ["", "## Chữ trên màn hình (bản gốc)", "", "| Vào | Ra | Chữ | Vị trí | Kiểu | Hiệu ứng |", "|---|---|---|---|---|---|"]
    L += [f"| {t['t_in']:g} | {t['t_out']:g} | {short(t['text'], 60)} | {short(t['position'], 40)} | {short(t['style_text'], 90)} | {short(t['effect'], 90)} |"
          for t in r["texts"]]
    L += ["", "## Đồ họa", ""] + [f"- {g}" for g in r["graphics"]]
    L += ["", "## Phụ đề", "", r["captions"] or "-", "", "## Màu", "", r["colour"] or "-", "", "## Âm thanh", "", r["sound"] or "-",
          "", "## Phong cách", ""] + [f"- **{k}:** {v}" for k, v in r["style"].items()]
    L += ["", "## Các bước làm lại", ""] + [f"{i}. {s}" for i, s in enumerate(r["steps"], 1)]
    L += ["", "## Kỹ thuật trong kit", ""] + [f"- {k['text']}" + (f" → {', '.join('`' + i + '`' for i in k['ids'])}" if k["ids"] else "") for k in r["kit"]]
    if r["gaps"]:
        L += ["", "## Kit chưa có (làm gần đúng hoặc thêm kỹ thuật theo references/adding-techniques.md)", ""] + [f"- {g}" for g in r["gaps"]]
    L += ["", "## Chưa kiểm chứng", ""] + [f"- {u}" for u in r["unverified"]] + [""]
    return "\n".join(L)


# ----------------------------------------------------------------------------- the library
def libraries(given: list[Path] | None) -> list[Path]:
    if given:
        return given
    env = os.environ.get("SVK_RECIPES")
    if env:
        return [Path(p) for p in env.split(os.pathsep) if p]
    data = svk_data()
    return sorted(p.parent for p in data.glob("jobs/*/recipes/recipes.json")) if data else []


def index_of(lib: Path) -> list[dict]:
    p = lib / "recipes.json"
    return [dict(e, library=str(lib)) for e in load_json(p)["recipes"]] if p.is_file() else []


def all_entries(libs: list[Path]) -> list[dict]:
    out = []
    for lib in libs:
        out += index_of(lib)
    return out


def find(key: str, libs: list[Path]) -> tuple[dict, Path]:
    entries = all_entries(libs)
    if not entries:
        sys.exit("no recipe library found: pass --library DIR, set SVK_RECIPES, or build one (recipe.py build ... --library DIR)")
    k = fold(key)
    hit = [e for e in entries if fold(e["id"]) == k or fold(e["folder"]) == k]
    if not hit:
        hit = [e for e in entries if all(w in fold(e["name"] + " " + e["folder"] + " " + e.get("client", "")) for w in k.split())]
    if len(hit) != 1:
        msg = "\n".join(f"  {e['id']:6} {e['name']}  ({e['library']})" for e in hit[:20]) or "  (none)"
        sys.exit(f"'{key}' matches {len(hit)} recipes:\n{msg}")
    folder = Path(hit[0]["library"]) / hit[0]["folder"]
    return load_json(folder / "recipe.json"), folder


def entry(r: dict, folder: str) -> dict:
    rs = r["measured"]["real_shots"]
    return {"id": r["id"], "folder": folder, "name": r["name"], "client": r["client"], "group": r["group"], "genre": r["genre"],
            "duration": r["format"]["duration"], "voice": r["voice"], "shots": rs.get("count", 0), "median_shot": rs.get("median"),
            "transitions_not_cut": r["measured"]["transitions_not_cut"], "texts": r["measured"]["text_events"], "gaps": len(r["gaps"]),
            "summary": short(r["summary"], 240)}


def cmd_build(a) -> int:
    cat = catalogue()
    lib = a.library[0] if a.library else None
    if lib is None:
        sys.exit("build needs --library DIR")
    lib.mkdir(parents=True, exist_ok=True)
    idx = {e["folder"]: {k: v for k, v in e.items() if k != "library"} for e in index_of(lib)}
    n = 0
    for p in a.analyses:
        src = p / "phan-tich.json" if p.is_dir() else p
        if not src.is_file():
            print(f"skip {p}: no phan-tich.json", file=sys.stderr)
            continue
        r = build_recipe(load_json(src), src, cat)
        folder = slug(f"{r['id']} {re.sub(ID_RE, '', r['name'])}")
        d = lib / folder
        d.mkdir(exist_ok=True)
        (d / "recipe.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "CONG-THUC.md").write_text(card_md(r), encoding="utf-8")
        if a.copy_analysis and src.resolve() != (d / "phan-tich.json").resolve():
            (d / "phan-tich.json").write_text(src.read_text(encoding="utf-8-sig"), encoding="utf-8")
        idx[folder] = entry(r, folder)
        n += 1
    rows = sorted(idx.values(), key=lambda e: e["id"])
    (lib / "recipes.json").write_text(json.dumps({"schema": SCHEMA, "recipes": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"built {n} recipe(s) into {lib} ({len(rows)} in its index)")
    return 0


def cmd_list(a) -> int:
    es = all_entries(libraries(a.library))
    words = fold(a.search or "").split()
    for e in es:
        blob = fold(" ".join(str(e.get(k, "")) for k in ("id", "name", "client", "group", "genre", "summary")))
        if (a.client and fold(a.client) not in fold(e["client"])) or (a.group and fold(a.group) not in fold(e["group"])) or not all(w in blob for w in words):
            continue
        print(f"{e['id']:6} {e['duration']:5.1f}s {e['shots']:3} shots {'voice' if e['voice'] else 'music'}  {short(e['client'], 18):18} {short(e['name'], 40):40} {short(e['genre'], 60)}")
    return 0


STOP = set("va cua cho la mot nhung cac voi trong video lam giong nhu the nay nay kieu".split())


def cmd_suggest(a) -> int:
    es = all_entries(libraries(a.library))
    q = [w for w in re.findall(r"[a-z0-9]+", fold(a.intent)) if w not in STOP and len(w) > 1]
    scored = []
    for e in es:
        strong = set(re.findall(r"[a-z0-9]+", fold(" ".join((e["genre"], e["name"], e["client"])))))
        weak = set(re.findall(r"[a-z0-9]+", fold(e["summary"])))
        s = sum(3 for w in q if w in strong) + sum(1 for w in q if w in weak)
        if a.duration:
            s += max(0.0, 2 - abs(e["duration"] - a.duration) / 10)
        if a.voice in ("yes", "no") and e["voice"] != (a.voice == "yes"):
            s -= 4
        scored.append((s, e))
    scored.sort(key=lambda x: -x[0])
    for s, e in scored[: a.top]:
        print(f"{s:5.1f}  {e['id']:6} {e['duration']:5.1f}s {'voice' if e['voice'] else 'music'}  {short(e['name'], 40):40} {short(e['genre'], 70)}")
    return 0


def cmd_show(a) -> int:
    r, folder = find(a.id, libraries(a.library))
    print(f"{folder / 'CONG-THUC.md'}\n")
    print((folder / "CONG-THUC.md").read_text(encoding="utf-8"))
    return 0


def cmd_shotlist(a) -> int:
    r, _ = find(a.id, libraries(a.library))
    k = (a.duration / r["format"]["duration"]) if a.duration else 1.0
    print(f"{r['id']} {r['name']}: {len(r['shots'])} shots, {r['format']['duration'] * k:.1f} s (scale {k:.2f})")
    for i, s in enumerate(r["shots"], 1):
        print(f"{i:3}. {s['start'] * k:6.2f}-{s['end'] * k:6.2f} ({(s['end'] - s['start']) * k:4.1f} s)  {short(s['size'], 40)} | {short(s['angle'], 40)} | "
              f"{short(s['camera_text'], 40)}\n      {short(s['description'] or s['content'], 200)}")
    return 0


# ----------------------------------------------------------------------------- plan
def camera_cell(cam: dict) -> str:
    mv = cam.get("move")
    if mv in ("push", "pull"):
        z = float(cam.get("zoom") or 1.12)
        a_, b_ = (1.0, z) if mv == "push" else (z, 1.0)
        return f"keys 0={a_:.2f} ; 1={b_:.2f} {cam['ease']}" if cam.get("ease") else f"{mv} {a_:.2f}>{b_:.2f}"
    if mv == "pan":
        return f"pan {cam.get('direction', 'right')} 8%"
    return "hold" if mv == "hold" else ""


def transition_plan_cell(e: dict | None) -> str:
    if not e:
        return "–"
    cell = e.get("kit") or "cut"
    if cell == "cut +flash" or cell == "cut":
        return cell
    d = e.get("direction") or ""
    if d and cell in ("slide", "wipe", "whip", "flip"):
        cell += f" {d}"
    fr = int(e.get("frames") or 0)
    return cell + (f" {fr}f" if 3 <= fr <= 45 else "")


def as_report(r: dict, bounds: list[tuple[float, float]]) -> dict:
    """The recipe's rhythm in the shape pacing_checker.py --reference reads (analyze_reference.py's report.json)."""
    lens = [e - s for s, e in bounds]
    shots = [{"start": s, "end": e, "length": round(e - s, 3), "enter": "start" if i == 0 else "hard-cut", "camera": {"quality": "unknown"}}
             for i, (s, e) in enumerate(bounds)]
    return {"video": f"recipe {r['id']} {r['name']}", "duration": round(bounds[-1][1], 3), "shots": shots,
            "shot_length": machine_stats(lens, bounds[-1][1]), "transitions": [], "flashes": [], "text_events": [], "text": {"available": False},
            "grade": {"nearest": [{"look": g} for g in r["measured"]["grades"]]}, "loudness": {"lufs": r["measured"]["lufs"]} if r["measured"]["lufs"] else None}


def cmd_plan(a) -> int:
    r, folder = find(a.id, libraries(a.library))
    dur = r["format"]["duration"]
    k = (a.duration / dur) if a.duration else 1.0
    words = R.load(a.words) if a.words else None
    shots = r["shots"]
    bounds = R.scene_bounds([{"start": s["start"], "end": s["end"]} for s in shots], k, words)
    total = bounds[-1][1]
    beats = [(b["start"] * k, b["end"] * k, b["role"]) for b in r["beats"]]

    def beat_at(t: float) -> str:
        return next((role for b0, b1, role in beats if b0 - 1e-6 <= t < b1), "")

    rows, notes = [], []
    for i, (s, (b0, b1)) in enumerate(zip(shots, bounds)):
        tr = transition_plan_cell(s["enter"]) if i else "–"
        e = s["enter"] or {}
        if i and not e.get("in_kit", True):
            notes.append(f"- scene {i + 1} ({R.fmt(b0)} s): the original enters with \"{short(e.get('label'), 80)}\", which the kit lacks: `{tr}` is the nearest")
        role = beat_at(b0)
        what = R.esc(short(f"{'[' + role + '] ' if role else ''}{s['size']}; {s['angle']}: {s['description'] or s['content']}", 220))
        rows.append(f"| {i + 1} | {R.fmt(b0)} | {R.fmt(b1)} | [CLIP] | [s] | {'HOOK' if b0 < 3 - 1e-6 else 'SHOT'} | {tr} | {camera_cell(s['camera'])} | | {what} |")

    events = [{"id": t["id"], "text": t["text"], "bbox": t["bbox"], "t_in": t["t_in"], "t_out": t["t_out"], "conf": 1.0, "precision": "frame",
               "motion_in": {"family": t["entry"]}, "style": t["style"]} for t in r["texts"]]
    cap_ids = R.is_caption_track(events)
    orows, onotes, unfilled = R.overlay_rows([e for e in events if e["id"] not in cap_ids], k, R.read_texts(a.texts), words, "textbox")
    band = R.caption_band([e for e in events if e["id"] in cap_ids], k)
    by_id = {t["id"]: t for t in r["texts"]}
    styles = [f"- {R.fmt(t['t_in'] * k)}-{R.fmt(t['t_out'] * k)} s: {short(t['style_text'], 120)}; {short(t['effect'], 140)}" for t in by_id.values()]

    rep = as_report(r, bounds)
    ref_path = a.out.parent / "reference.json"
    a.out.parent.mkdir(parents=True, exist_ok=True)
    ref_path.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    sl, m = rep["shot_length"], r["measured"]
    head = [f"# Edit Plan: {a.title or r['name']}", "", "**Playbook:** reference", f"**Platform:** {a.platform}",
            f"**Target runtime:** {total:.1f} s (the recipe runs {dur:.1f} s; every time is scaled by {k:.3f})",
            f"**Recipe:** {r['name'] if r['name'].startswith(r['id']) else r['id'] + ' ' + r['name']} ({folder / 'CONG-THUC.md'}): {sl['count']} shots, median {sl['median']} s, shortest {sl['shortest']} s",
            f"**Drive:** {'voice: cuts on pauses' if r['voice'] else 'music: cuts on beats'}",
            f"**Look:** {', '.join(m['grades']) or 'see the recipe card'} (indicative); colour of the original: {short(r['colour'], 200)}",
            f"**Sound of the original:** {m['lufs'] if m['lufs'] is not None else '?'} LUFS; {short(r['sound'], 200)}",
            "**Source footage:** (fill in)", "",
            "DRAFT written by scripts/recipe.py from a recipe: rhythm, transitions, camera and text slots are the original's; footage and words are yours.",
            f"Check with `pacing_checker.py {a.out.name} --reference {ref_path.name}`.", "", "---", "", "## Scenes", "",
            "| # | Start | End | Source | In | Type | Transition | Camera | Speed | Shot |", "|---|-------|-----|--------|----|------|------------|--------|-------|------|"]
    out = head + rows
    if notes:
        out += ["", "Notes on the scenes:"] + notes
    out += ["", "---", "", "## Overlays", "", "| # | Start | End | Component | Zone | Tone | Content |", "|---|-------|-----|-----------|------|------|---------|"]
    out += [f"| {i} | {x[0]:g} | {x[1]:g} | {x[2]} | – | – | {x[3]} |" for i, x in enumerate(orows, 1)]
    if onotes:
        out += ["", "Notes on the overlays:"] + [f"- {n}" for n in onotes]
    if unfilled:
        out += ["", "Slots without text (the original shows text here; write yours with --texts, or add a `textbox` row):"] + [f"- {u}" for u in unfilled]
    if styles:
        out += ["", "How the original's text looks and enters (pick the kit's font, title style and text effect to match):"] + styles
    if band:
        out += ["", "---", "", "## Caption bands", "", "| Start | End | Top | Size | Highlight |", "|-------|-----|-----|------|-----------|", band]
    out += ["", "Captions of the original: " + short(r["captions"], 400)]
    if r["graphics"]:
        out += ["", "Graphics of the original (stickers, logos, frames: add what the kit has, note the rest):"] + [f"- {short(g, 200)}" for g in r["graphics"]]
    if r["gaps"]:
        out += ["", "The kit lacks (make it close, or add the technique: references/adding-techniques.md):"] + [f"- {short(g, 200)}" for g in r["gaps"]]
    out += ["", "## Pacing check result", "", "```", "```", ""]
    a.out.write_text("\n".join(out), encoding="utf-8", newline="\n")
    print(f"wrote {a.out}: {len(rows)} scenes, {len(orows)} overlay rows, {len(unfilled)} slot(s) without text, {total:.1f} s; {ref_path}")
    print(f"next: fill [CLIP]/[s], pacing_checker.py {a.out} --reference {ref_path}")
    return 0


# ----------------------------------------------------------------------------- compare
def cmd_compare(a) -> int:
    r, _ = find(a.id, libraries(a.library))
    mine = load_json(a.report)
    m, sl = r["measured"], mine.get("shot_length") or {}
    ms = m["machine_shots"]
    k = mine["duration"] / m["duration"] if a.scale and m["duration"] else 1.0
    g = (mine.get("grade") or {}).get("global") or {}
    runs = [t for t in mine.get("transitions", []) if t.get("kind") == "run" and t.get("family") not in ("content-motion", "hard-cut")]
    text_ok = (mine.get("text") or {}).get("available")
    rows = [  # name, original, remake, tolerance (a difference this big scores 0), relative?
        ("duration (s)", m["duration"] * k, mine["duration"], 0.25, True),
        ("shots (machine count)", ms.get("count"), sl.get("count"), 0.4, True),
        ("median shot (s, machine)", (ms.get("median") or 0) * k or None, sl.get("median"), 0.4, True),
        ("shortest shot (s, machine)", (ms.get("shortest") or 0) * k or None, sl.get("shortest"), 0.6, True),
        ("changes per minute (machine)", ms.get("cuts_per_minute"), sl.get("cuts_per_minute"), 0.4, True),
        ("transitions with an effect", m["transitions_not_cut"], len(runs), 0.6, True),
        ("LUFS", m["lufs"], (mine.get("loudness") or {}).get("lufs"), 6.0, False),
        ("warmth b*", m["warmth_b"], g.get("warmth_b"), 8.0, False),
        ("chroma", m["chroma"], g.get("chroma"), 10.0, False),
        ("text events", m["text_events"] if text_ok else None, len(mine.get("text_events") or []) if text_ok else None, 0.5, True)]
    md = [f"# {r['id']} {r['name']}: original vs remake", "", f"Remake report: `{a.report}`. Measurements only: the look, the footage and the sound "
          "are for eyes and ears. Machine counts are compared with machine counts (the analyser splits shots more than a person does).", "",
          "| measure | original | remake | difference | score |", "|---|---|---|---|---|"]
    scores = []
    for name, o, me, tol, rel in rows:
        if o is None or me is None:
            md.append(f"| {name} | {o if o is not None else '?'} | {me if me is not None else '?'} | n/a | – |")
            continue
        d = me - o
        x = abs(d) / (abs(o) + 1e-6) if rel else abs(d)
        sc = round(100 * max(0.0, 1 - x / tol))
        scores.append(sc)
        md.append(f"| {name} | {round(o, 2)} | {round(me, 2)} | {d:+.2f} | {sc} |")
    total = round(sum(scores) / len(scores)) if scores else None
    md += ["", f"**Score of the measured parts: {total if total is not None else '?'}/100** over {len(scores)} measures "
           "(100 = the same numbers; it says nothing about whether it looks or sounds the same)."]
    md.append("Transitions: the original's were counted by a person, the remake's by the analyser (which also counts fast movement): "
              "read the remake's report.md transition table before acting on that row.")
    if not text_ok:
        md.append("Text was not compared: the remake was analysed without OCR.")
    out = a.out or a.report.parent / f"compare-{r['id']}.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[4:]))
    print(f"wrote {out}")
    return 0


def cmd_check(a) -> int:
    cat = catalogue()
    libs = libraries(a.library)
    bad, n = [], 0
    for lib in libs:
        for e in index_of(lib):
            p = Path(lib) / e["folder"] / "recipe.json"
            try:
                r = load_json(p)
            except Exception as ex:   # noqa: BLE001
                bad.append(f"{p}: {ex}")
                continue
            n += 1
            if r.get("schema") != SCHEMA or not r.get("shots"):
                bad.append(f"{p}: schema {r.get('schema')} or no shots")
            for t in r.get("transitions", []):
                base = t["kit"].split()[0]
                if base not in cat:
                    bad.append(f"{p}: transition `{base}` is not in the catalogue")
            if not (Path(lib) / e["folder"] / "CONG-THUC.md").is_file():
                bad.append(f"{p.parent}: no CONG-THUC.md")
    print("\n".join(bad) if bad else f"{n} recipe(s) in {len(libs)} librar{'y' if len(libs) == 1 else 'ies'}: all load, every transition is in the catalogue")
    return 1 if bad else 0


def main() -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--library", type=Path, action="append", help="a recipe library folder (repeatable)")
    ap = argparse.ArgumentParser(description="A library of edit recipes, one per analysed video.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    _add = sub.add_parser
    sub.add_parser = lambda name, **kw: _add(name, parents=[common], **kw)   # every command takes --library
    b = sub.add_parser("build")
    b.add_argument("analyses", type=Path, nargs="+")
    b.add_argument("--no-copy", dest="copy_analysis", action="store_false", help="do not keep a copy of phan-tich.json in the recipe folder")
    li = sub.add_parser("list")
    li.add_argument("--client")
    li.add_argument("--group")
    li.add_argument("--search")
    su = sub.add_parser("suggest")
    su.add_argument("--intent", required=True)
    su.add_argument("--duration", type=float)
    su.add_argument("--voice", choices=["yes", "no", "any"], default="any")
    su.add_argument("--top", type=int, default=5)
    for name in ("show", "shotlist"):
        p = sub.add_parser(name)
        p.add_argument("id")
        if name == "shotlist":
            p.add_argument("--duration", type=float)
    pl = sub.add_parser("plan")
    pl.add_argument("id")
    pl.add_argument("--out", type=Path, required=True)
    pl.add_argument("--duration", type=float)
    pl.add_argument("--texts", type=Path)
    pl.add_argument("--words", type=Path)
    pl.add_argument("--title")
    pl.add_argument("--platform", default="tiktok")
    co = sub.add_parser("compare")
    co.add_argument("id")
    co.add_argument("report", type=Path)
    co.add_argument("--out", type=Path)
    co.add_argument("--scale", action="store_true", help="the remake is meant to be longer or shorter: scale the original's times to its length")
    sub.add_parser("check")
    a = ap.parse_args()
    return {"build": cmd_build, "list": cmd_list, "suggest": cmd_suggest, "show": cmd_show, "shotlist": cmd_shotlist,
            "plan": cmd_plan, "compare": cmd_compare, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
