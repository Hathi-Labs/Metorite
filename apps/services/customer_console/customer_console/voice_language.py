"""The voice language hint of the transcribe door (VLANG-2, task 4554).

The chat mic sends the member's own ``apps.chat.voice_language`` as the form
field ``language``. This module holds the closed list, and the map from one
value to the parameters of each vendor. The Console imports no tenant
package, so it keeps its own copy of the list.
``tests/unit/test_voice_language.py`` fails when the copy and
``VOICE_LANGUAGES`` of the profile module of ``acb_common`` differ.

**An unknown value is ignored**, as ``auto``: a client that sends a wrong
code still gets a transcript, and the vendor never sees the wrong code.
"""
from __future__ import annotations

import re

__all__ = [
    "AUTO",
    "VOICE_LANGUAGES",
    "assemblyai_languages",
    "clean_hint",
    "detected_code",
    "sarvam_params",
    "whisper_language",
    "whisper_name_code",
]

AUTO = "auto"

#: The closed list. Keep it equal to ``VOICE_LANGUAGES`` of ``acb_common``.
VOICE_LANGUAGES: tuple[str, ...] = (
    "auto", "en-IN", "hi-IN", "hinglish", "ta-IN", "te-IN", "bn-IN", "mr-IN",
    "kn-IN", "ml-IN", "gu-IN", "pa-IN",
)

#: What a detected code may look like: ``hi-IN`` or ``en``.
_CODE_SHAPE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


def clean_hint(raw: str | None) -> str | None:
    """The hint of the form field, or None for no field or an unknown value."""
    if raw is None:
        return None
    value = raw.strip()
    return value if value in VOICE_LANGUAGES else None


def detected_code(value: object) -> str | None:
    """A language code that a vendor reported, or None when it is not a code.
    The shape check keeps vendor text out of the answer and the logs."""
    return value if isinstance(value, str) and _CODE_SHAPE.fullmatch(value) else None


def sarvam_params(hint: str | None, id_mode: str) -> tuple[str | None, str]:
    """``(language_code, mode)`` for Sarvam's ``/speech-to-text``.

    * ``auto`` or no hint: no ``language_code``, and the mode of the model id
      (today ``codemix``). The vendor detects the language.
    * ``hi-IN``: ``language_code=hi-IN`` with ``mode=transcribe``, which gives
      Devanagari.
    * ``hinglish``: ``mode=translit``, which gives Roman letters. The code is
      ``hi-IN``, because the member speaks Hindi.
    * ``en-IN``: ``language_code=en-IN`` and the mode of the model id.
    * Every Indic code: ``language_code=<code>`` with ``mode=transcribe``,
      which gives the native script. A model id with ``translit`` or
      ``codemix`` would give Roman letters, so the hint overrides it.
    """
    if hint is None or hint == AUTO:
        return None, id_mode
    if hint == "hinglish":
        return "hi-IN", "translit"
    if hint == "en-IN":
        return hint, id_mode
    return hint, "transcribe"


#: The codes that AssemblyAI's ``config.language_codes`` takes, by hint. A
#: hint that is not here leaves the request as the model id made it, because
#: an unknown code is a vendor 400 and a 400 stops the chain.
_ASSEMBLYAI: dict[str, tuple[str, ...]] = {
    "en-IN": ("en",),
    "hi-IN": ("hi",),
    "mr-IN": ("mr",),
}
# ``hinglish`` is NOT here. AssemblyAI with ``hi,en`` writes English speech in
# Devanagari (production try, 2026-11-09). Only Sarvam has a Roman-script mode.


def assemblyai_languages(hint: str | None, allowed: frozenset[str]) -> tuple[str, ...] | None:
    """The ``language_codes`` that the hint asks for, or None to keep the
    model id's own list. Each code must be in *allowed* (the vendor list)."""
    codes = _ASSEMBLYAI.get(hint or "")
    if codes and all(code in allowed for code in codes):
        return codes
    return None


#: The ``language`` of a litellm or Whisper call: ISO 639-1.
_WHISPER: dict[str, str] = {
    "en-IN": "en", "hi-IN": "hi", "ta-IN": "ta", "te-IN": "te",
    "bn-IN": "bn", "mr-IN": "mr", "kn-IN": "kn", "ml-IN": "ml", "gu-IN": "gu",
    "pa-IN": "pa",
}


#: The full names that Whisper's ``verbose_json`` gives, by code. A name that
#: is not here is dropped, so vendor text never reaches an answer or a log.
_WHISPER_NAMES: dict[str, str] = {
    "english": "en", "hindi": "hi", "tamil": "ta", "telugu": "te", "bengali": "bn",
    "marathi": "mr", "kannada": "kn", "malayalam": "ml", "gujarati": "gu",
    "punjabi": "pa", "urdu": "ur", "nepali": "ne",
}


def whisper_name_code(value: object) -> str | None:
    """The code of a language name that Whisper reported, or None."""
    return _WHISPER_NAMES.get(value.strip().lower()) if isinstance(value, str) else None


def whisper_language(hint: str | None) -> str | None:
    """The ``language`` parameter for a litellm transcription, or None."""
    return _WHISPER.get(hint or "")
