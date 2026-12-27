# short-video-kit — instructions for Claude

The user works in **Vietnamese**: reply in Vietnamese. This repo is a toolkit for making short vertical
videos of **many kinds** (TikTok, TikTok Shop, Reels; product demos, property tours, food, talking heads,
tutorials, fashion/beauty, montages, promos): the Claude skill `skill/short-video-editing` with one
**playbook** per genre (`playbooks/`), Python scripts (footage measurement and correction, contact sheets,
voice cleanup and mastering, jump cuts, cuts on pauses or beats, ElevenLabs voiceover, Whisper-aligned
captions, plan checkers, plan → project compiler) and a data-driven Remotion render template.

**Everything a new machine needs is in this repo.** A chat, a Claude memory or an installed skill on
another computer is not shared: if a rule or a fix matters, it belongs here (this file, `docs/`, or the
skill), not in someone's head.

**Where files go.** The code lives only in this repo. Everything a video job produces or needs (footage, `script.txt`,
`edit-plan.md`, `analysis.json`, the render project, outputs) goes **outside** it — under `$SVK_DATA/jobs/<job-slug>/`
(`_svk.py where` prints the folder when the shell lacks the variable), with models and caches in `$SVK_DATA/models`, `npm-cache`, `pipcache` and `tmp`. If a parent
`../AGENTS.md` exists on the machine, read it before creating any folder. Never put work, output or secrets inside this
repo or directly in its parent workspace folder.

## First thing in every session

Run `./setup.sh --check` (changes nothing; lists what is installed and what is missing). For the deep
check run `python skill/short-video-editing/scripts/doctor.py`: it also tests every ffmpeg filter the scripts
call (vidstab, zscale, haldclut, afftdn…), numpy in the venv, and free disk. The same script ships inside the
skill, so a chat opened **outside** this repo can run it too (SKILL.md step 0). On Windows run
bash through Git Bash — `& "C:\Program Files\Git\bin\bash.exe" ./setup.sh --check` from PowerShell. If
anything is missing, or the skill copy is out of date after a `git pull`, follow the setup steps below.

## When the user says "setup", "cài đặt" (Vietnamese for "install"), or has just cloned this repo

Do these in order. Show real output; never summarise a failure as success.

0. **Prerequisites** (Windows: `winget install Git.Git Python.Python.3.12 OpenJS.NodeJS.LTS Gyan.FFmpeg`,
   then open a **new** terminal so PATH refreshes; macOS: `brew install python node ffmpeg`; Ubuntu:
   `apt install python3 python3-venv nodejs ffmpeg`). Cloning this private repo needs
   `gh auth login --web` and `gh auth setup-git` once per machine. **Ask before installing anything.**
1. **The workspace** (`--check` says "none chosen"): ask the user which folder gets the videos, models and caches (tens of GB; suggest what
   `python skill/short-video-editing/scripts/_svk.py suggest` prints), then run **`./setup.sh --data DIR`** (bash; on Windows use Git Bash) and read all of
   it. It creates `jobs/ models/ npm-cache/ pipcache/ share/ tmp/` there, remembers it as `$SVK_DATA`, builds the venv in `share/`, fetches the Whisper
   model (~460 MB) into `models/`, installs the key file if present, and installs the skill into `~/.claude/skills/short-video-editing`. A machine that
   has a workspace keeps it: plain `./setup.sh`. Never choose the folder for the user. Re-run it after every
   `git pull` so the installed skill matches the repo (`./setup.sh --check` shows drift).
2. **ffmpeg missing?** Let the user choose: `brew install ffmpeg` / `apt install ffmpeg` /
   `winget install Gyan.FFmpeg`, or `./setup.sh --download-ffmpeg` (Linux static build, ~40 MB).
   Optional extras, each a download to **ask about**: `./setup.sh --ocr` (~85 MB, `analyze_reference.py` text events), `./setup.sh --person-model` (168 MB), `./setup.sh --all` (all of them).
   **Ask before any download.**
3. **No ElevenLabs key?** Only needed to synthesize a voice; a supplied voice works without one. The
   user runs **`./setup.sh --set-key` themselves** (typed hidden). **Never** ask for the key in chat;
   never read, print, log, commit it or put it on a command line. It lives at
   `~/.config/short-video-kit/env` (mode 600). Verify with `make_voiceover.py --quota`.
4. **Rendering needs Node 20+.** `./selftest.sh --render [DIR]` typechecks the template and renders one
   still; without `node_modules` in DIR it runs `npm install` (npm packages + Remotion's Chromium,
   ~300 MB), so ask first.
5. **Run `python skill/short-video-editing/scripts/doctor.py`** and read all of it: a build of ffmpeg without
   libvidstab or libzimg passes "ffmpeg on PATH" and then fails mid-encode. Fix every `✗`; low disk space is a
   stop sign for 4K work (put the venv, model and work folders on another drive).
6. **Run `./selftest.sh`** and report each PASS / FAIL / SKIP (a SKIP on group 5 is fine without a key).
7. Confirm `~/.claude/skills/short-video-editing/SKILL.md` exists and tell the user to start a **new**
   Claude Code session so the skill loads.

What `setup.sh` cannot install (OS packages, `gh auth login`, the key, each render project's npm install, HyperFrames, internet for Google Fonts at
render time) and what is still unverified (Windows, macOS, a first-time model or ffmpeg download) is listed in `README.md`, "Moving to another
computer". When a machine run shows a gap, fix `setup.sh`/`doctor.py` and that list in the same commit.

Machine-specific locations are overridable: `SVK_PYTHON` (the venv's python), `WHISPER_MODEL_DIR`
(folder holding `faster-whisper-small/`), `SVK_MODEL_DIR` (where `u2net_human_seg.onnx` is looked for first). If drive C: is small, put the venv, model and work folders on
another drive and set these two variables for the user.

## When the user asks for a rough cut ("cắt thô") of raw footage, or types /cattho

The `cattho` skill (`skill/cattho/SKILL.md`, installed by `setup.sh`) is the whole procedure for any kind of footage.
`rough_cut.py` (`references/rough-cut.md`): `transcribe` + `look` → `plan` (`--kind silent` when nobody talks) → `refine` →
`review --sheets --person` → read `review.md` and **look**
at the sheets → `edits.json` → again until clean → `export` **once** (`--names vi` for Vietnamese folder names). Never export
before the review: re-encoding a whole shoot to fix a countdown costs far more than reading a table. Unpacking archives first:
A campaign on the Workflow Hub runs this as step 2 of 3 (create the campaign → rough cut of the source → videos): the work folder is `$SVK_DATA/campaigns/<campaign>/rough-cut`, each skill step is reported with `flow_hub.py rough update`, the `review` is a human gate (`flow_hub.py rough check-approval --strict` before `export`), and a rough cut asked for in a chat starts with `flow_hub.py ensure` and `flow_hub.py rough start --source RAW` (opens the campaign, prints the Hub link and the work folder), `look` grabs a strip of frames per clip that the Hub shows as a storyboard of the raw footage, and the export updates the source path of the campaign's videos (`skill/short-video-editing/references/flow-hub.md` §5b).
check every member's size on disk (and the CRC, which Python's `zipfile` checks while reading) before deleting the archives.

## When the user wants the rough cut in CapCut, or types /timeline

The `timeline` skill (`skill/timeline/SKILL.md`): `rough_cut.py capcut RAW --work W --name "<project>" --names vi` writes CapCut
drafts on the **original** files (picks in line order, silent shots, other takes), nothing encoded; `capcut_draft.py write` does it
for any timeline JSON. `capcut_draft.py check` first; CapCut must be closed (ask the user, never kill it); a draft is proved only when
the user has opened it. Format, traps and CapCut updates: `references/capcut-timeline.md`.

## When the user asks for many videos from one footage library ("làm lô 20 video", the next batch of an earlier one)

`batch.py` (`references/batch.md`) does the whole batch: `init JOB --from <the last batch>` → `pool` → `sheet`/`mark` → `assign` → `check` → `sheet plan` → **show the
sheets and wait for the user's yes** → `text` → `render` → `verify` → `sheet final` → `deliver`. Do not copy an old job's scripts into a new job: a new brand or rule is
settings in `batch.json`; a missing ability goes into `batch.py`. Never render again or replace a delivered video unless the user asked for it.

## The editor's commands: /phude, /lamtieng, /suafootage, /khopmau, /phantich, /lammau

One job handed over on its own, each a skill in `skill/<name>/SKILL.md` (installed by `setup.sh`): `/phude` captions for a finished
video (`align_captions.py` then `burn_captions.py`; correct Whisper's words by hand), `/lamtieng` the sound (`process_audio.py video`
for speech, `master` when music is under it), `/suafootage` correct raw clips for an editor (`prepare_footage.py --keep`: own shape,
frame rate, name and sound), `/khopmau` match clips' colour to a reference clip (`match_colour.py`: `.cube` LUTs for CapCut + matched
copies; `--match skin` for people in different places), `/phantich` take a reference apart (`analyze_reference.py`, then look, then name techniques), `/lammau` cut new footage the way an
analysed video was cut (`recipe.py`: one recipe per analysed video, a plan from it, the remake scored against it; `references/recipes.md`). A request
in words means the same command. Adding one: a folder in `skill/`, its name in `SKILLS` in `setup.sh` (selftest group 15 checks).

## When the user asks for a video

Follow `docs/WORKFLOW.md` (Vietnamese) and the skill's `SKILL.md`. In short:

1. `./setup.sh --check` and `python skill/short-video-editing/scripts/flow_hub.py ensure` (starts the real-time AI Workflow & Storyboard Hub at `http://127.0.0.1:8787/` if not already running; give the user this link and call `flow_hub.py update --job <slug> --step <research|concept|footage|audio|plan|compile|storyboard|render> --status <running|waiting_approval|done|error> --message "..."` right as you start and finish **every** step so the server always shows live progress; `references/flow-hub.md`). A script PDF: open it with the Read tool (`pages` up to 20 at a time) and copy
   the spoken lines into one `script.txt` per video (no PDF library is installed).
2. **Analyse, then choose the playbook**: `inspect_footage.py CLIPS --measure --json analysis.json`,
   `contact_sheet.py CLIPS --out clips.png` (**look** at it), `playbook.py suggest --intent "<the user's
   words>" --analysis analysis.json`, then read `playbooks/<id>.md`. Say which playbook and why in one
   line; when the request and the footage disagree or facts are missing, ask **at most three** questions,
   each with a default.
3. Footage: `new_remotion_project.py RENDER --playbook <id> --proxies CLIPS` (corrected, graded proxies;
   look at `corrections.json` and a contact sheet of the proxies).
4. Sound: a supplied voice → `trim_voice.py` if longer than the playbook allows, `process_audio.py voice`,
   transcribe, correct the script **by hand**, `align_captions.py`; a talking head → `trim_voice.py
   --jumpcut`; no voice → ElevenLabs (after `--quota`) or music only (`process_audio.py music`).
5. Plan: `suggest_cuts.py` (pauses, or `--music` for beats) → `playbook.py skeleton <id> --cuts` →
   `plan_scenes.py --plan` → fill Scenes and Overlays; `pacing_checker.py`; `plan_to_project.py --auto-camera --analysis --auto-sfx` (read the sync report);
   **pre-render Storyboard approval gate** (`storyboard_overview.py RENDER/v1.json --plan edit-plan.md --out work/sheets/storyboard_overview.jpg` — inspect every settled scene card, present both `storyboard_overview.jpg` and the detailed scene-by-scene `storyboard_overview.md` to the user, and **STOP and wait for user approval** before encoding the video unless explicitly told to render immediately);
   render (Remotion, or HyperFrames with `project_to_hyperframes.py`: choose per video, `references/hyperframes-flow.md`
   §1); `process_audio.py master`; `contact_sheet.py VIDEO --project …` and **look** at it.
6. Report in Vietnamese: playbook and why, runtime, scenes, hook, footage corrections, what the sync report
   still flags, the publishing checklist, and what was **not** verified (never
   say "listened" unless it was).

Keep work files **outside this repo** (e.g. `<work>/v1/{script.txt,captions.srt,words.json,edit-plan.md}`,
`<work>/analysis.json` and one render project `<work>/render`); only the toolkit lives here.

## When the user hands over a reference video ("make it like this") or a presenter's takes with a voice

`skill/short-video-editing/references/agency-pitch-recipe.md` is the full recipe (steps 0-10, every tool and flag, the pitfalls met). In short: `analyze_reference.py sample.mp4 --out ref/` and
**look** at its sheets before planning; `match_voice_takes.py` when the voice is the takes' own sound; `find_cutaways.py`, `person_matte.py` (needs the 168 MB person model: ask, then
`./setup.sh --person-model`), `agency_plan.py` for the draft plan; build with `plan_to_project.py`; generate the detailed scene-by-scene storyboard with `storyboard_overview.py` (plus `node stills.mjs` + `montage.py` on custom cuts), **present `.jpg` + `.md` to the user and STOP for approval**; only then render Remotion with `--concurrency=5`;
finish with `finish_video.py`; prove with `check_lipsync.py` and `mix_report.py`. A technique the kit lacks is researched and added (component + doc row + selftest), not faked. Say what was not
verified: nobody has listened to the sound bank or the music, and a sentence guessed from a poor transcript or a logo keyed from a sample frame is the human's to confirm.

## A video starts from an idea, not from a genre's defaults

Before a plan, write the idea (`concept.py example`: feeling, tension, a motif, ONE signature move, the energy curve), build three different directions from it (`directions.py`), show `compare.md` and let the user choose, `concept.py lock` the choice, and after the video
`style_ledger.py add` it so the next video is not the same. Full loop and limits: `skill/short-video-editing/references/creative-direction.md`. Never rotate a fixed list of transitions or camera moves by index: choose by what the shot needs, with a reason.

## Growing the kit: the technique catalogue

The kit is a framework, not a record of past videos. Every technique it can do is one card in `skill/short-video-editing/assets/techniques.json`
(`python skill/short-video-editing/scripts/technique.py list | kinds | show ID | search "words"`; the search knows the names editors use). When a request
or a reference needs something the kit lacks: search first (it may exist under another name), then follow `references/adding-techniques.md`
(research with sources and licences, implement where its kind lives, card, doc, selftest, `technique.py check`). What was researched but not built is in
`references/technique-backlog.md`. Nothing client-specific (names, footage names, slogans, dates) goes into `skill/`, the template, scripts, examples or help
strings: use placeholders (`CLIP_A`, `BRAND`, `Text A`); the case itself is written in `docs/CASE-LOG.md`.

## Decisions that belong to the human — do not make them silently

- **Approving the detailed scene-by-scene Storyboard before full rendering.** After `plan_to_project.py`, ALWAYS run `storyboard_overview.py` (writing panoramic `storyboard_overview.jpg` + detailed per-scene `storyboard_overview.md` + `.html`), inspect every scene card yourself, present both the visual board and scene-by-scene breakdown to the user, and **STOP and wait for the user's explicit approval or scene-number edits (`#01..#N`)** before running `node render.mjs`, `npx remotion render` or `npx hyperframes … render` (unless the user explicitly instructed to render straight away without waiting).
- **ElevenLabs plan.** Free-plan audio is not licensed for commercial use, ever. Run `--quota` and say
  so before synthesizing anything meant to ship.
- **Remotion licence.** Free only for individuals or companies of up to 3 employees; $25/seat/month
  above that, and an AI writing Remotion code still counts as a seat. HyperFrames (the second renderer,
  `references/hyperframes-flow.md`) is Apache-2.0: say so when a client is above the Remotion limit. Its first
  `npx hyperframes` downloads a package: ask first.
- **Any download** (packages, models, binaries, stock media). Name it, its source and size; wait for yes.
- **Trimming a supplied voiceover**: say exactly which sentences.
- **The playbook**, when the request and the footage disagree: ask, do not force footage into a genre.
- **Facts on screen** (prices, areas, legal status of a property, offer dates): only what the user or the
  documents give; never invented or rounded.

## Facts already learned the hard way — do not relearn them

- `eleven_multilingual_v2` does **not** support Vietnamese. Default is `eleven_turbo_v2_5`.
- Free ElevenLabs plans can only use `premade` voices (library voices return HTTP 402).
- `[emotion]` tags only work on `eleven_v3`; other models read them aloud. The scripts strip them.
- Raw takes with a slate (measured, `references/rough-cut.md`): the operator's "ok, hai, ba" was 15 dB louder than the
  talent, and Whisper missed the lines after it until the audio was levelled (`dynaudnorm`); an `initial_prompt` made it stop
  after the countdown; "Bạn" comes back as "Bác", so one number word is not a countdown. Pass-1 word times drift up to 4 s in a
  70 s take: transcribe each pick again on its own before trusting a cut point. 13 of 64 picks had nobody in frame (voice
  recorded with the camera on the scenery): only a picture review finds them.
- A presenter's line lifted from a raw take into a hand-built voice track (measured on a reference remake): Whisper heard the operator's
  "một, hai, ba" as words ("hai bác", "rồi ai bắt") and put the first real word up to 1.5 s early, so the count stayed in one take and the
  presenter stood silent 1-2 s around another cut. Transcribe the first ~2 s of each take on its own, cut at the speech onset measured on the
  take's own sound after the count, and re-transcribe the joined voice (`references/agency-pitch-recipe.md` section 3).
- Windows 11, rough cut of many clips (measured, `references/rough-cut.md` section 4): a background faster-whisper at the default priority stalled (0 % CPU for minutes, threads in
  *Ready*): the scripts call `boost_priority()` (above-normal, no EcoQoS) and `transcribe`/`refine --jobs` run N worker processes with CPUs / N threads; workers are limited by free memory
  (`mkl_malloc` failure: the pool replaces a dead worker). `venv\Scripts\python.exe` is a launcher: stop a step with `python scripts/_svk.py kill PID` (the whole tree). A folder of several projects:
  `rough_cut.py sessions | assign | batch`. A countdown right before the first word can sit inside a pick: transcribe the joined cut again after `export`.
- Whisper mishears Vietnamese ("túi xách" (handbag) → "tui sách"): captions take **words from the script**,
  **timing from Whisper**. Supplied voice files often differ from the written script — transcribe,
  correct by hand, then align.
- A client's house style (e.g. scenes 3–4 s with soft transitions, no text in boxes) belongs to the playbook it was
  given for (`product-demo`), not to every genre (food, fashion and montages cut on the beat at 1–2 s): say so if
  the same client asks for another genre.
- Rules that depend on the kind of video live in `playbooks/<id>.json`; the scripts read the plan's
  `**Playbook:**` line. Never hard-code a genre's number in a script; add or change a playbook (or a
  variant) and run `playbook.py check`. The kit is a library: a technique no playbook recommends is allowed
  (`playbook.py check` lists it as a note); what keeps the library honest is `technique.py check` (every technique has a card, a doc and a test).
- Footage correction (measured, `references/image-processing.md`): white balance only from near-neutral
  pixels (a green bowl fooled grey-world); denoise only when dark or very noisy (texture fools the
  meter); an RGB filter right after `vidstabtransform` segfaults ffmpeg 7.0 (the script inserts
  `scale=iw:ih`); colour steps are baked into one 3D LUT (113 s → 45 s for 6 s of 4K60); a BEFORE and an
  AFTER get the same correction (`correction: shared`). Run one heavy 4K ffmpeg job at a time: two
  together exhausted 14 GB and were killed.
- Audio (measured, `references/audio-processing.md`): the noise floor is the 5th percentile of 100 ms
  windows (the 10th "cleaned" a clean TTS line and raised its floor 15 dB); the compressor threshold
  follows the voice; `afftdn` delays 25 ms and `alimiter` adds gain by default — the script handles both.
  Neither TikTok nor Instagram publishes a loudness target: −14 LUFS / −1 dBTP is common practice.
- Captions: whole phrases, the spoken word highlighted (`karaoke`, `pop`); never one word at a time
  (research: viewers read ahead; Vietnamese words are syllables).
- Speed ramps in Remotion re-time the source frame by frame inside `<Freeze>` (animating `playbackRate`
  does not work); slow motion needs a 60 fps proxy (`prepare_footage.py --slowmo`).
- Reels ads keep the bottom 35% clear (Meta): `plan_to_project.py --platform reels-ad`; there is no
  TikTok Shop product bar on Reels, so no cart arrow there.
- Shader transitions (`crossZoom`, `filmBurn`, `zoomBlur`...) and light leaks need WebGL in headless Chrome; without it the render throws
  ("Failed to create WebGL2 context"). Each machine is measured once and uses the GPU only where it is faster (`hardware.py`, the template's `gl.mjs`;
  `references/hardware.md`): on an integrated Intel GPU Remotion draws with `angle` (a 27 s video in 2 min instead of 13-19 min with `swangle`, same picture to the
  eye) while ffmpeg stays on x264. Render with `node render.mjs v1.json out/v1.mp4`: it goes to software when the GPU fails. `SVK_GPU=off` = the CPU everywhere. An integrated GPU takes system memory:
  one video of a batch failed twice at 4 and 3 workers with ~3 GB free and passed at 2; a 4 s sample failed now and then at 4 workers with
  "No frame found at position" and never at 2 (frame cache): `render.mjs` then halves the workers. A render project made before 1.13.0 keeps
  `swangle` until `new_remotion_project.py <dir> --update`.
- iPhone footage is 4K HEVC with rotation metadata: render from ffmpeg proxies
  (`new_remotion_project.py --proxies`), not the originals.
- White text vanishes on white fabric: over white garments use the `outline` or `marker` title style, not
  `gradient` or `stack` (white→sky fills). Check every title on the contact sheet.
- TikTok Shop's cart (the yellow bag tile of the product bar) is at frame (112, 1677), **not** (300, 1440):
  measured on a phone screenshot of the feed, details and how to re-measure in
  `references/layout-and-motion-graphics.md`. The `cart` arrow curves onto it; check any change with a
  mockup of the frame scaled to a real phone screen. When the voice lists three things, use the
  `thumbs` strip (three-photo header) with `+@"word"` timing and `~x,y,zoom` framing.
- Before/after: the reveal gets a `compare` card (BEFORE/AFTER labels by default; set `beforeLabel`/`afterLabel` for another language; frames of the same garment from ranges
  already on screen, with an honest time note). Details: `references/before-after.md`.
- Viewer-first layout (default for the feed playbooks; the `talking-head:agency` variant deliberately puts captions in a strip above its cards instead): titles hug the top edge (y 236–420), captions are the
  lower third (y ≈ 1340, 58 px, ≤ 2 lines), the middle ~900 px belongs to the footage. Title/caption blocks
  in the middle made viewers read instead of watch. Camera moves must be visible (≥ ~12% scale or ~8% pan,
  `focus` on the action, shot size alternating); render from 2880-tall proxies so the zoom stays sharp.
  Overlay targets (`highlight`, `callout`) are in screen space: re-check them on a still after the camera changes.
- Batches: `suggest_cuts.py` (cuts on pauses or beats) + `playbook.py skeleton` + `plan_scenes.py`
  (non-overlapping footage from a shot library, counting fast scenes) make the allocation;
  `plan_scenes.py` exiting 1 means the footage ran out: report the shortfall.
- Remotion: show a still of a clip with `trimBefore` and `<Freeze frame={0}>`; `Freeze frame={N}` with a
  large N inside a short overlay shows the wrong moment.
- Text cut by its own box (capitals' marks, italic overhang, outline) and a hard grey rectangle behind it: a `clip-path`
  or `mask` on the element that carries the `filter` shadow (CSS filters first, then clips). Put a wipe's clip/mask on an
  inner layer padded in px of the text (not `em` of an unsized wrapper: that is 16 px), use `revealClip()` for wipes that
  open a block, never `overflow: hidden` round text. Prove it on an alpha render (`--overlays-only`, ProRes 4444): a
  straight edge with half-transparent pixels on one side and none on the other is a cut.
- Stacked text lines laid out box to box overlap in ink (Vietnamese marks over capitals rise above a 1.1-line box,
  descenders hang below): every line primitive takes `inkMargins()` (`components/text/ink.ts`, canvas metrics of the real
  font); a new text component that stacks lines uses `FxText`/`StrokedSpan`/`OutlinedWord` or calls `inkMargins` itself,
  and anything drawn round a line (a stamp frame, a kicker, marks) is placed outside the line's ink, not by a fixed offset.
- CapCut drafts (measured on CapCut 9.9.0, Windows): plain JSON in microseconds; a material's size is the picture turned upright
  (a rotated 1920x1080 file is stored 1080x1920); the draft list is `root_meta_info.json`; CapCut lists a new draft folder after a
  restart. A template rebuilt from a hand-made draft carried the client's paths (`draft_agency_config.json`, the proxy list) and a
  muted main track: `capcut_draft.py template` now blanks both and refuses any leftover path. Learn only from drafts CapCut wrote.
- A skill's frontmatter is YAML: a value holding `: ` (an `argument-hint` like `[ghi chú: ...]`) must be quoted, or the whole
  frontmatter fails and Claude Code shows the title instead of the description (the skill stops triggering). Selftest group 15 checks it.
- Kit graphics over a CapCut cut: `plan_to_project.py --overlays-only`, render ProRes 4444 with alpha, cut one clip per
  overlay with `-c copy` (intra-only, frame-exact) and put them on a track above; CapCut must have the draft closed while
  its `draft_content.json` (and the copies in `Timelines/<id>/` and `template-2.tmp`) are written.
- Sound effects: only CC0 or self-made sounds go into `assets/sfx/` (row in `SOURCES.md` for each file);
  never the meme sounds in `@remotion/sfx` (`vine-boom`, `windows-xp-error`, `bruh`: no licence stated).
  Nothing across the reveal. A tool cannot hear: say whether you listened. Details:
  `references/sound-design.md`.
- Keep every `edit-plan.md`: a `project.json` cannot rebuild a lost plan.
- A render project is a **copy** of the template: after the template changes, run
  `new_remotion_project.py <render dir> --update` (replaces `src/` and config, keeps `public/`,
  `node_modules/` and your `*.json` projects).
- Windows PowerShell 5.1: `python -I` ignores `PYTHONIOENCODING`, use `python -X utf8`; the `python3`
  command may be the Microsoft Store stub (use the venv's `Scripts\python.exe`); a program installed by
  winget is not on PATH until a new terminal; `Get-Content` needs `-Encoding utf8` for Vietnamese files.
- HyperFrames renderer (measured on Windows, 0.9.26): same `project.json`, a pure function of the frame in `kit.js`;
  `check` gives 0 errors and `line_unread` warnings on fast-voice captions (normal); it does not draw `magnifier`,
  `thumbs`, `compare`, `ranking`; `+shake +glitch +rgb +pulse` and `--look` exist only there; an RGB split needs an
  SVG filter (a `drop-shadow` on an opaque frame only paints the edges); Python's `round()` is not JS `Math.round`
  (use the half-up helper); Remotion's `perceptual-scale` eases zoom in area (`√(a²+t(b²−a²))`), not geometrically
  (the first port got it wrong: SSIM 0.946 → 0.987 once fixed); `selftest.sh` needs `PYTHONUTF8=1` on Windows (it now exports it).
- Footage for a batch (measured): a scene uses a whole short clip (a 4 s clip hosts one scene of <= 3.2 s; two ranges of one clip need 0.5 s between them), so supply is about one scene per clip. Allocate **round-robin over all videos** (scene 1 of every video, then scene 2...; product beats before drinking shots), or the last video gets every leftover. Reserve one closing-shot clip per video. File names must not contain a dot (`…` becomes `...` and `Path.stem` cuts it: two clips collapse into one name). `plan_scenes.py --used` is case-insensitive; plans store clip names in upper case. A client's "X% new footage" is limited by the same arithmetic: say so with the numbers.
- A supplied voice that is the camera audio of the chosen takes, spliced, matches each take sample for sample (normalised correlation 0.98-1.0): `match_voice_takes.py` gives the lag per take; use the take's own picture with `In = start + lag` and the lips are exact. Lines no take holds get cutaways from the silent pre-roll and walk-off of the other takes, never another take of the same line; the other takes of a line are for cutaways only. Whisper `small` mishears Vietnamese company talk: give it `initial_prompt` with the brand and domain words, and correct by hand.
- Card layouts over the animated grid (`talking-head:agency`, theme `crimson`): `cardSlide`/`cardSwirl` transitions, `phrase`/`pill`/`arc`/`logo`. A logo keyed out of a sample frame (alpha = (R-G+55)/260 with ffmpeg `geq`, 4x Lanczos) is the last resort: ask the owner for the vector. 8 render workers fail with `No frame found at position` on 2880-tall proxies; `--concurrency=5` passes.
- A silhouette flash opener fills the speaker's outline with white on a few early frames (e.g. 0, 2, 4 at 30 fps), then plays the video; "hidden letters jumping up" is a pile of tilted copies (grey ghosts under, colour copies larger and nearer the edge): `burst`. A backlit face is grey beside a hand edit: `faceGlow` (brightness 1.26, saturate 0.88, blur 1, size 1.15, veil 0.07, head from `person_matte.py --faces`) matches it; a ring or ellipse effect must never cross the face. The person model `u2net_human_seg.onnx` (168 MB) is not in the repo: `./setup.sh --person-model` downloads it next to the Whisper model (ask first); `doctor.py` checks it. Full recipe: `references/agency-pitch-recipe.md`; draft the plan with `agency_plan.py`, finish with `finish_video.py`, prove the lips with `check_lipsync.py`.
- Sound bank: 68 recorded CC0 files in `assets/sfx` (Kenney, OpenGameArt, Remotion's CDN) + 17 sounds `make_sfx.py` synthesizes into each render project, rotated per event so nothing repeats; nobody listened to them: say so. `--music-levels=-6,-6` needs the `=`.
- House text style the client chose for the transformation-challenge videos (measured on a phone, 14-15 Dec): a short hook in two beats, one line of at most ~30 characters each (countdown or life-event hooks such as "Còn 30 ngày nữa là cưới", "Độ dáng đón Tết"), never stacked lines; text at y ≈ 0.12-0.15, not hugging the top edge and not on the face or body (pick hook clips with head room, measured with `person_matte.py --faces`: head top >= ~0.15); all text still, `in=softwipe` (no popword, flap, glitch, slice, blurin or typing); no brown (white or `#ffe600` outlined hook, black on `#ffe600` plates, white on `#ff2e63`); calm transitions only (`fade 10-16f`, `wipe 18f`, `iris 20f`), no flash, `pushCut`, `zoomThrough +flash`, `glitchSlice`, `whip` or blur slides; no music bed (SFX only, +11 dB instead of -14 LUFS, which would blow the SFX up). A render project's `src/theme.ts` cart colour (`cta: "#FFE600"`) is overwritten by `new_remotion_project.py --update`: set it again.
- No licensed track is bakeable into a business-account video (TikTok: Commercial Music Library only, not reachable by a render): `make_music.py` writes a self-made bed that follows the cuts;
  deliver a second master without music so the human can add a CML track at upload.
- Files sent to a phone or web viewer are limited to ~30 MB: `process_audio.py master … --phone` writes a
  CRF 24 copy beside the master.

## Read next

`README.md` → `docs/STRUCTURE.md` (what every folder and file is) → `docs/WORKFLOW.md` → `docs/DECISIONS.md` →
`skill/short-video-editing/SKILL.md` → `skill/short-video-editing/playbooks/README.md` (genres: how to choose and add) →
`references/hyperframes-flow.md` (the second renderer) and
`references/capcut-techniques.md` (where each CapCut technique lives in the kit) → `references/adding-techniques.md` (how the kit grows) → `docs/CASE-LOG.md` (the history of jobs done: not a guide). Adding, renaming or removing a file or script means updating
`docs/STRUCTURE.md` and the structure tree in `README.md` in the same commit.

## Releasing a version

The version is `skill/short-video-editing/VERSION`; every change that ships raises it and adds an entry to `CHANGELOG.md` (selftest group 15 fails when
they disagree). The steps (selftest, tag, `./setup.sh` on each machine, `--package`) and how to regenerate the template's lockfile are in `README.md`,
"Versions and releases". Never move or delete a pushed tag. `doctor.py` and `./setup.sh --check` show the version of this repository and of the installed skill.

## Working in this repo

- **Never commit** `.env*`, `bin/`, `models/`, `dist/`, media files. `.gitignore` enforces it; still
  read `git status` before every commit.
- **The repo must stay private**: `docs/CASE-LOG.md` and `docs/niche-data-queries.sql` hold client names and real campaign figures.
  Do not paste them into external services. Nothing under `skill/` (the part that is installed and shared) may name a client, a person or a
  real footage file: describe techniques, use placeholders (`CLIP_A`, `BRAND`, `Text A`) in every comment, example and help string.
- **Keep it clean**: no dead code, no unused files, no video content hard-coded in the template (it
  belongs in the plan / `project.json`). New genre or house style → a playbook or a variant
  (`playbooks/README.md`); any new technique (transition, text effect, subject effect, grade, camera option, speed curve, look, graphic) →
  the loop in `references/adding-techniques.md`: implement where its kind lives, a card in `assets/techniques.json`, a doc row, a selftest —
  `technique.py check` fails otherwise.
- After changing anything under `skill/short-video-editing/`, run `./selftest.sh`; after changing the
  template, run `./selftest.sh --render <render project>` and look at stills.
- Never label a staged or designed graphic as a "real customer review".
