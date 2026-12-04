---
name: cattho
description: Rough cut ("cắt thô") of a folder of raw video footage of any kind - presenter takes with slates, interviews and talking heads, product / food / property / fashion B-roll, events, travel, music - into selects an editor can cut from. Unpacks archives, measures and transcribes, drops slates, retakes, false starts, crew talk, dead air, shaky / soft / dark / whip-pan stretches and the record-button head and tail, keeps the best take of each line and every usable silent shot, reviews the result by reading and looking before encoding once, and writes a Vietnamese readme. Use when the user types /cattho, or asks to rough-cut, "cắt thô", "lọc take", "chọn take" or "lọc source" raw footage.
argument-hint: "<thư mục source> [thư mục kết quả] [ghi chú: tên người nói, kịch bản, xoá file nén...]"
---

# /cattho: rough cut of raw footage, any kind

Arguments: `$ARGUMENTS` = the source folder, optionally the output folder and notes (speaker names, a script, "xoá file nén"
to delete the archives after unpacking). No source folder given: ask for it, that is the only question to ask up front.
Reply to the user in **Vietnamese**; the folder names of the result are Vietnamese (`--names vi`).

The method, the thresholds and every pitfall already met are in the `short-video-editing` skill:
**read `references/rough-cut.md` first** (in the repo: `skill/short-video-editing/references/rough-cut.md`; installed:
`~/.claude/skills/short-video-editing/references/rough-cut.md`). The tool is `scripts/rough_cut.py` next to it. Run it with
`python -X utf8` on Windows (the script finds the kit's venv itself). What a rough cut is: which take of each line, which
seconds of each shot, nothing else: no grade, no effects, hard cuts, pauses inside a thought kept (that is the fine cut).

## Defaults (do not ask about these)

| Decision | Default |
|---|---|
| Output folder | `<parent of source>/<source name>-cattho` |
| Work folder (transcripts, plan, review) | `$SVK_DATA/jobs/<slug>/rough-cut` when `SVK_DATA` is set, else `<output>/_work`; never inside the kit repo |
| Archives (.zip .rar .7z) | unpack into the source folder; delete them **only** when the arguments say so, and only after every member is checked on disk (size, and CRC while reading) |
| Groups | the sub-folders that exist (one per speaker / subject / day); clips loose in the folder are one group. Speaker names given and clips not sorted: sort them into one sub-folder per person by looking at a contact sheet (moving on the same drive, never copying 4K twice) |
| Kind | measured, not guessed (step 2) |
| Order | shooting order; with a script, reorder the picks to it in the readme |
| Encoder | `export --encoder auto` (hardware when one really opens) |

## Steps

0. **Check the machine**: `python <kit>/scripts/doctor.py` (or `./setup.sh --check` in the repo). Anything to download
   (Whisper model, person model, packages): name it, its size, and ask. Low disk: say so before 4K work.
1. **Unpack and inventory**: unpack archives (see defaults), then `inspect_footage.py SRC --measure --json <work>/analysis.json`
   and `contact_sheet.py SRC --out <work>/clips.png`; **look** at the sheet. Note the count, minutes, resolution, fps, codec.
2. **Choose the kind** from the measurement (`speech` per clip) and the sheet:
   - people talking to camera (presenter takes, interview, talking head, testimonial, tutorial with a voice) or mixed: `auto`;
   - no one talking (product, food, property, fashion B-roll; events, travel, music, ambience): `--kind silent`, no Whisper.
   Say which and why in one line.
3. **Measure**: `rough_cut.py look SRC --work W` (picture, every kind) and, unless silent, `rough_cut.py transcribe SRC --work W`.
   Run them at the same time (look in the background). 4K / HEVC: `look --jobs 2`.
4. **Plan**: `plan SRC --work W [--kind silent]`, then (not silent) `refine`, then
   `review --sheets [--person]` (`--person` when the person model is present: it flags picks with nobody in frame).
5. **Review before encoding (never skip)**: read all of `review.md`; open every `review_<group>.png` and
   `review_<group>_broll.png` with the Read tool and **look**. Find and fix in `edits.json` (format in the script's help and
   rough-cut.md section 3):
   - talk: a countdown or "ok / lại luôn" left in a pick; two takes of one line both picked; crew talk; a pick with nobody in
     frame (`voice_only`); a false start inside a long line (`trim` at the word time); a lost take of another line (`pick`);
   - picture: `soft` / `shaky` / `dark` / `whip` flags on a pick (keep it only if no other take of the line is clean; else
     `alt` it and `pick` the clean one); a silent shot that is empty, accidental (pocket, floor, lens cap) or the same framing as
     a better one (drop it: `"broll": {"<group>/<clip>": []}`, or set its range by hand).
   **Be generous, do not cut rigidly.** For every shot ask whether the content is still good, not whether a number crossed a threshold: a shot that is
   steady and shows the product or the action is kept whole (minus the record-button head and tail), even when the measure flagged a patch of it;
   a clip of 8 s that is fine stays 8 s. Look at the frames of every flagged stretch (the Hub's storyboard shows them) and set the range by hand
   (`"broll": {"<group>/<clip>": [[a, b, "why"]]}`) when the measure cut something that is fine. The editor does the fine cut: a rough cut that
   leaves 1 s of an 8 s usable clip is wrong. Drop only what is clearly unusable (empty, accidental, a camera really shaking, whip, dark) or repeated.
   Run `plan` + `refine` + `review` again until nothing real is flagged. Minutes here save hours of encoding.
6. **Export once**: `export SRC --work W --out OUT --names vi` (`--jobs 1` for 4K). The editor cuts in CapCut: offer the `/timeline`
   command (`rough_cut.py capcut`), the same cut as CapCut projects on the original files, with or instead of the export.
7. **Verify**: every file's video and audio durations agree; no two outputs share a name; the joined `00_ROUGH-CUT_*` of a
   talk group transcribed again holds no countdown, cue, crew talk or repeated line; a contact sheet of each `_CANH` reel looks
   right. Report any failure as it is.
8. **Write `OUT/DOC-TRUOC.md`** (Vietnamese): the folder structure, the rules used, what was dropped and why (the log is in
   `_log/cut-log.md`), voice-only picks, whole clips dropped, and what was not verified: nobody listened to the performance
   ("the last complete take" is a rule about words), focus on the right subject is not judged, Whisper's words are not captions.
9. **Report** in Vietnamese, short: kind and why; per group: clips, raw minutes -> minutes of picks and of silent shots;
   voice-only picks; clips dropped whole; time per step; what was not verified; anything that needs the human.

## Inside a campaign (Workflow Hub)

When the source belongs to a campaign of the Workflow Hub (`references/flow-hub.md` section 5b: the user gave the folder on the
campaign page, or a task "Cắt thô source video" says so): use the **work folder the task names**
(`$SVK_DATA/campaigns/<campaign>/rough-cut`) so `rough_cut.py` reports `measure`, `plan`, `review` and `export` to the Hub by itself,
and report the other steps by hand: `flow_hub.py rough update --campaign <slug> --phase <check|inventory|kind|measure|plan|review|export|verify|report>
--status <running|done|error> --message "..."` at the start and the end of each. The Hub draws these as blocks, one per step above.
When the user asks for the cut in a chat and there is no campaign yet: `flow_hub.py ensure`, then `flow_hub.py rough start --source "<RAW>" [--title "..."]` (it opens the campaign, prints the work folder and the Hub link: give the link to the user; use that work folder). `look` grabs a strip of frames per clip: the Hub shows them with the measured, spoken and kept stretches, so the user sees the footage while you cut. `kind` is `flow_hub.py rough config --campaign <slug> --kind <auto|silent>`. **Step 5 is the human gate**: stop at `review`
(`waiting_approval`) and export only when `flow_hub.py rough check-approval --campaign <slug> --strict` exits 0; if the user asked for
changes, read the note, fix `edits.json`, run `plan` + `refine` + `review` again. After `export` the Hub points the campaign's videos at the
result folder; if the result is elsewhere, `flow_hub.py rough source --campaign <slug> --path "<folder>"`.

## Many clips, many projects, Windows

- **Speed.** `transcribe` and `refine` run `--jobs auto` Whisper worker processes (min(4, CPUs / 4, free GB)); on Windows the scripts raise their own
  priority (a background Whisper at the default priority stalled). Do not start your own PowerShell loop to raise priorities, and do not run
  several `transcribe` of one project: one command, `--jobs`. A run stopped halfway resumes (a JSON per clip).
- **Stopping a step** (Windows): `python <kit>/scripts/_svk.py kill <PID>` stops the process and its children; killing only the parent leaves a
  Whisper process running.
- **A folder holding several projects** (clips of different projects mixed, from several shooting sessions): `rough_cut.py sessions ROOT --work-root WR
  --listen 3`, **look** at each `WR/sessions/session_NN.png` and read the lines Whisper heard, name the projects with the user (ask: that is a
  decision of theirs), write `projects.json`, `assign` (dry run, show it, then `--apply`: the clips are moved inside ROOT, never copied), then
  `batch ROOT --work-root WR [--silent <folders without speech>]`. Every project gets its own campaign and its own review gate on the Hub; read
  each `review.md` and sheets as in step 5. When the user approves (on the Hub or in the chat), `batch ... --export --out-root OR [--approve A,B]`
  encodes the approved ones through one pool of encoder sessions. Details and numbers: `references/rough-cut.md` sections 1b and 4.
- **After the export** transcribe the joined rough cut again and read its first and last words: a countdown that pass 1 missed (the review shows no
  flag for it) sits there; fix it with `trim` and the first word's time, and export again.

## Kinds of footage and what changes

| Footage | Kind | What to watch in the review |
|---|---|---|
| Presenter takes with slates and retakes | auto | the takes of each line side by side; countdown leaks; voice-only takes |
| Interview, podcast, long talking head (one long take) | auto | no slates: lines are sentences; dead air over 1.6 s is cut, pauses stay; questions from off camera are crew talk |
| Tutorial / screen recording with a voice | auto | `soft` means little on a screen; ignore it there |
| Product, food, property, fashion B-roll | silent | empty or accidental shots; repeated framings; focus on the product, not the background |
| Events, travel, music, performance | silent | the sound is ignored: say so; a performance is kept whole when its picture is usable |
| Mixed (talk + B-roll) | auto | clips with no kept line become silent shots: check they are not a presenter waiting between takes |

## When the kit lacks something

A problem the rules miss, or a kind of footage they handle badly: fix it in the kit, not by hand around it -
`rough_cut.py` + `references/rough-cut.md` (the measurement and the reason) + a selftest case, following
`references/adding-techniques.md`. Do not commit without the user's yes. Nothing client-specific in the kit (names, footage
names, slogans): the case goes in the repo's `docs/CASE-LOG.md`.
