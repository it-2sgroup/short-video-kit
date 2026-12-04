# AI Video Workflow & Storyboard Hub (`flow_hub.py`)

`scripts/flow_hub.py` runs a local real-time control centre (`http://127.0.0.1:8787/`) that visualises **every video editing job** under `$SVK_DATA/jobs/` from initial footage research through scene-by-scene Storyboard approval and final MP4 delivery.

## 1. Starting and ensuring the server

```bash
python scripts/flow_hub.py ensure                     # start in the background on 127.0.0.1:8787 if not already live
python scripts/flow_hub.py serve --port 8787          # foreground server (opens browser unless --no-open)
```

The running server writes its address to `$SVK_DATA/share/flow-hub-server.json` so CLI calls from any terminal or agent push events straight to open browser tabs over Server-Sent Events (`/api/events`).

## 2. Live step updates from AI agents (mandatory at every stage)

Whenever an agent enters or completes a workflow stage on `<job-slug>`, it pushes a live update:

```bash
python scripts/flow_hub.py update --job <job-slug> --step <stage> --status <status> --version v1 --message "..."
```

The eight canonical stages (`--step`):
1. `research` — source footage inspection (`inspect_footage.py`), contact sheets, reference video analysis (`analyze_reference.py`)
2. `concept` — playbook choice, `concept.json`, creative directions (`directions.py`)
3. `footage` — colour correction, stabilisation, 9:16 proxies (`prepare_footage.py`)
4. `audio` — voiceover synthesis/cleanup, music levelling, Whisper word timings (`align_captions.py`)
5. `plan` — writing and checking `edit-plan.md` (`pacing_checker.py`, `footage_overlap_checker.py`)
6. `compile` — compiling `project.json` and verifying the sync report (`plan_to_project.py`)
7. `storyboard` — rendering settled scene cards & waiting for human review (`storyboard_overview.py` -> `--status waiting_approval`)
8. `render` — Remotion / HyperFrames full video encode, loudness mastering (`finish_video.py` -> `--status done`)

Core kit scripts (`inspect_footage.py`, `prepare_footage.py`, `align_captions.py`, `pacing_checker.py`, `plan_to_project.py`, `storyboard_overview.py`, `finish_video.py`) also invoke `flow_hub.auto_hook(...)` automatically whenever their target path sits inside `<jobs_dir>/<job-slug>/`. Explicit `flow_hub.py update` calls add rich human-readable narration while a step is in progress (`--status running`).

## 3. Interactive Storyboard approval & per-scene revision notes

The interface (`http://127.0.0.1:8787/`) has a project sidebar, an overview table of every job, and a per-job view with an 8-stage pipeline and six tabs: **Storyboard**, **Lớp chữ** (text layers), **Kế hoạch**, **Nguồn**, **Âm thanh**, **Thành phẩm**, plus an activity column. Every view has its own URL (`#/job/<slug>/<tab>?v=v1`), so a refresh or a shared link reopens the same place. Keyboard: `/` search, `J`/`K` move between jobs, `1`–`6` tabs, `A` activity, `?` all shortcuts.

In **Storyboard**, the user inspects every scene's 9:16 frame (or plays the proxy inline), writes optional notes per card plus a general note, and in the review bar at the bottom clicks:
- **Duyệt và cho phép render** (`status = approved`), or
- **Yêu cầu chỉnh sửa** (`status = changes_requested`).

Notes are kept as a local draft in the browser until submitted, and live updates never re-render the page while the user is typing or a video is playing.

Agents read the user's decision and per-scene notes via:

```bash
python scripts/flow_hub.py check-approval --job <job-slug> --version v1 [--strict]
python scripts/flow_hub.py status --job <job-slug>
```

## 4. One-click Export & Open in CapCut Desktop

Any workflow with a compiled `project.json` shows **Mở trong CapCut** in the job header; its menu chooses the video source (`proxy` / `raw`) and the graphics mode (`alpha` original graphics / `both` / `text` CapCut text boxes) (`POST /api/jobs/<slug>/open-capcut`). Clicking it:
1. Calls `capcut_draft.py from-project` (`--graphics alpha` by default) to render/cache 100% pixel-exact Remotion **ProRes 4444 Alpha** `.mov` clips for every animated text preset and karaoke caption block (`<job>/render/out/capcut_alpha/`), locked to exact timeline frame indices (`0` drift) alongside `Scenes`, `Voiceover`, `Music`, and `SFX` tracks.
2. Checks whether `CapCut.exe` is currently open (after caching Alpha layers, so once the user closes CapCut and clicks retry, writing the draft takes ~1 second).
3. Writes the draft to slot `#1` of CapCut's Home screen, copies `captions.srt` into `<job>/work/capcut/`, and triggers `capcut://` from the browser (or `os.startfile` when attached to the interactive desktop).

## 5. Campaigns: one campaign, many videos

A campaign groups the videos of one product or brief: `<data>/campaigns/<campaign>/campaign.json` holds the title, product, goal, platforms, brief and the job slugs of its videos (the videos themselves stay in `<data>/jobs/<slug>/`). In the UI: **Chiến dịch mới**, **Thêm video** (creates `jobs/<slug>/{raw,work,render,final}` and `work/brief.md`), and the campaign selector in a video's breadcrumb to move it. CLI:

```bash
python scripts/flow_hub.py campaign create --title "..." --brief "..." --product "..." --platforms TikTok,Reels
python scripts/flow_hub.py video create --campaign <campaign> --title "..." --brief "..." [--platform TikTok] [--duration "30-45s"]
python scripts/flow_hub.py campaign add --campaign <campaign> --job <slug>
python scripts/flow_hub.py campaign list
```

The campaign page shows every video as a live flow (8 nodes, the current one pulsing), its latest agent activity, what needs attention, and the campaign's agent tasks.

## 5b. The campaign flow: create → rough cut of the source → videos

Every campaign follows three steps, shown as three blocks at the top of its page:

1. **Create the campaign** (title, product, brief).
2. **Rough cut the source** (`/cattho`, `rough_cut.py`): the user gives the folder of raw footage (**Cấu hình** → source folder, result folder, kind of footage, folder names). The Hub draws the skill's steps as blocks, each with its own live status: `check` (doctor), `inventory` (unpack, `inspect_footage`, contact sheet), `kind` (auto or silent), `measure` (`look`, `transcribe`), `plan` (`plan`, `refine`), **`review`** (the human gate), `export` (once), `verify`, `report` (`DOC-TRUOC.md`). Clicking a block shows its log, its results (clips counted, plan table, `review.md`, the review sheets, outputs) and the commands with the campaign's real paths. At `review` the agent stops: the user reads `review.md`, looks at the sheets, and presses **Duyệt: cho phép export** or **Yêu cầu sửa lại** with a note (the loop back to `plan`). Skipping is allowed when the footage is already curated (**Bỏ qua cắt thô**).
3. **Videos**: once the cut exists, videos are made per type (a playbook chosen in the new-video form) with the edit flow of section 2. When the export is done the Hub **updates the source path**: `cut_source_dir` of the campaign, and `source_dir` of every video in it (existing and new), so each video takes its footage from the result of the rough cut (or, when the cut is skipped, from the user's own folder).

Files: the campaign's work folder is `<data>/campaigns/<campaign>/rough-cut/` (`analysis.json`, `look/`, `transcript/`, `plan.json`, `plan.md`, `review.md`, `review_*.png`, `edits.json`); the result folder is the user's (default `<source>-cattho`). State lives in `campaign.json` → `rough_cut`. `rough_cut.py` reports its own phases (look / transcribe → `measure`, plan / refine → `plan`, review → `review: waiting_approval`, export → `export: done` and the new source path) whenever `--work` is inside the campaign folder, and `inspect_footage.py --json <work>/analysis.json` reports `inventory`; the other phases are reported by the agent:

```bash
python scripts/flow_hub.py rough config  --campaign <slug> --source "<raw folder>" [--out "<result>"] [--kind auto|silent] [--names vi|en] [--skip|--no-skip]
python scripts/flow_hub.py rough update  --campaign <slug> --phase <check|inventory|kind|measure|plan|review|export|verify|report> --status <running|done|error|waiting_approval> --message "..." [--progress N]
python scripts/flow_hub.py rough check-approval --campaign <slug> --strict   # exit 0 only when the user approved the review: export only then
python scripts/flow_hub.py rough source  --campaign <slug> --path "<result folder>"   # when the cut landed somewhere else
python scripts/flow_hub.py rough status  --campaign <slug>                   # JSON
```

API: `GET /api/campaigns/<slug>/rough` (blocks, log, files), `POST /api/campaigns/<slug>/rough` (`action`: `config`, `skip`, `decide`, `source`, `update`); the review sheets are served from `/cfiles/<campaign>/rough-cut/`. The agent task "Cắt thô source video" (`rough_cut`) runs the whole flow up to the review gate.

A folder with several projects (`rough_cut.py sessions|assign|batch`, `rough-cut.md` section 1b) makes one campaign per project, each with its own
phases, storyboard and review gate; `batch --export` encodes only those approved on the Hub.

### A rough cut asked for in a chat, and the storyboard of the raw footage

- **From a chat (no campaign yet).** The user types "cắt thô thư mục X" in the chat: the agent runs `flow_hub.py ensure`, then
  `flow_hub.py rough start --source "<X>" [--title "..."] [--kind silent]`, which opens a campaign for that folder (`origin: rough-chat`, badge **Từ chat**)
  or finds the one that already tracks it, and prints its work folder and its Hub link (give the link to the user). From then on `rough_cut.py` reports by itself
  even when its `--work` is not in the campaign folder: with a Hub running, the first report opens/finds the campaign of the raw folder (`SVK_HUB=off` disables this,
  selftest sets it). The campaign appears on the overview in **Đang diễn ra** and as a card; the phases move live. The agent still reports `check`, `inventory`,
  `kind`, `verify` and `report` by hand (`flow_hub.py rough update ...`).
- **Storyboard of the raw footage.** `rough_cut.py look` measures every clip and also grabs a strip of at most 24 small frames (`<work>/frames/<group>/<clip>/f_001.jpg` +
  `index.json`; `--no-frames` skips, `--step S` sets the spacing). The campaign page shows, under the flow blocks, one card per clip: the strip of frames (click one to
  enlarge, arrow keys step through the clip) and three rows on the same time scale: **Hình** (usable stretches, and the bad ones by reason: dark, blown, soft, whip, shaky,
  head/tail), **Lời** (what Whisper heard, and the lines the plan dropped: slate, retake, crew talk) and **Cắt** (the picks, the other takes, the b-roll). A clip appears as soon as
  it is measured, with the clips still waiting listed under it. `GET /api/campaigns/<slug>/rough/clips` returns the same data; frames are served from `/cfiles/<slug>/rough-cut/frames/...`.

## 6. Live agent activity, the flow graph, and "needs attention"

Each video page draws the 8 stages as a flow graph with the two loop-backs an edit takes (Storyboard → Kịch bản when changes are requested, Render → Biên dịch on a render error). Clicking a node opens what happened inside that step: the agent's log lines for the step, its results (files, counts) and a one-click "làm lại bước này" task. Agents feed it with:

```bash
python scripts/flow_hub.py update --job <slug> --step <step> --status <running|waiting_approval|done|error> --message "..."   # stage changes
python scripts/flow_hub.py log    --job <slug> --step <step> --message "Đo clip 3/10" --progress 30                          # what is being done right now
python scripts/flow_hub.py flag   --job <slug> --step plan --message "Cảnh 4 dài 6 s" --scene 04 --action fix_scene           # needs attention
python scripts/flow_hub.py flag   --job <slug> --clear [ID]
```

"Cần chú ý" on a video combines the agent's flags with what the state implies (Storyboard waiting for approval, notes to apply, approved but not rendered, a stage in error), each with the agent task that resolves it.

## 7. Giving work to an AI agent from the UI

Any button that needs intelligence creates an **agent task** (`<data>/share/agent-tasks.json`): build a video, apply Storyboard notes, render, redo a step, fix one scene, review and suggest optimisations, make a new version, plan a campaign, build every video of a campaign, or a free-form request. The task carries a complete prompt (context, request, and how to report back).

- **Straight to an Antigravity agent:** when the Hub was started from an Antigravity agent shell (or after `flow_hub.py bridge connect` run by an agent), the Hub uses the local Antigravity `ConversationService` to open a new agent conversation with that prompt, in the same project, and mirrors its run state onto the task (`dispatched` → `running` → `done` / `review`). The session address and CSRF token stay in the server's memory; the browser never sees them and `/api/bridge` refuses browser requests.
- **Queue for any chat agent:** otherwise the task waits; tell the agent in chat "làm nhiệm vụ trong Workflow Hub" and it runs `flow_hub.py task next`, or copy the task's prompt from the UI into any agent chat.

Agents report with `flow_hub.py task update --id <id> --status running|done|failed --message "..."`. The **Agent** page lists every task, the connection state, and lets the user dispatch, copy or cancel.

## 8. Security boundaries

Like `editor.py`, `flow_hub.py` uses only the Python standard library, binds strictly to `127.0.0.1`, validates `Host` and `Origin` headers against DNS rebinding and cross-site requests, and resolves all `/files/<job>/...` paths under `jobs_dir` (blocking `..`, dot-files and external symlinks).
