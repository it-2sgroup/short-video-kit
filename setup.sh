#!/usr/bin/env bash
# Set up short-video-kit on this machine. Safe to run more than once.
#
#   ./setup.sh --check            report what is installed and what is missing, change nothing
#   ./setup.sh                    full setup; the first time it asks where the workspace goes (jobs, models, caches)
#   ./setup.sh --data DIR         the same with the workspace given: DIR gets jobs/ models/ npm-cache/ pipcache/ share/ tmp/ and is remembered as
#                                 $SVK_DATA. An agent asks the user where, then uses this (it cannot answer the question)
#   ./setup.sh --download-ffmpeg  also fetch a static ffmpeg if none is installed (Linux, ~40 MB)
#   ./setup.sh --no-model         skip the Whisper model (it then downloads on first use)
#   ./setup.sh --person-model     also download the person-segmentation model (u2net_human_seg.onnx, 168 MB; ASK THE USER FIRST).
#                                 Only the agency-pitch recipe needs it: silhouette flash, beauty light, cutaways (person_matte.py)
#   ./setup.sh --ocr              also install RapidOCR + OpenCV into the venv (requirements-ocr.txt, ~85 MB; ASK THE USER FIRST).
#                                 Only analyze_reference.py needs it (text events and caption style of a reference video)
#   ./setup.sh --all              everything optional that can be fetched unattended: --ocr, --person-model, --download-ffmpeg if none.
#                                 Never the ElevenLabs key (--set-key is typed by the person) and never Node or Chrome (see the list printed at the end)
#   ./setup.sh --no-skill         do not install the skills (short-video-editing and its /commands: the SKILLS list below) into ~/.claude/skills
#   ./setup.sh --set-key          type the ElevenLabs key (hidden) and store it, then exit
#   ./setup.sh --package          build dist/<skill>.skill for every skill in skill/ (for the Claude desktop app), then exit
#
# Works in bash on macOS, Linux and Windows (Git Bash): the venv's bin/ or Scripts/ is detected.
#
# The venv and the model go to the workspace, the key and the skills under $HOME; nothing goes into this folder, so it can
# be moved or deleted afterwards without breaking the install. Override HOME for a trial run:
#   HOME=/tmp/trial ./setup.sh
set -euo pipefail
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8  # Windows: doctor.py prints check marks that cp1252 cannot encode

KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SVK="$KIT/skill/short-video-editing/scripts/_svk.py"
SKILLS="short-video-editing cattho timeline phude lamtieng suafootage khopmau phantich lammau"   # every folder of skill/: the kit, then its /commands
KEYDIR="$HOME/.config/short-video-kit"; KEYFILE="$KEYDIR/env"

INSTALL_SKILL=1; GET_MODEL=1; GET_PERSON=0; GET_OCR=0; GET_FFMPEG=0; DATA_ARG=""; SET_KEY=0; PACKAGE=0; CHECK=0
PERSON_URL="https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx"
PERSON_SHA256="01eb6a29a5c4d8edb30b56adad9bb3a2a0535338e480724a213e0acfd2d1c73c"   # the file this kit was tested with
# where person_matte.py looks for it (same order)
person_model_file() { local d; for d in "${SVK_MODEL_DIR:-}" "${WHISPER_MODEL_DIR:-}" ${DATA:+"$DATA/models"} "$HOME/.cache/short-video-kit/models" "$SHARE/models"; do
  [[ -n "$d" && -f "$d/u2net_human_seg.onnx" ]] && { echo "$d/u2net_human_seg.onnx"; return 0; }; done; return 1; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --data) [[ $# -ge 2 ]] || { echo "--data needs a folder" >&2; exit 2; }; DATA_ARG="$2"; shift ;;
    --data=*) DATA_ARG="${1#--data=}" ;;
    --check) CHECK=1 ;;
    --no-skill) INSTALL_SKILL=0 ;;
    --no-model) GET_MODEL=0 ;;
    --person-model) GET_PERSON=1 ;;
    --ocr) GET_OCR=1 ;;
    --all) GET_OCR=1; GET_PERSON=1; GET_FFMPEG=1 ;;
    --download-ffmpeg) GET_FFMPEG=1 ;;
    --set-key) SET_KEY=1 ;;
    --package) PACKAGE=1 ;;
    -h|--help) sed -n '2,/^set -euo/{/^set -euo/!p}' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done

ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }
PROBLEMS=0

# ------------------------------------------------------------------ --set-key (and exit)
if [[ $SET_KEY -eq 1 ]]; then
  [[ -t 0 ]] || { echo "--set-key needs an interactive terminal (the key is typed hidden)." >&2; exit 1; }
  read -rsp "ElevenLabs API key (hidden, nothing is echoed): " k; echo
  [[ -n "$k" ]] || { echo "empty — nothing saved." >&2; exit 1; }
  mkdir -p "$KEYDIR"; chmod 700 "$KEYDIR"
  ( umask 077; printf 'ELEVENLABS_API_KEY=%s\n' "$k" > "$KEYFILE" )
  chmod 600 "$KEYFILE"; unset k
  echo "Saved to $KEYFILE (mode 600). Check it with:  python3 skill/short-video-editing/scripts/make_voiceover.py --quota"
  exit 0
fi

# A real Python 3 (on Windows "python3" can be the Microsoft Store stub, which fails to run).
PY=""; for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys' >/dev/null 2>&1; then PY="$cand"; break; fi
done
# Windows Python takes the home folder from USERPROFILE: the same as $HOME, also in a trial run
if command -v cygpath >/dev/null 2>&1; then export USERPROFILE="$(cygpath -w "$HOME")"; fi

# Where things are. A machine that already has a venv or a model under $HOME keeps using it; a new one puts them in the workspace.
locate() {
  DATA=""; [[ -n "$PY" ]] && DATA="$("$PY" "$SVK" data 2>/dev/null | tr -d '\r')"
  SHARE="${SVK_SHARE:-$HOME/.local/share/short-video-kit}"
  MODEL_DIR="${WHISPER_MODEL_DIR:-$HOME/.cache/short-video-kit/models}"
  if [[ -n "$DATA" ]]; then
    [[ -n "${SVK_SHARE:-}" || -d "$SHARE/venv" ]] || SHARE="$DATA/share"
    [[ -n "${WHISPER_MODEL_DIR:-}" || -f "$MODEL_DIR/faster-whisper-small/model.bin" ]] || MODEL_DIR="$DATA/models"
    export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$DATA/pipcache}"
  fi
  VENV="$SHARE/venv"
}
locate

# ------------------------------------------------------------------ --check (and exit)
# Honours the same overrides the scripts do: SVK_PYTHON (venv python) and WHISPER_MODEL_DIR.
if [[ $CHECK -eq 1 ]]; then
  VPY=""; for cand in "${SVK_PYTHON:-}" "$VENV/bin/python" "$VENV/Scripts/python.exe"; do
    if [[ -n "$cand" && -x "$cand" ]]; then VPY="$cand"; break; fi
  done
  py_ok()     { [[ -n "$PY" ]] && "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; }
  venv_ok()   { [[ -n "$VPY" ]] && "$VPY" -c 'import faster_whisper, numpy'; }
  ffmpeg_ok() { command -v ffmpeg && command -v ffprobe; }
  model_ok()  { [[ -f "$MODEL_DIR/faster-whisper-small/model.bin" ]]; }
  node_ok()   { command -v node && [[ "$(node -v | sed 's/^v//; s/\..*//')" -ge 20 ]]; }
  skill_ok()  {
    local s
    for s in $SKILLS; do diff -rq -x evals -x __pycache__ "$KIT/skill/$s" "$HOME/.claude/skills/$s" || return 1; done
    if [[ -d "$HOME/.gemini" ]]; then
      for s in $SKILLS; do diff -rq -x evals -x __pycache__ "$KIT/skill/$s" "$HOME/.gemini/config/skills/$s" || return 1; done
    fi
  }
  MISSING=0
  chk() { local label="$1" hint="$2"; shift 2
    if "$@" >/dev/null 2>&1; then ok "$label"; else bad "$label  ->  $hint"; MISSING=$((MISSING+1)); fi; }
  step "short-video-kit on this machine (nothing is changed)"
  chk "Python 3.10+"                        "install Python 3.10+ (Windows: winget install Python.Python.3.12)" py_ok
  chk "workspace for videos, models and caches: ${DATA:-none chosen}" "ask the user where, then ./setup.sh --data DIR (suggested: $("$PY" "$SVK" suggest 2>/dev/null | tr -d '\r'))" test -d "$DATA"
  chk "kit venv with faster-whisper"        "run ./setup.sh" venv_ok
  chk "ffmpeg and ffprobe on PATH"          "macOS: brew install ffmpeg | Ubuntu: sudo apt install ffmpeg | Windows: winget install Gyan.FFmpeg, then open a NEW terminal" ffmpeg_ok
  chk "Whisper model"                       "run ./setup.sh (downloads ~460 MB: ask the user first)" model_ok
  chk "Node 20+ (rendering only)"           "install Node 20+ (Windows: winget install OpenJS.NodeJS.LTS, then open a NEW terminal)" node_ok
  chk "skills installed and identical to this repo ($SKILLS)" "run ./setup.sh (after every git pull), then start a NEW Claude Code session" skill_ok
  version_of() { [[ ! -f "$1/VERSION" ]] || tr -d '[:space:]' < "$1/VERSION"; }
  KV=$(version_of "$KIT/skill/short-video-editing"); IV=$(version_of "$HOME/.claude/skills/short-video-editing")
  ok "versions: this repo ${KV:-unknown}, installed skill ${IV:-none}"
  DOCTOR="$KIT/skill/short-video-editing/scripts/doctor.py"
  if person_model_file >/dev/null; then ok "person-segmentation model (optional): $(person_model_file)"
  else warn "no person-segmentation model. Optional: only the agency-pitch recipe needs it (silhouette flash, beauty light). ./setup.sh --person-model (168 MB: ask the user first)"; fi
  ocr_ok()    { [[ -n "$VPY" ]] && "$VPY" -c 'import cv2, rapidocr'; }
  if ocr_ok >/dev/null 2>&1; then ok "OCR (optional): rapidocr + opencv in the venv"
  else warn "no OCR packages. Optional: only analyze_reference.py's text events and caption style need them. ./setup.sh --ocr (~85 MB: ask the user first)"; fi
  node22_ok() { command -v node >/dev/null && [[ "$(node -v | sed 's/^v//; s/\..*//')" -ge 22 ]]; }
  node22_ok >/dev/null 2>&1 && ok "Node 22+ (optional: the HyperFrames renderer)" || warn "Node is older than 22 or missing. Optional: only the HyperFrames renderer needs 22+ (Remotion needs 20.19+)"
  deep_ok()   { [[ -n "$PY" ]] && "$PY" "$DOCTOR" --only ffmpeg; }
  chk "ffmpeg has every filter and encoder the scripts call" "run: python skill/short-video-editing/scripts/doctor.py --only ffmpeg (names what is missing and the build to install)" deep_ok
  if [[ -f "$KEYFILE" || -n "${ELEVENLABS_API_KEY:-}" ]]; then ok "ElevenLabs key present (value not shown)"
  elif [[ -f "$KIT/.env.local" ]] && grep -q '^ELEVENLABS_API_KEY=.\+' "$KIT/.env.local"; then
    ok "ElevenLabs key found in .env.local (value not shown; ./setup.sh installs it for every folder)"
  else warn "no ElevenLabs key. Optional: only needed to synthesize a voice; a supplied voice works without it. ./setup.sh --set-key"; fi
  [[ -n "$PY" ]] && "$PY" "$DOCTOR" --only disk | grep -E '^\s+!' || true
  echo
  if [[ $MISSING -eq 0 ]]; then printf '\033[1mEverything required is in place.\033[0m Verify with ./selftest.sh\n'; exit 0; fi
  printf '\033[1;33m%d item(s) missing.\033[0m Run ./setup.sh (it fixes what it can and says what it cannot).\n' "$MISSING"; exit 1
fi

# ------------------------------------------------------------------ --package (and exit)
if [[ $PACKAGE -eq 1 ]]; then
  [[ -n "$PY" ]] || { echo "python not found" >&2; exit 1; }
  mkdir -p "$KIT/dist"
  for s in $SKILLS; do
  "$PY" - "$KIT/skill/$s" "$KIT/dist/$s.skill" << 'PY'
import sys, zipfile, pathlib
src, out = pathlib.Path(sys.argv[1]), sys.argv[2]
version = (src / "VERSION").read_text(encoding="utf-8").strip() if (src / "VERSION").exists() else "unknown"
skip = {"evals", "__pycache__", "node_modules"}
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src.parent)
        if p.is_file() and not skip.intersection(rel.parts):
            z.write(p, rel.as_posix())
print(f"wrote {out} (version {version})")
PY
  done
  exit 0
fi

# ------------------------------------------------------------------ 1. The workspace
[[ -n "$PY" ]] || { bad "Python not found. Install Python 3.10 or newer (Windows: winget install Python.Python.3.12, then open a NEW terminal)."; exit 1; }
step "1/7  Workspace (videos, models, caches)"
if [[ -n "$DATA_ARG" ]]; then
  if MADE="$("$PY" "$SVK" workspace "$DATA_ARG" | tr -d '\r')"; then export SVK_DATA="${MADE%%  (*}"; ok "$MADE"
  else bad "workspace not created: nothing was installed"; exit 1; fi
elif [[ -n "$DATA" ]]; then
  if [[ -d "$DATA" ]]; then ok "$DATA (kept as it is)"; else bad "$DATA does not exist. Connect that disk, or choose another folder: ./setup.sh --data DIR"; exit 1; fi
else
  SUGGEST="$("$PY" "$SVK" suggest | tr -d '\r')"
  if [[ -t 0 && -t 1 ]]; then
    echo "      Raw footage, renders and models need tens of GB. Where should they go? (outside this repository)"
    while :; do
      read -rp "      Folder [$SUGGEST]: " ANSWER || exit 1
      if MADE="$("$PY" "$SVK" workspace "${ANSWER:-$SUGGEST}" | tr -d '\r')"; then export SVK_DATA="${MADE%%  (*}"; ok "$MADE"; break; fi
    done
  else
    warn "no workspace chosen: the venv and the model go under $HOME. Ask the user where, then run  ./setup.sh --data DIR  (suggested: $SUGGEST)"
  fi
fi
locate

# ------------------------------------------------------------------ 2. Python + venv
step "2/7  Python environment"
PYV=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' \
  && ok "$PY $PYV" || { bad "$PY $PYV is too old (need 3.10+)"; exit 1; }
vbin() { if [[ -d "$VENV/Scripts" ]]; then echo "$VENV/Scripts"; else echo "$VENV/bin"; fi; }
if [[ ! -d "$VENV" ]]; then
  mkdir -p "$SHARE"; "$PY" -m venv "$VENV" && ok "created venv at $VENV" \
    || { bad "could not create a venv (on Debian/Ubuntu: sudo apt install python3-venv)"; exit 1; }
else ok "venv already exists"; fi
VBIN="$(vbin)"
"$VBIN/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
# The tested versions (constraints.txt); a Python they have no build for gets the ranges of the requirements file.
pip_install() {
  "$VBIN/python" -m pip install --quiet --disable-pip-version-check -r "$1" -c "$KIT/constraints.txt" 2>"$SHARE/pip-error.log" && { rm -f "$SHARE/pip-error.log"; return 0; }
  warn "the tested package versions do not install here ($(grep -m1 '^ERROR' "$SHARE/pip-error.log" | cut -c1-140)); trying newer or older ones: run ./selftest.sh afterwards"
  "$VBIN/python" -m pip install --quiet --disable-pip-version-check -r "$1"
}
if pip_install "$KIT/requirements.txt"; then
  ok "installed $(grep -v '^#' "$KIT/requirements.txt" | grep -v '^$' | tr '\n' ' ')"
else bad "pip install failed (needs internet)"; PROBLEMS=$((PROBLEMS+1)); fi
if [[ $GET_OCR -eq 1 ]]; then
  if pip_install "$KIT/requirements-ocr.txt"; then
    ok "installed OCR: $(grep -v '^#' "$KIT/requirements-ocr.txt" | grep -v '^$' | tr '\n' ' ')"
  else bad "OCR packages failed to install (needs internet)"; PROBLEMS=$((PROBLEMS+1)); fi
elif ! "$VBIN/python" -c 'import cv2, rapidocr' >/dev/null 2>&1; then
  echo "      (optional) OCR packages not installed: only analyze_reference.py's text events need them. ./setup.sh --ocr"
fi

# ------------------------------------------------------------------ 3. ffmpeg / ffprobe
download_ffmpeg() {
  local arch base dest tmp want got
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) arch=amd64 ;;
    Linux-aarch64|Linux-arm64) arch=arm64 ;;
    *) bad "no static build for $(uname -sm). macOS: brew install ffmpeg"; return 1 ;;
  esac
  command -v xz >/dev/null || { bad "need 'xz' to unpack (sudo apt install xz-utils)"; return 1; }
  base="https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-$arch-static.tar.xz"
  dest="$SHARE/bin"; tmp="$(mktemp -d)"; mkdir -p "$dest"
  echo "      downloading $base"
  # A progress bar is only useful on a terminal. Captured by a script or by Claude it becomes
  # thousands of characters of noise, so fall back to quiet mode (errors still show).
  local quiet=-sS; [[ -t 1 ]] && quiet=--progress-bar
  curl -fL --retry 3 $quiet -o "$tmp/ff.tar.xz" "$base" || { bad "download failed"; rm -rf "$tmp"; return 1; }
  if curl -fsSL -o "$tmp/ff.md5" "$base.md5"; then
    want=$(cut -d' ' -f1 "$tmp/ff.md5"); got=$(md5sum "$tmp/ff.tar.xz" | cut -d' ' -f1)
    [[ "$want" == "$got" ]] || { bad "checksum mismatch (expected $want, got $got) — not installed"; rm -rf "$tmp"; return 1; }
    ok "checksum matches the one published alongside the file"
  else warn "no checksum published to compare against"; fi
  tar -xJf "$tmp/ff.tar.xz" -C "$tmp" --strip-components=1
  install -m 755 "$tmp/ffmpeg" "$tmp/ffprobe" "$dest/"
  mkdir -p "$HOME/.local/bin"
  ln -sf "$dest/ffmpeg" "$HOME/.local/bin/ffmpeg"; ln -sf "$dest/ffprobe" "$HOME/.local/bin/ffprobe"
  rm -rf "$tmp"; ok "installed ffmpeg + ffprobe to $dest, linked into ~/.local/bin"
}

step "3/7  ffmpeg and ffprobe"
missing=0; for t in ffmpeg ffprobe; do command -v "$t" >/dev/null 2>&1 && ok "$t on PATH" || missing=1; done
if [[ $missing -eq 1 ]]; then
  if [[ -x "$KIT/bin/ffmpeg" ]] && "$KIT/bin/ffmpeg" -version >/dev/null 2>&1; then
    mkdir -p "$HOME/.local/bin"
    ln -sf "$KIT/bin/ffmpeg" "$HOME/.local/bin/ffmpeg"; ln -sf "$KIT/bin/ffprobe" "$HOME/.local/bin/ffprobe"
    ok "linked the bundled static ffmpeg (keep this folder in place)"
  elif [[ $GET_FFMPEG -eq 1 ]]; then
    download_ffmpeg || PROBLEMS=$((PROBLEMS+1))
  else
    bad "ffmpeg/ffprobe not found."
    echo "      macOS:   brew install ffmpeg"
    echo "      Ubuntu:  sudo apt install ffmpeg"
    echo "      Windows: winget install Gyan.FFmpeg   (then open a NEW terminal so PATH updates)"
    echo "      No sudo: ./setup.sh --download-ffmpeg   (static build from johnvansickle.com, ~40 MB)"
    PROBLEMS=$((PROBLEMS+1))
  fi
  case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *)
    warn "~/.local/bin is not on PATH. Add:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;; esac
fi

# The scripts call specific filters (vidstab, zscale, haldclut, afftdn, ...); a distro build can lack some.
export PATH="$HOME/.local/bin:$PATH"
if command -v ffmpeg >/dev/null 2>&1; then
  DOCTOR="$KIT/skill/short-video-editing/scripts/doctor.py"
  if "$PY" "$DOCTOR" --only ffmpeg >/dev/null 2>&1; then ok "ffmpeg has every filter and encoder the scripts call"
  else bad "this ffmpeg lacks something the scripts call:"; "$PY" "$DOCTOR" --only ffmpeg | grep -E '✗|->' | sed 's/^/      /'; PROBLEMS=$((PROBLEMS+1)); fi
fi

# ------------------------------------------------------------------ 4. Whisper model
step "4/7  Whisper model"
if [[ -f "$MODEL_DIR/faster-whisper-small/model.bin" ]]; then
  ok "model already present"
elif [[ -f "$KIT/models/faster-whisper-small/model.bin" ]]; then
  mkdir -p "$(dirname "$MODEL_DIR")"; ln -sfn "$KIT/models" "$MODEL_DIR"
  ok "linked bundled model (works offline; keep this folder in place)"
elif [[ $GET_MODEL -eq 0 ]]; then
  warn "skipped (--no-model); it will download the first time captions are aligned"
else
  echo "      downloading Systran/faster-whisper-small from Hugging Face (~460 MB)…"
  [[ -t 1 ]] || export HF_HUB_DISABLE_PROGRESS_BARS=1   # same reason as the curl bar above
  if "$VBIN/python" - "$MODEL_DIR/faster-whisper-small" << 'PY'
import sys
from huggingface_hub import snapshot_download
snapshot_download("Systran/faster-whisper-small", local_dir=sys.argv[1],
                  allow_patterns=["*.json", "*.txt", "model.bin"])
PY
  then
    [[ -f "$MODEL_DIR/faster-whisper-small/model.bin" ]] && ok "model downloaded to $MODEL_DIR" \
      || { bad "download finished but model.bin is missing"; PROBLEMS=$((PROBLEMS+1)); }
  else bad "model download failed (needs internet)"; PROBLEMS=$((PROBLEMS+1)); fi
fi

# Optional, on request only: the person-segmentation model (168 MB) for person_matte.py.
if [[ $GET_PERSON -eq 1 ]]; then
  if person_model_file >/dev/null; then ok "person-segmentation model already present: $(person_model_file)"
  else
    mkdir -p "$MODEL_DIR"; TARGET="$MODEL_DIR/u2net_human_seg.onnx"
    echo "      downloading u2net_human_seg.onnx from github.com/danielgatis/rembg (168 MB)…"
    if "$VBIN/python" - "$PERSON_URL" "$TARGET.part" "$PERSON_SHA256" << 'PY'
import hashlib, sys, urllib.request
url, out, want = sys.argv[1:4]
h = hashlib.sha256()
with urllib.request.urlopen(url, timeout=60) as r, open(out, "wb") as f:
    while chunk := r.read(1 << 20):
        f.write(chunk); h.update(chunk)
if h.hexdigest() != want:
    print(f"      checksum differs from the tested file ({h.hexdigest()[:12]}…): kept anyway, check it before relying on it", file=sys.stderr)
PY
    then mv -f "$TARGET.part" "$TARGET"; ok "person-segmentation model at $TARGET"
    else rm -f "$TARGET.part"; bad "person model download failed (needs internet)"; PROBLEMS=$((PROBLEMS+1)); fi
  fi
elif ! person_model_file >/dev/null; then
  echo "      (optional) person-segmentation model not installed: only the agency-pitch recipe needs it. ./setup.sh --person-model"
fi

# ------------------------------------------------------------------ 5. ElevenLabs key
step "5/7  ElevenLabs key"
if [[ -f "$KEYFILE" ]]; then ok "key already installed at $KEYFILE"
elif [[ -f "$KIT/.env.local" ]] && grep -q '^ELEVENLABS_API_KEY=.\+' "$KIT/.env.local"; then
  mkdir -p "$KEYDIR"; chmod 700 "$KEYDIR"; install -m 600 "$KIT/.env.local" "$KEYFILE"
  ok "installed key from .env.local to $KEYFILE (mode 600; value not printed)"
else
  warn "no key yet. Run  ./setup.sh --set-key  in a terminal (typed hidden; never paste a key into a chat)"
fi

# ------------------------------------------------------------------ 6. Node (Remotion)
step "6/7  Node.js (needed only for Remotion rendering)"
if command -v node >/dev/null; then
  NV=$(node -v | sed 's/^v//'); [[ ${NV%%.*} -ge 20 ]] && ok "node $NV" || warn "node $NV is older than 20; the render template needs 20.19+"
else warn "node not found. Install Node 20+ before rendering (Windows: winget install OpenJS.NodeJS.LTS)."; fi
echo "      Each render project needs its own npm install (npm packages + Remotion's Chromium, ~450 MB): ./selftest.sh --render DIR or new_remotion_project.py --install."
echo "      The HyperFrames renderer is optional: Node 22+, Chrome, and the first npx hyperframes downloads its package (ask first)."

# GPU or CPU: measured on this machine (under a minute, once), so the first job does not wait for it. A failure here stops nothing.
"$VBIN/python" -X utf8 "$KIT/skill/short-video-editing/scripts/hardware.py" 2>/dev/null | sed 's/^/      /' || true

# Remember where this repo is, so a new chat on this machine (even outside the repo) can find setup.sh.
mkdir -p "$SHARE"; printf '%s\n' "$KIT" > "$SHARE/repo-path"

# ------------------------------------------------------------------ 7. Skill
step "7/7  Agent skills"
if [[ $INSTALL_SKILL -eq 1 ]]; then
  mkdir -p "$HOME/.claude/skills"
  for s in $SKILLS; do
    DEST="$HOME/.claude/skills/$s"; rm -rf "$DEST"
    cp -r "$KIT/skill/$s" "$DEST"; rm -rf "$DEST/evals"
  done
  ok "installed to $HOME/.claude/skills/{${SKILLS// /,}} (version $(tr -d '[:space:]' < "$HOME/.claude/skills/short-video-editing/VERSION" || echo unknown)); commands: /cattho /timeline /phude /lamtieng /suafootage /khopmau /phantich /lammau"
  if [[ -d "$HOME/.gemini" ]]; then
    mkdir -p "$HOME/.gemini/config/skills"
    for s in $SKILLS; do
      DEST="$HOME/.gemini/config/skills/$s"; rm -rf "$DEST"
      cp -r "$KIT/skill/$s" "$DEST"; rm -rf "$DEST/evals"
    done
    ok "installed to $HOME/.gemini/config/skills/{${SKILLS// /,}} (for Antigravity / Gemini agents)"
  fi
  echo "      Start a NEW agent session so it loads the updated skills."
  echo "      Claude desktop app: ./setup.sh --package, then open each dist/*.skill and click Save skill."
else warn "skipped (--no-skill)"; fi

echo
if [[ $PROBLEMS -eq 0 ]]; then printf '\033[1mSetup finished.\033[0m Next:  ./selftest.sh\n'
else printf '\033[1;33mSetup finished with %d problem(s) above.\033[0m Fix them, then re-run.\n' "$PROBLEMS"; exit 1; fi
