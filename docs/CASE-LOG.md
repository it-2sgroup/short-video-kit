# Log of jobs done for clients (CASE LOG)

This file is **history**, not a guide. The skill and the toolkit **must not read it to learn how to work**: every reusable lesson
has been turned into a technique in `skill/short-video-editing/` (general documents, no client names, no footage file
names) and into `docs/DECISIONS.md` (technical decisions and pitfalls). Only here may a client name, campaign figures or real file names be written.

Rule for entries: one entry per job, with the **date, what the job was, what was measured, what was not checked**; a lesson that can be reused is written into
`DECISIONS.md` and a one-line pointer is left here. **The repo must stay private** (GMV figures, client names).

## Niche data (16,242 SAIZA mould-remover videos, 2025-06-02 → 2026-11-03)

Reproduced with `docs/niche-data-queries.sql`. Measured:
- The top 20% of videos by views account for **95.1% of GMV**; the remaining 80% average **171 views**, yet their GMV per 1,000 views
  is even *slightly higher* → the bottleneck is **reach**, not the sales pitch.
- CTR and the order rate peak at **35–44 seconds**; under 25 s is the worst. This holds when only proven KOCs are considered.
  Good KOCs make a video under 25 s only about 1% of the time.
- **9 KOCs produce 59.3% of GMV** out of ~2,900 people.

**Data that is NOT there:** retention / completion rate, hook type, cutting rhythm, sound. Every judgement about hooks and cutting
rhythm in the skill is **craft practice**, not a measurement: the skill labels them `[DATA]` / `[HYPOTHESIS]` to tell them apart.

The rules "scene ≤ 4 seconds" and "hook ≤ 3 seconds" come from common short-form practice, **not** from this data.
The rhythm "3–4 seconds per scene, soft transitions" is a **client requirement** (11/2026): a web search found no measured source for it.

## Service-intro video rebuilt from a sample video (11/2026)

The job: an agency ad video (SISMO) from 28 takes of one presenter + a 62.6 s voice file, following the client's sample video (63.7 s, 60 fps, 31 scenes). The full
recipe and the commands: `references/agency-pitch-recipe.md`. Why it was done this way, and what was tried and dropped:

- **The voice file is the takes' own camera audio, spliced** (correlation 0.98–1.0). So for each presenter scene the take's own picture is used with `In = start + lag`
  (`match_voice_takes.py`) and the lips match sample for sample; `check_lipsync.py` re-checks the final cut (21 scenes off by ≤ 5 ms). For the part that no take contains
  (the portfolio part), cutaway pictures come from the silent pre-roll/walk-off of other takes (`find_cutaways.py`), never another take of the same line.
- **The opening silhouette flash**: measured on the sample, the presenter is filled white on frames 0, 2, 4 (30 fps) and then the video plays. Made with the person-segmentation model `u2net_human_seg`
  (Apache-2.0, 168 MB, kept outside the repo, ask before downloading) → alpha PNG; the same model gives the head position (`--faces`) to brighten the skin. This model was chosen because it runs on CPU with
  onnxruntime (already there with faster-whisper), needs no GPU and no account.
- **Text**: 14 effects in one engine (`Fx.tsx`) instead of one component per effect; each effect is used once or twice in the video. The ellipse around the "stamp" text
  cut across the presenter's face → replaced by a two-bar frame hugging the text; a flickering neon made the text disappear → a gentler flicker pattern.
- **Sound**: a single whoosh and a single pop made the video monotonous, so the bank has 58 CC0 recordings (Kenney, OpenGameArt) + 17 self-synthesized sounds, rotated per
  event (no immediate repeats), each text effect has its own sound, the variant's `sfx.rules` allows 5 sounds per 3 s. Nobody listened: chosen by name, pack description and measurements.
  **Tried and dropped**: automatically detecting the effect sounds in the mix (energy jumps above 1 kHz). Tested on a mix with 68 sounds at known positions: it found 5 sounds, and
  the measure separating moments with a sound from random moments gave only AUC 0.53–0.58 (almost a coin toss) because the voice masks them. `analyze_reference.py` instead gives a
  spectrogram image (`spectrum_*.png`) for people to look at; the number of sounds and the share of cuts with a sound are NOT reported.
- **Music**: a TikTok business account may only use the Commercial Music Library (which a render cannot reach) → `make_music.py` writes a self-made bed that follows the cuts, and delivers an
  extra version without music. Music level `--music-levels=-6,-6` (the `=` is required): the first render came out without music because argparse rejected `-8,-8` and nobody read the "wrote" line.
- **Colour range**: Remotion exports full-range `yuvj420p`; phones show it washed out or burnt → `finish_video.py` converts it back to limited BT.709, master −14 LUFS / ≤ −1 dBTP.
- **Render**: 8 workers report "No frame found at position" with 2880-tall proxies → `--concurrency=5`.
- **Logo** was keyed out of a sample frame (alpha = (R−G+55)/260, ffmpeg `geq`, 4× Lanczos upscale): the last resort, ask the client for the vector file.
- **Not checked**: nobody listened to the sound/music or watched the whole video; sentence 8 of the script was guessed from a poor Whisper transcript; the figures in the voice (more than 300 brands, 10–50 videos/month,
  5–10 days, an offer valid only this month) come from the client and were not checked.
- **Tools added for this job** (all in `docs/STRUCTURE.md`): `analyze_reference.py`, `montage.py`, `stills.mjs` (template), `mix_report.py`, `match_voice_takes.py`,
  `find_cutaways.py`, `person_matte.py`, `agency_plan.py`, `make_music.py`, `finish_video.py`, `check_lipsync.py`; `align_captions.py --prompt`; `doctor.py` checks
  onnxruntime, the person-segmentation model and the new ffmpeg filters; `./setup.sh --person-model`; `project_to_hyperframes.py` reports every feature only Remotion has.

## The "object drop" technique learned from a public TikTok video (2026-11-15)

The job: the user sent https://vt.tiktok.com/ZSpqrEJLQ/ (a 14.6 s video, 576x1024, "Trên đường về nhà" (On the way home), channel vantien96666, tag #editcapcut) and asked for research into the "object placement" technique. Viewed only in the browser; **nothing of theirs was downloaded or taken** into the kit.

Measured (frames at 1/30 s around second 6.1): the object (a gate) enters from the top edge at 6.10, falls for 3-4 frames, **hard cut** to a new scene at 6.20 with a yellow-orange explosion flash at the foot of the gate (4 frames), then grey smoke for 2 frames, gone by 6.33. The same pattern at 0.6 (a crane), 2.5 (a half-built house), 12.2 (a tower), 12.6 (a church dropping in front of the tower); plus vertical slide transitions (2.9 / 4.0 / 11.4 s) and tilted rotation (9.0-9.6 s). Sound: continuous music with a beat of ~0.4-0.6 s, the beat 6-8 dB louder right after the touchdown at 6.2 and after the cut at 8.1 (level measured, not listened to).

Not checked: which tool the author used to cut out the object (searches in Vietnamese and English found neither the technique's name nor a tutorial); the sound was not listened to; nobody asked permission to use that video as a reference (the kit takes only the technique).

Built into the kit: the overlays `objectDrop` and `impact` (`Drop.tsx`), `scripts/object_cutout.py` (`--poly` needs no model; `--model` only runs with a model the user supplies, so far tried with `u2net_human_seg` on a scene with a person, **not tried with `isnet-*`**), the method in `references/layout-and-motion-graphics.md` ("The object drop"). Licences of the background-removal weights, checked on 2026-11-15 through the GitHub pages: SAM 2 Apache-2.0 (code and checkpoint); rembg MIT but each model has its own licence; `isnet-general-use` the DIS page does not state; RMBG-2.0 needs a paid agreement; BiRefNet code MIT, weights not stated. No full video has been rendered with this technique yet; only stills of each falling and exploding frame on a test scene were looked at.

The first SISMO demo (4 drops, each scene 2.4 s, the presenter standing still, a big round explosion flash) was scored 4/10: against the original video, 4 events in 12.4 s instead of ~22 in 14.6 s, median motion 1.7 instead of 9.7, the explosion flash was a round glow covering the whole torso. The original was measured frame by frame (the meter: the brightness difference between two consecutive frames at 72x128, counting yellow pixels): each drop is a fall of 3-4 frames, a hard cut, a whole-frame horizontal blur for 2 frames, a thin flat yellow-white burst of rays on the ground (about 29% of the frame wide, 10% high), brown dust thinning out. `impact` was rewritten the way a post-production artist layers it (an exposure pop, a small core, sparks with trails, embers falling with gravity, noisy dust with ragged edges, a contact shadow, a very faint shock ring), and a `+jolt` hit was added (a horizontal blur and a decaying shake at the cut). Version 2: 12 scenes of 0.8-1.6 s, 11 drops, re-measured as 11 events in 11.6 s, median motion 3.8. Still not equal to the original in motion (a static camera, a fake push-in) and two presenters are still visible for 4 frames at the moment of the drop because the old scene also contained her. The sound was not listened to.

## Two technique-breakdown videos taken apart and built into the kit (2026-11-16)

The user supplied two public short videos (576 x 1024, 30 fps, 32.7 s and 23.4 s) that show one editing technique after another: the clip in a window, the name of the technique under it, the editor's timeline below with a playhead sweeping across it (`references/transition-pack.md`, section 1). Nothing was downloaded or reused; the files were analysed with `analyze_reference.py`, half-second and per-frame sheets of the window, and the timeline panel measured (the playhead moves linearly: 15.4 px/s on the first video, 22.2 px/s on the second).
Measured: 17 technique segments (9 + 8); the names read from the pictures are Flicker, Dolly zoom, Grid transition, Frame click, Teleport, Shape transition, Reverse, Crop + negative, Motion blur / Match cut, Grid mask, iPhone green screen, Grid mask, Mask transition, Black flash + mix, Pull in II, Zoom fade in. The label times were found by the shape of the label text (a pulse between bold and pale hides a plain frame difference).
Built into the kit: six transitions `gridFlash`, `cropPop`, `cropNegative`, `flashWipe`, `blackFlicker`, `zoomFade` (engine/transitions.tsx, cards, selftest), `scripts/find_occluders.py` (it found the passing sleeve at 9.90 s on the second video's window), `scripts/reverse_clip.py`, and the frame-by-frame description of every technique with its sound.
Not built (in `technique-backlog.md`): the dolly zoom, a full-frame object matte, the mosaic of nine clips, the strip split cut, a locked phone-screen composite. The six transitions were rendered as stills on two test clips and tested in `selftest.sh`; nobody has judged them on real footage, and nobody has listened to any sound. That the Reverse segment is reversed is read from the label and the timeline, not proven by a still.

## Batch of 8 videos posted for real: the client's original prompt and where it is ambiguous (11/2026)

An analysis of the real prompt of one batch (source: `docs/PROMPT-LO-VIDEO.md` before it was split; now `docs/PROMPT-BATCH-VIDEO.md`). The reusable frame stays in `PROMPT-BATCH-VIDEO.md`.

### The prompt rewritten into the frame

```
Use the skill `short-video-editing`. Work in Vietnamese. Today is 2026-11-11. General rules and workflow as in
docs/PROMPT-VIDEO.md (sections 2–6).

## A. Goal and risk level
- Make 8 vertical 9:16 videos for the TikTok channel [channel name], [organic / run as ads]. This is the version that gets POSTED FOR REAL.
- Success: 8 files that meet the criteria in section E, in the right destination folder, no video sharing a scene with another.

## B. Input
- NEW footage (made today, both new video and AI voice): the Drive folder "video ngày [11-10-2026 — confirm the date]" (that day's videos) at
  `[path downloaded to the machine]`; the new footage is [AI-generated with which tool / really shot].
- OLD footage: the folder "Video AI cà phê" (AI coffee videos) at `[path]`; [AI-generated / really shot].
- AI voice: in the folder "[...]", [number] files, each 1 minute 07 seconds – 1 minute 18 seconds; made with [ElevenLabs plan ... / another
  tool]. Pairing: [one voice per video / a voice reused across several videos].
- Music: [not used / please find some, ask before downloading]. Text script: [yes/no]. On-screen facts: [price, product name, ...].

## C. Quantity and constraints
- 8 videos, each 40–45 seconds.
- Footage ratio: about 40% new / 60% old, by seconds on screen in EACH video, tolerance ±5 percentage points.
- No source range is used twice across all 8 videos (no exceptions).
- Genre: let Claude propose (the product is [name]); give the reason.
- Special requirements: [keep the client's conventions if any: scenes of 3–4 s, soft transitions, no text in boxes].

## D. Voice handling
- The voice reads slowly: speed it up so each video is 40–45 s, at most 1.7×, keeping the pitch; every word clearly audible, no distortion.
  If more than 1.7× is needed → stop and report. Transcription and captions are done after the speed-up.

## E. Acceptance: as in the frame, section E.

## F. Method: as in the frame, section F (make video 1 first, then multiply to the other 7 videos, no need to wait for my approval of the sample).

## G. Delivery
- Destination: `G:\[...]\Video Final\[11-09-2026 or 11-11-2026 — confirm]`. File names `[Channel]_[date]_V01 … V08.mp4`. Copy, do not move,
  check that all 8 files are there, do not overwrite. Drive syncing is the Drive app's job.
```

---

### Where the original prompt could make Claude guess wrong (and the fix)

| Original sentence | Problem | Fix |
|---|---|---|
| "dài từ 1.07s cho tới 1.18s" (from 1.07s to 1.18s long) | Is it 1:07–1:18 (67–78 s) or 1.07 s? If 67–78 s, dividing by 1.7 gives **39.4–45.9 s**: just enough, with almost nothing spare to drop a sentence. | Write "1 minute 07 seconds". Check the arithmetic first: the voice length ÷ the factor must land in 40–45 s. |
| "tăng lên khoảng 1.7x" (speed up by about 1.7x) | 1.7× is a method, not a goal. The kit notes that a commercial voice faster than ~1.15× already sounds rushed (`voiceover-and-captions.md`); 1.7× on a Vietnamese voice easily loses tones and swallows sounds. The kit **has no speed-up script yet** (only `make_voiceover.py --speed` when synthesizing), so Claude would use `ffmpeg atempo` in the work folder. | Make the goal = length and clarity, with 1.7× as a ceiling; give a plan for when the ceiling is exceeded. |
| "40% video thô hôm nay và 60% cũ" (40% of today's raw video and 60% old) | By seconds on screen, by number of clips, or by file size? Per video or the whole batch? No tolerance. And `CLAUDE.md` records that the "new" share is capped by arithmetic when reuse is not allowed: 8 × ~42 s = ~336 s of usable footage, 40% is ~134 s new and ~202 s old. | State how it is measured and the tolerance; Claude computes the budget and reports it before editing. |
| "ko trùng nhau" (do not overlap) | Overlapping scenes, overlapping source ranges, or only a different order? | Say which, e.g. "No source range is used twice across the whole batch" (`plan_scenes.py --used`). When the scenes run out, stop and report. |
| "11-10-2026" source, "11-09-2026" destination | Two different dates, while today is 11-11. One of them may be a slip. | Write the full path or let Claude list the folder and you confirm. |
| "đẩy vào ổ G … tự đồng bộ" (push into drive G … syncs by itself) | Drive G may not be mounted; Drive files are sometimes only placeholders that are not downloaded; an existing file may be overwritten by mistake. | Section G and F.1: check existence, copy, do not overwrite, check after copying. |
| "ai voice audio" (AI voice audio) | An AI voice: which plan? ElevenLabs' free plan is not for commercial use; posting to a real channel is commercial use. | Write down where each thing comes from in section B; Claude puts it in the publishing checklist. |
| "Áp dụng mọi kỹ thuật … tuyệt đối không được lỗi" (Apply every technique … there must absolutely be no errors) | Not checkable, and "every technique" can be overused (the kit says to use what the playbook says, not everything). | Replace with measurable criteria (section E) and the sample-then-multiply workflow. |
| "Bắt đầu làm đi!!!" (Start now!!!) together with "nghiên cứu kĩ trước" (research carefully first) | Two requests pulling in opposite directions: both take inventory and start right away. | Section F: the inventory and the budget are steps 1–2 (no waiting), stopping only at the listed conditions. |

---

## Rough cut of a two-presenter shoot (Sismo AUTONUOI, 2026-11-29)

Source: 14 Google Drive zip parts (26 GB) of Sony XAVC 1080p59.94 vertical takes, already split by presenter (Nguyệt 83 clips /
25 min, Yến 81 clips / 24 min): presenters holding a laptop and reading lines about the Auto nuôi Facebook automation tool,
lavalier mic, the operator counting "ok, hai, ba" before each take. Unzipped into `D:\Source video thô Sismo\source 2\autonuoi`
(sizes and CRC checked, then the zips deleted at the user's request), rough cut into `...\autonuoi-cattho`.

- Result: Nguyệt 4:15 on camera + 2:41 voice-only, Yến 3:26 + 0:44; 8 clips dropped whole (retakes, crew talk, a camera carried
  around with a mic test). C4485/C4486 (Nguyệt) are a different script (an English-learning app), kept in her voice-only file.
- It took about 2.5 hours; it should take 40 minutes. Lost: Whisper restarted three times (PyAV `metadata_errors`, an
  `initial_prompt` that stopped transcription after the countdown, the countdown 15 dB louder than the talent), and the whole shoot
  was encoded three times because each review of the exported rough cut found more (countdowns let back in by the handles, two
  picks of one line, crew talk, a 4 s drift of pass-1 word times in a long take). The user asked why it took two hours; the
  answer and the fix became `rough_cut.py` with `review` before `export` (1.5.0).
- 13 of 64 picks had nobody in frame (camera on the river, the railing, an empty chair, a covered lens): only the contact sheets
  showed it; they went to a voice-only folder.
- Not verified: nobody listened to compare performances between takes; Whisper `small` text in the log is misspelt.
- 1.6.0 (2026-11-30): the user asked for one command for any footage; `/cattho` and `rough_cut.py look` came from it. Re-run on
  this shoot: the same 38 + 26 picks, `review --person` found 12 of the 13 voice-only picks by itself, `look` 3.7 min; a first
  whole-frame motion measure called a presenter laughing and turning "shaky" until the 3 x 3 grid median replaced it.
- 1.7.0 (2026-11-30): the user asked for `/timeline` into CapCut. Six drafts written from this plan (picks 06:57 and 04:11, silent
  shots, other takes) on the original 4K files in seconds; CapCut 9.9.0 listed all six with the right durations after a restart.
  The first template, rebuilt from a hand-made draft of another job, still held that job's file paths (CapCut's proxy list) and a
  muted main track: caught by scanning the template's strings before commit. Not verified at the time: a draft opened and played.

## Rough cuts of 04/12/2026: five projects in one folder, a product shoot, five retakes

- **A folder of five projects (Windows 11, i5-14400 16 threads, no NVIDIA GPU, QSV; 437 clips, 126 min, 1080x1920 29.97p H.264, seven shooting sessions).** Seven sessions became five
  projects; three "black" clips filmed another day were one project's voice-over (found by listening to their first 50 s). A hidden background Whisper stopped (0 % CPU, threads *Ready*) until
  `AboveNormal`; five processes x 3 threads next to `look --jobs 6` transcribed all 126 min in about 28 min; one 16-thread process never finished. `review --sheets` took 185 s for 20 takes, the first
  `plan` 183 s for 28 clips (8 s again). Stopping the parent of a `venv\Scripts\python.exe` left a second 16-thread Whisper on the same project. All of it became `rough_batch.py`, `_svk.py` and `--jobs` (1.10.0).
- **A product shoot of 7 overhead 4K clips (Saiza, 04/08).** Four of 7 clips were cut to a quarter because a hand scrubbing a shoe filled the frame and `look` read it as a shaking camera
  (an 8.4 s clip left at 1.9 s). The camera motion is now the median of the 4 slowest tiles and brief shake/soft patches stay in the shot (1.9.0). Final: 6 shots, 39.7 s of 49.3 s.
- **Five retakes of one hook (presenter Yen, autonuoi folder, first 5 clips C4287-C4292).** The kit grouped the five takes as one line (1 pick, 4 alternates); the user wanted one select per clip.
  Transcribing the joined cut again found the countdown "ok, hai ba" inside the first 0.8 s of four picks (pass 1 had not heard it, the review showed no flag): fixed with `trim` at the first word, exported
  again (final 38.8 s). The takes list the services differently (two with five items, two with "gia dung"): which one is the script is the client's to say. Nobody listened to the sound.

## Shot library from finished videos, 16/12/2026: "Voice Viral - VSLG" (Saiza, drum cleaner)

- **Input**: 1,416 crawled finished ads (Douyin, Bilibili, Xiaohongshu, YouTube Shorts...), 25.5 GB; 1,187 after dropping the same platform id / same size+duration
  across three folders (23 h). Not raw footage: every video is already cut, with Chinese subtitles, presenters and competitor bottles. `rough_cut.py` has no mode for
  this (it keeps whole clips); a job-only pipeline was written in `$SVK_DATA/jobs/vslg-voice-viral/scripts` (shots → dedup → sheets → labels → export).
- **Shots**: hard cuts from 64x64 frame differences + colour histograms, dissolves from a k-frame change; 0.12 s trimmed at each end (first/last frames checked: no
  neighbour flash); shots cut into ≤ 6 s segments. 23,355 segments in 43 min (6 processes, CPU-bound; running the export at the same time slowed both, so it was paused).
  dHash of the middle frame merged 2,050 re-uploaded segments.
- **Labels**: 19,761 segments on 300 sheets of 66 tiles, labelled by 51 Sonnet subagents in parallel (≈1 min per 6 sheets): category of 9 + drop, quality 1-3, text 0-2,
  competitor brand. **Missed hooks**: 31 of 65 videos named "hook nhúng lồng" got no hook label: landscape videos (Korean/Chinese, split-screen "VS") were tiny in 9:16 tiles.
  A second pass on the 109 hook/drain-named videos with 240x300 tiles and a focused brief found them (114 H). Lesson: tile shape must follow the source shape.
- **Output**: 8,285 clips (quality ≥ 2), 8.2 h, 16.7 GB, no audio, own resolution, QSV H.264 q20 at ~3.6 clips/s with 8 workers; folders by scene × A clean / B subtitles / C big text
  or competitor brand; hook 135 clips, drain 222. Not verified: labels from one middle frame (subtitles may appear at the ends), only samples of the other categories looked at.
- **1 s clips (user's complaint, same day)**: of 9 one-second hook clips checked by eye, 6 were one continuous shot the detector split (drum plunging into
  water, foam, a flashing sticker): the neighbour piece got another label or was dropped, leaving a 1 s scrap. Fix: every cut between two usable pieces
  measured again (8x8 grey-block correlation + colour histogram, 0.13 s each side; join when hist <= 0.25 and corr >= 0.3, or corr >= 0.6 and hist <= 0.35;
  calibrated on 12 cuts seen by eye): 988 joined. The 0.12 s trim at each cut went down to 0.05 s. The 2,482 clips still under 2 s were real fast cuts
  (10 of 10 checked) and went to `_ngan-duoi-2s/`. A first/last-frame scan then found 95 clips holding a slide/push transition the detector had missed;
  each was trimmed to the side holding the labelled middle frame. Result: 7,427 clips, 9.0 h, median 2.7 s (hook: 7 of 125 under 2 s, was 19 of 135).
- **A collaborator's folder (17/12)**: 18 Dettol ads (17.6 min) added to the same library as `VL01`-`VL18` (Chinese file names with `#` and spaces renamed;
  the map is shipped as a CSV): 406 segments, 22 duplicates of the library, 5 sheets labelled by 5 agents in parallel, 165 clips (18 hook, 6 drain; 2 clean,
  98 subtitles, 65 big text or the Dettol bottle). Trap met: `rebuild.py` recomputed every clip from the segments and silently undid the 95 trims of the
  first/last-frame scan; the trims are now stored (`meta/split_check*.json`) and applied by every rebuild.
- **Burned-in Chinese text removed overnight (17/12, no NVIDIA GPU, nothing downloaded: RapidOCR + OpenCV were already in the venv)**:
  OCR boxes every second (`Det.limit_type max 736`: 3x faster; recognition on every box was the bottleneck, so detection first and
  recognition only on candidate boxes, which also dropped drum holes and mesh read as "text"). Per clip: crop window first (zoom <= 1.25)
  -> 1a crop only (602), 1b subtitles/titles covered by rounded plates with the Vietnamese translation (5,049; 8,800 lines translated by
  37 agents, brand names and % claims dropped), 2 painted out (1,492). Paint-out lessons: filling whole boxes (Telea) left visible smears;
  stroke-only masks (grey top/black-hat + a saturation top-hat for red/pink fills) are near invisible on ordinary subtitles; inpainting the
  union of all boxes made each frame cost the whole frame (paint each box on its own, measure strokes every 6th frame); a subtitle seen in
  one OCR sample only was first dropped as "not static" and stayed visible after a 1a crop (verified boxes are now all kept). Not solved:
  text on a coloured band/sticker leaves the empty band; a flat-band test could not tell it from a subtitle over a white wall. Post-checks
  moved 1,032 clips to `_can-xem-lai` (OCR still finds text: 948; group 2 repainted > 10 % of the frame: 84). Machine-panel labels read as
  subtitles get plates or are erased.
- Follow-up for the kit: a "mine finished videos" mode (shot split + sheets + labels + export) belongs in `rough_cut.py` or a script of its own, with the tile-shape lesson.

## Saiza batches (Dec 2026) turned into `batch.py` (27/12)

- **Why**: 452 job scripts (35,487 lines) had been copied from batch to batch, 187 with fixed paths. The newest batch (`saiza-bot-ban-2612`, 80 videos) was the model.
- **Settings**: `jobs/saiza-lo-mau` holds the converted `batch.json`, 20 voices with word times, texts, 1,478 reviewed clips and 407 rejected names. A new batch starts
  with `batch.py init JOB --from jobs/saiza-lo-mau`.
- **Compared with the delivered files**: videos 01, 10 and 75 rendered into a scratch folder: SSIM 0.996 on average, lowest on the cuts (the corrected frame) and on one
  extra last frame of 01. Captions of all 80: 20,663 of 20,808 events the same within 4 px, the rest off by 0.01 s of rounding or in six hooks whose times differ by
  0.05-0.1 s. All 80 old plans pass `check` without errors; five hold 31-33 % own footage (limit 30 %).
- **Supply**: with the reviewed hooks, 20 new videos can be filled (61 % of the scenes unused before); 80 cannot be filled without repeating (hooks run out first).
- **Not done**: no delivered video was rendered again, so the one-frame double product picture (173 cuts) is still in the delivered 80. Nobody listened to the test renders.
- **Hooks**: all 80 reviewed hook clips have been in an earlier video. New hooks (`sheet pool PAIN --unused`, then `mark --move ... --to HOOK`) come before the next batch.
