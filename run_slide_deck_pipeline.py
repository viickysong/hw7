"""Run the full lecture pipeline: PDF + transcript → style.json, agents, TTS, MP4.

Requires:
  - Python deps from requirements.txt (incl. pymupdf)
  - ffmpeg on PATH
  - GEMINI_API_KEY in repo-root .env

Usage (from repo root)::

    python3 run_slide_deck_pipeline.py --pdf path/to/Lecture_17_AI_screenplays.pdf \\
        --transcript path/to/lecture_17_transcript.txt

Creates ``projects/project_<UTC>/`` with slide_images/, slide_description.json,
premise.json, arc.json, slide_description_narration.json, audio/slide_NNN.mp3,
and ``<pdf_stem>.mp4``. Writes ``style.json`` at the repo root.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lecture_pipeline.pipeline import run_pipeline


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Multi-stage pipeline: transcript→style.json; PDF→PNGs; vision slide descriptions; "
            "premise; arc; narrations; Gemini TTS→MP3; ffmpeg→single MP4."
        ),
        epilog=(
            "Example (cd to repo root first — do not paste a bare folder path after --transcript):\n"
            "  .venv/bin/python run_slide_deck_pipeline.py \\\n"
            '    --pdf "Lecture_17_AI_screenplays.pdf" \\\n'
            '    --transcript "lecture_materials/Lecture_17_transcript.txt"\n'
            "Or: bash run_lecture17_pipeline.sh"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        required=True,
        help="Path to the lecture PDF (e.g. Lecture_17_AI_screenplays.pdf).",
    )
    parser.add_argument(
        "--transcript",
        type=Path,
        required=True,
        help="Path to the lecture transcript text file.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repository root (default: parent of this script).",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=150,
        help="Rasterization DPI for slide PNGs (default: 150).",
    )
    args = parser.parse_args(argv)
    root = args.repo_root.resolve() if args.repo_root else Path(__file__).resolve().parent
    try:
        out = run_pipeline(
            pdf_path=args.pdf.resolve(),
            transcript_path=args.transcript.resolve(),
            repo_root=root,
            dpi=args.dpi,
        )
    except Exception as e:  # noqa: BLE001 — CLI surfaces all failures
        print(f"Pipeline failed: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    print(f"Done. Project directory: {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
