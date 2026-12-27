# A batch of videos from one footage library (`batch.py`)

Use it when many videos (tens) come from one library of clips and a few voices: the same kind of cut every time, a different picture in every video.
One video with its own idea is made with the normal flow (`SKILL.md`), not with this. The engine is in the skill; everything that belongs to a brand
(voices, words, colours, folders, rules) is in the job folder, so a new batch is new settings, never new scripts.

## 1. The run

```bash
B="python scripts/batch.py"
$B init JOB --from OLD_JOB      # or without --from: the example settings
$B voices JOB                   # word times; correct the script in voices.json by hand first when the voice says something else
$B pool JOB                     # clips against scenes, per function: "! clips will repeat" = tell the user before going on
$B sheet JOB pool HOOK --unused # numbered pictures; LOOK, then:
$B mark JOB HOOK --keep 0,3,8 --drop 1,2 --move 5 --to RUN
$B assign JOB                   # dry run; --apply writes the plans
$B check JOB
$B sheet JOB plan               # LOOK at every sheet, then fix what is wrong:
$B fix JOB 3.4 5.2=RESULT 7.1=w --apply
$B text JOB
#   --- stop: show the plan sheets to the user and wait for a yes ---
$B render JOB 1                 # one video first: look at it
$B render JOB
$B verify JOB && $B sheet JOB final
$B deliver JOB "FOLDER NAME"
```

Approval: the plan sheets are this flow's storyboard. Show them, STOP, render the batch only after the user's yes, and report each step to the Hub
(`flow-hub.md`). Every command can be run again: `render` skips a video whose plan, texts, clips and voice did not change.

Nothing is lost silently: `assign` and `fix` save the plans they replace in `work/plans_prev/`, `render` keeps the version before in
`work/final_prev/`, and `deliver` refuses a delivered file that differs unless `--replace` (the old one goes to `work/delivered_prev/`).
These folders grow: list them with sizes and ask before deleting.

## 2. The job folder

```
batch.json      settings (section 3)            work/marks.json   what was decided by eye, per clip
voices.json     the voices and their script     work/plans/       vNN.json, one per video
texts.json      the short texts on screen       work/sheets/      pictures to look at
voice/          NN_words.json (from `voices`)   work/render.json  what each finished video was made from
meta/           vNN_text.json (from `text`)     final/            the videos
```

`voices.json`: `[{"file", "title", "lines": [[ROLE, sentence], ...]}]`. ROLE is any short code (H hook, P problem, R result, C call to action...).
Fewer voices than videos: they are taken in turn (video 21 of 20 voices uses voice 1).

`texts.json`: `voices` holds, per voice number, `palette`, `variant` (A-D: how the key word is stressed) and the texts by role
(`hook`, `promise`, `proof`, `benefit`, `cta`): `{"text", "kw", "at", "for"}` with `kw` one word or phrase of the text, `at` the second it comes in and
`for` its length. `more_hooks` `[[text, kw], ...]` replaces the hook when a voice is used again; the palette and the variant turn as well.

`work/marks.json`: `{clip path in lower case: {"keep"|"drop": true, "F": function, "tags": [...], "windows": [[from, to], ...]}}`. `mark` writes it;
A hook is usually a clip of another function: `--move N --to HOOK`. `windows` (the only seconds that may be shown) is added by hand. A clip that was kept is not judged again by its size, shape or the `only` list.

## 3. `batch.json`

Relative paths start at the job folder.

| Key | Meaning |
|---|---|
| `videos`, `fps`, `seed` | how many; frames per second; another seed gives another allocation |
| `file_name` | `{n:02d}` and `{title}`: the finished files' names |
| `voices` | `dir` of the audio files; `prompt` with brand and domain words for Whisper |
| `library[]` | one entry per kind of clip, the first that matches wins: `dir`, `match` (regex on the path below `dir`), `func` (what it shows), `kind` (which stock), `tags`, `min_s`, `min_px`, `aspect` [lowest, highest width/height], `only` (a JSON list of allowed paths), `pack: "baked"` (the clip already shows the product picture) |
| `source_id` | regex on the file name, group 1 = the original the clip was cut from: one video never shows two clips of one original |
| `reject`, `used` | text files with file names never to use; globs of earlier jobs' plans, to prefer clips no video showed |
| `slots.from` | plans of an earlier batch with the same voices: its scene lengths and functions are kept |
| `slots.pace`, `hook`, `first`, `funcs`, `kind` | without `from`: scene length, hook length, the hook's function, functions per ROLE in turn, the stock per function |
| `look` | `mirror`, `zoom`, `push` (slow zoom per scene, in and out in turn), `filter` (any ffmpeg chain), `slow` {roles, every, offset, min_s, speed} |
| `pack` | `image`, `x`, `y`: a product picture over every scene whose clip is not `baked` |
| `text` | font (`file`, `cell` = cell height / letter size: Segoe UI 1.33, Arial 1.0), `sub` (karaoke captions), `roles`, `palettes` |
| `deliver` | folders that get a copy |

`rules`: `hook` [least, most seconds]; `max_scene`; `min_speed` (a clip slightly short is slowed, never below this); `repeat_gap` (videos between two
uses of a clip); `unique` (functions whose clips are shown once in the batch); `reviewed_only` (functions that need a `keep`); `pinned` (functions that
exist in one stock only: shortened, not swapped); `fallback` (what else may be shown); `max_share` (highest share of the time per kind);
`per_video` (tag: scenes per video); `only_roles` (tag: roles); `claim` {`words` regex, `except_roles`, `ban` tags}: no dirty picture while the voice says
it is clean. `check` prints broken rules as notes; holes, missing files and clips that are too short are errors and stop `render`.

## 4. What was measured (16 threads, integrated Intel GPU, 1080x1920 at 30 fps)

- A 23 s video: 27 s with the per-job script this replaces, 15 s here. The time went into the text pass at preset `medium`, a second encode and a third
  pass for the loudness. Preset `veryfast` against `medium` at the same CRF: SSIM 0.9668 against 0.9676.
- Two videos at once is the default. `--keep-picture` keeps the picture without text: a change of the text alone then takes a third of the time.
- The picture over a cut is switched by frame number. By seconds, ffmpeg's `between()` includes the end, so the product stood twice for one frame.
- Hardware encoding (QSV) was slower than `veryfast` and slightly worse; hardware decoding (d3d11va) was slower too.

## 5. What it does not do

It does not listen and does not judge a picture: a wrong `func` in the library puts a wrong clip on screen, and only the sheets show it. It writes no music
or sound effects. It does not decide facts: prices and claims in `texts.json` come from the user.
