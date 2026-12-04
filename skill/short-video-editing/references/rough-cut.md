# Rough cut of raw footage (selects): talking takes and silent shots

A shoot where someone talks to camera comes back as dozens or hundreds of clips: each starts with a slate ("ok, two,
three"), many end with "again", some are false starts, some are talk with the crew, some were filmed with the camera
pointing elsewhere. The rough cut is the editor's first pass: **which take of each line, which seconds of it, nothing
else.** It is not the fine cut: pauses between thoughts stay, nothing is graded, there are no effects, cuts are hard.

Footage where nobody talks (product, food, property, fashion B-roll; events, travel, music) gets the same treatment by
its picture: every usable stretch of each shot, without the press of the record button, black frames, focus hunting, a
shaking camera or a whip pan (section 2b).

`scripts/rough_cut.py` does it in six steps; the `/cattho` command (the `cattho` skill, installed by `setup.sh`) runs the
whole loop for any kind of footage, review included. Reading what it wrote (steps 3 and 4) is part of the job: the rules
find almost everything, the human eye finds the rest, and it costs minutes before encoding, hours after.

## 1. The steps

```bash
W=$SVK_DATA/jobs/<job>/work/rough-cut                     # outside the repo
python scripts/rough_cut.py transcribe RAW --work $W      # Whisper per clip (levelled audio, no prompt): ~1 min of CPU per 5 min of footage
python scripts/rough_cut.py look RAW --work $W            # the picture of every clip (run it at the same time as transcribe)
python scripts/rough_cut.py plan RAW --work $W            # pass 1: the rules below -> plan.json, plan.md  (--kind silent: no speech)
python scripts/rough_cut.py refine RAW --work $W          # pass 2: each pick transcribed alone, tightened only where justified
python scripts/rough_cut.py review RAW --work $W --sheets --person   # review.md (words + flags per pick, the silent shots) and the sheets
#   read review.md and LOOK at the sheets; write edits.json; run plan + refine + review again until nothing is flagged
python scripts/rough_cut.py export RAW --work $W --out OUT [--names vi]   # encode ONCE: hardware encoder when one opens
python scripts/rough_cut.py capcut RAW --work $W --name "PROJECT" [--names vi]   # or/and: CapCut drafts on the originals, nothing encoded
```

`RAW` holds one sub-folder per speaker or subject (or the clips directly). Out, per group: `00_ROUGH-CUT_<group>.mp4` (the picks
in shooting order), `00_ROUGH-CUT_<group>_VOICE.mp4` (voice-only picks), `00_ROUGH-CUT_<group>_BROLL.mp4` (`_CANH` with
`--names vi`: the silent shots in shooting order), `01_selects/` (one file per line: `L###_<clip>`,
`_a`/`_b` when a long pause split it, `_t1`/`_t2` when one clip holds two takes of the line), `02_alternates/`, `03_broll/`
(`<clip>.mp4`, or `<clip>_a`, `_b` when the clip holds several usable stretches), `04_voice-only/`, and `_log/cut-log.md` + `.csv`
(every clip: seconds kept, file, words, why the rest was dropped). `--names vi` gives the folders Vietnamese names
(`01_take-chon`, `02_take-phu`, `03_canh-khong-thoai`, `04_giong-doc-khong-hinh`).

`capcut` (the `/timeline` command) writes the same plan as CapCut drafts instead of files: `PROJECT <group>` (the picks in line
order, voice-only ones in place), `... CANH` / `BROLL` (silent shots) and `... TAKE-PHU` / `ALT` (the other takes); CapCut closed
first. `export` leaves `_log/source.json` (RAW and WORK) so `/timeline` can start from the result folder later. Format and traps:
`references/capcut-timeline.md`.

Without a script the order is the shooting order. With one, the editor reorders the selects; the line numbers make that
quick.

**Many clips, many CPUs.** `transcribe` and `refine` take `--jobs N` (default `auto` = min(4, CPUs / 4, free memory in GB)): N worker
processes, each with its own model and CPUs / N threads (`$SVK_WHISPER_THREADS` sets the threads of one model), the longest clips first,
a JSON written per clip so a stopped run resumes. A worker that dies for lack of memory (`mkl_malloc: failed to allocate memory`) is
replaced and its jobs go again with half the workers, down to one. `plan` and `review` take `--jobs` too (clips analysed, sheet rows
grabbed, at once). `plan` keeps each clip's audio energy in `WORK/energy/`; `review --sheets` makes a row with one ffmpeg (three seeks)
and reads a frame `look` already grabbed when one lies within 0.4 s. On Windows the scripts put themselves at above-normal priority
and out of power throttling (section 4: without it a background Whisper stalled).

## 1b. Several projects in one folder

A shoot day can leave clips of several projects in one folder (measured: 437 clips, 126 min, five projects, seven shooting sessions).

```bash
python scripts/rough_cut.py sessions ROOT --work-root WR [--listen 3]   # clips grouped by shooting session + a labelled sheet per session
#   LOOK at WR/sessions/session_NN.png (and the lines Whisper heard in the first 50 s of --listen N clips per session): name the projects
python scripts/rough_cut.py assign ROOT --work-root WR --map projects.json            # dry run: {"Project": ["session:1", "CLIP.MP4"]}
python scripts/rough_cut.py assign ROOT --work-root WR --map projects.json --apply    # MOVES the clips into ROOT/<project>/ (a rename, no copy)
python scripts/rough_cut.py batch ROOT --work-root WR [--silent A,B] [--jobs auto]    # look + transcribe of ALL projects through one queue;
#   a project that has its transcripts and its picture measure goes on to plan -> refine -> review --sheets at once; each ends at its own gate
python scripts/rough_cut.py batch ROOT --work-root WR --export --out-root OR [--approve A] [--jobs-export 2]   # the approved projects, ONE encoder pool
```

A session starts after a gap of more than 40 min (`--gap-min`) between modification times. A clip filmed on another day that belongs to a
project (a voice-over recorded separately: its picture shows the room, not the shoot) is the one case where the picture says nothing:
`--listen` has Whisper hear its first 50 s, and the human names the project. Each project is a campaign on the Workflow Hub
(`flow_hub.py`, section 5b of `flow-hub.md`) with its own review gate; `--export` encodes only the projects approved on the Hub (or named in
`--approve` when the human approved them in the chat) and counts `--jobs-export` over the whole group: a hardware encoder has a limit on
sessions, so two projects exporting at once must not take twice the sessions.

## 2. The rules (pass 1, per clip)

| Rule | How it is found | Status in plan.md |
|---|---|---|
| Slate / countdown | A Whisper segment that starts with cue words containing two numbers ("ok hai ba", "2, 3") or ok / action; also two number words inside the first 10 words of a line | `cue` |
| Director's cue, retake called | "lại luôn", "lại đi", "làm lại", "cắt", "again", "cut" at the end of a line or right after it | `ng-retake` |
| False start | A unit whose opening (4 words) comes again within the next 3 units, and what follows is not shorter; then the scan jumps to the retake, so a retake is never marked by a later unit | `ng-restart` |
| Fragment | A short piece that only repeats the opening of an earlier complete take in the same clip | `ng-fragment` |
| Stutter at the head | The same word pair twice within 4 words ("chưa đến chưa đến") | `stumble` |
| Crew talk | A line of at most 12 words matching crew phrases ("anh ơi", "đợi em", "tắt luôn", a question to "anh") | `crew-talk` |
| Scraps | Fewer than 4 words | `short` |
| Dead air | A pause longer than 1.6 s inside a take splits it (two ranges); shorter pauses stay | — |

Each kept stretch gets handles: 0.30 s before, 0.45 s after, snapped outward to where the voice energy really starts and
ends (floor + 8 dB, at most 0.5 s / 0.8 s), but never closer than 0.12 s to a dropped neighbour (the handle once put
"three" of the countdown back in front of every line).

**Takes of one line:** consecutive segments (within six lines) whose words match (ratio ≥ 0.45 on the whole, or the first
six words) are takes of one line. The pick is the **last** take with at least 80 % of the most complete take's words (the
director stops when it is right), counting distinct word pairs so a phrase said three times does not win. A lone remark
under 8 words is an alternate, not a pick.

**Pass 2 (`refine`):** each pick is transcribed again on its own. Whisper on a 10 s range times words far better than on a
70 s clip (pass-1 word times drifted by up to 4 s in long takes). The same rules run, but a cut only moves where pass 2
found something to drop (a slate, a retake, crew talk). Whisper hearing nothing is not a reason to cut: unconditional
tightening cut 3.7 s of real speech off one take.

## 2b. Silent shots: the picture (`look`)

`look` decodes each clip once at 10 frames a second into a 256 x 256 grey copy and measures, per frame:

| Problem | How it is found | Threshold |
|---|---|---|
| Record button | the first 0.5 s and the last 0.7 s of every clip | `HEAD`, `TAIL` |
| Black / lens covered, blown out | mean luma | < 0.07, > 0.93 |
| Soft (focus hunting, motion blur, something close in front of the lens) | mean absolute Laplacian against the clip's own 90th percentile | < 45 % |
| Whip pan | camera motion in one tenth of a second | > 8 % of the frame width |
| Shaking camera | camera motion minus its 1 s average, averaged over 1 s | > 1.2 % of the frame width |

The camera's motion is read from a **3 x 3 grid** of phase correlations between consecutive frames: the median of the **4 slowest
tiles**. Measured on a real shoot: the whole-frame correlation followed the subject (a presenter laughing and turning, a laptop
held up) and called a tripod shot shaky; the median of all 9 tiles fixed that (shake p95 0.006 on tripod clips) but still read a
hand scrubbing a shoe, or a hand pouring, that fills most of an overhead product shot as a shaking camera: on a product shoot
(7 overhead 4K clips, camera on a stand) 4 of 7 clips were cut to a quarter of their length, 3.6 s of an 8.4 s clip flagged
"shaky" while the frame was steady. A camera that really shakes moves **every** tile, a subject does not, so the 4 slowest tiles
keep a subject out of the estimate: the same clips then show 0.003 (0.4 s over the threshold) against 0.03-0.06 for a camera
jittered by 9-40 px (a synthetic clip with a subject covering most of the frame: median of 9 tiles 3.3 s of "shake", 4 slowest 0 s).
A shake or soft patch shorter than 1.5 s between good frames (a 0.4 s shake measures about 1.1 s after the 1 s smoothing) is **not
cut**: it is part of the shot and the fine cut trims it. A rough cut is generous: it removes what is clearly unusable (record-button
head and tail, dark, blown, whip, a long shaking or soft stretch), not what is merely imperfect. Someone walking close past the lens
still reads as shake or soft: that stretch is unusable anyway.

`plan` (default `--kind auto`) turns every clip that keeps **no line** into silent shots: its usable stretches of at least
1.5 s, minus anything said in it (0.3 s margin: lips moving in a cutaway are useless). `--kind silent` ignores the sound
entirely (music, events, ambience; Whisper is not run) and `--kind talk` makes no silent shots. A shot is kept whole however
long it is: choosing the moment inside it is the fine cut. Picks are never cut by the picture: the review flags them.

Not judged: whether the shot shows the right thing, framing, continuity, two shots of the same framing (look at the sheet).
Detail is relative to the clip, so a clip soft from start to end passes: the sheet shows it.

## 3. Review before export (the step that saves the hours)

`review.md` lists every pick with its words and flags: `count` (still starts with a countdown), `cue` (ends with ok /
again), `dup Lnnn` (the same words as another pick, whole text ratio ≥ 0.55 at a similar length: two takes of one line both
picked), `crew?`, `soft` / `shaky` / `dark` / `whip` N s (picture problems inside the pick, from `look`) and, with `--person`
(the 168 MB person model of `person_matte.py`), `nobody?` (no person in 3 frames: likely a voice-only take). Measured: two takes of one opening line scored 0.58, while versions of a shared CTA (the same
opening sentence, "Text A…", continued differently for different videos) scored at most 0.47 on the whole text but up to 0.90 on the first six words, so only the
whole text is used. Takes Whisper heard very differently (0.22-0.29) are found by nobody but the reader: read the picks of
each opening line side by side. `--sheets` writes three frames per pick: **look** for picks with nobody in frame
(camera on the river, an empty chair, a lens covered): their voice is usable, their picture is not: `voice_only`.

Then put the decisions in `edits.json` (format in the script's help) and run `plan`, `refine`, `review` again:

| Seen in review | edits.json |
|---|---|
| Crew talk the rules missed | `"clips": {"SPK/CLIP.MP4": [[a, b, "drop", "crew-talk"]]}` (drops chunks inside a..b) |
| A false start inside one long line | `[[a, b, "trim", start_word_time, null]]`: get the word time from pass 2's transcript |
| Two picks of one line | `[[a, b, "alt"]]` on the one to demote |
| A take of a different line lost to grouping | `[[a, b, "pick"]]` |
| Nobody in frame | `"voice_only": {"SPK": ["CLIP"]}` |
| A silent shot worth keeping, or a better range | `"broll": {"SPK/CLIP.MP4": [0.0, 3.9, "note"]}` (or a list of such) |
| A silent shot that is empty, accidental or repeated | `"broll": {"SPK/CLIP.MP4": []}` |
| A pick flagged `soft` / `shaky` with a clean other take | `[[a, b, "alt"]]` on it, `[[a, b, "pick"]]` on the clean take |

## 4. Measured on a real shoot (two speakers, 164 clips, 49 min, Sony XAVC 1080p59.94 vertical)

- **Level the audio before Whisper.** The slate (the operator, near the camera) was −15 dB, the talent on the lavalier
  −30 dB; Whisper normalises per 30 s window and missed whole lines after the countdown. `dynaudnorm` (in `NORM_AF`)
  fixed it.
- **No initial prompt.** With a prompt of product words, Whisper transcribed "ok, hai, ba" and stopped (a 14 s take came
  back as three words). Without a prompt the line came back. `--prompt` exists; use it only if a test clip proves it helps.
- **Decode with ffmpeg, not faster-whisper's PyAV path:** an older PyAV raised `open() got an unexpected keyword argument
  'metadata_errors'`; the script always feeds Whisper an array decoded by ffmpeg.
- **Whisper `small` misspells Vietnamese** ("phòng mềm" for "phần mềm"): good enough to find and group lines, never
  captions. Two takes of one line were twice heard too differently to group (fixed in review with `alt`).
- **"Bác" alone is not a countdown word**: Whisper writes "Bạn" (you) as "Bác"; treating it as "ba" (three) cut the first
  word of lines. A countdown needs two number words.
- **Voice-only picks:** 13 of 64 picks had nobody in frame (voice-over recorded with the camera on the scenery, a covered
  lens). Words cannot find them. `review --person` (3 frames per pick through the person model) flagged 12 of the 13 and no
  other pick, in 1.5 min; the one missed had passers-by in frame. Still look at the sheet.
- **Picture flags on a talking shoot:** after the grid median, only 8 of 164 clips had a problem, all real: a camera carried
  while the mic was tested, people walking close past the lens, the operator panning away at the end of a take. `look` took
  3.7 min for the 49 min of 1080p59.94 with 4 jobs.
- **Encode once.** The first run exported everything, then reviewed, three times: about an hour of encoding thrown away.
  Review on the plan costs minutes. `export` uses Intel QSV / NVENC / AMF when one really opens (tested with a 0.2 s
  encode, since being listed by ffmpeg is not enough), else x264 CRF 16 `fast`.
- Timing with the tool (16-core CPU, Intel QSV): `plan` 1 min, `refine` seconds when pass 2 exists (about 3 min to
  transcribe 64 picks), `review --sheets` 45 s, `export` about 10 min for 173 files and 27 min of output plus the joined cuts
  (x264 CRF 16 took 20-25 min for the same). Transcribing 49 min of raw: about 10 min.
- One clip can hold two takes of one line (two alternates): they are numbered `_t1`, `_t2`; before that, the second
  silently overwrote the first, and two encoders writing one file crashed the export. `export` now refuses to start if two
  ranges would write the same file.
- Result: 25 min of raw per speaker → 4-7 min of picks; the dropped material was mostly slates, retakes and the walk
  in/out of frame.

### Windows 11, many projects at once (measured 04/12/2026: i5-14400 with 16 threads, no NVIDIA GPU, Intel QSV; 437 clips, 126 min, 5 projects)

- **A background Whisper stalled.** Run in the background (`Start-Process`, a hidden PowerShell) faster-whisper stopped: 0 % CPU for minutes,
  no child process, its compute threads in the *Ready* state while the machine used about 30 % of its CPU; once all five processes at the
  same time. Raising the class to `AboveNormal` started it again at once (0 to 12.5 s of CPU in 8 s). So `boost_priority()` (`_svk.py`) puts
  every Whisper process (and each command's main process) at ABOVE_NORMAL and opts it out of power throttling (EcoQoS); an above-normal
  class is not inherited by children, so each worker raises itself. Checked here: parent and both workers `AboveNormal`, a `transcribe
  --jobs 2` in the background beside `look --jobs 6` ran to the end.
- **Threads were not the cause.** `cpu_threads` 16, 8 and 6 stalled beside `look`, 4 did not: the same stall. One 16-thread process never
  finished the 126 min; five processes of 3 threads (one per project) next to `look --jobs 6` did it in about 28 min. Hence N workers with CPUs / N
  threads each, and `$SVK_WHISPER_THREADS` for the threads of one model.
- **Memory limits the workers.** On a 16 GB machine with 3-4 GB free, 4 workers (about 1 GB each: model, audio, MKL scratch) died with `mkl_malloc:
  failed to allocate memory`, 3 workers died once in two runs. `auto` counts free memory, and the pool replaces a dead worker (selftest kills one).
- **Timing on that machine** (24 clips of 1080p60, 4.1 GB, 6 min of speech; same plan.json, review.md and sheet byte for byte as before):
  `transcribe` 212 s with 1 worker, 160 s with 2, 147 s with 3 (the CPU is shared, so the gain is 1.3-1.4x here, not Nx); `refine` of 10 picks
  93 s then, 32 s with 2 workers; `plan` 5.9 s then, 1.8 s now (first run), 4.3 s then and 0.8 s now (second run, energy cached);
  `review --sheets` of 10 picks 7.7 s then, 3.2 s now. The 183 s first `plan` of the real shoot (28 clips, busy CPU) came back as 8 s on the second
  run: the first run decodes every clip's audio once from a cold disk, now in parallel and kept in `WORK/energy/`. It could not be reproduced on
  warm files, so that figure is not claimed.
- **Stopping a step on Windows:** `venv\Scripts\python.exe` is a launcher, the work is a child process. Stopping the parent left a 16-thread
  Whisper running (two processes on one project). Stop the whole tree: `python scripts/_svk.py kill PID` (`taskkill /T /F`).
- **Where the kit's data lives.** `$SVK_DATA` was set for the user but not in the agent's shell, and the venv and the models sat under
  `$SVK_DATA/.svk/`: the scripts now read the user-level variable (the registry on Windows) and look in `<data>/share`, `<data>/.svk/share`,
  `<data>/models` and `<data>/.svk/models` (`python scripts/_svk.py where` lists them). `doctor.py` says when `python` on PATH is the Microsoft Store
  stub and which Python to run instead.

## 5. What it does not do

- It does not listen. "The last complete take" is a rule about words, not performance; say so, and leave alternates.
- It does not judge focus or shake: a pick may contain a short soft or shaky stretch (`inspect_footage.py --measure`
  measures shake per clip).
- A countdown or cue right before the first word, which pass 1 did not hear, can sit inside the first second of a pick: the review table shows
  no `count` flag because the words do not contain it (measured: 4 of 5 picks of one speaker, "ok, hai ba" 0.8 s before the line). After
  `export`, transcribe the joined cut again and read its edges; a pick that starts early gets `"trim"` with the first word's time (`rough_cut.py`
  then starts 0.06 s before it, with no handle).
- It does not know the script's order: with a script, reorder the selects to it.
