"""MOD-G4 (task 5552): litellm treats Gemini 4 as a Gemini 3 or newer model.

**The defect.** litellm 1.103.x keeps the thought signatures of a tool call,
and forwards the Gemini tool-call ids, only for a model that
``VertexGeminiConfig._is_gemini_3_or_newer`` names. In 1.103.x that check is
``"gemini-3" in model``. So it misses ``gemini-4-hydrogen``. The first tool
round works, and the next model call fails with HTTP 400: "Function call is
missing a thought_signature in functionCall parts".

**The fix.** :func:`apply` widens the check once per process. A model that the
old check names stays named. A model that :data:`GEMINI_3_OR_NEWER` matches is
named too: ``gemini-3``, ``gemini-4`` to ``gemini-9``, and any ``gemini-NN``.

**When it stops.** litellm 1.104.0 and later replace the check with a rule that
names every Gemini model after 2.x. :func:`apply` asks litellm first. When the
check already names :data:`PROBE_MODEL`, it changes nothing and returns
``"native"``. So an upgrade makes this module a no-op, and the upgrade can then
delete it.

Fence: ``tests/unit/test_litellm_gemini4.py``. It fails when the check, after
:func:`apply`, misses ``gemini-4-hydrogen``.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any, Literal

#: The model that proves the check works. The owner's production target.
PROBE_MODEL = "gemini-4-hydrogen"

#: Gemini 3 and every later major version. ``gemini-2.5-flash`` and
#: ``gemini-1.5-pro`` do not match, because their major is 1 or 2.
GEMINI_3_OR_NEWER = re.compile(r"gemini-(?:3|[4-9]|\d{2,})")

Outcome = Literal["native", "patched", "already", "unavailable"]

_log = logging.getLogger(__name__)

_lock = threading.Lock()
_state: dict[str, Outcome] = {}


def widened(original: Any) -> Any:
    """The check that names what *original* names, and Gemini 3 or newer."""

    def _is_gemini_3_or_newer(model: str) -> bool:
        return bool(original(model)) or bool(GEMINI_3_OR_NEWER.search(model or ""))

    _is_gemini_3_or_newer.__wrapped__ = original  # type: ignore[attr-defined]
    _is_gemini_3_or_newer.__mod_g4__ = True  # type: ignore[attr-defined]
    return staticmethod(_is_gemini_3_or_newer)


def apply() -> Outcome:
    """Widen litellm's Gemini 3 check, once per process. Safe to call often.

    Returns ``"native"`` when litellm already names :data:`PROBE_MODEL`,
    ``"patched"`` on the call that widens the check, and ``"already"`` after.

    ⚠️ **It fails open** (review P3). The router calls it before every provider
    call, for every vendor. If litellm moves the class or drops the check, it
    logs one warning and returns ``"unavailable"`` from then on. Then only a
    Gemini 4 tool turn fails, and the calls to the other vendors go on.
    """
    done = _state.get("outcome")
    if done is not None:
        return "already" if done == "patched" else done
    with _lock:
        done = _state.get("outcome")
        if done is not None:
            return "already" if done == "patched" else done
        try:
            _state["outcome"] = _widen()
        except Exception:  # fail open: one Gemini route, never every vendor
            _log.warning("MOD-G4: litellm's Gemini 3 check was not widened", exc_info=True)
            _state["outcome"] = "unavailable"
        return _state["outcome"]


def _widen() -> Outcome:
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    if VertexGeminiConfig._is_gemini_3_or_newer(PROBE_MODEL):
        return "native"
    original = VertexGeminiConfig.__dict__["_is_gemini_3_or_newer"].__func__
    VertexGeminiConfig._is_gemini_3_or_newer = widened(original)  # type: ignore[method-assign]
    return "patched"
