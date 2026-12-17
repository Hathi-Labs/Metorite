"""The family of the model that served each tier, as this process saw it.

Task 6391 (AROH-GEMINI 8+9). The agent sends a tier alias
(``tier-balanced``), and the Router picks the model. Two places name the
model that served a step:

* **The answer body** (``model``). The Customer Console Router calls the
  vendor model itself, so its answer names it (``gemini-4-hydrogen``).
  ``acb_skills.gemini_adapter`` reads it after each step.
* **The headers of a LiteLLM proxy** (the eval router, a dev router). Its
  answer body names only the alias, and the headers name the model:
  ``x-litellm-model-group`` (the alias) and ``x-litellm-model-name``
  (``gemini/gemini-4-hydrogen``). :func:`learn_from_headers` reads them, as a
  response hook of the one OpenAI client seam (``acb_llm.attribution``).

This module only RECORDS. It changes no request. The one reader that acts on
it is ``acb_skills.gemini_adapter``, and it acts only for :data:`GEMINI`.
"""

from __future__ import annotations

import threading
from typing import Any

from acb_common import get_logger

__all__ = [
    "GEMINI",
    "GROUP_HEADER",
    "NAME_HEADER",
    "OTHER",
    "family_of",
    "learn",
    "learn_from_headers",
    "reset",
    "served_family",
    "served_model",
]

_log = get_logger(__name__)

#: The two families that this module tells apart.
GEMINI = "gemini"
OTHER = "other"

#: The LiteLLM proxy headers: the alias that the caller sent, and the model
#: that served it.
GROUP_HEADER = "x-litellm-model-group"
NAME_HEADER = "x-litellm-model-name"

#: The served family of each model key (a tier alias or a model name), for
#: the life of the process. A dict read is atomic. The lock keeps one log
#: line for each change.
_SERVED: dict[str, str] = {}
#: The last model name that served each key (task 6367: the spend limit
#: prices the served model, not the alias). Recorded only, like _SERVED.
_NAMES: dict[str, str] = {}
_lock = threading.Lock()


def family_of(model: Any) -> str:
    """:data:`GEMINI` when *model* names a Gemini model, else :data:`OTHER`.

    ``gemini/gemini-4-hydrogen``, ``vertex_ai/gemini-3.8-flash`` and
    ``gemini-4-hydrogen`` are Gemini. A tier alias, a Claude name, a DeepSeek
    name and an empty value are not.
    """
    name = str(model or "").strip().lower()
    if not name:
        return OTHER
    return GEMINI if name.rsplit("/", 1)[-1].startswith("gemini") else OTHER


def served_family(key: Any) -> str | None:
    """The family that served *key* last, or None before the first answer.

    A *key* that itself names a Gemini model is :data:`GEMINI` at once.
    """
    name = str(key or "")
    if family_of(name) == GEMINI:
        return GEMINI
    return _SERVED.get(name)


def served_model(key: Any) -> str | None:
    """The model name that served *key* last, or None before the first
    answer with the LiteLLM headers. Task 6367: the spend limit of one chat
    answer prices this name when the answer body names only the alias."""
    return _NAMES.get(str(key or "").strip())


def learn(key: Any, served: Any) -> None:
    """Keep the family of the model *served* for *key*. Never raises.

    An empty *served* name tells nothing, so it changes nothing. A *served*
    name that is the *key* itself (an alias that the answer echoes) tells
    nothing either.
    """
    try:
        name = str(key or "").strip()
        model = str(served or "").strip()
        if not name or not model or model == name:
            return
        _NAMES[name] = model
        family = family_of(model)
        with _lock:
            before = _SERVED.get(name)
            if before == family:
                return
            _SERVED[name] = family
        _log.info("served_family.learned", key=name, family=family, before=before)
    except Exception:  # a record never costs a model call
        return


def learn_from_headers(headers: Any) -> None:
    """Learn from the headers of a LiteLLM proxy answer. Never raises."""
    try:
        learn(headers.get(GROUP_HEADER), headers.get(NAME_HEADER))
    except Exception:  # a record never costs a model call
        return


def reset() -> None:
    """Forget every family. For a test only."""
    with _lock:
        _SERVED.clear()
        _NAMES.clear()
