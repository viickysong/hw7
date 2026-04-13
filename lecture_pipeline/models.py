"""Structured outputs for the slide-deck → video pipeline."""

from __future__ import annotations

from pydantic import BaseModel, Field


class StyleProfile(BaseModel):
    """Speaking style derived from a lecture transcript (written to repo root style.json)."""

    tone: str = Field(description="Overall vocal tone, e.g. warm, clinical, urgent, playful.")
    pacing: str = Field(description="How fast ideas arrive; pauses, digressions, density.")
    fillers: list[str] = Field(
        default_factory=list,
        description="Verbal tics: 'you know', 'right?', 'sort of', etc.",
    )
    framing_devices: list[str] = Field(
        default_factory=list,
        description="How the instructor frames ideas: rhetorical questions, analogies, lists.",
    )
    audience_address: str = Field(
        default="",
        description="How they talk to the room: formal 'we', direct 'you', Socratic, etc.",
    )
    formality: str = Field(default="", description="Register on a casual↔formal spectrum.")
    signature_phrases: list[str] = Field(
        default_factory=list,
        description="Repeated phrases or catchwords that mark this speaker.",
    )
    rhetorical_moves: list[str] = Field(
        default_factory=list,
        description="Common moves: preview/review, contrast, worked example, caveat.",
    )
    instructor_display_name: str | None = Field(
        default=None,
        description="Best-effort name or title from transcript; null if unclear.",
    )
    notes: str | None = Field(
        default=None,
        description="Anything else useful for a narration mimic (avoid copying copyrighted long quotes).",
    )


class SlideRow(BaseModel):
    slide_index: int = Field(ge=1, description="1-based slide index.")
    image_path: str = Field(description="Path relative to project dir, e.g. slide_images/slide_001.png.")
    description: str = Field(description="What is on the slide and why it matters in the lecture.")


class SlideDescriptionsDocument(BaseModel):
    source_pdf: str = Field(description="Basename of the source PDF.")
    slides: list[SlideRow] = Field(default_factory=list)


class LecturePremise(BaseModel):
    """Structured lecture premise from slide descriptions."""

    title: str = Field(description="Working title for the lecture unit.")
    thesis: str = Field(description="Central claim or through-line.")
    scope: str = Field(description="What is in / out of scope for this deck.")
    learning_objectives: list[str] = Field(
        default_factory=list,
        description="Observable objectives a student could check off.",
    )
    audience: str = Field(description="Who this is for and assumed background.")
    key_takeaways: list[str] = Field(
        default_factory=list,
        description="3–7 bullets a student should remember.",
    )
    prerequisites: list[str] = Field(
        default_factory=list,
        description="What they should already know, if any.",
    )


class LecturePhase(BaseModel):
    name: str
    slide_indices: list[int] = Field(description="1-based slide numbers covered in this phase.")
    goal: str = Field(description="What this phase accomplishes narratively / pedagogically.")
    builds_on: str = Field(default="", description="How it connects to the prior phase.")


class LectureArc(BaseModel):
    """Structured arc: flow across the deck, consistent with premise."""

    flow_summary: str = Field(description="One paragraph on how ideas escalate across slides.")
    phases: list[LecturePhase] = Field(default_factory=list)
    cadence_notes: str | None = Field(
        default=None,
        description="Where to slow down, where to recap, energy curve.",
    )
    transition_hooks: list[str] = Field(
        default_factory=list,
        description="Short phrases that can bridge phases when narrating.",
    )


class SlideNarrationRow(BaseModel):
    slide_index: int = Field(ge=1)
    image_path: str
    description: str
    narration: str = Field(
        description="Spoken script for this slide; plain text, no stage directions unless brief."
    )


class SlideNarrationBundle(BaseModel):
    """slide_description_narration.json — descriptions plus narrations per slide."""

    source_pdf: str
    slides: list[SlideNarrationRow] = Field(default_factory=list)


class SingleSlideDescription(BaseModel):
    """Vision agent output for one slide."""

    description: str = Field(..., min_length=10)


class SingleSlideNarration(BaseModel):
    """Narration agent output for one slide."""

    narration: str = Field(..., min_length=5)
