"""A voice note as WAV, from a confined child (TC-8b, task 6464).

Spec: ``project-docs/specs/team_chats.md`` §7.11 item 3. WhatsApp sends a voice
note as Ogg Opus, and the speech service takes WAV. A stranger sent the bytes, so
the gateway process never decodes them. :func:`to_wav` starts one child
(``voice_note_worker.py``) for one note, and the child ends with it.

It blocks, so a caller on the event loop runs it in a thread. It writes nothing
to a disk. A log line holds a code and a size, and never a byte of the note.

Fence: ``tests/unit/test_voice_note.py``.
"""
from __future__ import annotations

import io
import json
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from acb_common import get_logger

from acb_skills import attachment_ocr

__all__ = ["MAX_BYTES", "MAX_SECONDS", "NoteRefused", "NoteUnavailable", "Wav", "to_wav"]

_log = get_logger("acb_skills.voice_note")

#: The limits of a note (§7.11 item 2).
MAX_BYTES = 16 * 1024 * 1024
MAX_SECONDS = 600
#: The caps of the child on Linux, and the deadline of the parent on every system.
MEMORY_BYTES = 768 * 1024 * 1024
CPU_SECONDS = 30
DEADLINE_S = 45.0
#: Ten minutes of 16 kHz mono in 16 bits, and the header.
_MAX_ANSWER = MAX_SECONDS * 16_000 * 2 + 1024
#: Landlock for the file system. Seccomp closes the network with no Landlock rule.
_LANDLOCK_ABI = 1

_WORKER = Path(__file__).resolve().with_name("voice_note_worker.py")


class NoteRefused(ValueError):
    """The note gives no audio. ``code`` is ``too_long`` or ``bad``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NoteUnavailable(RuntimeError):
    """No child started, or it could not confine itself. This says nothing about
    the note, so a later try can work."""


@dataclass(frozen=True)
class Wav:
    data: bytes = field(repr=False)
    seconds: float


class _Answer:
    """The bytes of one child, up to the cap."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.flooded = False
        self.timed_out = False

    def feed(self, chunk: bytes) -> bool:
        self.flooded = len(self.data) + len(chunk) > _MAX_ANSWER
        if not self.flooded:
            self.data += chunk
        return not self.flooded


class _NoSlot:
    """``attachment_ocr._run_blocking`` gives a slot back. The caller has it here."""

    def release(self) -> None:
        return


def _argv() -> list[str]:
    """The child's command line. A test replaces it to drive a fake child."""
    spec = {"memory_bytes": MEMORY_BYTES, "cpu_seconds": CPU_SECONDS,
            "landlock_abi": _LANDLOCK_ABI, "max_bytes": MAX_BYTES, "max_seconds": MAX_SECONDS}
    return [sys.executable, "-I", str(_WORKER), json.dumps(spec)]


def _wav_of(data: bytes) -> Wav | None:
    """The answer as WAV, or None when it is not whole. The child read hostile
    bytes, so the parent checks its answer."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            good = (wav.getnchannels(), wav.getsampwidth()) == (1, 2)
            whole = len(wav.readframes(frames)) == frames * 2
    except (wave.Error, EOFError, ValueError):
        return None
    if not (good and whole and frames and 8_000 <= rate <= 16_000):
        return None
    return Wav(data, frames / rate)


def to_wav(note: bytes) -> Wav:
    """*note* (Ogg Opus) as mono WAV at 16 kHz or less. It raises
    :class:`NoteRefused` or :class:`NoteUnavailable`."""
    if not note:
        raise NoteRefused("bad")
    if len(note) > MAX_BYTES:
        raise NoteRefused("too_long")
    attachment_ocr._note_unconfined()
    answer: Any = _Answer()
    running = attachment_ocr._Running()
    got = attachment_ocr._run_blocking(
        _argv(), note, DEADLINE_S, _NoSlot(), running, answer)  # type: ignore[arg-type]
    why = "no_start"
    if not isinstance(got, str):
        data = bytes(answer.data)
        if data[:1] == b"{":
            try:
                why = str(json.loads(data)["fault"])[:20]
            except (ValueError, KeyError, TypeError, RecursionError):
                why = "bad_answer"
        elif (wav := _wav_of(data)) is not None and not answer.flooded and not answer.timed_out:
            return wav
        else:
            why = "flooded" if answer.flooded else "timeout" if answer.timed_out else "crash"
    code = getattr(running._proc, "returncode", None)
    _log.warning("voice_note.no_audio", why=why, size=len(note), code=code)
    if why in ("no_start", "unavailable"):
        raise NoteUnavailable(why)
    raise NoteRefused("too_long" if why == "too_long" else "bad")
