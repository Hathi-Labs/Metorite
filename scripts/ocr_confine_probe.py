"""Check the lock of the OCR child on a real box (task 6040, C3).

Read-only. It starts the OCR worker on three made-up pages, one at a time, as
the gateway starts it. It opens no database, no customer file and no network,
and it leaves no file. It takes about 30 s, and up to 900 MB, at low priority::

    .venv/bin/python scripts/ocr_confine_probe.py
    .venv/bin/python scripts/ocr_confine_probe.py --worker /tmp/x/attachment_ocr_worker.py

Run it as the user of the gateway, with the Python of the gateway. ``--worker``
names a copy of the worker, with ``child_confine.py`` beside it, so a box can be
checked before a release. The last line is ``PASS`` or ``FAIL``, and the exit
code is 0 or 1. Spec: ``project-docs/specs/one_assistant_context.md`` §4.1.2.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from importlib import metadata
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKER = REPO / "packages/acb_skills/acb_skills/attachment_ocr_worker.py"
#: The caps of ``attachment_ocr``, and more time: this measures, it serves nobody.
SPEC = {
    "max_bytes": 15 * 1024 * 1024, "max_pages": 15, "dpi": 150, "max_page_pixels": 4_000_000,
    "max_page_side": 4_000, "max_image_pixels": 50_000_000, "max_page_chars": 20_000,
    "soft_seconds": 60.0, "memory_bytes": 1536 * 1024 * 1024, "cpu_seconds": 90,
    "landlock_abi": 4,
}
ENV = {
    "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": os.environ.get("HOME", "/"),
    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
    "MALLOC_ARENA_MAX": "2",
}
#: The worker's own ``main``. Where it starts to read a file, it asks the kernel
#: for each of these calls instead. No one may pass.
CALLS = {
    "execve": (59, 0, 0, 0), "fork": (57,), "clone": (56, 0x800), "clone3": (435, 0, 0),
    "socket": (41, 2, 1, 0), "connect": (42, -1, 0, 0), "openat": (257, -100, 0, 0),
    "open": (2, 0, 0), "stat": (4, 0, 0), "ptrace": (101, 16, 0x3FFFFFFF, 0, 0),
    "process_vm_readv": (310, 0x3FFFFFFF, 0, 0, 0, 0, 0), "io_uring_setup": (425, 0, 0),
    "bpf": (321, 0, 0, 0), "userfaultfd": (323, 1), "keyctl": (250, 9999),
    "perf_event_open": (298, 0, 0, 0, 0, 0), "unshare": (272, 1), "prctl": (157, 3),
    "seccomp": (317, 99, 0, 0), "mmap_exec": (9, 0, 4096, 5, 0x22, -1, 0),
    "memfd_create": (319, 0, 0), "kill": (62, 0x3FFFFFFF, 0), "getpid": (39,),
}
LOCK = r'''
import ctypes, importlib.util, json, sys
spec = importlib.util.spec_from_file_location("w", sys.argv[1])
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
libc = ctypes.CDLL(None, use_errno=True); libc.syscall.restype = ctypes.c_long
calls = json.loads(sys.argv[3])
def ask(*_):
    got = {}
    for name, args in calls.items():
        ctypes.set_errno(0)
        done = libc.syscall(*(ctypes.c_long(a) for a in args))
        got[name] = "passed" if done != -1 else ctypes.get_errno()
    w._emit(got)
w._read = ask
sys.exit(w.main(["w", sys.argv[2]]))
'''


def pages() -> dict[str, tuple[str, bytes]]:
    """The made-up files: (the kind of the spec, the bytes)."""
    from PIL import Image, ImageDraw, ImageFont

    def page(lines: list[str], size: tuple[int, int]) -> Image.Image:
        image = Image.new("L", size, 255)
        draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=44)
        for index, line in enumerate(lines):
            draw.text((80, 60 + index * 80), line, fill=0, font=font)
        return image

    def save(image: Image.Image, fmt: str, **extra: object) -> bytes:
        buf = io.BytesIO()
        image.save(buf, format=fmt, **extra)
        return buf.getvalue()

    short = page(["PROBE ORDER 4471", "Total 1200 INR"], (1240, 400)).convert("RGB")
    dense = [page([f"PROBE {n} ROW {r} 4471" for r in range(20)], (1240, 1754)) for n in range(4)]
    return {
        "a .png": ("image", save(short, "PNG")),
        "a .jpg": ("image", save(short, "JPEG")),
        # Long on purpose: the child once died after 9 s, in the telemetry of
        # onnxruntime (spec 4.1.2).
        "a scanned .pdf of 4 pages": (
            "pdf", save(dense[0], "PDF", save_all=True, append_images=dense[1:], resolution=150)),
    }


def watch(pid: int, seen: dict[str, int], stop: threading.Event) -> None:
    """The largest thread count, memory and count of seccomp filters of *pid*."""
    names = {"Threads": "threads", "VmHWM": "peak_kb", "Seccomp_filters": "filters"}
    while not stop.wait(0.1):
        with contextlib.suppress(OSError, ValueError, IndexError):
            for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii", errors="replace").splitlines():
                name, _, value = line.partition(":")
                if name in names:
                    key = names[name]
                    seen[key] = max(seen.get(key, 0), int(value.split()[0]))


def read(worker: Path, kind: str, data: bytes) -> tuple[list[dict], dict[str, int], int, float]:
    """One file through the worker: its lines, what ``watch`` saw, the exit
    code and the seconds."""
    started = time.monotonic()
    child = subprocess.Popen(
        [sys.executable, "-I", str(worker), json.dumps({**SPEC, "kind": kind})], env=ENV,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    seen: dict[str, int] = {}
    stop = threading.Event()
    watcher = threading.Thread(target=watch, args=(child.pid, seen, stop), daemon=True)
    watcher.start()
    try:
        out, _ = child.communicate(data, timeout=120)
    except subprocess.TimeoutExpired:
        child.kill()
        out, _ = child.communicate()
    stop.set()
    watcher.join()
    lines = [json.loads(line) for line in out.decode().splitlines()]
    return lines, seen, child.returncode, time.monotonic() - started


def trace(worker: Path, kind: str, data: bytes) -> dict[str, int]:
    """The calls that the list refused while the worker read, when the box has
    strace. The trace goes to a temporary file, which is removed."""
    with tempfile.NamedTemporaryFile(prefix="ocr-probe-") as out:
        subprocess.run(
            ["strace", "-f", "-qq", "-o", out.name, sys.executable, "-I", str(worker),
             json.dumps({**SPEC, "kind": kind})],
            env=ENV, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=180,
            check=False,
        )
        text = Path(out.name).read_text(encoding="utf-8", errors="replace")
    _, _, after = text.partition("SECCOMP_FILTER_FLAG_TSYNC")
    return dict(Counter(
        line.split(None, 1)[1].split("(")[0] for line in after.splitlines() if "= -1 EPERM" in line))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--worker", type=Path, default=WORKER)
    worker = parser.parse_args().worker.resolve()
    if sys.platform != "linux":
        print("FAIL: the lock exists on Linux only")
        return 1
    bad: list[str] = []
    clock = Path("/sys/devices/system/clocksource/clocksource0/current_clocksource")
    print(f"kernel {platform.release()} {platform.machine()}, {os.confstr('CS_GNU_LIBC_VERSION')}, "
          f"python {platform.python_version()}, clock "
          f"{clock.read_text().strip() if clock.exists() else '?'}")
    print(", ".join(f"{n} {metadata.version(n)}" for n in (
        "onnxruntime", "rapidocr", "pypdfium2", "pillow", "opencv-python-headless", "numpy")))
    print(f"worker {worker}")
    files = pages()
    for name, (kind, data) in files.items():
        lines, seen, code, seconds = read(worker, kind, data)
        ok = (code == 0 and "4471" in json.dumps(lines) and lines[-1] == {"end": None}
              and seen.get("filters", 0) >= 2 and seen.get("threads") == 1)
        print(f"{'ok  ' if ok else 'BAD '} {name}: exit {code}, {seconds:.1f} s, "
              f"{seen.get('peak_kb', 0) // 1024} MB, threads {seen.get('threads')}, "
              f"seccomp filters {seen.get('filters')}, last line {lines[-1] if lines else None}")
        if not ok:
            bad.append(name)
    done = subprocess.run(
        [sys.executable, "-I", "-c", LOCK, str(worker), json.dumps({**SPEC, "kind": "image"}),
         json.dumps(CALLS)],
        env=ENV, input=b"x", capture_output=True, timeout=120, check=False,
    )
    got = json.loads(done.stdout or b"{}")
    passed = {name: got.get(name) for name in CALLS if got.get(name) != 1}  # 1 is EPERM
    print(f"{'BAD ' if passed else 'ok  '} the list refused {len(CALLS) - len(passed)} of "
          f"{len(CALLS)} calls {passed or ''}")
    if passed:
        bad.append("the refusals")
    if shutil.which("strace"):
        kind, data = files["a .png"]
        print(f"     strace: refused in a good read: {trace(worker, kind, data)}")
    print(f"FAIL: {', '.join(bad)}" if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
