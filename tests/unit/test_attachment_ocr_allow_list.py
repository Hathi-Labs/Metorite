"""Task 6040, C3 — the OCR child reads a hostile file inside an ALLOW list.

Spec: ``project-docs/specs/one_assistant_context.md`` §4.1.2. The filter is
:func:`acb_skills.child_confine.allow_program`, and the OCR child installs it
with ``allow_only`` after it loaded everything and before its first byte of
stdin. The deny list of ``confine`` stays below it.

R7 fences, each a test class:

1. **The list** (:class:`TestTheList`, every system). The filter runs in a
   small BPF interpreter. It passes the twelve calls, seven of them with the
   argument that the spec names, and it refuses each other number. The other
   children keep the deny list, byte for byte.
2. **The refusals** (:class:`TestTheRefusals`, Linux). A locked child asks the
   real kernel for each dangerous call, and each one answers EPERM. The same
   child with no lock gets another answer, so EPERM is the filter's.
3. **The reader** (:class:`TestTheReader`). The real child reads each kind of
   file inside the list, opens no file and imports nothing while it parses.
4. **The answer** (:class:`TestTheAnswer`, :class:`TestTheMemoryKill`). Each
   refusal says what to do next, no lone surrogate leaves the parent, and the
   kernel picks the child at an out-of-memory kill.
5. **It fails closed** (:class:`TestItFailsClosed`, Linux). A filter that does
   not install, or another machine, answers the one sentence, and logs it.

Run::

    uv run pytest tests/unit/test_attachment_ocr_allow_list.py -q -p no:cacheprovider
"""
from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

PIL = pytest.importorskip("PIL", reason="Pillow builds the scanned files")
from acb_skills import attachment_ocr as ocr  # noqa: E402
from acb_skills import attachment_text as at  # noqa: E402
from acb_skills import attachment_tools as tools  # noqa: E402
from gateway.routes.email.transport import attachments as mail_route  # noqa: E402
from PIL import Image, TiffImagePlugin  # noqa: E402, F401

from tests.unit import test_attachment_ocr as base  # noqa: E402
from tests.unit.test_attachment_ocr import (  # noqa: E402, F401
    _bound_tenant,
    _no_reader_held,
    linux_only,
    listener,
    needs_real_ocr,
    ocr_on,
)

REPO = Path(__file__).resolve().parents[2]
CC = base._W._cc
EPERM = CC._SECCOMP_RET_ERRNO | CC._EPERM
ALLOW = CC._SECCOMP_RET_ALLOW
X86 = CC._AUDIT_ARCH_X86_64
#: The deny list of the other children, as it was on main before C3.
DENY_PROGRAM_SHA256 = "7959b9c1ca6f524653d7cf378bb043ec87403dba45c20fe8cd6ec41396c1d0b2"
#: A hostile file is bytes on stdin, and the answer is lines on stdout.
ABI = min(max(base.LANDLOCK_ABI, 1), ocr.MIN_LANDLOCK_ABI)
locks_here = pytest.mark.skipif(
    sys.platform != "linux" or os.uname().machine != "x86_64" or base.LANDLOCK_ABI < 1,
    reason="the allow list needs Linux on x86-64 with Landlock; the box and CI have it",
)


# ── 1. The list ─────────────────────────────────────────────────────────────


def _verdict(number: int, *args: int, arch: int = X86) -> int:
    return base._run_bpf(CC.allow_program(), number, arch, args)


class TestTheList:
    def test_it_holds_twelve_calls_and_no_other(self) -> None:
        """A new call here needs a reason in the spec's table, and a review."""
        assert CC.SECCOMP_ALLOWED == {
            "read": 0, "write": 1, "mmap": 9, "mprotect": 10, "munmap": 11, "brk": 12,
            "mremap": 25, "madvise": 28, "exit": 60, "futex": 202, "clock_gettime": 228,
            "exit_group": 231,
        }
        assert not set(CC.SECCOMP_ALLOWED) & set(CC.SECCOMP_DENIED)
        assert not set(CC.SECCOMP_ALLOWED.values()) & set(CC.SECCOMP_DENIED.values())

    def test_every_other_number_is_refused(self) -> None:
        """Each number that a kernel has, or will have, and each x32 number."""
        program = CC.allow_program()
        plain = {n for n in range(0, 2048)
                 if base._run_bpf(program, n, X86, (0, 0, 4, 0x22)) == ALLOW}
        free = {"munmap", "brk", "mremap", "exit", "clock_gettime", "exit_group", "read",
                "madvise", "futex"}
        assert plain == {CC.SECCOMP_ALLOWED[n] for n in free}
        for number in range(0, 2048):
            assert base._run_bpf(program, number | CC._X32_SYSCALL_BIT, X86) == EPERM, number
        assert base._run_bpf(program, 0xFFFFFFFF, X86) == EPERM

    @pytest.mark.parametrize("arch", [0x40000003, 0xC00000B7, 0xC000003E & 0x7FFFFFFF, 0])
    def test_another_architecture_is_killed(self, arch: int) -> None:
        for number in (0, 1, 9, 11, 59, 231):
            assert _verdict(number, 0, 0, 0, 0x22, arch=arch) == CC._SECCOMP_RET_KILL_PROCESS

    def test_seven_calls_pass_with_one_argument_only(self) -> None:
        read, write, mmap, protect, advise, futex, clock = (
            CC.SECCOMP_ALLOWED[n] for n in (
                "read", "write", "mmap", "mprotect", "madvise", "futex", "clock_gettime"))
        # The wall clock and the steady clock. A negative id is the CPU clock
        # of a process that the caller names.
        for clk in (0, 1):
            assert _verdict(clock, clk) == ALLOW, clk
        for clk in (2, 3, 4, 7, 11, 16, -1, -6, (~1234 << 3) | 2):
            assert _verdict(clock, clk) == EPERM, clk
        assert _verdict(read, 0) == ALLOW
        for fd in (1, 2, 3, 4, 255, -1):
            assert _verdict(read, fd) == EPERM, fd
        assert _verdict(write, 1) == ALLOW and _verdict(write, 2) == ALLOW
        for fd in (0, 3, 4, 255, -1):
            assert _verdict(write, fd) == EPERM, fd
        anon = 0x22  # MAP_PRIVATE | MAP_ANONYMOUS
        for prot, flags, verdict in (
            (0, anon, ALLOW), (1, anon, ALLOW), (3, anon, ALLOW),
            (4, anon, EPERM), (5, anon, EPERM), (7, anon, EPERM), (4 | 1 << 24, anon, EPERM),
            (1, 0x02, EPERM), (3, 0x01, EPERM),  # a mapped file
            (3 | 1 << 34, anon, ALLOW),  # a high word changes nothing
        ):
            assert _verdict(mmap, 0, 4096, prot, flags) == verdict, (prot, flags)
        for prot, verdict in ((0, ALLOW), (1, ALLOW), (3, ALLOW), (4, EPERM), (5, EPERM),
                              (7, EPERM)):
            assert _verdict(protect, 4096, 4096, prot) == verdict, prot
        for advice in range(0, 32):
            want = ALLOW if advice in (4, 8, 14) else EPERM
            assert _verdict(advise, 4096, 4096, advice) == want, advice
        assert _verdict(advise, 4096, 4096, 100) == EPERM  # MADV_HWPOISON
        for op in range(0, 16):
            want = ALLOW if op in (0, 1, 9, 10) else EPERM
            for flags in (0, 128, 256, 128 | 256):
                assert _verdict(futex, 4096, op | flags) == want, (op, flags)
        assert _verdict(futex, 4096, 1 | 512) == EPERM

    def test_the_other_children_keep_the_deny_list_byte_for_byte(self) -> None:
        got = hashlib.sha256(repr(CC.seccomp_program()).encode()).hexdigest()
        assert got == DENY_PROGRAM_SHA256, (
            "the deny list of the five other children changed. That is a change of its own, "
            "with its own review"
        )

    def test_only_the_ocr_child_asks_for_the_allow_list(self) -> None:
        users = set()
        for root in ("apps", "packages"):
            for path in (REPO / root).rglob("*.py"):
                if {".venv", "node_modules"} & set(path.parts):
                    continue
                if "allow_only" in path.read_text(encoding="utf-8", errors="replace"):
                    users.add(path.name)
        assert users == {"child_confine.py", "attachment_ocr_worker.py"}

    def test_the_install_binds_every_thread_and_refuses_any_other_answer(self) -> None:
        """``prctl`` binds the caller alone, and ``seccomp`` can answer the id
        of a thread that it could not bind. Both are a refusal here."""
        tree = ast.parse(Path(CC.__file__).read_text(encoding="utf-8"))
        func = next(n for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name == "allow_only")
        source = ast.unparse(func)
        assert "_SECCOMP_FILTER_FLAG_TSYNC" in source and CC._SECCOMP_FILTER_FLAG_TSYNC == 1
        assert "prctl(" not in source and "!= 0" in source


# ── 2. The refusals ─────────────────────────────────────────────────────────

#: The child: it locks itself as the worker does (or not, for the control),
#: then it asks the kernel for each call by its number. Everything that it
#: needs is open or loaded before the lock.
_PROBE = r'''
import ctypes, errno, importlib.util, json, os, socket, struct, sys
spec = importlib.util.spec_from_file_location("w", sys.argv[1])
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
locked, abi, out_path, port = sys.argv[2] == "lock", int(sys.argv[3]), sys.argv[4], int(sys.argv[5])
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
pipe_r, pipe_w = os.pipe()
os.write(pipe_w, b"data")
source = os.open(os.__file__, os.O_RDONLY)
buf = ctypes.create_string_buffer(8192)
B = ctypes.addressof(buf)
path = {n: ctypes.create_string_buffer(os.fsencode(p)) for n, p in {
    "none": "/nonexistent-oa3", "out": out_path, "py": os.__file__, "pw": "/etc/passwd"}.items()}
P = {n: ctypes.addressof(b) for n, b in path.items()}
addr = ctypes.create_string_buffer(struct.pack("<HH4s8x", 2, socket.htons(port), b"\x7f\0\0\1"))
A = ctypes.addressof(addr)
CWD, NO_PID, ANON = -100, 0x3FFFFFFF, 0x22

def call(number, *args):
    ctypes.set_errno(0)
    got = libc.syscall(ctypes.c_long(number), *(ctypes.c_long(a) for a in args))
    return "ok" if got != -1 else errno.errorcode.get(ctypes.get_errno(), "?")

page = libc.syscall(ctypes.c_long(9), *(ctypes.c_long(a) for a in (0, 8192, 3, ANON, -1, 0)))
CALLS = {
    "execve": (59, P["none"], 0, 0), "execveat": (322, CWD, P["none"], 0, 0, 0),
    "clone_process": (56, 0x800), "clone3": (435, 0, 0), "unshare": (272, 1),
    "ptrace": (101, 16, NO_PID, 0, 0), "process_vm_readv": (310, os.getpid(), 0, 0, 0, 0, 1),
    "process_vm_writev": (311, os.getpid(), 0, 0, 0, 0, 1), "kill": (62, NO_PID, 0),
    "tgkill": (234, NO_PID, NO_PID, 0), "pidfd_open": (434, NO_PID, 0), "setns": (308, -1, 0),
    "kcmp": (312, NO_PID, NO_PID, 0, 0, 0), "process_madvise": (440, -1, 0, 0, 0, 0),
    "socket_tcp": (41, 2, 1, 0), "socket_unix": (41, 1, 1, 0),
    "connect": (42, tcp.fileno(), A, 16), "sendto": (44, udp.fileno(), B, 1, 0, A, 16),
    "bind": (49, -1, A, 16), "listen": (50, -1, 1), "accept4": (288, -1, 0, 0, 0),
    "sendmsg": (46, -1, 0, 0), "recvfrom": (45, -1, 0, 0, 0, 0, 0),
    "open_write": (2, P["out"], 0o101, 0o600), "openat_write": (257, CWD, P["out"], 0o101, 0o600),
    "creat": (85, P["out"], 0o600), "openat_read_python": (257, CWD, P["py"], 0),
    "open_read_passwd": (2, P["pw"], 0), "openat2": (437, CWD, P["py"], 0, 0),
    "stat": (4, P["pw"], B), "newfstatat": (262, CWD, P["pw"], B, 0), "readlink": (89, P["none"], B, 99),
    "unlink": (87, P["none"]), "rename": (82, P["none"], P["none"]), "mkdir": (83, P["none"], 0),
    "ftruncate": (77, source, 0), "memfd_create": (319, 0, 0),
    "io_uring_setup": (425, 0, 0), "bpf": (321, 0, 0, 0), "userfaultfd": (323, 1 | 0x8000),
    "perf_event_open": (298, 0, 0, 0, 0, 0), "keyctl": (250, 9999), "add_key": (248, 0, 0, 0, 0, 0),
    "request_key": (249, 0, 0, 0, 0), "seccomp": (317, 99, 0, 0), "prctl": (157, 3),
    "personality": (135, 0xFFFFFFFF), "modify_ldt": (154, 0, B, 16), "arch_prctl": (158, 0x1003, B),
    "landlock": (444, 0, 0, 1), "shmget": (29, 0, 0, 0), "msgget": (68, 0x7FFFFF01, 0),
    "semget": (64, 0x7FFFFF01, 1, 0), "prlimit64_self": (302, 0, 0, 0, B),
    "mmap_exec": (9, 0, 4096, 5, ANON, -1, 0), "mmap_write_exec": (9, 0, 4096, 7, ANON, -1, 0),
    "mmap_file": (9, 0, 4096, 1, 2, source, 0), "mprotect_exec": (10, page, 4096, 5),
    "pkey_mprotect_exec": (329, page, 4096, 5, -1), "madvise_dontfork": (28, page, 4096, 10),
    "futex_requeue": (202, page, 3, 0, 0, page, 0), "futex_pi": (202, page, 8, 0, 0, 0, 0),
    "read_pipe": (0, pipe_r, B, 1), "write_pipe": (1, pipe_w, B, 1), "pread64": (17, source, B, 1, 0),
    "readv": (19, -1, 0, 0), "writev": (20, -1, 0, 0), "dup2": (33, pipe_r, pipe_r),
    "fcntl_getfl": (72, pipe_r, 3), "ioctl_tcgets": (16, pipe_r, 0x5401, B), "lseek": (8, source, 0, 0),
    "fstat": (5, source, B), "close": (3, -1), "epoll_create1": (291, 0), "eventfd2": (290, 0, 0),
    "rt_sigaction": (13, 10, 0, B, 8), "getpid": (39,), "uname": (63, B), "getrandom": (318, B, 8, 0),
    "clock_of_the_parent": (228, (~os.getppid() << 3) | 2, B), "clock_of_the_cpu": (228, 2, B),
    "nanosleep": (35, 0, 0), "timer_create": (222, -1, 0, 0), "sched_setaffinity": (203, NO_PID, 8, B),
}
PASS = {
    "mmap_anonymous": (9, 0, 4096, 3, ANON, -1, 0), "mprotect_read": (10, page, 4096, 1),
    "madvise_dontneed": (28, page, 4096, 4), "futex_wake": (202, page, 129, 1, 0, 0, 0),
    "clock_gettime": (228, 1, B), "brk": (12, 0), "write_stderr": (1, 2, B, 0), "read_stdin": (0, 0, B, 1),
    "mremap": (25, page + 4096, 4096, 4096, 0), "munmap": (11, page, 8192),
}
#: Two calls that the control cannot make in this process.
ONLY_LOCKED = {"fork": (57,), "vfork": (58,), "rt_sigreturn": (15,)}
if locked:
    w._confine({"landlock_abi": abi})
    w._close_limits()
    w._allow_only()
got = {name: call(*args) for name, args in CALLS.items()}
if locked:
    got.update({name: call(*args) for name, args in ONLY_LOCKED.items()})
ok = {name: call(*args) for name, args in PASS.items()}
text = json.dumps({"calls": got, "ok": ok}) + "\n"
os.write(1, text.encode()) if not locked else (sys.stdout.write(text), sys.stdout.flush())
'''

#: The calls that a plain process may not make on some host: the sysctl of the
#: distribution, a container or a capability already refuses them. The control
#: says nothing about those, and the interpreter of section 1 proves them.
_HOST_MAY_REFUSE = {
    "io_uring_setup", "bpf", "userfaultfd", "perf_event_open", "keyctl", "add_key",
    "request_key", "unshare", "setns", "kcmp", "personality", "modify_ldt", "process_madvise",
    "pkey_mprotect_exec",
}


@locks_here
class TestTheRefusals:
    def _run(self, tmp_path: Path, mode: str, port: int) -> dict[str, dict[str, str]]:
        out = tmp_path / f"written-{mode}.txt"
        done = subprocess.run(
            [sys.executable, "-I", "-c", _PROBE, str(base.WORKER), mode, str(ABI), str(out),
             str(port)],
            input=b"x", capture_output=True, timeout=60, check=False,
        )
        assert done.stdout, (done.returncode, done.stderr.decode(errors="replace")[-2000:])
        got = json.loads(done.stdout)
        got["file"] = out.exists()
        return got

    def test_each_call_outside_the_list_is_refused(self, tmp_path, listener) -> None:  # noqa: F811
        got = self._run(tmp_path, "lock", listener)
        assert {n: v for n, v in got["calls"].items() if v != "EPERM"} == {}
        # What the task names by name, so that a rename of a row cannot drop it.
        for name in ("execve", "connect", "ptrace", "openat_write", "open_write", "fork",
                     "vfork", "clone_process", "clone3", "io_uring_setup", "bpf", "userfaultfd",
                     "keyctl", "process_vm_readv", "mmap_exec", "mprotect_exec",
                     "perf_event_open", "unshare", "rt_sigreturn"):
            assert got["calls"][name] == "EPERM", name
        assert got["file"] is False

    def test_each_call_on_the_list_passes(self, tmp_path, listener) -> None:  # noqa: F811
        got = self._run(tmp_path, "lock", listener)["ok"]
        assert {n: v for n, v in got.items() if v != "ok"} == {}

    def test_the_control_makes_the_same_calls(self, tmp_path, listener) -> None:  # noqa: F811
        """With no lock no call answers EPERM, so EPERM above is the filter."""
        got = self._run(tmp_path, "none", listener)
        refused = {n for n, v in got["calls"].items() if v == "EPERM"}
        assert refused <= _HOST_MAY_REFUSE, got["calls"]
        assert got["calls"]["connect"] == "ok" and got["file"] is True

    def test_the_real_main_locks_itself_before_the_bytes(self) -> None:
        """The probe calls ``_allow_only`` itself. This one runs the whole
        ``main`` of the worker, with the real load of the libraries. It asks
        when ``main`` takes its first byte of stdin, and when it parses."""
        pytest.importorskip("rapidocr")
        code = _LOAD + (
            "import ctypes\n"
            "libc = ctypes.CDLL(None, use_errno=True)\n"
            "def ask(when):\n"
            "    out = []\n"
            "    for args in ((59, 0, 0, 0), (41, 2, 1, 0), (257, -100, 0, 0), (57,), (39,)):\n"
            "        out.append([libc.syscall(*args), ctypes.get_errno()])\n"
            "    w._emit({when: out})\n"
            "class Stdin:\n"
            "    buffer = property(lambda self: self)\n"
            "    def read(self, _size):\n"
            "        ask('first byte')\n"
            "        return b'x'\n"
            "sys.stdin = Stdin()\n"
            "w._read = lambda *_a: ask('parse')\n"
            "sys.exit(w.main(['w', sys.argv[2]]))\n"
        )
        got = _child(code, json.dumps({**ocr._spec("image", 99), "landlock_abi": ABI}))
        refused = [[-1, 1]] * 5
        assert got == [{"first byte": refused}, {"parse": refused}], got


#: The start of each driver: it loads the worker by its path as ``w``.
_LOAD = (
    "import importlib.util, json, os, sys\n"
    "spec = importlib.util.spec_from_file_location('w', sys.argv[1])\n"
    "w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)\n"
)


def _child(code: str, *args: str, data: bytes = b"x") -> list[Any]:
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(base.WORKER), *args], input=data,
        capture_output=True, timeout=120, check=False, env=ocr._child_env(),
    )
    assert done.stdout, (done.returncode, done.stderr.decode(errors="replace")[-2000:])
    return [json.loads(line) for line in done.stdout.decode().splitlines()]


# ── 3. The reader ───────────────────────────────────────────────────────────


def _jpeg(image: Image.Image, **extra: Any) -> bytes:
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format=extra.pop("fmt", "JPEG"), **extra)
    return buf.getvalue()


def _pdf_of(filter_: bytes, data: bytes, size: tuple[int, int], space: bytes) -> bytes:
    """A PDF of one page, with one picture in the given encoding."""
    stream = b"<< %s /Length %d >>\nstream\n%s\nendstream"
    draw = b"q 595 0 0 288 0 200 cm /I Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /XObject << /I 5 0 R >>"
        b" /Font << /F << /Type /Font /Subtype /TrueType /BaseFont /NoSuchFont >> >> >> >>",
        # Two words in a font that no system has, so PDFium looks for one.
        stream % (b"", len(draw) + 45, draw + b" BT /F 9 Tf 9 9 Td (abc) Tj ET".ljust(45)),
        stream % (b"/Type /XObject /Subtype /Image /Width %d /Height %d /BitsPerComponent %d"
                  b" /ColorSpace /%s %s" % (*size, 1 if b"CCITT" in filter_ else 8, space, filter_),
                  len(data), data),
    ]
    out, offsets = io.BytesIO(b""), []
    out.write(b"%PDF-1.7\n")
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    table = out.tell()
    out.write(b"xref\n0 6\n0000000000 65535 f \n")
    out.write(b"".join(b"%010d 00000 n \n" % o for o in offsets))
    out.write(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % table)
    return out.getvalue()


def _files() -> dict[str, tuple[str, bytes]]:
    """One made-up page in each encoding that reaches another decoder, or
    another branch of Pillow."""
    page = base._page(["PURCHASE ORDER 4471"], (1240, 300))
    rgb = page.convert("RGB")
    png = io.BytesIO()
    rgb.quantize(64).save(png, format="PNG", transparency=bytes(range(64)))
    broken_exif = b"Exif\0\0II*\0\xff\xff\xff\x7f" + b"\x07" * 40
    jp2 = io.BytesIO()
    rgb.save(jp2, format="JPEG2000")
    tiff = io.BytesIO()
    page.convert("1").save(tiff, format="TIFF", compression="group4", strip_size=10**8)
    tags = Image.open(io.BytesIO(tiff.getvalue())).tag_v2
    start, count = tags[273][0], tags[279][0]
    fax = tiff.getvalue()[start:start + count]
    black = b"true" if tags[262] == 1 else b"false"
    return {
        "png": (".png", base._image(["PURCHASE ORDER 4471"], "PNG")),
        # Each of these makes Pillow warn. The source line of a warning does not
        # open, and the read goes on.
        "png palette": (".png", png.getvalue()),
        "jpeg with bad EXIF": (".jpg", _jpeg(rgb, exif=broken_exif)),
        # A phone photo: Pillow loads one more module for it.
        "jpeg with a second picture": (
            ".jpg", _jpeg(rgb, fmt="MPO", save_all=True, append_images=[rgb.copy()])),
        "scan pdf": (".pdf", base._scan([["PURCHASE ORDER 4471"]])),
        "jpeg2000 pdf": (".pdf", _pdf_of(b"/Filter /JPXDecode", jp2.getvalue(), rgb.size,
                                         b"DeviceRGB")),
        "ccitt pdf": (".pdf", _pdf_of(
            b"/Filter /CCITTFaxDecode /DecodeParms << /K -1 /Columns 1240 /Rows 300"
            b" /BlackIs1 %s >>" % black, fax, rgb.size, b"DeviceGray")),
    }


@needs_real_ocr
class TestTheReader:
    async def test_it_reads_each_kind_of_file(self, ocr_on) -> None:  # noqa: F811
        bad = {}
        for name, (suffix, data) in _files().items():
            got = await ocr.ocr_bounded(data, suffix)
            if not (isinstance(got, at.Extracted) and "4471" in got.text):
                bad[name] = got
        assert bad == {}

    async def test_the_two_read_paths_still_read(self, ocr_on) -> None:  # noqa: F811
        pdf = await tools.parse_bounded(base._scan([["ORDER 4471"], ["TOTAL 1200"]]), ".pdf")
        jpg = await tools.parse_bounded(base._image(["Total 1200 INR"], "JPEG"), ".jpg")
        assert isinstance(pdf, at.Extracted) and "4471" in pdf.text and "1200" in pdf.text
        assert isinstance(jpg, at.Extracted) and "1200" in jpg.text

    def test_the_parse_opens_no_file(self) -> None:
        """Inside the list nothing can open, so a module or a source line that
        a library loads late would fail that file. The audit hook of Python
        sees each try, also on a dev box with no seccomp. The last line is the
        control: the hook does see an open."""
        files = _files()
        files["broken"] = (".png", b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR")
        files["too many pixels"] = (".png", base._bomb())
        seen: dict[str, Any] = {}
        for name, (suffix, data) in files.items():
            kind = "pdf" if suffix == ".pdf" else "image"
            spec = {**ocr._spec(kind, len(data)), "landlock_abi": ABI}
            lines = _child(_AUDIT, json.dumps(spec), data=data)
            assert lines[-1]["control"], (name, lines[-1])
            if lines[-1]["tries"]:
                seen[name] = lines[-1]["tries"]
        assert seen == {}

    def test_the_load_starts_no_thread(self) -> None:
        """onnxruntime of 1.30.0 reports to Microsoft by default: a thread, a
        shell and a device id. The worker turns it off before the import."""
        if sys.platform != "linux":
            pytest.skip("the count comes from /proc")
        code = _LOAD + (
            "w._preload('image')\n"
            "print(json.dumps([w.thread_count(), os.environ.get('ORT_DISABLE_TELEMETRY')]))\n"
        )
        assert _child(code) == [[1, "1"]]


#: The worker's own ``main``, with an audit hook from where it locks itself.
_AUDIT = _LOAD + r'''
tries, on = [], False
def hook(name, args):
    if on and name.split(".")[0] in ("import", "open", "os", "ctypes", "socket", "subprocess"):
        tries.append([name, repr(args)[:120]])
sys.addaudithook(hook)
real = w._allow_only
def lock():
    global on
    real()
    on = True
w._allow_only = lock
w.main(["w", sys.argv[2]])
during = list(tries)
try:
    open(os.devnull).close()
except OSError:
    pass
on = False
w._emit({"tries": during, "control": len(tries) > len(during)})
'''


# ── 4. The answer, and the memory ───────────────────────────────────────────

#: The words of a sentence that tells the member what to do next (task 6040).
NEXT = re.compile(r"\b([Aa]sk the member|Open|Save|Try|Attach)\b")


class TestTheAnswer:
    @pytest.mark.parametrize("text", [
        *ocr._REASONS.values(), ocr._FAILED, ocr._TOO_SLOW, ocr._NO_START, ocr._BUSY,
        ocr._NOT_AN_IMAGE, ocr.OTHER_IMAGE_SENTENCE, ocr.NO_WORDS_SENTENCE,
        ocr.no_words_sentence(at.Extracted(
            text="", kind="pdf", unit="page", read=2, total=9, stopped=True, ocr=True)),
        mail_route._IMAGE_REASON, mail_route._NO_TEXT_REASON,
        mail_route._too_large(15 * 1024 * 1024),
    ])
    def test_each_refusal_says_what_to_do_next(self, text: str) -> None:
        assert NEXT.search(text), text
        assert ";" not in text and text.endswith(".")

    @linux_only
    @pytest.mark.parametrize("sig", ["SIGKILL", "SIGSEGV", "SIGSYS", "SIGXCPU"])
    async def test_a_killed_child_says_what_to_do_next(
        self, ocr_on, monkeypatch, sig: str,  # noqa: F811
    ) -> None:
        """The memory kill, a crash of a decoder, the filter and the CPU cap."""
        base._fake_child(
            monkeypatch, f"import os, signal; os.kill(os.getpid(), signal.{sig})")
        got = await tools.parse_bounded(base._image(["x"], "PNG"), ".png")
        assert got == ocr._FAILED and NEXT.search(got)

    def test_a_lone_surrogate_never_leaves_the_parent(self) -> None:
        """The child's JSON can spell one, and nothing can write it as UTF-8."""
        stream = ocr._Stream()
        assert stream.feed(b'{"total": 1}\n{"page": "OR\\ud800DER \\udfff4471"}\n{"end": null}\n')
        assert stream.pages == ["ORDER 4471"]
        got = ocr._answer_of(stream, "pdf", None)
        assert isinstance(got, at.Extracted) and got.text.encode("utf-8")
        # A character above U+FFFF is a pair in JSON, and it stays.
        assert ocr._clean(json.loads('"\\ud83d\\ude00"')) == "\U0001f600"


@linux_only
class TestTheMemoryKill:
    """The child runs in the cgroup of the gateway. The kernel must pick the
    child, and never the gateway. Its unit has ``OOMPolicy=continue``
    (``test_unit_hardening.py``)."""

    _ASK = "print(json.dumps(int(open('/proc/self/oom_score_adj').read())))\n"

    def test_the_child_asks_to_die_first(self) -> None:
        code = _LOAD + "w._limit_self(json.loads(sys.argv[2]))\n" + self._ASK
        assert _child(code, json.dumps(ocr._spec("pdf", 1))) == [1000]

    def test_a_score_that_does_not_write_stops_nothing(self) -> None:
        code = _LOAD + (
            "def refuse(*a, **k): raise PermissionError(13, 'no')\n"
            "w._cc.open = refuse\n"
            "w._limit_self(json.loads(sys.argv[2]))\n"
        ) + self._ASK
        own = int(Path("/proc/self/oom_score_adj").read_text(encoding="ascii"))
        assert _child(code, json.dumps(ocr._spec("pdf", 1))) == [own]


# ── 5. It fails closed ──────────────────────────────────────────────────────

_BREAKS = {
    "the kernel has no seccomp call": "w._cc._SYS_SECCOMP = 100000\n",
    "the kernel refuses the filter": "w._cc.allow_program = lambda: [(0, 0, 0, 0)]\n",
    "a thread that the filter cannot bind": (
        "real = w._cc._libc\n"
        "class Lib:\n"
        "    prctl = staticmethod(lambda *a: 0)\n"
        "    syscall = staticmethod(lambda *a: 4242)\n"
        "w._allow_only = lambda: (setattr(w._cc, '_libc', Lib), w._cc.allow_only())\n"
    ),
    "another machine": (
        "from types import SimpleNamespace\n"
        "w._allow_only = lambda: (setattr(os, 'uname', lambda: SimpleNamespace("
        "machine='aarch64')), w._cc.allow_only())\n"
    ),
}


@locks_here
@pytest.mark.skipif(base.LANDLOCK_ABI < ocr.MIN_LANDLOCK_ABI, reason="the kernel has no Landlock ABI 4")
class TestItFailsClosed:
    @pytest.mark.parametrize("name", list(_BREAKS))
    async def test_a_filter_that_does_not_install_answers_one_sentence(
        self, ocr_on, monkeypatch, name: str,  # noqa: F811
    ) -> None:
        logged: list[str] = []
        monkeypatch.setattr(ocr._log, "error", lambda event, **_k: logged.append(event))
        code = _LOAD + _BREAKS[name] + "sys.exit(w.main(['w', sys.argv[2]]))\n"
        monkeypatch.setattr(ocr, "_worker_argv", lambda spec: [
            sys.executable, "-I", "-c", code, str(base.WORKER), json.dumps(spec)])
        got = await ocr.ocr_bounded(base._image(["PURCHASE ORDER 4471"], "PNG"), ".png")
        assert got == ocr._REASONS["unavailable"]
        assert logged == ["attachment_ocr.unavailable"]

    @pytest.mark.parametrize("act", [
        "os.abort()", "__import__('ctypes').string_at(0)", "bytearray(1 << 33)",
    ])
    async def test_a_crash_inside_the_list_ends_the_child(
        self, ocr_on, monkeypatch, act: str,  # noqa: F811
    ) -> None:
        """glibc's abort sends itself a signal, which the list refuses. It
        then faults, so a crash ends the child and never hangs it."""
        code = _LOAD + (
            f"import ctypes\nw._read = lambda *_a: {act}\nsys.exit(w.main(['w', sys.argv[2]]))\n")
        monkeypatch.setattr(ocr, "_worker_argv", lambda spec: [
            sys.executable, "-I", "-c", code, str(base.WORKER), json.dumps(spec)])
        started = time.monotonic()
        got = await ocr.ocr_bounded(base._image(["x"], "PNG"), ".png")
        assert got == ocr._FAILED
        assert time.monotonic() - started < 20
