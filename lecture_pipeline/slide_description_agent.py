"""Slide description agent: new project folder, rasterize PDF, vision → slide_description.json."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.messages import BinaryImage
from tqdm import tqdm

from awesome_o.model_settings import resolve_default_model
from lecture_pipeline.agent_retry import run_agent_sync_with_retry
from lecture_pipeline.models import SingleSlideDescription, SlideDescriptionsDocument, SlideRow
from lecture_pipeline.prompts import SLIDE_DESCRIPTION_VISION
from lecture_pipeline.rasterize_pdf import rasterize_pdf_to_pngs


def _write_slide_descriptions(
    project_dir: Path,
    source_pdf_basename: str,
    slides_rows: list[SlideRow],
) -> Path:
    """Persist full slide_description.json (call after each new slide for durability)."""
    doc = SlideDescriptionsDocument(source_pdf=source_pdf_basename, slides=list(slides_rows))
    path = project_dir / "slide_description.json"
    path.write_text(
        json.dumps(doc.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def run_slide_description_agent(
    *,
    pdf_path: Path,
    repo_root: Path,
    dpi: int = 150,
    project_dir: Path | None = None,
    copy_pdf_into_project: bool = True,
) -> Path:
    """
    Assignment behavior:

    1. Create ``projects/project_<UTC YYYYMMDD_HHMMSS>/`` (unless ``project_dir`` is passed in).
    2. Rasterize the PDF to one PNG per page under ``slide_images/``.
    3. For each slide, call the vision model with the **current slide image** and
       **all previous slide descriptions** (JSON array, empty on first slide).
    4. After **each** slide, rewrite ``slide_description.json`` so progress is not lost.

    When ``project_dir`` is set (e.g. full deck pipeline), rasterizes into that folder and does
    not create a new stamped directory. Set ``copy_pdf_into_project=False`` if the PDF is
    already copied there.

    Returns the project directory path.
    """
    repo_root = repo_root.resolve()
    pdf_path = pdf_path.resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    resolve_default_model()

    if project_dir is None:
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        project_dir = repo_root / "projects" / f"project_{stamp}"
        project_dir.mkdir(parents=True, exist_ok=False)
        if copy_pdf_into_project:
            shutil.copy2(pdf_path, project_dir / pdf_path.name)
    else:
        project_dir = project_dir.resolve()

    slide_img_dir = project_dir / "slide_images"
    slide_img_dir.mkdir(parents=True, exist_ok=True)

    png_paths = rasterize_pdf_to_pngs(pdf_path, slide_img_dir, dpi=dpi)

    vision_agent = Agent(
        resolve_default_model(),
        system_prompt=SLIDE_DESCRIPTION_VISION,
        output_type=SingleSlideDescription,
        output_retries=3,
    )

    slides_rows: list[SlideRow] = []
    existing_path = project_dir / "slide_description.json"
    if existing_path.is_file():
        try:
            existing_doc = SlideDescriptionsDocument.model_validate_json(
                existing_path.read_text(encoding="utf-8")
            )
        except Exception:  # noqa: BLE001 — corrupt JSON: start fresh
            existing_doc = None
        else:
            if existing_doc.slides:
                n_ex = len(existing_doc.slides)
                n_tot = len(png_paths)
                aligned = n_ex <= n_tot and all(
                    existing_doc.slides[i].image_path
                    == str(Path("slide_images") / png_paths[i].name).replace("\\", "/")
                    for i in range(n_ex)
                )
                if aligned:
                    if n_ex == n_tot:
                        print(
                            f"Slide descriptions already complete ({n_tot} slides); skipping vision.",
                            flush=True,
                        )
                        return project_dir
                    slides_rows = list(existing_doc.slides)
                    print(
                        f"Resuming slide descriptions from slide {n_ex + 1}/{n_tot}…",
                        flush=True,
                    )

    slide_desc_path: Path | None = None
    start = len(slides_rows)
    iterator = range(start, len(png_paths))
    for idx in tqdm(iterator, desc="Slide descriptions", unit="slide", initial=start, total=len(png_paths)):
        png = png_paths[idx]
        rel = str(Path("slide_images") / png.name).replace("\\", "/")
        prior = [r.model_dump() for r in slides_rows]
        img_bytes = png.read_bytes()
        prompt = (
            f"slide_index (1-based): {idx + 1}\n"
            f"total_slides: {len(png_paths)}\n"
            f"image_path (relative to project folder): {rel}\n\n"
            "PREVIOUS_SLIDE_DESCRIPTIONS_JSON (empty array on first slide):\n"
            f"{json.dumps(prior, indent=2, ensure_ascii=False)}\n\n"
            "Describe only the current slide image."
        )
        vr = run_agent_sync_with_retry(
            vision_agent,
            [prompt, BinaryImage(data=img_bytes, media_type="image/png")],
            label=f"Slide {idx + 1}/{len(png_paths)}",
        )
        desc = vr.output.description.strip()
        slides_rows.append(SlideRow(slide_index=idx + 1, image_path=rel, description=desc))
        slide_desc_path = _write_slide_descriptions(project_dir, pdf_path.name, slides_rows)

    assert slide_desc_path is not None
    print(f"Wrote slide descriptions → {slide_desc_path.resolve()}")
    return project_dir
