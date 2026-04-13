"""Resolve LLM id for Awesome-O (Gemini via GEMINI_API_KEY in .env)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Repo root (parent of ``awesome_o/``): ``load_dotenv()`` alone only reads CWD, so running
# from e.g. ``projects/...`` would miss ``<root>/.env``.
_REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_GEMINI_MODEL = "google-gla:gemini-2.5-flash"


def resolve_default_model() -> str:
    """
    Pick a model string for pydantic-ai.

    Loads ``<repo>/.env`` when present, else falls back to dotenv’s default (CWD).

    Precedence:
    1. ``AWESOME_O_MODEL`` if set (full provider id).
    2. Otherwise ``DEFAULT_GEMINI_MODEL`` when ``GEMINI_API_KEY`` or ``GOOGLE_API_KEY`` is set
       after loading dotenv.
    """
    env_file = _REPO_ROOT / ".env"
    if env_file.is_file():
        # Prefer values from repo .env over empty exports (e.g. GEMINI_API_KEY="" in the shell).
        load_dotenv(env_file, override=True)
    else:
        load_dotenv(override=True)

    override = os.environ.get("AWESOME_O_MODEL", "").strip()
    if override:
        return override

    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return DEFAULT_GEMINI_MODEL

    raise RuntimeError(
        "No Gemini API key found. Put GEMINI_API_KEY in .env at the repo root (same folder as "
        "requirements.txt — save the file if you just pasted the key), export it, or set "
        "AWESOME_O_MODEL to a full provider id."
    )
