"""Locate ``ffmpeg``: env override, PATH (with libx264 check), then ``imageio-ffmpeg``."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def _ffmpeg_lists_encoder(exe: str, encoder_substr: str) -> bool:
    """True if ``ffmpeg -encoders`` output mentions ``encoder_substr`` (e.g. libx264)."""
    try:
        r = subprocess.run(
            [exe, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    blob = (r.stdout or "") + (r.stderr or "")
    return encoder_substr in blob


def resolve_ffmpeg() -> str:
    for key in ("LECTURE_FFMPEG", "FFMPEG_PATH"):
        raw = (os.environ.get(key) or "").strip()
        if not raw:
            continue
        p = Path(raw).expanduser()
        if p.is_file():
            return str(p.resolve())

    exe = shutil.which("ffmpeg")
    if exe and _ffmpeg_lists_encoder(exe, "libx264") and _ffmpeg_lists_encoder(
        exe, "libmp3lame"
    ):
        return exe

    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).is_file():
            return bundled
    except Exception:
        pass

    hint = (
        "Install a full ffmpeg build with libx264 and libmp3lame (e.g. brew install ffmpeg), "
        "set LECTURE_FFMPEG to the binary path, or: pip install imageio-ffmpeg"
    )
    if exe and (
        not _ffmpeg_lists_encoder(exe, "libx264")
        or not _ffmpeg_lists_encoder(exe, "libmp3lame")
    ):
        raise RuntimeError(
            f"ffmpeg on PATH ({exe}) must include libx264 and libmp3lame (needed for MP4 and TTS). {hint}"
        )
    raise RuntimeError(f"ffmpeg not found. {hint}")
