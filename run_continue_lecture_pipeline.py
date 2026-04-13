"""Continue from slide_description.json: premise → arc → narrations → TTS → MP4.

Use when ``projects/project_.../`` already has ``slide_description.json`` and ``slide_images/``.

Requires repo-root ``style.json``, or pass ``--transcript`` to generate it.

Example::

    .venv/bin/python run_continue_lecture_pipeline.py \\
        --project projects/project_20260413_025437
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lecture_pipeline.pipeline import continue_from_slide_descriptions


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run premise, arc, per-slide narration, Gemini TTS, and ffmpeg assembly "
            "for an existing project folder with slide_description.json."
        ),
    )
    parser.add_argument(
        "--project",
        type=Path,
        required=True,
        help="Project directory (contains slide_description.json and slide_images/).",
    )
    parser.add_argument(
        "--transcript",
        type=Path,
        default=None,
        help="Optional: build repo-root style.json from this transcript if style.json is missing.",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repository root (default: parent of this script).",
    )
    args = parser.parse_args(argv)
    root = args.repo_root.resolve() if args.repo_root else Path(__file__).resolve().parent
    try:
        out = continue_from_slide_descriptions(
            project_dir=args.project.resolve(),
            repo_root=root,
            transcript_path=args.transcript.resolve() if args.transcript else None,
        )
    except Exception as e:  # noqa: BLE001
        print(f"Continue pipeline failed: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    print(f"Done. Project directory: {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
