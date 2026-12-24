---
name: phantich
description: Take apart a sample or reference video ("make it like this one") - every cut and shot length, transitions by family, camera moves, speed ramps, flashes, on-screen text, grade and palette, loudness, sound spectrograms - and explain in Vietnamese how it is built and how the kit would remake it (techniques by name, what is missing). Measures, then looks at the evidence frames before naming anything. Use when the user types /phantich, or asks to analyse, break down or study a video ("phân tích video", "video này dựng thế nào", "học nhịp cắt", "làm giống video này").
argument-hint: "<video mẫu> [video của mình để so sánh] [ghi chú: chỉ cần nhịp cắt, chú ý chữ...]"
---

# /phantich: how a reference video is built

Arguments: `$ARGUMENTS` = a video file the user has (and optionally their own version to compare), and notes. Reply in **Vietnamese**.
Tools in the `short-video-editing` skill (repo `skill/short-video-editing/`, installed `~/.claude/skills/short-video-editing/`):
`scripts/analyze_reference.py` (how to read every key: `references/reference-analysis.md`), the technique catalogue
`scripts/technique.py search "<words>"`, and `references/capcut-techniques.md`. Run Python with `python -X utf8` on Windows.

**Input**: a file the user supplies; for a link only, ask the user for the file.

## Steps

1. `doctor.py` (numpy in the venv, ffmpeg with `vidstab`; OCR is optional: without it, add `--no-ocr` and say text was not read).
2. Measure: `analyze_reference.py SAMPLE --out <work>/ref [--dense auto] [--compare MINE]`. Work folder: `$SVK_DATA/jobs/<slug>/ref` or
   beside the video in `<name>-phantich/`. It takes about 8 s of computing per second of video with OCR (3 min for 25 s).
3. **Read `report.md`, then LOOK** at `scenes.png`, the `dense_*.png` sheets and every `evidence/ev_*.png` before naming anything:
   the numbers give times and sizes; what a transition, a graphic or a text effect IS comes from the pictures. A family marked `look` or
   `unknown` is yours to name from the strip.
4. Map each thing seen to the kit: `technique.py search "<what it looks like>"` (it knows CapCut / Premiere names), else
   `capcut-techniques.md`. Not in the kit: say so, and note it for `references/technique-backlog.md` only if the user wants it built.
5. Report in Vietnamese, as a recipe a person can follow:
   - the skeleton: length, number of shots, median and shortest shot, cuts per minute, hook (first 3 s), energy curve;
   - a timeline table (time, what happens, technique, kit name or "chưa có");
   - text (style, position, how it enters), captions, colour/grade (the closest kit look, low confidence), sound (loudness, cuts on
     beats or not; **sounds were not listened to**: spectrograms show where, not what);
   - how to remake it with the kit (playbook, techniques, footage needed) or in CapCut;
   - with `--compare`: the biggest differences first (`diff.md`).
6. Keep it for later (when the user may want videos cut the same way, or analyses many): write the reading as `phan-tich.json` (schema in
   `references/recipes.md`: the real shots, every transition and text as seen, the kit's ids in `ky_thuat_kit`) and
   `recipe.py build phan-tich.json --library $SVK_DATA/jobs/<job>/recipes`. `/lammau` then cuts new footage from that recipe.

## Limits

- Detecting sound effects automatically under a voice does not work (5 of 68 found in a test): say where they seem to be, not what.
- The grade is a guess (the ungraded original is unknown); camera moves need picture detail (`unknown` otherwise).
