"""The child process that decodes one voice note (TC-8b, task 6464).

Spec: ``project-docs/specs/team_chats.md`` §7.11 item 3. The parent,
:mod:`acb_skills.voice_note`, starts this file as a SCRIPT, never with ``-m``::

    python -I <path>/voice_note_worker.py '<spec as JSON>'

A stranger sent the audio, and a C library decodes it. So one process decodes
one note, and then it ends. It reads the note from stdin and writes the answer
to stdout. No disk holds the audio.

**The order of the steps** is the control, as in ``attachment_text_worker``:

1. ``close_inherited_fds``: shut each descriptor from 3 up.
2. ``_limit_self``: the memory cap, the CPU cap, no core file, a low priority.
3. ``confine``, while the child has ONE thread: Landlock and the seccomp filter
   of ``child_confine``. It fails closed on Linux.
4. Load numpy (one thread) and soundfile, and then ``close_limits``: no fork, no
   thread and no file growth.
5. Only then does the child read the note.

**The answer.** The bytes of a mono WAV file of 16 bits at 16 kHz at most, or one
JSON object ``{"fault": "..."}``: ``unavailable`` (the child did not get ready),
``too_long`` or ``bad`` (not an Ogg Opus note, or it does not decode).

Fence: ``tests/unit/test_voice_note.py``.
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import wave
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
#: Each rate that Opus decodes to, and the step that brings it to 16 kHz or less.
_STEPS = {48000: 3, 24000: 2, 16000: 1, 12000: 1, 8000: 1}
#: The samples of one block, for each channel. Each step divides it.
_BLOCK = 48_000 * 6
#: The taps of the low-pass filter before the step.
_TAPS = 63


class _Refused(Exception):
    """A note that gives no audio. The first argument is the code."""


def _load_confine() -> Any:
    """``child_confine.py`` of this dir, by its path and with no bytecode."""
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location("child_confine", _HERE / "child_confine.py")
        if spec is None or spec.loader is None:
            raise ImportError("child_confine.py does not load")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def _limit_self(confine: Any, memory: int, cpu: int) -> None:
    """The caps of the child. Windows has no ``resource`` module, and no cap."""
    sys.dont_write_bytecode = True
    if os.name != "posix":
        return
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    except (OSError, ValueError):  # macOS refuses it, and it is a dev box
        if sys.platform == "linux":
            raise
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with contextlib.suppress(OSError):
        os.nice(5)  # under the event loop
    confine.oom_first()


def _low_pass(np: Any, step: int) -> Any:
    """A windowed sinc that cuts just under the half of the new rate."""
    n = np.arange(_TAPS) - (_TAPS - 1) / 2
    taps = np.sinc(0.92 * n / step) * np.hamming(_TAPS)
    return (taps / taps.sum()).astype(np.float32)


def _decode(np: Any, soundfile: Any, data: bytes, max_seconds: int) -> bytes:
    """The note as WAV. The time counts decoded samples, never a header."""
    try:
        note = soundfile.SoundFile(io.BytesIO(data))
    except Exception:
        raise _Refused("bad") from None
    rate, step = note.samplerate, _STEPS.get(note.samplerate)
    if (note.format, note.subtype) != ("OGG", "OPUS") or step is None or note.channels > 2:
        raise _Refused("bad")
    out = io.BytesIO()
    taps = _low_pass(np, step)
    tail = np.zeros(_TAPS - 1, dtype=np.float32)
    read = 0
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate // step)
        while True:
            try:
                block = note.read(_BLOCK, dtype="float32", always_2d=True)
            except Exception:
                raise _Refused("bad") from None
            if not len(block):
                break
            read += len(block)
            if read > max_seconds * rate:
                raise _Refused("too_long")
            mono = np.nan_to_num(block.mean(axis=1, dtype=np.float32))
            if step > 1:
                joined = np.concatenate([tail, mono])
                tail = joined[-(_TAPS - 1):]
                mono = np.convolve(joined, taps, mode="valid")[::step]
            wav.writeframes((np.clip(mono, -1.0, 1.0) * 32767).astype("<i2").tobytes())
    if not read:
        raise _Refused("bad")
    return out.getvalue()


def main(argv: list[str]) -> int:
    ready = False
    try:
        spec = json.loads(argv[1])
        confine = _load_confine()
        confine.close_inherited_fds()
        _limit_self(confine, spec["memory_bytes"], spec["cpu_seconds"])
        # numpy starts a pool of threads when it loads, and `close_limits` allows none.
        for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ[name] = "1"
        confine.confine(spec["landlock_abi"])
        import numpy as np
        import soundfile

        confine.close_limits()
        ready = True
        # The untrusted bytes arrive only now, after the confinement.
        data = sys.stdin.buffer.read(spec["max_bytes"] + 1)
        if len(data) > spec["max_bytes"]:
            raise _Refused("too_long")
        answer = _decode(np, soundfile, data, spec["max_seconds"])
    except _Refused as exc:
        answer = json.dumps({"fault": exc.args[0]}).encode()
    except Exception:  # no traceback reaches the parent, only a code
        answer = json.dumps({"fault": "bad" if ready else "unavailable"}).encode()
    sys.stdout.buffer.write(answer)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
