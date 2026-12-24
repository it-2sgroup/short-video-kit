# Edit recipes: one per analysed video (`recipe.py`, `/lammau`)

A finished video that has been taken apart (`/phantich`: measured with `analyze_reference.py`, then read frame by frame by a person or by
Claude) is kept as a **recipe**, so that later a new video can be cut the same way from new footage and new words. `analyze_reference.py`
measures; the reading names. The recipe stores the reading, because the machine's own lists are not good enough to copy from: its scenes
are split wherever a hand or a sticker moves (one real shot becomes two to four), and it gives transitions by family, not by name.

## 1. The reading: `phan-tich.json`

One JSON file per video, written after looking at the evidence (keys in Vietnamese, as the readers write them). Times in seconds of the
original, frames in the original's own frame numbers. Only `canh` is required; every other key makes the recipe better.

| key | type | what |
|---|---|---|
| `id`, `ten`, `khach`, `nhom` | text | video id (V001), name, client, group (folder); `build` takes the name from the folder when `ten` is missing |
| `tom_tat`, `the_loai`, `hook`, `nhip` | text | summary, genre, the first seconds and why they hold, the rhythm in words |
| `cau_truc` | list of text | beats: `"0.00-2.37 Hook: what happens"` (start-end, role, colon, content) |
| `canh` | list | the machine's scenes, each read: `so`, `bat_dau`, `ket_thuc`, `khung` ("0-141"), `co_canh` (shot size), `goc_may` (angle), `chuyen_dong_may` (camera), `noi_dung`, `chuyen_canh_vao`, `hieu_ung` (list), `chu` (list), `am_thanh`, `mau`, `ghi_chu` |
| `shot_that` | list | the REAL shots: `so`, `khung` ("0-199"), `gom_canh_may` (machine scenes it merges), `mo_ta` |
| `chuyen_canh` | list | `t`, `khung` ("216-226"), `loai` (what it is, any words: "lia trượt mờ", "whip blur dọc", "cắt thẳng"), `mo_ta`. An entry whose `loai` says "không phải chuyển cảnh" is skipped |
| `chu_tren_man_hinh` | list | `t_vao`, `t_ra`, `noi_dung`, `vi_tri` ("x≈21-80%, y≈19-21%"), `kieu` (font, colour, outline: "trắng viền đen"), `hieu_ung` (how it enters and leaves) |
| `do_hoa`, `phu_de`, `mau`, `am_thanh` | list / text | graphics; captions; colour (with `L / a* / b*`, `chroma` and the nearest kit grade id when measured); sound (with `-18,9 LUFS` when measured) |
| `phong_cach` | object | style in a few lines: `cat_dung`, `chuyen_canh`, `camera`, `chu_do_hoa`, `mau_anh_sang`, `am_thanh` |
| `cong_thuc_lam_lai` | list of text | the steps to remake it (shoot, rough cut, titles, transitions, text, sound, export) |
| `ky_thuat_kit` | list of text | `"what in the original -> the kit's id in back-quotes"`, with the time (`3,6 s`) when it is one moment; "chưa có" when the kit lacks it |
| `chua_kiem_chung` | list of text | what was not verified (sound not listened to, fonts guessed, text unread) |

Optional: `fps`, `thoi_luong` (else from `canh`), `rong`, `cao`.

## 2. The recipe and the library

`recipe.py build ANALYSIS... --library DIR` writes, per video, `DIR/<id-name>/recipe.json`, the card `CONG-THUC.md` (Vietnamese, for
people and for Claude) and a copy of `phan-tich.json`; `DIR/recipes.json` is the index. A library is data, not code: it holds client names
and the original's words, so it lives in the job (`$SVK_DATA/jobs/<job>/recipes/`), never in this repo. `recipe.py` finds every
`$SVK_DATA/jobs/*/recipes/recipes.json` by itself; `--library DIR` or `$SVK_RECIPES` choose others.

What `build` derives (`recipe.json`, schema `svk-recipe/1`):

- **shots**: the real shots (`shot_that`, else the machine's scenes), each with size, angle, content, camera (push / pull / pan / hold,
  a zoom factor when the reading gives one: `×1,13`, `z1.13`) and how it is entered: the `chuyen_canh` entry at that boundary, its family,
  its length in frames at 30 fps and the kit's transition. The transition is the id the reader named in `ky_thuat_kit` for that time when
  there is one, else the nearest by its words (`whip`, `slide`, `wipe`, `fade`, `ripple`, `glitchSlice`…); "vỡ mảnh" (shatter) and other
  things the kit lacks become `cut` with `in_kit: false`.
- **texts**: each on-screen text with a box from its position, fill and outline from its description, and its entry family
  (typewriter, pop, slide, fade), for `reference_to_plan.py`'s overlay rows.
- **beats** with their share of the runtime, **measured** numbers (real and machine shot lengths, transitions with an effect, LUFS,
  warmth b*, chroma, text count, grades), **gaps** (what the kit lacks) and everything else of the reading as text.

`recipe.py check` loads every recipe and checks every transition id against `assets/techniques.json`.

## 3. Using a recipe

    recipe.py suggest --intent "review đồ gia dụng, không lời" --duration 25 --voice no
    recipe.py show V001                       # the card
    recipe.py shotlist V001 --duration 25     # what to pick from the footage, scaled to 25 s
    recipe.py plan V001 --out work/v1/edit-plan.md --duration 25 --texts work/v1/texts.txt [--words work/v1/words.json]
    pacing_checker.py work/v1/edit-plan.md --reference work/v1/reference.json
    analyze_reference.py VIDEO --out work/v1/remake-ref --no-ocr
    recipe.py compare V001 work/v1/remake-ref/report.json [--scale]

`plan` writes the playbook `reference` plan of `reference_to_plan.py` (same overlay rows, same caption band, same `--texts` and `--words`
rules: the original's words are never copied) with the recipe's real shots, its kit transitions, its camera, each scene's beat and what the
original showed, and notes on how each text looked, the graphics and the gaps. Beside it, `reference.json` carries the recipe's rhythm in the
shape `pacing_checker.py --reference` reads.

`compare` scores the remake against the recipe: duration, machine shot count, median and shortest shot, changes per minute, transitions with
an effect, LUFS, warmth, chroma (text count when both have OCR). Each measure scores 100 when equal and 0 at its tolerance (25 % of the
duration, 40 % of shot counts and lengths, 6 dB, 8 b*, 10 chroma); the total is their mean. Machine counts are compared with machine counts.
It measures numbers, not taste: say so when reporting it.

## 4. Limits met

- A reading written without OCR has text positions estimated from frames (±5 % of the frame).
- A reading without `shot_that` gives the machine's scenes: more and shorter shots than the original had (a moving hand or sticker splits a shot).
- The original's fonts and CapCut effect names are the reader's guesses from frames; stickers and music are not in the recipe.
