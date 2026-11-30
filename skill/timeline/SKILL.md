---
name: timeline
description: Turn a rough cut ("cắt thô") into CapCut desktop projects (drafts) that point at the ORIGINAL footage - the picks in line order on the main track, the silent shots and the other takes in their own projects - so the editor opens CapCut and cuts from a ready timeline, with nothing re-encoded. Works from a /cattho result folder, from a rough-cut work folder, or from raw footage (it runs the rough cut first, without exporting files). Use when the user types /timeline, or asks for a CapCut timeline, a CapCut draft / project from footage or a rough cut, "đưa vào CapCut", "dựng timeline", "xuất timeline".
argument-hint: "<thư mục kết quả /cattho | thư mục source> [tên dự án] [ghi chú: khung 9:16, không cần take phụ...]"
---

# /timeline: the rough cut as CapCut projects

Arguments: `$ARGUMENTS` = a folder and, optionally, the project name and notes. Reply in **Vietnamese**. Nothing is re-encoded: CapCut
reads the original files, so they must stay where they are (say so in the report).

The tools are in the `short-video-editing` skill (in the repo `skill/short-video-editing/`, installed `~/.claude/skills/short-video-editing/`):
`scripts/rough_cut.py capcut` (from a rough-cut plan) and `scripts/capcut_draft.py` (any timeline JSON). **Read
`references/capcut-timeline.md` first**: what is written, where CapCut keeps drafts, what was verified and the traps. Run Python with
`python -X utf8` on Windows.

## Which folder was given

| The folder holds | Do |
|---|---|
| `_log/source.json` (a `/cattho` result made by kit 1.7.0 or later) | read `raw` and `work` from it |
| `plan.json` (a rough-cut work folder) | it is `--work`; the raw folder is the one the plan's clips live in (ask only if it cannot be found) |
| raw clips (no plan anywhere) | run the `/cattho` loop (`cattho` skill, steps 0-5: measure, plan, review, fix `edits.json`) but **not** the export; then this |
| an older `/cattho` result with no `source.json` | look for the work folder (`$SVK_DATA/jobs/<slug>/rough-cut`, `<out>/_work`, `<out>/_log/plan.json`); if its plan is not in the kit's format, re-run `plan` + `refine` on the raw folder (same edits) |

## Steps

1. `python <kit>/scripts/capcut_draft.py check`: does this machine's CapCut still write drafts like the kit's template? If it says
   "template differs", follow "When CapCut updates" in `capcut-timeline.md` before writing anything.
2. Dry run: `rough_cut.py capcut RAW --work W --name "<project>" --names vi --dry-run`. Project name: the user's, else the source
   folder's name. Defaults: canvas = the footage's own shape turned upright (`--canvas 1080x1920` when the user asks for 9:16 from
   landscape footage: say that CapCut will then fit it with bars, the reframing is the editor's), other takes included
   (`--no-alternates` when the user does not want them).
3. **CapCut must be closed**: the script refuses while it runs. Ask the user to close it (never kill it: an open project may be unsaved).
4. Write: the same command without `--dry-run`. A draft of the same name is refused; `--replace` moves the old one aside to
   `com.lveditor.draft.svk-replaced/` (never deletes it): use it only when the user asks to redo the same project.
5. Check what was written: every source file exists; durations per draft match the plan (`plan` prints them); the drafts are in
   `capcut_draft.py list`. Ask the user to open CapCut and open one project; that is the only proof the timeline loads.
6. Report in Vietnamese, short: the drafts' names and what each holds (clips, minutes, canvas), where the timelines' JSON are,
   that the original footage must not be moved or renamed (CapCut would show it offline), and what was not verified.

## When the kit lacks something

A CapCut that writes drafts differently, a feature asked for (markers, colour labels, audio on its own track, text): research it
on a draft CapCut itself wrote on this machine (make one by hand with that feature, read its `draft_content.json`), then add it to
`capcut_draft.py` + `capcut-timeline.md` + a selftest case (`references/adding-techniques.md`). Do not commit without the user's
yes. Nothing client-specific in the kit.
