---
name: khopmau
description: Match the colour of clips shot on different cameras, days or places to one reference clip - a .cube LUT per clip that CapCut, Premiere and DaVinci load (nothing re-encoded) and matched copies of the clips - measuring either the whole picture (same scene, another camera) or only the people's skin (presenters in different places), with a reference | before | after sheet and the colour distance before and after, measured on the result. Use when the user types /khopmau, or asks to match colours between clips or cameras ("khớp màu", "đồng bộ màu", "màu hai máy lệch nhau", "cho màu giống clip này").
argument-hint: "<thư mục clip> [clip chuẩn] [ghi chú: chỉ cần LUT, khớp theo da, cùng một cảnh...]"
---

# /khopmau: match clips' colour to a reference clip

Arguments: `$ARGUMENTS` = a folder of clips (or files), optionally the reference clip and notes. Reply in **Vietnamese**.
Tool: `scripts/match_colour.py` in the `short-video-editing` skill (repo `skill/short-video-editing/`, installed
`~/.claude/skills/short-video-editing/`); the method and its limits are in `references/image-processing.md` ("Matching clips to each
other"). Run Python with `python -X utf8` on Windows. Out: `<folder>-khopmau/` (`luts/<clip>.cube`, matched `<clip>.mp4`,
`compare.png`, `match.json`); the originals are never touched.

## Defaults (do not ask)

| Decision | Default |
|---|---|
| Reference | the clip the user names; none named: make a contact sheet (`contact_sheet.py`), pick the best-exposed, most neutral clip of the main camera, say which and why |
| What to match | `--match frame` when the clips show the same scene (two cameras on one set, a day and a re-shoot of it); `--match skin` when people talk in different places or lights (the backgrounds would mislead a whole-frame match) |
| Strength | 0.8 (a full match can look forced); 1 when the user asks for "giống hệt" (identical) |
| Output | LUTs + matched clips; "chỉ cần LUT" (only the LUTs) → `--lut-only`, for an editor who applies them in CapCut |
| Raw clips also need correcting | `/suafootage` first (white balance, exposure, noise), then match the corrected clips |

## Steps

1. `doctor.py` (numpy in the venv, ffmpeg with `haldclut`; `zscale` for HDR). 4K: matched copies take time; one job at a time.
2. `contact_sheet.py CLIPS --out <work>/clips.png` and **look**: are they the same scene (frame) or the same people in different places
   (skin)? Clips that are a different scene entirely (product B-roll beside a talking head) are not matched to the speaker: leave them
   out, or give them their own reference.
3. `match_colour.py CLIPS --ref <clip> --match frame|skin [--strength 0.8] [--region x,y,w,h] [--lut-only]`. `--region` measures
   only part of the frame in every clip (the product on a table in the same place, the speaker's face when it does not move).
4. **Look at `compare.png`** (reference | before | after, the same moment): skin natural, whites not tinted, nothing crushed. A clip made
   worse: lower `--strength`, try the other `--match`, or leave that clip out. Read `match.json`: the colour distance (delta E of the
   Lab means) before and after, measured on the matched clip (a LUT-only run gives the predicted value).
5. Report (Vietnamese, short): reference and why; frame or skin and why; per clip the distance before -> after; files written; how to use
   a LUT in CapCut (Điều chỉnh / Adjust > LUT > Nhập / Import the `.cube`, on that clip) [not verified in CapCut: say so]; what was not
   verified (colour judged on a laptop screen; nobody watched every clip in full).

## Limits

- A LUT moves every pixel the same way: it matches overall colour and contrast (or the skin), not each object; two lights of different
  colour in one frame (a window and a lamp) stay different.
- It cannot add detail to blown highlights or crushed shadows, and a match between a very dark and a very bright clip adds noise.
