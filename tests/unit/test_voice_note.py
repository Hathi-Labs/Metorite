"""TC-8b (task 6464): a voice note becomes WAV in a confined child.

Spec: ``project-docs/specs/team_chats.md`` §7.11 items 2 and 3. Code:
``acb_skills/voice_note.py`` and ``acb_skills/voice_note_worker.py``. Hermetic: the
test makes its own Ogg Opus notes. On Linux the child runs with its real
confinement, so a library that needs a refused call fails here.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the child counts no time | ``test_a_long_note_is_refused_by_its_samples`` |
| M2 | the child takes any format | ``test_another_file_is_no_note`` |
| M3 | no low-pass filter before the step | ``test_a_high_tone_does_not_fold_into_the_speech`` |
| M4 | the parent trusts the answer | ``test_an_answer_that_is_not_whole_is_refused`` |
"""

from __future__ import annotations

import ast
import io
import sys
import wave
from pathlib import Path

import pytest

pytest.importorskip("soundfile")

import numpy as np
import soundfile as sf
from acb_skills import voice_note

PACKAGE = Path(voice_note.__file__).resolve().parent


def _note(seconds: float = 2.0, hz: float = 440.0, rate: int = 48_000, channels: int = 1,
          fmt: str = "OGG", subtype: str = "OPUS") -> bytes:
    at = np.arange(int(seconds * rate)) / rate
    tone = (0.5 * np.sin(2 * np.pi * hz * at)).astype("float32")
    out = io.BytesIO()
    sf.write(out, np.column_stack([tone] * channels), rate, format=fmt, subtype=subtype)
    return out.getvalue()


def _samples(wav: voice_note.Wav) -> tuple[int, np.ndarray]:
    with wave.open(io.BytesIO(wav.data)) as f:
        assert (f.getnchannels(), f.getsampwidth()) == (1, 2)
        return f.getframerate(), np.frombuffer(f.readframes(f.getnframes()), "<i2") / 32767


def _peak_hz(rate: int, x: np.ndarray) -> float:
    return float(np.argmax(np.abs(np.fft.rfft(x))) * rate / len(x))


@pytest.mark.parametrize("rate", [48_000, 24_000, 16_000])
@pytest.mark.parametrize("channels", [1, 2])
def test_a_note_keeps_its_sound_and_its_length(rate: int, channels: int) -> None:
    got = voice_note.to_wav(_note(rate=rate, channels=channels))
    out_rate, x = _samples(got)
    assert out_rate <= 16_000 and got.seconds == pytest.approx(2.0, abs=0.05)
    assert _peak_hz(out_rate, x) == pytest.approx(440, abs=3)
    # The level of the middle: the encoder of libsndfile rings at the last samples.
    middle = x[out_rate // 2:-out_rate // 2]
    assert float(np.sqrt(np.mean(middle ** 2))) == pytest.approx(0.5 / np.sqrt(2), abs=0.01)


def test_a_high_tone_does_not_fold_into_the_speech() -> None:
    """A tone of 11 kHz folds to 5 kHz at 16 kHz, when no filter stops it."""
    _, x = _samples(voice_note.to_wav(_note(hz=11_000)))
    assert float(np.sqrt(np.mean(x[2_000:-2_000] ** 2))) < 0.01


def test_a_long_note_is_refused_by_its_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_note, "MAX_SECONDS", 3)
    assert voice_note.to_wav(_note(2.9)).seconds == pytest.approx(2.9, abs=0.05)
    with pytest.raises(voice_note.NoteRefused) as refused:
        voice_note.to_wav(_note(3.5))
    assert refused.value.code == "too_long"


def test_a_note_of_ten_minutes_fits() -> None:
    got = voice_note.to_wav(_note(voice_note.MAX_SECONDS - 1))
    assert got.seconds == pytest.approx(voice_note.MAX_SECONDS - 1, abs=0.1)
    # The Console takes 25 MiB at most.
    assert len(got.data) < 25 * 1024 * 1024


def test_a_note_over_the_bytes_starts_no_child(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_note, "_argv", lambda: pytest.fail("a child started"))
    for data, code in ((b"x" * (voice_note.MAX_BYTES + 1), "too_long"), (b"", "bad")):
        with pytest.raises(voice_note.NoteRefused) as refused:
            voice_note.to_wav(data)
        assert refused.value.code == code


@pytest.mark.parametrize("data", [
    b"not audio", b"OggS" + b"\0" * 400, _note()[:300],
    _note(fmt="OGG", subtype="VORBIS"), _note(fmt="WAV", subtype="PCM_16"),
], ids=["text", "broken", "cut", "vorbis", "wav"])
def test_another_file_is_no_note(data: bytes) -> None:
    with pytest.raises(voice_note.NoteRefused) as refused:
        voice_note.to_wav(data)
    assert refused.value.code == "bad"


@pytest.mark.parametrize(("code", "error"), [
    ("b'{\"fault\": \"unavailable\"}'", voice_note.NoteUnavailable),
    ("b'{broken'", voice_note.NoteRefused), ("b''", voice_note.NoteRefused),
    ("b'RIFF' + bytes(40)", voice_note.NoteRefused),
    ("bytes(21_000_000)", voice_note.NoteRefused),
])
def test_an_answer_that_is_not_whole_is_refused(
    monkeypatch: pytest.MonkeyPatch, code: str, error: type[Exception],
) -> None:
    monkeypatch.setattr(voice_note, "_argv", lambda: [
        sys.executable, "-c", f"import sys; sys.stdout.buffer.write({code})"])
    with pytest.raises(error):
        voice_note.to_wav(b"OggS")


def test_a_cut_wav_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    whole = voice_note.to_wav(_note()).data
    (tmp_path / "cut").write_bytes(whole[:-500])
    monkeypatch.setattr(voice_note, "_argv", lambda: [
        sys.executable, "-c", "import sys; sys.stdout.buffer.write(open(sys.argv[1], 'rb').read())",
        str(tmp_path / "cut")])
    with pytest.raises(voice_note.NoteRefused):
        voice_note.to_wav(b"OggS")


def test_no_log_and_no_repr_holds_the_note() -> None:
    wav = voice_note.Wav(b"SECRETBYTES", 1.0)
    assert "SECRET" not in repr(wav)


def test_only_the_child_loads_the_decoder() -> None:
    """The gateway process never decodes the bytes of a stranger. The child loads
    the decoder and closes its limits before it reads the note."""
    for path in PACKAGE.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)) if "soundfile" in source else ():
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if "soundfile" in names:
                assert path.name == "voice_note_worker.py", path
    src = (PACKAGE / "voice_note_worker.py").read_text(encoding="utf-8")
    main = src[src.index("def main("):]
    steps = ["close_inherited_fds()", "_limit_self(", "confine.confine(", "import soundfile",
             "confine.close_limits()", "sys.stdin.buffer.read("]
    assert [main.index(s) for s in steps] == sorted(main.index(s) for s in steps)
