"""Thin wrapper around the custom ffmpeg engine build."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # project root
ENGINE = ROOT / "engine"
MODELS = ENGINE / "models"


class EngineError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    env = os.environ.get("SHORTSFORGE_FFMPEG")
    if env:
        return env
    local = ENGINE / "bin" / "ffmpeg"
    if local.exists():
        return str(local)
    sys_ff = shutil.which("ffmpeg")
    if not sys_ff:
        raise EngineError("no ffmpeg found (build engine/ with engine/build.sh)")
    return sys_ff


def ffprobe_bin() -> str:
    local = ENGINE / "bin" / "ffprobe"
    return str(local) if local.exists() else (shutil.which("ffprobe") or "ffprobe")


def has_filter(name: str) -> bool:
    out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-filters"],
                         capture_output=True, text=True).stdout
    return any(line.split()[1:2] == [name] for line in out.splitlines() if len(line.split()) > 1)


def run(args: list[str], log: Path, *, label: str = "ffmpeg") -> str:
    """Run ffmpeg with full stderr captured to a log file; raise with the log on failure."""
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", *args]
    with open(log, "w") as fh:
        fh.write(" ".join(_q(a) for a in cmd) + "\n\n")
        fh.flush()
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        fh.write(proc.stdout)
    if proc.returncode != 0:
        raise EngineError(f"{label} failed (exit {proc.returncode}); log: {log}\n{proc.stdout[-4000:]}")
    return proc.stdout


def probe(path: str | Path) -> dict:
    out = subprocess.run([ffprobe_bin(), "-v", "error", "-print_format", "json",
                          "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise EngineError(f"ffprobe failed on {path}: {out.stderr}")
    return json.loads(out.stdout)


def duration(path: str | Path) -> float:
    return float(probe(path)["format"]["duration"])


def video_stream(info: dict) -> dict | None:
    return next((s for s in info["streams"] if s["codec_type"] == "video"), None)


def has_audio(info: dict) -> bool:
    return any(s["codec_type"] == "audio" for s in info["streams"])


def fesc(path: str | Path) -> str:
    """Escape a path for use as a filter option value inside a filtergraph."""
    s = str(path)
    for ch in ("\\", ":", "'", ",", "[", "]", ";"):
        s = s.replace(ch, "\\" + ch)
    return s


def _q(a: str) -> str:
    return a if all(c.isalnum() or c in "-_./=:+@" for c in a) else "'" + a.replace("'", "'\\''") + "'"
