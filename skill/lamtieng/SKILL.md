---
name: lamtieng
description: Clean and level the sound of a video or a recording - noise reduction only when it is measured to help, EQ, de-esser, compression and -14 LUFS / -1 dBTP for TikTok and Reels (or -16 LUFS for a voice that goes under music), the picture copied untouched - and report the numbers before and after. Use when the user types /lamtieng, or asks to clean, fix, denoise, level or normalise sound ("làm sạch tiếng", "lọc ồn", "chuẩn âm lượng", "tiếng nhỏ quá", "tiếng rè") of a video or an audio file.
argument-hint: "<video / file âm thanh / thư mục> [ghi chú: có nhạc nền, chỉ chuẩn âm lượng, giọng đọc để lồng nhạc...]"
---

# /lamtieng: clean and level the sound

Arguments: `$ARGUMENTS` = a file or a folder, and notes. Reply in **Vietnamese**. Tool: `scripts/process_audio.py` in the
`short-video-editing` skill (repo `skill/short-video-editing/`, installed `~/.claude/skills/short-video-editing/`); every threshold and why
is in `references/audio-processing.md`. Run Python with `python -X utf8` on Windows. Outputs beside the input as `<name>_clean.<ext>`
unless the user names a folder; never overwrite the input.

## Choose the mode from what the file is (measure first: `process_audio.py measure FILE`)

| The file | Mode | Why |
|---|---|---|
| a video whose sound is speech (talking head, interview, review, camera sound) | `video FILE --out NAME_clean.mp4` | voice chain + master level in one step, the picture copied |
| a finished video with **music under the voice** (an edit from CapCut) | `master FILE --out NAME_clean.mp4` | loudness only: noise reduction and the voice EQ would damage the music |
| a voice recording (.wav .mp3 .m4a) to be mixed later | `voice FILE --out NAME_clean.wav` | -16 LUFS, room left for music |
| a music track | `music FILE --out NAME_clean.wav` | -14 LUFS so the bed levels of a plan mean the same thing |
| a voice + a music track to mix | `duck VOICE MUSIC --out mix.wav` | the music drops under the voice (sidechain) |

Unsure whether music is under the voice: look at `measure`'s LRA and listen to nothing (you cannot): ask the user one question, default `master`.

## Steps

1. `doctor.py` (ffmpeg with `afftdn`, `deesser`, `alimiter`).
2. `measure`, choose the mode (table), run it. Read what it printed: the noise decision (none when speech is 35 dB above the floor,
   a noise print from the quietest pause otherwise), and the numbers before and after. Under 20 dB of speech over noise it warns:
   say so (re-record if possible).
3. Options only when the result calls for them: `--denoise off` (the voice sounds underwater, metallic), `--deess strong` (harsh "s"),
   `--presence 0` (a bright voice), `--no-clean` (a studio or TTS voice: level only), `--phone` (a CRF 24 copy under ~30 MB to send).
4. Check: the output's length equals the input's (ffprobe); after = -14 LUFS / <= -1 dBTP for a video, -16 / -1.5 for a voice.
5. Report (Vietnamese, short): mode and why; before -> after (LUFS, true peak, noise floor, speech-to-noise); what the chain did;
   **"chưa ai nghe thử" (nobody has listened)**: a tool cannot hear, the user must play it before delivering.

## Limits

- It cannot separate a voice from music or from other people talking (no source separation in the kit).
- Strong noise (traffic, wind on the mic) is reduced, not removed; artefacts grow with the noise. RNNoise (`arnndn`) needs a model the
  user installs: ask.
- Neither TikTok nor Instagram publishes a loudness target: -14 LUFS / -1 dBTP is common practice, say so if asked.
