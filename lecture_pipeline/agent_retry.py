"""Retry transient HTTP errors from model providers (503, 429, etc.)."""

from __future__ import annotations

import time
from typing import Any

from pydantic_ai.exceptions import ModelHTTPError

_RETRYABLE = frozenset({429, 500, 502, 503, 504})
_BACKOFF_SEC = (3, 5, 10, 15, 30, 45, 60, 90, 120, 180)


def run_agent_sync_with_retry(agent: Any, prompt: str | list[Any], *, label: str = "LLM") -> Any:
    """Call ``agent.run_sync(prompt)`` with backoff on retryable ``ModelHTTPError``."""
    last: BaseException | None = None
    for attempt in range(len(_BACKOFF_SEC)):
        try:
            return agent.run_sync(prompt)
        except ModelHTTPError as e:
            last = e
            if e.status_code in _RETRYABLE and attempt < len(_BACKOFF_SEC) - 1:
                delay = _BACKOFF_SEC[attempt]
                print(f"{label}: HTTP {e.status_code} ({e.model_name}); retry in {delay}s…", flush=True)
                time.sleep(delay)
            else:
                raise
    assert last is not None
    raise last
