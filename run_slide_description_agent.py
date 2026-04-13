"""Run only the slide description agent (no transcript / premise / TTS / video).

Creates ``projects/project_<UTC>/``, rasterizes the PDF to ``slide_images/slide_NNN.png``,
calls the vision model per slide with prior descriptions, and writes
``slide_description.json`` after each slide.

Usage (repo root)::

    python3 run_slide_description_agent.py --pdf path/to/Lecture_17_AI_screenplays.pdf
    python3 run_slide_description_agent.py --help
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lecture_pipeline.slide_description_agent import run_slide_description_agent


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Slide description agent: new projects/project_<datetime>/, slide_images/*.png, "
            "slide_description.json (updated after each slide)."
        ),
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        required=True,
        help="Path to the lecture PDF (e.g. Lecture_17_AI_screenplays.pdf).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repository root (default: directory containing this script).",
    )
    parser.add_argument("--dpi", type=int, default=150, help="Rasterization DPI (default: 150).")
    parser.add_argument(
        "--project",
        type=Path,
        default=None,
        help=(
            "Existing project folder to resume (must contain partial slide_description.json). "
            "Skips creating a new projects/project_* directory."
        ),
    )
    args = parser.parse_args(argv)
    root = args.repo_root.resolve() if args.repo_root else Path(__file__).resolve().parent
    pdf = args.pdf.resolve()
    proj = args.project.resolve() if args.project else None
    pdf_already = proj is not None and (proj / pdf.name).is_file()
    try:
        out = run_slide_description_agent(
            pdf_path=pdf,
            repo_root=root,
            dpi=args.dpi,
            project_dir=proj,
            copy_pdf_into_project=not pdf_already,
        )
    except Exception as e:  # noqa: BLE001
        print(f"Failed: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    print(f"Done. Project: {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
