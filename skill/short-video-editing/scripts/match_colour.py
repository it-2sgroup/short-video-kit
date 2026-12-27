#!/usr/bin/env python3
"""Match the colour of clips to one reference clip (two cameras, two days, two rooms): a LUT per clip, and matched copies.

    python scripts/match_colour.py CLIPS --ref CLIP_A [--match frame|skin] [--out DIR] [--strength 0.8] [--region x,y,w,h] [--lut-only]

CLIPS is a folder of clips (or several files); --ref is the clip the others must look like (a path, or a file name in CLIPS).
Per clip, out of DIR (default `<CLIPS>-khopmau`):
  luts/<clip>.cube   a 33-point 3D LUT: load it in CapCut (Adjust > LUT > import), Premiere, DaVinci; nothing is re-encoded
  <clip>.mp4         the clip through the same LUT, its own size, frame rate, name and sound (not with --lut-only)
  compare.png        per clip: the reference | before | after, the same moment
  match.json         the measurements: colour distance to the reference (Lab, delta E of the means) before and after

How (Reinhard colour transfer, in CIE Lab, D65): 12 frames of each clip (256 px wide; HDR tone-mapped first) give the mean and
spread of L, a and b over the pixels that are neither clipped nor black; each clip's L, a, b are moved to the reference's mean and
spread. The spread ratio is held to 0.75-1.33 (L) and 0.7-1.4 (a, b), so a flat clip is not stretched into noise; --strength
blends the result with the original (1 = full match). --region measures only part of the frame (fractions of the width and height,
e.g. the face or the product in every clip), for clips whose backgrounds differ but whose subject is the same.
--match skin (people talking in different places): only skin-coloured pixels are measured (YCbCr box Cb 77-127, Cr 133-173, not too
dark or bright) and the clip is only SHIFTED in L, a, b towards the reference's skin (no change of spread), so a white sky or a
dark room in one clip does not drag the other. Tried on two presenters, one outdoors under a white sky, one indoors: the whole-frame
match warmed and darkened the indoor clip without making them alike (looked at); the skin match brought the skin closer (delta E
of the skin 18.1 -> 6.5 at strength 0.8) and left the room alone. Under 1 % skin: it stops.
The LUT acts on the whole picture: it matches overall colour and contrast, not a specific object's colour, and it cannot make two
lights of different colour in one frame agree. Look at compare.png; a clip made worse: lower --strength or use --region.
Needs numpy (the kit's venv) and ffmpeg with haldclut (and zscale for HDR).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _venv import ensure_venv  # noqa: E402

ensure_venv("numpy")
import numpy as np  # noqa: E402

import hardware  # noqa: E402
import inspect_footage as insp  # noqa: E402

VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv", ".mts", ".mxf"}
FRAMES, WIDTH = 12, 256
CLAMP_L, CLAMP_AB = (0.75, 1.33), (0.7, 1.4)
WHITE = np.array([0.95047, 1.0, 1.08883])


# ------------------------------------------------------------------ colour maths (sRGB <-> CIE Lab, D65)
def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / WHITE
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def lab_to_srgb(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1)
    xyz = np.where(f ** 3 > 216 / 24389, f ** 3, (116 * f - 16) / (24389 / 27)) * WHITE
    m = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560], [0.0556434, -0.2040259, 1.0572252]])
    c = np.clip(xyz @ m.T, 0, 1)
    return np.clip(np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055), 0, 1)


# ------------------------------------------------------------------ measuring
def skin(px: np.ndarray) -> np.ndarray:
    """Skin-coloured pixels (0-255 RGB in, mask out): the usual YCbCr box, any skin tone, not too dark or bright."""
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return (cb > 77) & (cb < 127) & (cr > 133) & (cr < 173) & (y > 40) & (y < 235)


def frames(clip: Path, info: dict, region: tuple | None, only_skin: bool = False) -> np.ndarray:
    """RGB pixels (0-1) of FRAMES moments, neither clipped nor black (and only skin with only_skin)."""
    w = WIDTH
    h = round(w * info["height"] / info["width"] / 2) * 2
    pre = (insp.TONEMAP + "," if info.get("hdr") else "") + f"scale={w}:{h}"
    dur = info["duration_s"]
    out = []
    for k in range(FRAMES):
        t = dur * (k + 0.5) / FRAMES
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(clip), "-frames:v", "1", "-vf", pre,
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        if r.returncode or len(r.stdout) != w * h * 3:
            continue
        f = np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)
        if region:
            x, y, rw, rh = region
            f = f[int(y * h):int((y + rh) * h), int(x * w):int((x + rw) * w)]
        out.append(f.reshape(-1, 3))
    if not out:
        sys.exit(f"could not read frames of {clip}")
    px = np.concatenate(out).astype(np.float64)
    keep = (px.max(1) < 250) & (px.max(1) > 6)
    if only_skin:
        share = float(skin(px[keep]).mean()) if keep.any() else 0.0
        if share < 0.01:
            sys.exit(f"{clip.name}: {share:.1%} of the picture is skin-coloured: use --match frame (or --region)")
        keep &= skin(px)
    return px[keep] / 255.0


def stats(lab: np.ndarray) -> dict:
    return {"mean": lab.mean(0), "std": lab.std(0) + 1e-6}


def transfer(src: dict, ref: dict, strength: float, shift_only: bool = False):
    lo = np.array([CLAMP_L[0], CLAMP_AB[0], CLAMP_AB[0]])
    hi = np.array([CLAMP_L[1], CLAMP_AB[1], CLAMP_AB[1]])
    ratio = np.ones(3) if shift_only else np.clip(ref["std"] / src["std"], lo, hi)

    def f(lab: np.ndarray) -> np.ndarray:
        matched = (lab - src["mean"]) * ratio + ref["mean"]
        return lab + strength * (matched - lab)
    return f, ratio


def delta_e(a: dict, b: dict) -> float:
    return float(np.sqrt(((a["mean"] - b["mean"]) ** 2).sum()))


# ------------------------------------------------------------------ LUTs
def hald(fn, level: int = 8) -> bytes:
    """A Hald CLUT image (level 8: 64 steps per channel, 512x512) of the transform, 16 bits per channel, for ffmpeg haldclut."""
    n = level * level
    idx = np.arange(n ** 3)
    rgb = np.stack([idx % n, idx // n % n, idx // (n * n)], -1) / (n - 1)
    out = lab_to_srgb(fn(srgb_to_lab(rgb)))
    return np.round(out * 65535).astype("<u2").tobytes()


def cube(fn, title: str, size: int = 33) -> str:
    g = np.linspace(0, 1, size)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # red changes fastest, as .cube requires
    rgb = np.stack([r, gg, b], -1).reshape(-1, 3)
    out = lab_to_srgb(fn(srgb_to_lab(rgb)))
    head = f'TITLE "{title}"\nLUT_3D_SIZE {size}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n'
    return head + "".join(f"{x:.6f} {y:.6f} {z:.6f}\n" for x, y, z in out)


def run(cmd: list[str], cwd: str | None = None) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if r.returncode:
        sys.exit(f"ffmpeg failed:\n{' '.join(cmd)}\n{r.stderr[-800:]}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Match clips' colour to a reference clip: a .cube LUT per clip and matched copies.")
    ap.add_argument("clips", nargs="+", type=Path, help="a folder of clips, or clip files")
    ap.add_argument("--ref", required=True, help="the reference clip: a path, or a file name among the clips")
    ap.add_argument("--out", type=Path, help="output folder (default: <first folder>-khopmau)")
    ap.add_argument("--match", choices=["frame", "skin"], default="frame",
                    help="frame: the whole picture's colour and contrast (same scene, other camera); skin: the people's skin only, "
                         "a shift (different places, people talking)")
    ap.add_argument("--strength", type=float, default=0.8, help="0..1, 1 = the full match (default 0.8)")
    ap.add_argument("--region", help="x,y,w,h fractions of the frame to measure (e.g. 0.3,0.2,0.4,0.4 for the middle)")
    ap.add_argument("--lut-only", action="store_true", help="write the LUTs and compare.png, no video")
    ap.add_argument("--force", action="store_true", help="re-encode clips that already exist")
    a = ap.parse_args()

    files = []
    for c in a.clips:
        files += sorted(p for p in c.rglob("*") if p.suffix.lower() in VIDEO_EXT) if c.is_dir() else [c]
    ref = Path(a.ref) if Path(a.ref).is_file() else next((p for p in files if p.name.lower() == a.ref.lower()
                                                           or p.stem.lower() == Path(a.ref).stem.lower()), None)
    if not ref:
        sys.exit(f"reference {a.ref!r} not found among the clips")
    others = [p for p in files if p.resolve() != ref.resolve()]
    if not others:
        sys.exit("no clip to match besides the reference")
    first = a.clips[0] if a.clips[0].is_dir() else a.clips[0].parent
    out = a.out or first.parent / f"{first.name}-khopmau"
    if any(p.parent.resolve() == out.resolve() for p in files):
        sys.exit("--out must not be the clips' own folder (matched clips keep their names)")
    region = tuple(float(x) for x in a.region.split(",")) if a.region else None
    if region and (len(region) != 4 or not all(0 <= v <= 1 for v in region)):
        sys.exit("--region is x,y,w,h, each 0..1")
    s = min(1.0, max(0.0, a.strength))
    (out / "luts").mkdir(parents=True, exist_ok=True)

    info = {p: insp.probe(p) for p in [ref] + others}
    for p, i in info.items():
        if "error" in i:
            sys.exit(f"cannot read {p}: {i['error']}")
    print(f"reference {ref.name}: measuring {FRAMES} frames" + (f" in region {a.region}" if region else ""))
    sk = a.match == "skin"
    ref_lab = srgb_to_lab(frames(ref, info[ref], region, sk))
    rs = stats(ref_lab)
    report = {"reference": str(ref), "match": a.match, "strength": s, "region": region, "clips": {}}
    for n, p in enumerate(others, 1):
        lab = srgb_to_lab(frames(p, info[p], region, sk))
        st = stats(lab)
        fn, ratio = transfer(st, rs, s, sk)
        after = stats(fn(lab))
        before_de, after_de = delta_e(st, rs), delta_e(after, rs)
        (out / "luts" / f"{p.stem}.cube").write_text(cube(fn, f"{p.stem} to {ref.stem}"), encoding="utf-8")
        report["clips"][p.name] = {"deltaE_before": round(before_de, 2), "deltaE_after": round(after_de, 2),
                                   "L_a_b_mean_before": [round(x, 2) for x in st["mean"]],
                                   "spread_ratio": [round(x, 3) for x in ratio], "lut": f"luts/{p.stem}.cube"}
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "hald.raw"
            raw.write_bytes(hald(fn))
            run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", "512x512", "-i", "hald.raw", "hald.png"], cwd=tmp)
            pre = insp.TONEMAP + "," if info[p].get("hdr") else ""
            if not a.lut_only:
                dst = out / f"{p.stem}.mp4"
                if not dst.exists() or a.force:
                    part = Path(tmp) / dst.name
                    hardware.encode(lambda enc: run(["ffmpeg", "-v", "error", "-y", "-i", str(p.resolve()), "-i", "hald.png", "-filter_complex",
                                                     f"[0:v]{pre}format=rgb24[v];[v][1:v]haldclut=interp=tetrahedral,format=yuv420p[o]", "-map", "[o]",
                                                     "-map", "0:a:0?", *enc, "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", str(part)], cwd=tmp), crf=17)
                    shutil.move(str(part), str(dst))
                # measured on the encoded file, the same way as the reference (the predicted value ignores gamut clipping)
                after_de = delta_e(stats(srgb_to_lab(frames(dst, {**info[p], "hdr": False}, region, sk))), rs)
                report["clips"][p.name]["deltaE_after"] = round(after_de, 2)
                report["clips"][p.name]["after_measured_on"] = dst.name
            # one row of the comparison: the reference, this clip before, and after, at the middle of each
            row = Path(tmp) / "row.png"
            tr, tp = info[ref]["duration_s"] / 2, info[p]["duration_s"] / 2
            pre_r = insp.TONEMAP + "," if info[ref].get("hdr") else ""
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tr:.2f}", "-i", str(ref.resolve()), "-ss", f"{tp:.2f}", "-i", str(p.resolve()),
                 "-i", "hald.png", "-filter_complex",
                 f"[0:v]{pre_r}scale=-2:480,format=rgb24[r];[1:v]{pre}scale=-2:480,format=rgb24,split[b][c];"
                 f"[c][2:v]haldclut=interp=tetrahedral[d];[r][b][d]hstack=3", "-frames:v", "1", str(row)], cwd=tmp)
            shutil.move(str(row), str(out / f".row{n:03d}.png"))
        how = "measured on the matched clip" if not a.lut_only else "predicted"
        print(f"  {p.name}: colour distance to the reference {before_de:.1f} -> {after_de:.1f} (delta E of the Lab means, {how})")
    rowfiles = sorted(out.glob(".row*.png"))
    if len(rowfiles) == 1:
        rowfiles[0].replace(out / "compare.png")
    else:
        ins = sum((["-i", str(f)] for f in rowfiles), [])
        run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex",
             "".join(f"[{i}:v]scale=1440:-2[s{i}];" for i in range(len(rowfiles))) +
             "".join(f"[s{i}]" for i in range(len(rowfiles))) + f"vstack={len(rowfiles)}", "-frames:v", "1", str(out / "compare.png")])
        for f in rowfiles:
            f.unlink()
    (out / "match.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out}: {len(others)} LUT(s) in luts/" + ("" if a.lut_only else f", {len(others)} matched clip(s)") +
          ", compare.png (reference | before | after): LOOK at it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
