"""The read check of a release (task 6072): does an attachment read on this box?

``vps_apply.sh`` runs it before it restarts the gateway, in the app dir and as
the service user. The exit code is 0 when a confined child reads two tiny files.
It tries three times, because a busy box is no fault of the release.

It also prints whether OCR is on, as the settings of the new code read the
``.env``. It prints the value of that one flag, and no other line of the file.
"""
from __future__ import annotations

import sys
import time

ATTEMPTS = 3
PAUSE_S = 2.0


def ocr_line() -> str:
    """The evidence about ``ATTACHMENT_OCR``. It never fails the release."""
    try:
        from acb_common import get_settings

        if get_settings().attachment_ocr:
            return "    ATTACHMENT_OCR is on: the assistant reads a scan"
        return ("    WARN ATTACHMENT_OCR is off: the assistant reads no scan and no image. "
                "Look for ATTACHMENT_OCR=false in the .env")
    except Exception as exc:  # the type only, because an error text can quote the .env
        return f"    WARN ATTACHMENT_OCR is not known: {type(exc).__name__}"


def main() -> int:
    from acb_skills.attachment_child import check

    print(ocr_line(), flush=True)
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(PAUSE_S)
        if check():
            print("    the attachment reader reads in its confined child", flush=True)
            return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
