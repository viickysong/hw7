"""End-to-end: transcript → style.json; PDF → slide images → agents → TTS → MP4."""

from __future__ import annotations

import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai import Agent
from pydantic_ai.messages import BinaryImage
from tqdm import tqdm

from awesome_o.model_settings import resolve_default_model
from lecture_pipeline.agent_retry import run_agent_sync_with_retry
from lecture_pipeline.ffmpeg_resolve import resolve_ffmpeg
from lecture_pipeline.models import (
    LectureArc,
    LecturePremise,
    SingleSlideNarration,
    SlideDescriptionsDocument,
    SlideNarrationBundle,
    SlideNarrationRow,
    StyleProfile,
)
from lecture_pipeline.prompts import (
    LECTURE_ARC_FROM_PREMISE,
    LECTURE_PREMISE_FROM_SLIDES,
    NARRATION_PER_SLIDE,
    STYLE_FROM_TRANSCRIPT,
)
from lecture_pipeline.slide_description_agent import run_slide_description_agent
from lecture_pipeline.tts_gemini import synthesize_narration_to_mp3
from lecture_pipeline.video_ffmpeg import concat_segments, make_segment

_REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_api_key() -> str:
    env_path = _REPO_ROOT / ".env"
    if env_path.is_file():
        load_dotenv(env_path, override=True)
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError(
            "Missing GEMINI_API_KEY (or GOOGLE_API_KEY) in .env at repo root or environment."
        )
    return key


def _style_instruction_text(style: StyleProfile) -> str:
    return json.dumps(style.model_dump(), indent=2, ensure_ascii=False)


def _load_or_build_style(repo_root: Path, transcript_path: Path | None) -> StyleProfile:
    """Load repo-root ``style.json`` or build it from ``transcript_path``."""
    style_path = repo_root / "style.json"
    if style_path.is_file():
        return StyleProfile.model_validate_json(style_path.read_text(encoding="utf-8"))
    if transcript_path is None or not transcript_path.is_file():
        raise FileNotFoundError(
            f"No style.json at {style_path}. Provide --transcript to generate it, or run the full pipeline first."
        )
    transcript_text = transcript_path.read_text(encoding="utf-8", errors="replace")
    if len(transcript_text.strip()) < 20:
        raise ValueError("Transcript file is too short to infer style meaningfully.")
    resolve_default_model()
    style_agent = Agent(
        resolve_default_model(),
        system_prompt=STYLE_FROM_TRANSCRIPT,
        output_type=StyleProfile,
        output_retries=3,
    )
    style_result = run_agent_sync_with_retry(
        style_agent,
        "LECTURE_TRANSCRIPT (may be partial):\n\n" + transcript_text[:120_000],
        label="Style from transcript",
    )
    style: StyleProfile = style_result.output
    style_path.write_text(
        json.dumps(style.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote style profile → {style_path}")
    return style


def _narration_matches_slides(
    bundle: SlideNarrationBundle, doc: SlideDescriptionsDocument
) -> bool:
    if len(bundle.slides) != len(doc.slides):
        return False
    for a, b in zip(bundle.slides, doc.slides):
        if a.slide_index != b.slide_index or a.image_path != b.image_path:
            return False
    return True


def run_premise_arc_narration_tts_video(
    *,
    project_dir: Path,
    repo_root: Path,
    style: StyleProfile,
    slide_desc_doc: SlideDescriptionsDocument,
    pdf_basename: str,
) -> Path:
    """
    Assignment steps after ``slide_description.json`` exists:

    - premise.json from slide descriptions only
    - arc.json from premise + slide descriptions
    - slide_description_narration.json (per-slide image + context + prior narrations)
    - audio/slide_NNN.mp3 via Gemini TTS (chunked merge)
    - mux segments with ``-shortest``, concat to ``<pdf_stem>.mp4`` in ``project_dir``
    """
    project_dir = project_dir.resolve()
    repo_root = repo_root.resolve()
    api_key = _load_api_key()
    resolve_default_model()

    audio_dir = project_dir / "audio"
    segments_dir = project_dir / "_segments"
    audio_dir.mkdir(parents=True, exist_ok=True)
    segments_dir.mkdir(parents=True, exist_ok=True)

    pdf_stem = Path(pdf_basename).stem

    # --- Premise ---
    premise_path = project_dir / "premise.json"
    if premise_path.is_file():
        premise = LecturePremise.model_validate_json(
            premise_path.read_text(encoding="utf-8")
        )
        print(f"Using existing lecture premise → {premise_path}")
    else:
        premise_agent = Agent(
            resolve_default_model(),
            system_prompt=LECTURE_PREMISE_FROM_SLIDES,
            output_type=LecturePremise,
            output_retries=3,
        )
        pr = run_agent_sync_with_retry(
            premise_agent,
            "SLIDE_DESCRIPTIONS_JSON:\n"
            + json.dumps(slide_desc_doc.model_dump(), indent=2, ensure_ascii=False),
            label="Premise",
        )
        premise = pr.output
        premise_path.write_text(
            json.dumps(premise.model_dump(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote lecture premise → {premise_path}")

    # --- Arc ---
    arc_path = project_dir / "arc.json"
    if arc_path.is_file():
        arc = LectureArc.model_validate_json(arc_path.read_text(encoding="utf-8"))
        print(f"Using existing lecture arc → {arc_path}")
    else:
        arc_agent = Agent(
            resolve_default_model(),
            system_prompt=LECTURE_ARC_FROM_PREMISE,
            output_type=LectureArc,
            output_retries=3,
        )
        ar = run_agent_sync_with_retry(
            arc_agent,
            "LECTURE_PREMISE_JSON:\n"
            + json.dumps(premise.model_dump(), indent=2, ensure_ascii=False)
            + "\n\nSLIDE_DESCRIPTIONS_JSON:\n"
            + json.dumps(slide_desc_doc.model_dump(), indent=2, ensure_ascii=False),
            label="Arc",
        )
        arc = ar.output
        arc_path.write_text(
            json.dumps(arc.model_dump(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote lecture arc → {arc_path}")

    # --- Narration ---
    style_hint = _style_instruction_text(style)
    premise_json = json.dumps(premise.model_dump(), indent=2, ensure_ascii=False)
    arc_json = json.dumps(arc.model_dump(), indent=2, ensure_ascii=False)
    slide_json = json.dumps(slide_desc_doc.model_dump(), indent=2, ensure_ascii=False)
    instr_name = style.instructor_display_name or "the instructor"

    narr_path = project_dir / "slide_description_narration.json"
    narr_bundle: SlideNarrationBundle | None = None
    if narr_path.is_file():
        try:
            cand = SlideNarrationBundle.model_validate_json(
                narr_path.read_text(encoding="utf-8")
            )
            if _narration_matches_slides(cand, slide_desc_doc):
                narr_bundle = cand
                print(f"Using existing narrations → {narr_path}")
        except Exception:  # noqa: BLE001
            narr_bundle = None

    if narr_bundle is None:
        narr_agent = Agent(
            resolve_default_model(),
            system_prompt=NARRATION_PER_SLIDE,
            output_type=SingleSlideNarration,
            output_retries=3,
        )
        narr_rows: list[SlideNarrationRow] = []
        prior_narrations: list[str] = []

        for row in tqdm(slide_desc_doc.slides, desc="Narrations", unit="slide"):
            png = project_dir / Path(row.image_path)
            if not png.is_file():
                raise FileNotFoundError(f"Slide image missing for narration: {png}")
            img_bytes = png.read_bytes()
            prior_blob = json.dumps(prior_narrations, indent=2, ensure_ascii=False)
            blob = (
                f"slide_index: {row.slide_index}\n"
                f"total_slides: {len(slide_desc_doc.slides)}\n"
                f"instructor_display_name_hint: {instr_name}\n\n"
                "STYLE_JSON:\n"
                f"{style_hint}\n\n"
                "PREMISE_JSON:\n"
                f"{premise_json}\n\n"
                "ARC_JSON:\n"
                f"{arc_json}\n\n"
                "FULL_SLIDE_DESCRIPTIONS_JSON (context):\n"
                f"{slide_json}\n\n"
                "CURRENT_SLIDE_DESCRIPTION:\n"
                f"{row.description}\n\n"
                "PRIOR_SLIDE_NARRATIONS_TEXT_ONLY (in order, may be empty):\n"
                f"{prior_blob}\n\n"
                "Write narration for this slide only."
            )
            nr = run_agent_sync_with_retry(
                narr_agent,
                [blob, BinaryImage(data=img_bytes, media_type="image/png")],
                label=f"Narration slide {row.slide_index}/{len(slide_desc_doc.slides)}",
            )
            text = nr.output.narration.strip()
            prior_narrations.append(text)
            narr_rows.append(
                SlideNarrationRow(
                    slide_index=row.slide_index,
                    image_path=row.image_path,
                    description=row.description,
                    narration=text,
                )
            )

        narr_bundle = SlideNarrationBundle(source_pdf=pdf_basename, slides=narr_rows)
        narr_path.write_text(
            json.dumps(narr_bundle.model_dump(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Wrote narrations → {narr_path}")

    # --- TTS ---
    for row in tqdm(narr_bundle.slides, desc="TTS", unit="slide"):
        out_mp3 = audio_dir / f"slide_{row.slide_index:03d}.mp3"
        if out_mp3.is_file() and out_mp3.stat().st_size > 32:
            continue
        synthesize_narration_to_mp3(
            row.narration,
            api_key,
            style_instruction=style_hint,
            out_mp3=out_mp3,
        )
    print(f"Wrote MP3s → {audio_dir}")

    # --- Video ---
    ffmpeg = resolve_ffmpeg()
    seg_paths: list[Path] = []
    for row in narr_bundle.slides:
        png = project_dir / Path(row.image_path)
        mp3 = audio_dir / f"slide_{row.slide_index:03d}.mp3"
        seg = segments_dir / f"seg_{row.slide_index:03d}.mp4"
        make_segment(ffmpeg, png, mp3, seg)
        seg_paths.append(seg)

    final_mp4 = project_dir / f"{pdf_stem}.mp4"
    concat_segments(ffmpeg, seg_paths, final_mp4)
    shutil.rmtree(segments_dir, ignore_errors=True)
    print(f"Wrote final video → {final_mp4}")

    return final_mp4


def continue_from_slide_descriptions(
    *,
    project_dir: Path,
    repo_root: Path | None = None,
    transcript_path: Path | None = None,
) -> Path:
    """
    Run premise → arc → narration → TTS → video for a folder that already has
    ``slide_description.json`` and ``slide_images/``.

    Uses ``repo_root/style.json`` if present; otherwise requires ``transcript_path`` to build it.
    """
    repo_root = (repo_root or _REPO_ROOT).resolve()
    project_dir = project_dir.resolve()
    slide_desc_path = project_dir / "slide_description.json"
    if not slide_desc_path.is_file():
        raise FileNotFoundError(f"Missing {slide_desc_path}")
    slide_desc_doc = SlideDescriptionsDocument.model_validate_json(
        slide_desc_path.read_text(encoding="utf-8")
    )
    if not slide_desc_doc.slides:
        raise ValueError("slide_description.json has no slides.")
    style = _load_or_build_style(repo_root, transcript_path)
    pdf_basename = slide_desc_doc.source_pdf or "lecture.pdf"
    run_premise_arc_narration_tts_video(
        project_dir=project_dir,
        repo_root=repo_root,
        style=style,
        slide_desc_doc=slide_desc_doc,
        pdf_basename=pdf_basename,
    )
    return project_dir


def run_pipeline(
    *,
    pdf_path: Path,
    transcript_path: Path,
    repo_root: Path | None = None,
    dpi: int = 150,
) -> Path:
    """
    Run all assignment steps. Returns project directory path.

    Writes:
    - repo_root/style.json
    - projects/project_<UTC>/... deliverables
    """
    repo_root = (repo_root or _REPO_ROOT).resolve()
    pdf_path = pdf_path.resolve()
    transcript_path = transcript_path.resolve()
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if not transcript_path.is_file():
        raise FileNotFoundError(f"Transcript not found: {transcript_path}")

    # Ensures pydantic-ai model env is ready
    resolve_default_model()

    transcript_text = transcript_path.read_text(encoding="utf-8", errors="replace")
    if len(transcript_text.strip()) < 20:
        raise ValueError("Transcript file is too short to infer style meaningfully.")

    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    project_dir = repo_root / "projects" / f"project_{stamp}"
    project_dir.mkdir(parents=True, exist_ok=False)

    shutil.copy2(pdf_path, project_dir / pdf_path.name)

    # --- Style file (repo root) ---
    style_agent = Agent(
        resolve_default_model(),
        system_prompt=STYLE_FROM_TRANSCRIPT,
        output_type=StyleProfile,
        output_retries=3,
    )
    style_result = run_agent_sync_with_retry(
        style_agent,
        "LECTURE_TRANSCRIPT (may be partial):\n\n" + transcript_text[:120_000],
        label="Style from transcript",
    )
    style: StyleProfile = style_result.output
    style_path = repo_root / "style.json"
    style_path.write_text(
        json.dumps(style.model_dump(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote style profile → {style_path}")

    # --- Slide description agent (rasterize + vision per slide; incremental JSON) ---
    run_slide_description_agent(
        pdf_path=pdf_path,
        repo_root=repo_root,
        dpi=dpi,
        project_dir=project_dir,
        copy_pdf_into_project=False,
    )
    slide_desc_path = project_dir / "slide_description.json"
    slide_desc_doc = SlideDescriptionsDocument.model_validate_json(
        slide_desc_path.read_text(encoding="utf-8")
    )

    run_premise_arc_narration_tts_video(
        project_dir=project_dir,
        repo_root=repo_root,
        style=style,
        slide_desc_doc=slide_desc_doc,
        pdf_basename=pdf_path.name,
    )
    return project_dir
