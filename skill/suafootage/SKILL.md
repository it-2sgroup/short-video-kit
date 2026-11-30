---
name: suafootage
description: Correct raw footage clip by clip for an editor - HDR tone-mapping, white balance from neutral pixels, exposure, denoise when measured as noisy, stabilisation when measured as shaky, optional levelling and lens fix, one gentle grade - keeping each clip's own shape, size, frame rate, name and sound, with a before/after sheet and a log of what was done to each clip. Use when the user types /suafootage, or asks to fix, correct, stabilise, denoise, colour-correct or grade raw clips ("sửa footage", "chỉnh màu", "cân màu", "chống rung", "khử nhiễu", "footage tối quá") before editing.
argument-hint: "<thư mục footage hoặc một clip> [thư mục kết quả] [ghi chú: màu ấm, giữ nguyên màu, clip X bị nghiêng...]"
---

# /suafootage: correct raw clips for the editor

Arguments: `$ARGUMENTS` = a folder of clips (or one clip), optionally the output folder and notes. Reply in **Vietnamese**.
Tool: `scripts/prepare_footage.py --keep` in the `short-video-editing` skill (repo `skill/short-video-editing/`, installed
`~/.claude/skills/short-video-editing/`); every step, threshold and pitfall is in `references/image-processing.md`. `--keep` writes clips
for an editor (own shape, size, frame rate, name, sound AAC 320k); without it the script makes 9:16 render proxies for the kit's own
renderer, which is not this command. Run Python with `python -X utf8` on Windows.

## Defaults (do not ask)

| Decision | Default |
|---|---|
| Output | `<source>-dasua` beside the source folder; the originals are never touched; the output folder must differ from the source |
| Correction | per clip (`natural` grade: correction only, a light look) |
| Same scene, several clips (an interview with two cameras, a BEFORE and an AFTER) | `--playbook product-demo` = one shared white balance and exposure for all of them; say so |
| A look asked for ("ấm", "điện ảnh", "trong trẻo") | `--grade` from `assets/grades.json` (`warm-food`, `cinematic-fade`, `bright-interior`, `soft-skin`...), `--grade-strength 0.5` first |
| "giữ nguyên màu" (keep the colour) | `--no-correct` (tone-mapping only) or `--fix "CLIP:wb=off,exposure=off"` |

## Steps

1. `doctor.py`: ffmpeg with `vidstab`, `zscale`, `haldclut`, `hqdn3d`; free disk (a corrected 4K clip is about the size of the original).
   4K: one job at a time (two together ran out of 14 GB of memory).
2. Measure: `inspect_footage.py SRC --measure --json <work>/analysis.json` and `contact_sheet.py SRC --out <work>/before.png`; **look**.
   Note per clip what the measurement recommends (white balance, exposure, denoise, stabilise, tone-map).
3. Run: `prepare_footage.py SRC OUT --keep --analysis <work>/analysis.json [--grade G] [--fix "CLIP_A:rotate=-1.5,stabilize=on"]`.
   `--fix` keys: `rotate=deg`, `lens=k1:k2`, `stabilize=on|off`, `denoise=on|off`, `wb=off`, `exposure=off`.
4. **Look**: `contact_sheet.py OUT --out <work>/after.png`, and for 2-3 clips one frame before and after side by side
   (`ffmpeg -ss 3 -i SRC/C.MP4 -ss 3 -i OUT/C.mp4 -filter_complex "[0:v]scale=360:-2[a];[1:v]scale=360:-2[b];[a][b]hstack" -frames:v 1 cmp.png`).
   Check: skin not grey or orange (`skin_check.py` if in doubt), no stabilisation wobble at the edges, no clipped highlights. A clip made
   worse: `--fix` it off and run with `--force` for that clip.
5. Report (Vietnamese, short): per clip what was done (`OUT/corrections.json`), the before/after sheets, clips left untouched and why,
   time taken; and what was not verified: colour judged on a laptop screen, not a calibrated one; nobody watched every clip in full.

## Limits

- It does not reframe, cut or change speed (that is the edit); it does not match one clip's colour to another clip by eye: `shared`
  correction gives clips the same correction, not the same look.
- Stabilisation crops a little (optimal zoom); a clip that walks or runs may still wobble. Lens correction only by `--fix`.
