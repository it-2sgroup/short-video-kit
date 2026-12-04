# CapCut timeline: a rough cut (or any cut) as a CapCut desktop draft

The `/timeline` command, `rough_cut.py capcut` and `scripts/capcut_draft.py` write CapCut **drafts** (the projects in CapCut's
home screen) whose clips point at the **original** footage with in and out points. Nothing is encoded: a 4K rough cut that takes
tens of minutes to export as files takes seconds as a draft, and the editor gets the cut on a timeline instead of a folder of files.
Tags: **[M]** measured on this kit's machine, **[D]** derived, **[U]** not verified.

## 1. What is written

Per group (speaker / subject) of a rough-cut plan, `rough_cut.py capcut RAW --work W --name "PROJECT" [--names vi]` writes:

| Draft | Main track |
|---|---|
| `PROJECT <group>` | the picks in line order, hard cuts; voice-only picks in their place (the editor covers them with B-roll) |
| `PROJECT <group> CANH` (`BROLL`) | the silent shots, shooting order |
| `PROJECT <group> TAKE-PHU` (`ALT`) | the other takes, line by line (`--no-alternates`: none) |

The timelines are kept as JSON in `W/capcut/` (the format in `capcut_draft.py`'s help): `capcut_draft.py write` writes a draft
from any such file, so a cut made elsewhere in the kit can go to CapCut the same way. The canvas is the first clip's shape turned
upright (`--canvas WxH` to force one); the draft's frame rate is the footage's rounded to 24/25/30/50/60, else 30, and every in and
out point is snapped to that frame grid.

For a compiled Remotion edit (`RENDER/v1.json`), `python scripts/capcut_draft.py from-project RENDER/v1.json --graphics alpha --replace`
exports a **frame-locked multi-track project (`0` frames drift)**:
- **Video Track 1 (`Scenes`)**: scene clips locked to exact `[round(sc.start * fps), round(sc.end * fps)]` frame boundaries, with speed and camera push/pull/pan keyframes (`uniform_scale.on = false`).
- **Video Track 2+ (`Text Anim Alpha`, `Captions Karaoke Alpha`)**: when Remotion dependencies are installed (`--graphics alpha`, default via `--graphics auto`), `alpha.mjs` renders all 62-preset text animations, `thumbs`/`compare` cards, and karaoke captions as transparent **ProRes 4444 (`yuva444p10le`)** passes from a single bundle & Chromium session, slices each overlay and caption block losslessly (`ffmpeg -c copy`) into `<job>/render/out/capcut_alpha/<ver>/`, and caches by content SHA-256 so re-exports finish in ~1 second. Pass `--graphics text` for lightweight native CapCut text boxes when offline, or `--graphics both` to include hidden reference text tracks alongside the Alpha layers.
- **Audio Tracks (`Voiceover`, `Music`, `SFX 1..N`)**: clamped to exact `project.duration` so trailing silence never stretches the timeline.

## 2. CapCut's draft folder [M: CapCut 9.9.0, Windows 11]

- Drafts live in `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\<name>\` (macOS:
  `~/Movies/CapCut/User Data/Projects/com.lveditor.draft/` [U]); `--drafts` or `$SVK_CAPCUT_DRAFTS` override it.
- `draft_content.json` is plain JSON in 9.9.0 (some CapCut / JianYing builds encrypt it; then this tool cannot work [U]). Times are
  in **microseconds**. A clip is a `segment` (`source_timerange` in the file, `target_timerange` on the timeline) pointing at a
  `materials.videos` entry (path, whole-file duration, size) and six small linked materials (speed, canvas, placeholder, sound
  channel mapping, colour, vocal separation), each with its own id.
- A material's `width`/`height` is the picture **turned upright**: a camera shooting tall stores 1920x1080 with a 90 degree rotation
  flag, and CapCut wrote 1080x1920 [M: three clips compared with ffprobe].
- The same content is also in `template-2.tmp` and `Timelines/<timeline id>/draft_content.json`; `Timelines/project.json` names the
  main timeline; `draft_meta_info.json` holds the media panel (`draft_materials`, one entry per file); `root_meta_info.json` in the
  drafts folder is CapCut's list of drafts. The script writes all of them and inserts its draft at the top of that list (backed up
  once to `root_meta_info.json.svk-bak`).
- A track with `attribute: 1` and segments at volume 0 was a muted main track in a draft made by hand; `config.video_mute` mutes the
  main track's sound. The template is rebuilt with both off, the writer sets them off again [D].
- `draft_agency_config.json` holds CapCut's proxy list (`marterials`, the source draft's own paths): the template keeps it empty.

## 3. What was verified, and what was not

- [M] Six drafts written from a real 164-clip, two-speaker rough cut (4K HEVC at 59.94 fps, rotated): CapCut 9.9.0 listed all six on
  its home screen after a restart, with the right durations (picks 06:57 and 04:11, the joined rough cuts' lengths) and sizes.
- [U] Opening a draft and playing it: ask the user to open one project and scrub it; that is the proof the timeline loads. Report it
  as not verified until they have.
- [U] macOS, other CapCut versions, CapCut's cloud sync of a draft written this way.
- The footage must stay where it was when the draft was written: CapCut stores absolute paths and shows a moved file as offline
  (relink in CapCut).

## 4. Traps

- **CapCut must be closed.** It keeps the draft list in memory and rewrites it; the script refuses while `CapCut.exe` runs. Do not
  kill CapCut for the user: an open project may be unsaved.
- **Same name**: refused. `--replace` moves the old draft folder to `com.lveditor.draft.svk-replaced/` beside the drafts folder; it
  is never deleted.
- **Learn only from CapCut's own drafts.** Every draft this script writes holds a `.svk-draft` file; `check` and `template` skip or
  refuse those, so the kit never copies its own guesses back into its template.
- **The template must carry nothing of a client**: `template` blanks every id, path and name, empties the proxy list, and refuses to
  save if any value still looks like a path or an address.

## 5. When CapCut updates

1. `capcut_draft.py check`: compares the fields of the template with the newest draft CapCut wrote on this machine (one with a video
   clip). "template matches": nothing to do.
2. "template differs": in CapCut, make a project with one video clip on the timeline, close CapCut, then
   `capcut_draft.py template --from "<that project's name>"`. It rebuilds `assets/capcut/draft_template.json` from it.
3. Write a test draft (`capcut_draft.py write` on a small timeline), open it in CapCut, scrub it. Then `./selftest.sh` and commit
   the new template with a CHANGELOG line naming the CapCut version.
