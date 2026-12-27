# Changelog

Versions follow [Semantic Versioning](https://semver.org/): the number lives in `skill/short-video-editing/VERSION`
(it is installed and packaged with the skill, so `doctor.py` and `./setup.sh --check` can show which version a machine has).
MAJOR: a plan, `project.json` or script interface changes in a way that breaks existing plans. MINOR: a new playbook,
technique, script or option. PATCH: a fix or a documentation change. Releasing: see "Releasing a version" in `README.md`.

## [1.15.1] - 2026-12-27

### Fixed
- A new machine had no workspace: videos went to a hidden folder under the home folder. `setup.sh` now asks for one folder (or takes `--data DIR`), creates `jobs/ models/
  npm-cache/ pipcache/ share/ tmp/` in it, remembers it and puts the venv, the model and the download caches there. A machine that has a workspace, venv or model keeps them.
  `--check` and `doctor.py` say when none is chosen. `suggest_cuts.py`, `object_cutout.py`, `capcut_draft.py`, `new_remotion_project.py` and `selftest.sh` look there too.
- `constraints.txt`: a new machine gets the tested version of every Python package, not the newest one of the day.
- `./setup.sh --check` stopped halfway on a machine without the installed skill.

## [1.15.0] - 2026-12-27

### Added
- `scripts/hardware.py`, the template's `gl.mjs` and `render.mjs`, `references/hardware.md`: GPU or CPU is measured once per machine and step (Remotion drawing, ffmpeg
  encoder, Whisper on CUDA, masks). The GPU is used only where it is at least 15 % faster and as good; when it fails, the same work runs again on the CPU.
  `render.mjs` also halves the workers when Remotion loses frames ("No frame found at position"). `SVK_GPU=off` = the CPU everywhere. `setup.sh` measures at the end. Selftest group 14i.

### Changed
- Render with `node render.mjs PROJECT.json OUT.mp4` (the editor does); `npx remotion render` still works, without the second try. Existing render projects get
  the files with `new_remotion_project.py <dir> --update`.
- `prepare_footage.py`, `match_colour.py` and `batch.py` use the measured encoder; `align_captions.py`, `rough_cut.py` and the mask scripts the measured device.

## [1.14.0] - 2026-12-27

### Added
- `scripts/batch.py` (with `batch_plan.py`, `batch_text.py`), `references/batch.md` and `assets/batch-example/`: a batch of videos from one footage library over a
  few voices. `init`, `voices`, `pool`, `sheet`, `mark`, `assign`, `check`, `fix`, `text`, `render`, `verify`, `deliver`; it replaces the scripts that were copied and
  edited for every batch. Voices, texts, folders, colours and rules are settings of the job. Picture and text are encoded once (a 23 s video: 27 s before, 15 s now);
  unchanged videos are skipped; replaced plans, videos and delivered files are kept. Selftest group 14h.

### Fixed
- The product picture over a cut is switched by frame number: with seconds, ffmpeg's `between()` also takes the frame on the cut, and the product stood twice for
  one frame (173 cuts of one delivered batch of 80 videos).

## [1.13.0] - 2026-12-24

### Changed
- The Remotion template and `stills.mjs` draw on the GPU by default (`angle`, was `swangle`). Measured on an integrated Intel GPU: a 27 s 1080x1920 video
  rendered in about 2 minutes instead of 13-19, with the same picture to the eye. On a machine without a GPU set `SVK_GL=swangle`. An integrated GPU
  uses system memory: in one batch a video failed twice and passed with 2 workers (cause not confirmed). Existing render projects change only with
  `new_remotion_project.py <dir> --update`.

## [1.12.0] - 2026-12-22

### Added
- `scripts/recipe.py` and the `/lammau` command (`skill/lammau/SKILL.md`): a library of edit recipes, one per analysed video. `build` turns a
  reading (`phan-tich.json`) into `recipe.json` + a Vietnamese card `CONG-THUC.md` + an index: the real shots (not the machine's split scenes),
  the kit's transition for each cut (the id the reader named for that moment, else the nearest by its words; what the kit lacks is a gap), the
  camera, text boxes, colours and entries, beats as shares of the runtime, measured numbers. `list`, `suggest`, `show`, `shotlist`; `plan` drafts a
  `reference` plan (overlay rows from `reference_to_plan.py`: the original's words are never copied) with `reference.json` for
  `pacing_checker.py --reference`; `compare` scores a remake's `report.json` against the recipe; `check`. Libraries live in jobs
  (`$SVK_DATA/jobs/*/recipes/`), never in the repo.
- `references/recipes.md`: the schema of a reading, what a recipe derives, how a plan is drafted and a remake scored.
- `/phantich` step 6: keep the reading as a recipe. Selftest group 14g.

### Changed
- `references/agency-pitch-recipe.md` section 3 and Pitfalls: a presenter's line lifted from a raw take is cut at the speech onset measured on the
  take's own sound after the operator's count, not at Whisper's first-word time (Whisper hears "một, hai, ba" as words).

### Fixed
- `stills.mjs` (storyboard stills): `bundle()` without `outDir` copied the whole `public/` folder (1-4 GB of proxies) into the system Temp
  folder on every call and never removed it (44 calls filled 99 GB of drive C:). The bundle now lives in the render project (`out/.stills_bundle`),
  is rebuilt only when `src/` changes, and `public/` is hard-linked into it.

## [1.11.0] - 2026-12-16

### Removed
- The policy layer: `references/policy.md` (footage rights, Douyin, reuse and duplicate content, posting limits) and
  `references/claims-and-compliance.md` (advertising law, banned claims, ad-policy rules), with every pointer to them in `CLAUDE.md`,
  `README.md`, `docs/`, `SKILL.md` (rules 5 and 6; the rules are now 1-9), the playbooks and the references.
- The `compliance` checklist: the key in every playbook (and `playbook.py check`), the "Compliance check" section printed by
  `playbook.py skeleton`, in `assets/edit-plan-template.md`, and the "Compliance" sections of the playbook guides; `reference_to_plan.py --genre`.
- `scripts/footage_overlap_checker.py` and its steps in the workflow; the evals `rejects-banned-claims` and the compliance grader of
  `routes-real-estate-tour`.

### Changed
- The Speed cell helpers (`SPEED_PRESETS`, `parse_speed`, `speed_factor`) live in `scripts/speed_curves.py`; `plan_scenes.py` reads the source
  ranges of the plans given with `--used` itself. Selftest group 7 tests `speed_curves.py`; group 7b checks with its own helper that
  `plan_scenes.py` reuses no range.

## [1.10.0] - 2026-12-04

### Added
- `scripts/rough_batch.py` (`rough_cut.py sessions | assign | batch`): a folder holding several projects. `sessions` groups the clips by shooting session with a
  labelled sheet each (and `--listen N`: Whisper hears the first 50 s of N clips per session), `assign` moves the clips into project folders (dry run unless `--apply`,
  a rename, a table `_projects.csv`), `batch` makes a campaign per project on the Workflow Hub, runs look and transcribe of all projects through one queue, and takes each project
  on to plan, refine and review as soon as it is ready, every one stopping at its own gate; `batch --export` encodes the approved projects through one pool of encoder sessions.
- `rough_cut.py transcribe | refine --jobs N` (default `auto`: min(4, CPUs / 4, free memory in GB)): N Whisper worker processes, each with its own model and CPUs / N threads,
  longest clips first, resumable, a worker that dies out of memory replaced (jobs go again with half the workers); `$SVK_WHISPER_THREADS` sets the threads of one model. `plan --jobs`
  analyses clips side by side and keeps each clip's audio energy in `WORK/energy/`; `review --jobs`: sheet rows in parallel, one ffmpeg per row, frames read from `look`'s strip when close enough.
- `scripts/_svk.py`: `boost_priority()` (Windows: above-normal priority and no EcoQoS for every Whisper process and command), `kill_tree()` / `_svk.py kill PID` (stop a step with its
  children), `svk_data()` / `share_dirs()` / `model_dirs()` / `venv_pythons()` (also `$SVK_DATA` at user level and `<data>/.svk/`), `auto_jobs()`, `whisper_threads()`.
- `doctor.py` says when `python` on PATH is the Microsoft Store stub and which Python to run; `flow_hub.py`, `align_captions.py`, `person_matte.py` and `_venv.py` find the venv, models and data
  folder the same way. Selftest 8c covers `--jobs`, the dying worker, `_svk`, sessions, assign, batch and the export gate.

### Fixed
- A background Whisper stalled on Windows 11 (0 % CPU for minutes, threads in *Ready*) until its priority was raised (`references/rough-cut.md` section 4, measured). With 4 workers on a machine
  short of memory, workers died with `mkl_malloc: failed to allocate memory`: `auto` counts free memory and a dead worker is replaced.
- Measured on 24 clips (same output byte for byte): `refine` 93 s → 32 s (2 workers), `plan` 5.9 s → 1.8 s (first) and 0.8 s (cached), `review --sheets` 7.7 s → 3.2 s.

## [1.9.0] - 2026-12-02

### Fixed
- `rough_cut.py look` cut footage that was fine: the camera's motion was the median of 9 tiles, so a hand or a shoe filling an overhead product shot read as a shaking camera (4 of 7 clips cut to a quarter, an 8.4 s clip left at 1.9 s). It is now the median of the 4 slowest tiles, and a shake or soft patch under 1.5 s between good frames no longer cuts a shot (`BRIEF`). The cattho skill says to be generous and to set a range by hand when the measure cut something that is fine. Selftest covers both.

### Added
- `scripts/flow_hub.py` + `assets/flow-hub/{index.html,hub.css,hub.js}` + `references/flow-hub.md`: real-time **AI Video Workflow & Storyboard Hub** (`http://127.0.0.1:8787/`, Python stdlib + Server-Sent Events `/api/events`, zero external dependencies). Discovers and visualises every video editing job under `$SVK_DATA/jobs/` across 8 canonical stages (`research`, `concept`, `footage`, `audio`, `plan`, `compile`, `storyboard`, `render`), with an All-Workflows matrix, a deep per-job multi-version (`v1`/`v2`/...) inspector, interactive scene-by-scene Storyboard cards (zoomable 9:16 frames, inline moving proxy playback, per-scene revision notes, 1-click **Approve** / **Request Changes** buttons), 1-click **`✂️ Mở trong CapCut`** export & desktop launcher, research & `analysis.json` tables, `concept.json` SVG energy curve, audio/SRT players, final MP4 players and a live SSE agent activity feed.
- `scripts/capcut_draft.py` + `assets/remotion-template/alpha.mjs`: added `from-project` (`--graphics alpha|text|both|auto`), telescoping frame-locked `tl_start`/`tl_end` sync (`0` frames drift, clamping `Voiceover`, `Music` and `SFX` to `project.duration`), single-bundle/single-Chromium **ProRes 4444 (`yuva444p10le`)** transparent Alpha layer rendering & lossless slicing (`<job>/render/out/capcut_alpha/<ver>/`, SHA-256 cached) for 100% pixel-exact Remotion 62-preset animations and karaoke captions on independent CapCut video tracks, `camera` zoom/pan `common_keyframes` (`uniform_scale.on = false`), native `text_tracks` fallback, `draft_cover.jpg` copy, and `--launch` (`capcut://` browser protocol + interactive desktop guard).
- Automatic + explicit live telemetry: `flow_hub.auto_hook(...)` wired into `inspect_footage.py`, `prepare_footage.py`, `align_captions.py`, `pacing_checker.py`, `plan_to_project.py`, `storyboard_overview.py` and `finish_video.py` updates `<job>/work/flow-state.json` and broadcasts SSE events automatically whenever a stage completes, alongside mandatory `flow_hub.py ensure` / `flow_hub.py update` / `flow_hub.py check-approval` rules in `SKILL.md`, `CLAUDE.md` and `AGENTS.md`.
- Flow Hub interface rebuilt: neutral light/dark themes with one accent, line icons, a project sidebar and overview table, an 8-stage pipeline, six tabs (Storyboard, Lớp chữ, Kế hoạch, Nguồn, Âm thanh, Thành phẩm), an activity column, URL routing (`#/job/<slug>/<tab>?v=`), keyboard shortcuts, local note drafts, and live updates deferred while the user types or plays media.
- Hot single-layer text editing: `POST /api/jobs/<slug>/overlay` + `capcut_draft.rerender_single_overlay()` re-render one overlay's ProRes 4444 clip in place (cached Webpack bundle, GPU ANGLE with software fallback, ~5–8 s) and refresh its Storyboard still, so an open CapCut draft picks up the new text.
- Campaigns with several videos (`scripts/hub_store.py`, `<data>/campaigns/<slug>/campaign.json`): create/edit campaigns, add or move videos, per-campaign live board of every video's flow; `flow_hub.py campaign create|add|list` and `flow_hub.py video create`.
- Live agent activity: an interactive 8-node flow graph per video with loop-backs (Storyboard → Kịch bản, Render → Biên dịch) and a per-step detail panel (step log, results, redo); `flow_hub.py log` (fine-grained "doing now" lines with progress) and `flow_hub.py flag` (needs-attention items with a suggested agent action); computed "Cần chú ý" hints.
- Campaign flow **create → rough cut of the source → videos**: the campaign page shows the three steps as blocks. Step 2 is the `/cattho` skill as a block flow (`check`, `inventory`, `kind`, `measure`, `plan`, `review`, `export`, `verify`, `report`) with a live status per phase, the loop `review → plan`, a human **review gate** (approve or ask for changes with a note) and each phase's log, results (clips counted, plan table, `review.md`, review sheets, outputs) and commands with the campaign's real paths. The user gives the raw-footage folder (or skips the cut); `rough_cut.py` and `inspect_footage.py` report their phases by themselves when their work folder is inside `<data>/campaigns/<campaign>/`, and after `export` the Hub updates the cut-source path of the campaign and of every video in it (`flow_hub.py rough config|update|source|status|check-approval`, `GET|POST /api/campaigns/<slug>/rough`, `/cfiles/`). A rough cut asked for in a chat opens its own campaign (`flow_hub.py rough start --source RAW`, or by itself on the first report of `rough_cut.py` when a Hub runs; badge “Từ chat”, a card on the overview and in the live strip), and `rough_cut.py look` grabs a strip of frames per clip: the campaign page shows a **storyboard of the raw footage** (frames, usable / bad stretches by reason, what was said, what the plan dropped and kept) clip by clip as they are measured (`GET /api/campaigns/<slug>/rough/clips`). New agent task "Cắt thô source video"; new-video form picks the video type (playbook). Selftest covers the flow.
- AI agent tasks from the UI: build, apply notes, render, redo a step, fix a scene, optimise, new version, plan or build a campaign, free-form. Tasks open a new local Antigravity agent conversation through the documented `ConversationService` (session kept in memory only, `/api/bridge` CLI-only) and mirror its run state, or wait in a queue for any chat agent (`flow_hub.py task next|list|show|update|create`, `flow_hub.py bridge connect|status`). New Agent page; AGENTS.md / SKILL.md rules for taking and reporting tasks.

## [1.8.0] - 2026-12-02

### Added
- `scripts/storyboard_overview.py`: pre-render panoramic **Overview Storyboard** and scene-by-scene review generator that turns `project.json` (plus optional `edit-plan.md`) into one high-resolution full-video card board (`.jpg`/`.png` + interactive `.html`), a **detailed scene-by-scene Storyboard Markdown document (`.md`)**, and a `.json` manifest. Selects component-aware settled timestamps per scene (accounting for `thumbs` `+@"word"` card delays, `compare` sweeps, staggered `checklist`/`specs`/`kickerBar` rows, and `emphAt` beats, while splitting non-overlapping sequential overlays in one scene into `03a`/`03b` so no text animation is hidden), renders 9:16 composited keyframes via `stills.mjs`, and pairs every unobstructed 9:16 frame with its scene #, timing, beat badge, overlay preset + copy, clip/camera/transition, shot note and spoken voice line. Includes `--no-remotion` ffmpeg proxy/slate fallback for offline checks.
- Hard pre-render Storyboard approval gate across `SKILL.md` (Rule 10 + human decisions + Step 7), `CLAUDE.md`, `AGENTS.md`, `docs/WORKFLOW.md`, `references/{remotion-output,hyperframes-flow,agency-pitch-recipe}.md`, and `plan_to_project.py` / `new_remotion_project.py` CLI output: every agent must generate and present the scene-by-scene Storyboard (`.jpg` + `.md`) and **stop to wait for human approval** before running `npx remotion render` or `npx hyperframes render`. `setup.sh` now installs and checks skills in both `~/.claude/skills` and `~/.gemini/config/skills` when present.
- `assets/remotion-template/stills.mjs`: reuses a single `openBrowser()` Chromium instance across `selectComposition` and all `renderStill` frames (~3-5x faster multi-still batches), and adds `--html-shot board.html out.jpg [--width W]` for full-board HTML storyboard capture.

### Fixed
- `scripts/contact_sheet.py` & `scripts/match_colour.py`: use `shutil.copyfile` / `shutil.move` instead of `Path.replace` when moving temporary files out of `tempfile.TemporaryDirectory()`, fixing `WinError 17` on Windows when `TEMP` and `--out` live on different drives.

## [1.7.0] - 2026-11-30

### Added
- `/timeline`: a third skill, `skill/timeline/SKILL.md`, installed, checked and packaged by `setup.sh` (now one `SKILLS` list for all of them). It turns a rough cut into CapCut desktop projects that point at the original footage, nothing re-encoded: from a `/cattho` result (`_log/source.json`, written by `export` from now on), a work folder, or raw footage (the `/cattho` loop without the export). `doctor.py` warns when it is not installed.
- `rough_cut.py capcut`: per group, a draft of the picks in line order (voice-only picks in place), one of the silent shots and one of the other takes (`--no-alternates`), canvas from the footage turned upright (`--canvas`), `--names vi`, `--dry-run`, `--replace` (moves the old draft aside, never deletes); the timelines are kept as JSON in `WORK/capcut/`.
- `scripts/capcut_draft.py`: `write` (any timeline JSON to a CapCut draft: the content and its copies, `Timelines/`, meta and media panel, an entry in CapCut's draft list backed up once; refuses while CapCut runs), `check` (the template against the newest draft CapCut wrote on this machine), `template --from DRAFT` (rebuilds the template after a CapCut update, blanking ids, paths, names and the proxy list, refusing any leftover path), `list`. `assets/capcut/draft_template.json` taken from CapCut 9.9.0 (Windows). `references/capcut-timeline.md`; selftest group 8b writes, refuses and replaces a draft and checks it frame by frame.
- The editor's commands, five skills installed by `setup.sh` beside the others: `/phude` (captions for a finished video made anywhere), `/lamtieng` (its sound), `/suafootage` (raw clips corrected for an editor), `/khopmau` (clips' colour matched to a reference clip), `/phantich` (a reference video taken apart into a recipe). Selftest group 15 now checks that every folder of `skill/` is in `setup.sh`'s `SKILLS`, names itself in its frontmatter and names only scripts and references that exist; `doctor.py` warns for each command not installed.
- `scripts/burn_captions.py`: from `align_captions.py`'s SRT and word times, an `.ass` in the kit's caption layout (whole phrases, two lines at most, foot at y 1340 of 1920, 58 px at 1080 wide, the spoken word highlighted, or `plain`) and a copy with it burned in (libass). Selftest group 4.
- `scripts/match_colour.py`: Reinhard colour transfer in CIE Lab to a reference clip, `--match frame` (mean and spread) or `skin` (skin pixels only, a shift, for people in different places), `--strength`, `--region`; a 33-point `.cube` per clip for CapCut / Premiere / DaVinci, the matched clip (Hald CLUT), `compare.png` and the delta E before and after measured on the result. `references/image-processing.md` section 7b; selftest group 13.
- `process_audio.py video`: a video's own speech through the voice chain and the master level (-14 LUFS, -1 dBTP) in one step, the picture copied whole. Selftest group 12.
- `prepare_footage.py --keep`: corrected clips for an editor instead of 9:16 proxies (own shape, size, frame rate, name, sound AAC 320k); refuses to write into the source folder. Selftest group 13.

### Fixed
- `/cattho` (1.6.0): its `argument-hint` held `ghi chú: ...` unquoted, so the frontmatter was not YAML and Claude Code showed the title instead of the description (the skill did not trigger on words like "cắt thô"). Every command quotes it now; selftest group 15 rejects an unquoted value holding `: ` or ` #`.
- `prepare_footage.py`: an unreadable clip stopped with a `KeyError`; it now names the file and the reason. `--fix rotate` hid the corners only for 9:16 frames; it now uses the frame's own shape. `image-processing.md` named a `--proxy-height` option that does not exist (`--height`).

## [1.6.0] - 2026-11-30

### Added
- `/cattho`: a second skill, `skill/cattho/SKILL.md`, installed (and checked, and packaged) by `setup.sh` beside `short-video-editing`. Typing `/cattho <source folder>` runs the whole rough cut of raw footage of any kind: machine check, archives, inventory, the kind chosen by measurement, transcribe + look, plan, refine, the review by reading and looking, export once, verification, a Vietnamese readme and the report. `doctor.py` warns when it is not installed.
- `rough_cut.py look`: the picture of every clip at 10 fps (record-button head and tail, black, blown, soft against the clip's own detail, whip pan, shake). Camera motion is the median of a 3 x 3 grid of phase correlations, so a moving subject is not read as shake (measured on a 164-clip shoot: tripod p95 0.006, a camera carried in the hand 0.053, threshold 0.012).
- `rough_cut.py plan --kind auto|talk|silent`: clips that keep no line become silent shots (their usable picture minus anything said); `silent` ignores the sound and needs no transcript (product, food, property B-roll, events, music). `export` writes them to `03_broll/` (`_a`, `_b` when a clip holds several) and joins them into `00_ROUGH-CUT_<group>_BROLL.mp4` (`_CANH` with `--names vi`); `edits.json` `"broll"` takes a list of ranges or `[]`.
- `rough_cut.py review`: `soft` / `shaky` / `dark` / `whip` flags on picks, `--person` flags picks with nobody in frame (the person model), a table and a sheet of the silent shots. Selftest group 8b: a silent case (black, shaking, soft stretches).

## [1.5.0] - 2026-11-29

### Added
- `scripts/rough_cut.py`: the rough cut (selects) of raw talking takes, from one sub-folder per speaker: `transcribe` (Whisper on levelled audio, no prompt), `plan` (slate/countdown, retakes, false starts, fragments, head stutters, crew talk and dead air out; handles snapped to the voice and kept 0.12 s off dropped neighbours; the takes of each line grouped and the last complete one picked), `refine` (each pick transcribed alone and tightened only where something is dropped), `review` (words and flags per pick, `--sheets` three frames per pick to find picks with nobody in frame), `export` (selects, alternates, b-roll, voice-only picks, the joined rough cut and a cut log; Intel QSV / NVENC / AMF when one really opens, else x264). The human's decisions go in `edits.json`. `references/rough-cut.md` (rules, thresholds, the review, pitfalls measured on a 164-clip shoot); selftest group 8b.

## [1.4.1] - 2026-11-29

### Added
- `overlaysOnly` in `project.json` (`plan_to_project.py --overlays-only`): the overlays and captions on a transparent frame, no footage or sound, rendered as ProRes 4444 with alpha to lay the kit's graphics over a cut made in CapCut or Premiere (`references/remotion-output.md`, "Graphics for an edit made in another editor").

### Fixed
- Text was cut by its own box (the top of capitals and their marks, the italic overhang, the outline) and its shadow showed as a hard grey rectangle behind the words: CSS applies a `filter` before a `clip-path`/`mask`, and the wipes put both on one element whose box is one line high. `FxText` now draws the shadow on an outer layer and the wipe's clip or mask on an inner layer padded by half a line and the outline (in px of the text, not the inherited 16 px); `softwipe`, `maskwipe`, `split`, `slice`, `flap` and the scribble exit leave room round the glyphs; the reveal wipes of `tripleStack`, `kickerBar` banners, the `dropCap` emphasis, the `propText` badge and ribbon and the `stickyNote` use `revealClip()` (open on every side once revealed); `MaskRise` (every `title`) clips only its bottom edge. Measured on a 56 s alpha render of 27 kit overlays: frames with a straight cut edge 114/280 -> 2/280 (both the moving edge of a wipe).
- Stacked lines overlapped in ink (a serif lead's descenders on the marks of the capitals under it, "nhưng chẳng biết" over "BẮT ĐẦU"): lines were laid out box to box 2-4 px apart, but Vietnamese stacked marks rise above a 1.1-line box and descenders hang below it. New `components/text/ink.ts` measures each line's real glyphs with canvas text metrics in the rendering font and gives it margins for its overhang, half its outline and a 4 % clearance; `FxText`, `StrokedSpan` and `OutlinedWord` (every stacked line of `contrastPair`, `phrase`, `tripleStack`, `stickyNote`, `propText`, `dropCap`, `cashRain`, `laurelCrest`, `kickerBar`) use it. A `stamp` line also keeps room for its frame; the `kickerBar` kicker sits on the main word's shoulder (above its ink) instead of 0.72 of its size into it; the `tripleStack` cross marks sit beside the main line, centred, clear of a kicker. Checked on stills of all 62 gallery presets and the 27 overlays of a real plan.
- `plan_text.py`: when two overlays touched, the earlier one's end was set to its own start (the tuple from `nudge_away_from_cuts` was unpacked the wrong way round), so about half of the planned texts lasted 0 s.
- `PropText.tsx` & `plan_text.py`: `prop=plate` and `depth="behind"` now stack the illustrated prop cleanly above the headline (and optional `lead`/`sub` lines) instead of drawing the icon on top of the middle glyphs.
- `align_captions.py`, `_venv.py`, `doctor.py` & `setup.sh`: support `$SVK_DATA/share/venv` alongside `~/.local/share/short-video-kit/venv`, and fall back from `compute_type="int8"` to `"int8_float32"` when `faster-whisper` hits an `mkl_malloc` `RuntimeError` on Windows 11.

## [1.4.0] - 2026-11-28

### Added
- AI Text Animation Kit (`Fx.tsx`, `Phrase.tsx`, `Lockups.tsx`, `Editorial.tsx`, `PropText.tsx`): 6 new Remotion text effects (`softwipe`, `glowburst`, `blurpop`, `scribble` brush-erase exit, `zoomslam`, `archdrop`; 28 total), extended `phrase` (`order=emph-first`, `exit=scribble`, `align=stagger`) and `pill` (`variant=glass`, `outline=royal|ink`), 5 compositional & stateful lockups (`dropCap`, `slotSeq`, `contrastPair`, `prefixSwap`, `kickerBar`), 5 editorial & authority lockups (`dualSplit`, `tripleStack` in `script`/`pill`/`oval`/`cross` modes, `laurelCrest` golden laurel wreath & curved `<textPath>` arc CTA, `stickyNote`, `cashRain` 3D falling banknotes), and 2.5D prop-depth text (`propText` with 14 pure-SVG animated props).
- `scripts/plan_text.py`: semantic text choreographer routing timed spoken words (`words.json` / `.srt`) onto non-repeating typography lockups and prop-paired graphics clear of scene cuts, plus `--gallery` to build a 62-preset footage-free Remotion showcase project.

### Fixed
- `analyze_reference.py`: guard `packets[("flash",)]` when more than 16 unique transition observations fill the evidence cap before flashes are recorded.
- `Grid.tsx`: merge 96 wavy grid line elements into 2 SVG `<path>` nodes for ~15x faster Remotion frame rendering.

## [1.3.0] - 2026-11-20

### Added
- The creative layer (`references/creative-direction.md`): `concept.py` (the idea of a video: feeling, tension, a returning motif, ONE signature move, the restraint of the vocabulary, the energy curve; `check` against a plan, `lock` a chosen direction's
  vocabulary), `directions.py` (three different directions from one plan and one concept, from the axes of `assets/style-axes.json` built only from catalogue ids, with `compare.md`, `--keep`, `--retime`, `--stills`; the same `--seed` gives the same plans)
  and `style_ledger.py` (a memory of the style of finished videos; a repeat of the last eight is flagged and `directions.py` steers away from it). Selftest group 14f. `SKILL.md` step 1a, `docs/WORKFLOW.md` and `CLAUDE.md` put the idea before the plan.

## [1.2.0] - 2026-11-19

### Added
- `textbox` overlay: text in a box you give (`box=x,y,w[,h]`), measured with the real font by `@remotion/layout-utils` (pinned 4.0.540, lockfile regenerated; `fontReady.ts` makes the measurement wait for the font), wrapped at word
  boundaries, shrunk to fit, never drawn outside the box sideways; colour, outline, background plate, alignment, case and any text effect are keys. `reference_to_plan.py` now writes a sample's text slots as `textbox` rows in the sample's own box,
  size, ink and entry effect (`--text-component phrase` keeps the older blocks).
- `layout_check.py`, run by `plan_to_project.py` after every build: text against text, the captions (and their hide bands), the speaker's head, TikTok's right rail and the frame edge.
- `analyze_reference.py --compare` pairs the text events of the recreation with the sample's by time (when, where, how big, how it enters).
- Plan tables: `\;`, `\|` and `\/` write a literal semicolon, pipe and slash between spaces; a mistyped key of `textbox`, `phrase` or `pill` is reported instead of ignored.

### Fixed
- `title` no longer drops the lines between the first and the last (they joined the lead line); `End=auto` of a `phrase` counts its `lead` and `emph` text; a textbox is not judged by the zone-overlap rule.

## [1.1.0] - 2026-11-19

### Added
- Reference mode, so a sample video drives the edit instead of a genre's defaults: `reference_to_plan.py` writes a first-draft plan from `analyze_reference.py`'s `report.json` (the sample's shots, transitions, camera moves,
  text slots and caption track; the user's footage cells and words), the neutral playbook `reference` (no genre numbers), `pacing_checker.py --reference report.json` (the sample's own shot lengths and runtime; rhythm rules are
  warnings, gaps and overlaps stay errors) and `playbook.py suggest --reference` (a request that names a sample picks `reference`). `SKILL.md` step 1b says the sample wins over the genre. Selftest group 14e.

### Changed
- `pacing_checker.check()` reports rhythm rules through one helper so a plan can be judged softly; genre playbooks behave exactly as before.

## [1.0.0] - 2026-11-16

First packaged release.

### Added
- Packaging: `VERSION`, this changelog, `LICENSE`, a lockfile for the Remotion template (`package-lock.json`, every platform's optional
  binaries), compatible-range pins for `numpy` and `onnxruntime`, the version shown by `doctor.py` and `./setup.sh --check` (and a warning when the
  installed skill is another version than the repository), and a selftest group that guards all of it (group 15).
- Showreel transition pack (experimental, Remotion only): `gridFlash`, `cropPop`, `cropNegative`, `flashWipe`, `blackFlicker`, `zoomFade`;
  the `timelinePanel` overlay; `find_occluders.py` and `reverse_clip.py`; recipes in `references/transition-pack.md`.
- `skin_check.py` is documented and tested (it measured skin tones under a grade but was in no document and no test).

### Changed
- Documentation counts (techniques, transitions, selftest groups, sound files) now match the code; the README states what was verified on Windows.

## Before 1.0.0

Kept as a summary of the git history (`git log` has the detail).

- 2026-11-15: object drop technique (`objectDrop`, `impact`, `+jolt`, `object_cutout.py`); five more CC0 sounds; the selftest runs on Windows;
  `SKILL.md` frontmatter parses in YAML loaders; the repository converted to English.
- 2026-11-13: setup covers the optional extras (OCR, person model, static ffmpeg) and checks dependency drift; the technique catalogue
  (`techniques.json`, `technique.py`), the browser timeline editor (`editor.py`) and reference-video analysis (`analyze_reference.py`).
- 2026-11-11 to 11-12: the agency-pitch flow (cards over an animated grid, lip-synced takes, `finish_video.py`, `check_lipsync.py`);
  prompt templates for any genre and for a batch; the content-rights policy file renamed to `policy.md`.
- 2026-11-09: HyperFrames as a second renderer; CapCut-style hits and a CapCut technique catalogue; keyframed camera in both renderers.
- 2026-11-07: genre playbooks, footage and audio processing, beat cuts and speed ramps; `doctor.py` (a fresh machine or chat can install and use the whole skill).
- 2026-11-05 to 11-06: the first versions: the skill, the scripts, `setup.sh`, the data-driven Remotion template, motion graphics, camera and
  sync tooling, sound design with licence-safe sounds, the before/after card, the viewer-first layout, batch planners and the content-rights policy.
