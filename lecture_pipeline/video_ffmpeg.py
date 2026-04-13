"""Mux slide PNG + slide MP3 into segments; concat to final MP4."""

from __future__ import annotations

import subprocess
from pathlib import Path

from lecture_pipeline.ffmpeg_resolve import resolve_ffmpeg


def _ffmpeg() -> str:
    return resolve_ffmpeg()


def make_segment(
    ffmpeg: str,
    png: Path,
    mp3: Path,
    out_mp4: Path,
) -> None:
    """Video length tracks audio via -shortest (still image loops under audio)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    # libx264 requires even width/height; slide PNGs may be odd (e.g. 1500x1125).
    cmd = [
        ffmpeg,
        "-y",
        "-loop",
        "1",
        "-i",
        str(png),
        "-i",
        str(mp3),
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v",
        "libx264",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg segment failed: {p.stderr or p.stdout}")


def concat_segments(ffmpeg: str, segments: list[Path], out_mp4: Path) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    lst = out_mp4.parent / "_concat_segments.txt"
    # POSIX paths in the concat list avoid backslash/escaping issues on Windows.
    lst.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in segments) + "\n",
        encoding="utf-8",
    )
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(lst),
        "-c",
        "copy",
        str(out_mp4),
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            cmd2 = [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(lst),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(out_mp4),
            ]
            p2 = subprocess.run(cmd2, capture_output=True, text=True)
            if p2.returncode != 0:
                raise RuntimeError(f"ffmpeg concat failed: {p2.stderr or p2.stdout}")
    finally:
        lst.unlink(missing_ok=True)
