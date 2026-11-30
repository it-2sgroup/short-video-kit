#!/usr/bin/env python3
"""Captions for ANY finished video (made in CapCut, Premiere, by a phone): an .ass file in the kit's caption layout and, if asked,
a copy of the video with them burned in. The words and their times come from align_captions.py (script spelling, Whisper timing).

    python scripts/align_captions.py VIDEO --script script.txt --out captions.srt --words-out words.json   # first
    python scripts/burn_captions.py VIDEO --srt captions.srt --words words.json --out VIDEO_sub.mp4 [--style karaoke|plain]
    python scripts/burn_captions.py VIDEO --srt captions.srt --ass-only --out captions.ass                 # no video written

Layout (the kit's viewer-first rule, references/captions-and-text.md): whole phrases from the SRT, never one word at a time; at most two
lines; the block's foot at y = 1340 of 1920 (scaled to the video's height), 58 px at 1080 wide (scaled), white with a dark outline;
`karaoke` (default) colours the word being spoken (--hl, default yellow) from the word times, `plain` shows the phrase only.
Font: --font (default Arial, which has every Vietnamese mark on Windows and macOS); libass looks it up in the system fonts.
The picture is re-encoded (x264 CRF 18), the sound copied. Needs ffmpeg built with libass (doctor.py checks the `ass` filter).
CapCut imports the .srt itself (its own caption styles); the .ass is for burning in or for players that read it.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

FOOT, SIZE, MARGIN_X = 1340 / 1920, 58 / 1080, 0.08


def probe(video: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_side_data=rotation", "-of", "json", str(video)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"cannot read {video}")
    s = json.loads(r.stdout)["streams"][0]
    w, h = int(s["width"]), int(s["height"])
    if any(abs(int(float(d.get("rotation", 0)))) % 180 == 90 for d in s.get("side_data_list", [])):
        w, h = h, w
    return w, h


def read_srt(path: Path) -> list[tuple[float, float, str]]:
    def t(x: str) -> float:
        h, m, s = x.replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)
    out = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        lines = block.strip().splitlines()
        i = next((k for k, l in enumerate(lines) if "-->" in l), None)
        if i is None:
            continue
        a, b = (x.strip() for x in lines[i].split("-->"))
        out.append((t(a), t(b), " ".join(l.strip() for l in lines[i + 1:] if l.strip())))
    return out


def ass_time(sec: float) -> str:
    cs = max(0, round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_colour(hexrgb: str) -> str:
    h = hexrgb.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def two_lines(words: list[str], size: int, width: int) -> list[str]:
    """Break a phrase into at most two balanced lines when it is wider than the frame (0.55 em per character, a rough width)."""
    text = " ".join(words)
    if len(text) * size * 0.55 <= width or len(words) < 2:
        return [text]
    best = min(range(1, len(words)), key=lambda k: abs(len(" ".join(words[:k])) - len(" ".join(words[k:]))))
    return [" ".join(words[:best]), " ".join(words[best:])]


def build_ass(groups, words, w: int, h: int, style: str, font: str, hl: str) -> tuple[str, int]:
    size = round(SIZE * w)
    margin_v = round(h - FOOT * h)
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Cap,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,-1,0,0,0,100,100,0,0,1,{max(2, round(size * 0.09))},"
            f"{max(1, round(size * 0.04))},2,{round(MARGIN_X * w)},{round(MARGIN_X * w)},{margin_v},1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    events, n, pos = [], 0, 0
    # the SRT's phrases are the word list cut in order: when the counts agree, walk it; after a hand edit, use the time window
    in_order = bool(words) and sum(len(g[2].split()) for g in groups) == len(words)
    for gs, ge, text in groups:
        gw = text.split()
        lines = two_lines(gw, size, round(w * (1 - 2 * MARGIN_X)))
        breaks = {len(lines[0].split())} if len(lines) == 2 else set()
        if in_order:
            inside, pos = words[pos:pos + len(gw)], pos + len(gw)
        else:
            inside = [x for x in words if gs - 0.05 <= x["start"] < ge]
        times = [max(gs, x["start"]) for x in inside] if len(inside) == len(gw) else []
        if style == "plain" or not times:
            events.append((gs, ge, "\\N".join(esc(l) for l in lines)))
            n += 1
            continue
        edges = [gs] + times[1:] + [ge]
        for k in range(len(gw)):
            if edges[k + 1] <= edges[k]:
                continue
            parts = []
            for i, word in enumerate(gw):
                if i in breaks:
                    parts.append("\\N")
                elif i:
                    parts.append(" ")
                parts.append(f"{{\\c{ass_colour(hl)}}}{esc(word)}{{\\c&H00FFFFFF}}" if i == k else esc(word))
            events.append((edges[k], edges[k + 1], "".join(parts)))
        n += 1
    body = "".join(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{t}\n" for a, b, t in events)
    return head + body, n


def main() -> int:
    ap = argparse.ArgumentParser(description="Burn the kit's captions into any video (or write the .ass only).")
    ap.add_argument("video", type=Path)
    ap.add_argument("--srt", type=Path, required=True, help="the phrases (align_captions.py --out)")
    ap.add_argument("--words", type=Path, help="word times (align_captions.py --words-out): needed for karaoke")
    ap.add_argument("--out", type=Path, required=True, help=".mp4 (burned copy) or, with --ass-only, the .ass")
    ap.add_argument("--style", choices=["karaoke", "plain"], default="karaoke")
    ap.add_argument("--font", default="Arial")
    ap.add_argument("--hl", default="#FFD400", help="colour of the spoken word (karaoke)")
    ap.add_argument("--ass-only", action="store_true", help="write the .ass, no video")
    a = ap.parse_args()
    w, h = probe(a.video)
    groups = read_srt(a.srt)
    if not groups:
        sys.exit(f"no captions in {a.srt}")
    words = json.loads(a.words.read_text(encoding="utf-8")) if a.words else []
    if words and isinstance(words, dict):
        words = words.get("words", [])
    ass, n = build_ass(groups, words, w, h, a.style if words else "plain", a.font, a.hl)
    if a.style == "karaoke" and not words:
        print("  ! no --words: plain phrases (karaoke needs the word times)")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.ass_only:
        a.out.write_text(ass, encoding="utf-8")
        print(f"wrote {a.out}: {n} phrases, {w}x{h}")
        return 0
    if a.out.resolve() == a.video.resolve():
        sys.exit("--out must be a new file")
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "c.ass").write_text(ass, encoding="utf-8")
        # run inside the temp folder: the ass filter's path argument then needs no Windows drive-letter escaping
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(a.video.resolve()), "-vf", "ass=c.ass", "-map", "0:v:0", "-map", "0:a?",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
                            "-movflags", "+faststart", str(a.out.resolve())], cwd=tmp, capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr[-800:])
        a.out.with_suffix(".ass").write_text(ass, encoding="utf-8")
    print(f"wrote {a.out} and {a.out.with_suffix('.ass').name}: {n} phrases burned in ({a.style}), {w}x{h}. Look at it: "
          f"contact_sheet.py {a.out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
