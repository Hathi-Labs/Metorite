"""The picture work of the logo of a Studio app (WS-STU STU-LOGO, task 5588).

Pure: no database, no network. :func:`make_logo` turns the bytes of an image
into the two PNG sizes and the stamp. :func:`logo_prompt` writes the one
prompt of the house style. The route is ``routes/studio/logo.py``.

An upload is untrusted. The size of the file is capped before a decode, the
pixel count is read from the header and capped before a decode, and Pillow
re-encodes the picture, so no byte of the upload reaches a viewer.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

__all__ = ["MAX_UPLOAD_BYTES", "LogoImages", "LogoRefused", "logo_prompt", "make_logo"]

#: The most bytes of an uploaded or generated image.
MAX_UPLOAD_BYTES = 4_000_000
#: The most pixels that a decode may read (a header says it before the decode).
MAX_PIXELS = 25_000_000
#: The two sizes. The 256 px one shows large, and the 64 px one fills a card tile.
BIG = 256
SMALL = 64
_FORMATS = frozenset({"PNG", "JPEG", "WEBP"})
_MAX_HINT = 200


class LogoRefused(ValueError):
    """An image that the logo refuses. The text is one sentence for the member."""


@dataclass(frozen=True)
class LogoImages:
    png_256: bytes
    png_64: bytes
    #: The first 12 hex digits of the SHA-256 of ``png_256``.
    stamp: str


def make_logo(raw: bytes) -> LogoImages:
    """The two PNG sizes of the image *raw*, cropped to a square at the middle."""
    if not isinstance(raw, bytes | bytearray) or not raw:
        raise LogoRefused("Choose an image file.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise LogoRefused("The image is too large. Use one under 4 MB.")
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(bytes(raw)))
        if image.format not in _FORMATS:
            raise LogoRefused("Use a PNG, a JPEG or a WebP image.")
        width, height = image.size
        if width < 16 or height < 16:
            raise LogoRefused("The image is too small. Use one of at least 16 by 16 pixels.")
        if width * height > MAX_PIXELS:
            raise LogoRefused("The image has too many pixels. Use a smaller one.")
        image = ImageOps.exif_transpose(image) or image
        image = image.convert("RGBA")
    except LogoRefused:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise LogoRefused("The file is not an image that the logo can read.") from None
    big = ImageOps.fit(image, (BIG, BIG), method=Image.Resampling.LANCZOS)
    small = ImageOps.fit(image, (SMALL, SMALL), method=Image.Resampling.LANCZOS)
    big_png, small_png = _png(big), _png(small)
    return LogoImages(png_256=big_png, png_64=small_png,
                      stamp=hashlib.sha256(big_png).hexdigest()[:12])


def _png(image: object) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)  # type: ignore[attr-defined]
    return out.getvalue()


#: The house style, in one sentence. The tool rule and the menu both use it.
HOUSE_STYLE = (
    "A flat app icon: simple geometric shapes on a rounded square, one or two "
    "on-brand colours, a plain background, centred, no text, no letters, no "
    "numbers, no border, no shadow, no photograph."
)


def logo_prompt(name: str, purpose: str, hint: str = "") -> str:
    """The prompt of one logo. The name and the purpose are the app's own."""
    clean = " ".join(str(hint or "").split())[:_MAX_HINT]
    parts = [HOUSE_STYLE, f"The app is called {' '.join(str(name).split())[:80]}."]
    about = " ".join(str(purpose or "").split())[:240]
    if about:
        parts.append(f"It is for: {about}")
    if clean:
        parts.append(f"The member asks for: {clean}")
    return " ".join(parts)
