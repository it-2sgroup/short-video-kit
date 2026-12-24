---
name: lammau
description: Cut a new video the way an analysed video was cut - its rhythm, shot list, transitions, camera, text slots, look and sound - from new footage and new words, using a library of edit recipes (one per analysed video, built from its phan-tich.json), then score the remake against the original's measurements. Use when the user types /lammau, names a video of the recipe library ("dựng như V001", "làm giống video KB3 của khách X"), or asks to edit new source "giống video cũ", "theo công thức", "theo mẫu đã phân tích".
argument-hint: "<mã video hoặc tên công thức> <thư mục source> [thời lượng, lời thoại, ghi chú]"
---

# /lammau: a new video cut like an analysed one

Arguments: `$ARGUMENTS` = which recipe (a video id such as V001, or words of its name; none = suggest), the new footage, and notes. Reply in
**Vietnamese**. Tools are in the `short-video-editing` skill (repo `skill/short-video-editing/`, installed `~/.claude/skills/short-video-editing/`);
run Python with `python -X utf8` on Windows. The library and its commands: `scripts/recipe.py` and `references/recipes.md`.

A recipe holds the original's skeleton (real shots, transitions with the kit's names, camera, text slots, beats as shares of the runtime), its look,
sound, graphics, the steps to remake it, which kit techniques do each part and which are missing. It never carries footage or the right to copy a
client's words: the new video uses the user's footage and the user's words.

## Steps

1. Setup as in `short-video-editing` (`./setup.sh --check`, `doctor.py`), `flow_hub.py ensure` and one job folder
   `$SVK_DATA/jobs/<brand>-<slug>/` (`raw/`, `work/v1/`, `render/`, `final/`); report every step to the Hub (`flow_hub.py update`).
2. **The recipe.** Named: `recipe.py show ID`. Not named: `recipe.py suggest --intent "<the user's words>" [--duration S] [--voice yes|no]`, show
   the top three (id, length, kind, one line each) and let the user choose. Read the whole `CONG-THUC.md`: hook, beats, shot list, transitions,
   text, look, sound, gaps, what was never verified. No library (`recipe.py list` empty): say so; a reference video goes through `/phantich`
   first, and its reading becomes a recipe with `recipe.py build` (`references/recipes.md`).
3. **Footage against the shot list.** `inspect_footage.py RAW --measure --json work/analysis.json`, `contact_sheet.py RAW --out work/sheets/clips.png`
   and LOOK. `recipe.py shotlist ID --duration S`: say which shots the footage has, which it lacks and what replaces them; a missing hook shot or
   product shot is worth one question (with a default).
4. **Words.** The user's script or text lines; voice as in `short-video-editing` (supplied voice: `process_audio.py voice`, transcribe, correct by hand,
   `align_captions.py --words-out`; none: music only, or ElevenLabs after `--quota`). Write the on-screen lines in order into `work/v1/texts.txt`
   (`@12.4 | TEXT` binds a line to the original's slot nearest 12.4 s). Never copy the original's claims, prices or brand onto another product.
5. **Plan.** `recipe.py plan ID --out work/v1/edit-plan.md --duration S --texts work/v1/texts.txt [--words work/v1/words.json] --title "<name>"`.
   Fill `[CLIP]`/`[s]` (`plan_scenes.py` or by hand, from the shot list), write the slots without text, choose a font, title style and text effect
   close to the original's (the plan lists how each text looked and entered), make the gaps close (the plan names them) and say which.
   `pacing_checker.py work/v1/edit-plan.md --reference work/v1/reference.json`.
6. **Build and approve.** `new_remotion_project.py render --playbook reference --proxies RAW`,
   `plan_to_project.py work/v1/edit-plan.md --out render/v1.json --analysis work/analysis.json --auto-camera --auto-sfx [--voice … --captions … --words …]`
   (read the sync report), then `storyboard_overview.py render/v1.json --plan work/v1/edit-plan.md --out work/sheets/storyboard_overview.jpg`,
   look at every card and **STOP for the user's approval** (`short-video-editing` rule) before any render.
7. **Render and finish** as in `short-video-editing` (render, `process_audio.py master` to the original's loudness when it is known, else -14 LUFS),
   `contact_sheet.py VIDEO --project ...` and LOOK.
8. **Score.** `analyze_reference.py VIDEO --out work/v1/remake-ref --no-ocr` (or with OCR), then
   `recipe.py compare ID work/v1/remake-ref/report.json [--scale]`: fix the largest differences that matter, render again if needed.
9. Report in Vietnamese: the recipe and why, the score per measure, shots the footage lacked, techniques the kit lacks and what replaced them,
   and what was not verified (nobody listened unless someone did; fonts and CapCut effect names of the original are guesses).

## Limits

- A recipe is a reading of the finished video: the original's footage, fonts, stickers and music are not in it. The score compares numbers
  (length, shot rhythm, transitions, loudness, colour), not taste: look at both videos side by side before calling it the same.
- A recipe built from a reading made without OCR has estimated text positions; one with a machine scene list instead of a person's
  shot list (`shot_that`) has more, shorter shots than the original really had.
