#!/usr/bin/env python3
"""A mail server for the local stack. It SENDS nothing.

``scripts/dev_up.sh --operator`` starts it, so that the sign-in code of the
operator console arrives somewhere on this machine. It listens on loopback only.
Each mail is one JSON line in the file that you name: ``to``, ``subject`` and
``text``.

    python scripts/dev_mail_sink.py <port> <file.jsonl>

Fence: ``tests/unit/test_dev_operator_stack.py``.
"""
from __future__ import annotations

import json
import os
import socketserver
import sys
from email import message_from_bytes, policy
from pathlib import Path

HOST = "127.0.0.1"
#: A mail of the console is under 4 KiB. A longer one is a mistake.
MAX_BYTES = 256 * 1024


def _keep(path: Path, to: list[str], raw: bytes) -> None:
    mail = message_from_bytes(raw, policy=policy.default)
    part = mail.get_body(("plain",))
    line = json.dumps({"to": to, "subject": str(mail["subject"]),
                       "text": part.get_content() if part else ""})
    # The code of a sign-in is in it, so only this user reads the file.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as out:
        out.write(line + "\n")


class _Mail(socketserver.StreamRequestHandler):
    timeout = 30

    def _say(self, text: str) -> None:
        self.wfile.write(text.encode("ascii") + b"\r\n")

    def _data(self) -> bytes | None:
        lines: list[bytes] = []
        size = 0
        while True:
            line = self.rfile.readline(MAX_BYTES)
            size += len(line)
            if not line or size > MAX_BYTES:
                return None
            if line == b".\r\n":
                return b"".join(lines)
            lines.append(line[1:] if line.startswith(b".") else line)

    def handle(self) -> None:
        to: list[str] = []
        self._say("220 dev_mail_sink")
        while line := self.rfile.readline(2048):
            said = line.decode("ascii", "replace").strip()
            verb = said[:4].upper()
            if verb == "RCPT":
                to.append(said.partition(":")[2].strip().split(" ")[0].strip("<>"))
                self._say("250 ok")
            elif verb == "DATA":
                self._say("354 go on")
                raw = self._data()
                if raw is None:
                    return
                _keep(self.server.path, to, raw)  # type: ignore[attr-defined]
                to = []
                self._say("250 kept on this machine")
            elif verb == "QUIT":
                self._say("221 bye")
                return
            elif verb in {"EHLO", "HELO", "MAIL", "RSET", "NOOP"}:
                self._say("250 ok")
            else:
                self._say("502 not here")


class Sink(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, port: int, path: Path) -> None:
        super().__init__((HOST, port), _Mail)
        self.path = path


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not argv[1].isdigit():
        print(__doc__, file=sys.stderr)
        return 2
    with Sink(int(argv[1]), Path(argv[2])) as sink:
        sink.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
