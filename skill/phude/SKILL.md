---
name: phude
description: Vietnamese (or any language) captions for a finished video made anywhere - CapCut, Premiere, a phone - with the words spelt from the script and timed by Whisper - an .srt CapCut imports, an .ass in the kit's caption layout, and a copy with the captions burned in (whole phrases, the spoken word highlighted, lower third). Use when the user types /phude, or asks for captions or subtitles ("phụ đề", "sub", "caption", "chèn chữ chạy", "gắn sub") on a video that is already edited.
argument-hint: "<video hoặc thư mục video> [kịch bản .txt/.pdf] [ghi chú: chỉ SRT, không tô chữ, 2 dòng...]"
---

# /phude: captions for a finished video

Arguments: `$ARGUMENTS` = a video (or a folder of videos), optionally a script and notes. Reply in **Vietnamese**.
Tools in the `short-video-editing` skill (repo `skill/short-video-editing/`, installed `~/.claude/skills/short-video-editing/`):
`scripts/align_captions.py` (words + timing) and `scripts/burn_captions.py` (the .ass and the burned copy). Rules for captions:
`references/captions-and-text.md`. Run Python with `python -X utf8` on Windows. Outputs beside the video unless the user names a folder:
`<name>.srt`, `<name>_words.json`, `<name>_sub.mp4` + `<name>_sub.ass`. Never overwrite the video.

## Defaults (do not ask)

| Decision | Default |
|---|---|
| Text | the script's words when a script is given (a PDF: read it with the Read tool, copy the spoken lines to a .txt); without one, Whisper's words **corrected by hand** (below) |
| Style | `karaoke` (the spoken word highlighted yellow), white with a dark outline, 4 words per phrase, at most 2 lines, lower third |
| Output | SRT + burned copy; "chỉ SRT" (only the SRT) → no video written |
| Whisper | `small` with `--prompt` = brand and product names from the user's words or the script; speech over loud music → `medium` is better (a download of ~1.5 GB: ask first) |

## Steps

1. `doctor.py` (Whisper model present, ffmpeg with the `ass` filter). Anything to download: name, size, ask.
2. First pass: `align_captions.py VIDEO --out <name>.srt --words-out <name>_words.json [--script script.txt] [--prompt "BRAND, PRODUCT"]`.
3. **Read the SRT.** Without a script, Whisper mishears Vietnamese (a missing tone, s/x, d/gi; "túi xách" (handbag) heard as "tui sách"), so fix
   the words: write the corrected spoken text into `<name>_script.txt` (the user's own words when they gave them, else your correction of the
   transcript, marked as such) and run step 2 again with `--script`: the script's spelling wins, Whisper keeps only the timing. Brand names you
   cannot confirm: ask the user, and list them in the report.
4. Burn: `burn_captions.py VIDEO --srt <name>.srt --words <name>_words.json --out <name>_sub.mp4 [--style plain] [--font "..."]`.
5. **Look**: `contact_sheet.py <name>_sub.mp4` and open it; check that no line is cut at the frame edge, the marks of Vietnamese capitals
   are whole, and the text does not cover a face or the product. Over white clothes or a bright background, try `--hl` with a darker
   colour or `--style plain`.
6. Report (Vietnamese, short): files written; how many phrases; which words were corrected from Whisper; names to confirm; that nobody
   checked the captions by listening to the whole video unless someone did. CapCut: import the .srt in its captions panel to restyle
   them there [not verified in CapCut: say so].

## Limits

- Burned captions cannot be edited afterwards: keep the .srt and the .ass.
- TikTok and Reels put their own buttons and text on the bottom and the right: the kit's lower third (foot at y 1340 of 1920) stays above
  them; a video meant as a Reels ad keeps the bottom 35 % clear (`references/platforms.md`).
- One video at a time per Whisper run; a folder is a loop over its videos.
