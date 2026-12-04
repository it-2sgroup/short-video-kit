"""Shared by the long-running scripts (rough_cut.py, align_captions.py, doctor.py, flow_hub.py): where the kit's data, venv and models live,
how many workers a machine can feed, and the two Windows traps met on a real rough cut (references/rough-cut.md section 4).
Not a script, except `python scripts/_svk.py kill PID` (stop a step with all of its children) and `python scripts/_svk.py where`.

- Windows runs a background Python at the efficiency level: threads sit in the *Ready* state while the CPU idles at 30 % (faster-whisper
  stopped for minutes, all five processes at once). `boost_priority()` puts the process at ABOVE_NORMAL and opts it out of power
  throttling (EcoQoS). Above-normal is not inherited by child processes: every worker raises itself (the ffmpeg children stay normal).
- `venv\\Scripts\\python.exe` is a launcher: the real work is a child process. Killing the parent leaves the worker running (two Whisper
  processes on one project). `kill_tree()` stops the whole tree (`taskkill /T /F` on Windows, the process group elsewhere).
- $SVK_DATA is set for the user, not always for an agent's shell, and a data folder may keep the kit's share under `.svk/`: `svk_data()`,
  `share_dirs()` and `model_dirs()` look in every place, in the order the kit's own scripts used.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
PY_REL = "Scripts/python.exe" if os.name == "nt" else "bin/python"


# ---------------------------------------------------------------- where things are
def _user_env(name: str) -> str:
    """The value of an environment variable at user (or machine) level: a shell started before it was set does not have it."""
    if os.name != "nt":
        return ""
    try:
        import winreg
        for hive, sub in ((winreg.HKEY_CURRENT_USER, "Environment"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    v, _ = winreg.QueryValueEx(k, name)
                    if v:
                        return os.path.expandvars(str(v))
            except OSError:
                continue
    except ImportError:
        pass
    return ""


def env_or_user(name: str) -> str:
    return os.environ.get(name) or _user_env(name)


def svk_data() -> Path | None:
    v = env_or_user("SVK_DATA")
    return Path(v).expanduser() if v else None


def _dedupe(paths) -> list[Path]:
    seen, out = set(), []
    for p in paths:
        if p and str(p) not in seen:
            seen.add(str(p))
            out.append(Path(p))
    return out


def share_dirs() -> list[Path]:
    """Folders that may hold `venv/`, in order: $SVK_SHARE, the default under $HOME, then <data>/share and <data>/.svk/share."""
    d = svk_data()
    return _dedupe([env_or_user("SVK_SHARE") or None, HOME / ".local" / "share" / "short-video-kit",
                    d / "share" if d else None, d / ".svk" / "share" if d else None])


def model_dirs() -> list[Path]:
    """Folders that may hold `faster-whisper-<size>/` or the person model, in order."""
    d = svk_data()
    return _dedupe([env_or_user("WHISPER_MODEL_DIR") or None, env_or_user("SVK_MODEL_DIR") or None,
                    d / "models" if d else None, d / ".svk" / "models" if d else None,
                    HOME / ".cache" / "short-video-kit" / "models", HOME / ".local" / "share" / "short-video-kit" / "models"]
                   + [s / "models" for s in share_dirs()])


def venv_pythons() -> list[Path]:
    return _dedupe([Path(p) for p in (env_or_user("SVK_PYTHON"),) if p] + [s / "venv" / PY_REL for s in share_dirs()])


def real_python() -> str:
    """The Python to tell a person to run. On Windows `python` on PATH may be the Microsoft Store stub (opens the Store, runs nothing)."""
    for c in venv_pythons():
        if c.exists():
            return str(c)
    return sys.executable


def is_store_stub(path: str) -> bool:
    return os.name == "nt" and "windowsapps" in str(path).lower().replace("/", "\\")


# ---------------------------------------------------------------- workers
def cpu_count() -> int:
    return os.cpu_count() or 4


def free_ram_gb() -> float | None:
    """Memory available right now, in GB (None when it cannot be read)."""
    try:
        if os.name == "nt":
            import ctypes

            class _Mem(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tpage", ctypes.c_ulonglong), ("apage", ctypes.c_ulonglong), ("tvirt", ctypes.c_ulonglong),
                            ("avirt", ctypes.c_ulonglong), ("ext", ctypes.c_ulonglong)]

            m = _Mem()
            m.length = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.avail / 2**30
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30
    except (OSError, ValueError, AttributeError):
        return None


WHISPER_WORKER_GB = 1.0     # one worker (model + audio + MKL scratch); a worker short of memory died with "mkl_malloc: failed to allocate memory"


def auto_jobs(kind: str = "whisper") -> int:
    """How many worker processes: Whisper min(4, cpus // 4, free memory in GB) (each worker takes cpus // N threads and about 1 GB), picture
    work and frame grabs about half the CPUs."""
    if kind == "whisper":
        ram = free_ram_gb()
        return max(1, min(4, cpu_count() // 4, int(ram // WHISPER_WORKER_GB) if ram is not None else 4))
    return max(2, min(8, cpu_count() // 2))


def whisper_threads(workers: int = 1) -> int:
    """cpu_threads for one faster-whisper model: $SVK_WHISPER_THREADS, else the CPUs shared out over the workers (at least 2)."""
    env = os.environ.get("SVK_WHISPER_THREADS", "")
    if env.isdigit() and int(env) > 0:
        return int(env)
    return max(2, cpu_count() // max(1, workers))


# ---------------------------------------------------------------- Windows scheduling
def boost_priority() -> bool:
    """Windows: this process at ABOVE_NORMAL priority and out of power throttling (EcoQoS). No-op elsewhere. Never raises. True if applied."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]      # without argtypes the 64-bit pseudo-handle is cut to an int and the call fails
        k32.SetPriorityClass.restype = wintypes.BOOL
        h = k32.GetCurrentProcess()
        ok = bool(k32.SetPriorityClass(h, 0x00008000))      # ABOVE_NORMAL_PRIORITY_CLASS

        class _Throttle(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        st = _Throttle(1, 0x1, 0x0)                           # PROCESS_POWER_THROTTLING_EXECUTION_SPEED controlled, switched off
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st))   # ProcessPowerThrottling = 4
        return ok
    except Exception:
        return False


def priority_class() -> int | None:
    """The current process's Windows priority class (0x8000 = above normal), None elsewhere."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.GetPriorityClass.argtypes = [wintypes.HANDLE]
        k32.GetPriorityClass.restype = wintypes.DWORD
        return int(k32.GetPriorityClass(k32.GetCurrentProcess()))
    except Exception:
        return None


# ---------------------------------------------------------------- stopping a step
def kill_tree(pid: int) -> bool:
    """Stop `pid` and everything it started. Windows: `taskkill /T /F`; elsewhere the process group, then the process."""
    try:
        if os.name == "nt":
            r = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            return r.returncode == 0
        try:
            if os.getpgid(pid) == pid:           # the leader of its own group (started with start_new_session): the whole group
                os.killpg(pid, signal.SIGTERM)
            else:                                # sharing our group: killing the group would stop us too
                os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "kill" and argv[1].isdigit():
        ok = kill_tree(int(argv[1]))
        print(f"{'stopped' if ok else 'could not stop'} process tree {argv[1]}")
        return 0 if ok else 1
    if argv[:1] == ["where"]:
        print(f"SVK_DATA   : {svk_data() or '(not set, nor at user level)'}")
        print("venv python:", *(f"\n  {'*' if p.exists() else ' '} {p}" for p in venv_pythons()))
        print("model dirs :", *(f"\n  {'*' if p.is_dir() else ' '} {p}" for p in model_dirs()))
        print(f"python to run scripts with: {real_python()}")
        return 0
    print(__doc__.split("\n\n")[0])
    print("usage: _svk.py kill PID | where")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
