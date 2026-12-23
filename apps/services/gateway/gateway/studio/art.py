"""The picture work of the graphics of a Studio app (WS-STU STU-ART, task 6523).

Pure: no database, no network. It is the twin of :mod:`gateway.studio.logo`
for the named graphics of an app (icons, illustrations, banners and covers).
The routes are ``routes/studio/art.py``.

:func:`make_asset` turns the bytes of one picture into one WebP of the size of
its kind. :func:`art_prompt` writes the prompt, with the colours of the logo of
the app (:func:`palette`), so all the graphics of one app share one look.

An upload is untrusted. The size of the file is capped before a decode, the
pixel count is read from the header and capped before a decode, and Pillow
re-encodes the picture, so no byte of the upload reaches a viewer.
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

from gateway.studio.logo import MAX_PIXELS, MAX_UPLOAD_BYTES

__all__ = [
    "KINDS", "MAX_ASSET_BYTES", "NAME_RE", "Asset", "AssetRefused", "art_prompt", "make_asset",
    "palette",
]

#: The kinds of a graphic and the size of its stored picture, in pixels.
KINDS: dict[str, tuple[int, int]] = {
    "icon": (256, 256),
    "illustration": (768, 768),
    "banner": (1024, 341),
    "cover": (1024, 1024),
}
#: The most bytes of one stored graphic. The CHECK of the table holds the same number.
MAX_ASSET_BYTES = 600_000
#: The name of a graphic, as the manifest key ``assets`` holds it.
NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,39}", re.ASCII)
_FORMATS = frozenset({"PNG", "JPEG", "WEBP"})
_MAX_HINT = 200
#: The WebP qualities that :func:`make_asset` tries, best first.
_QUALITIES = (90, 80, 68, 55)


class AssetRefused(ValueError):
    """A picture or a name that a graphic refuses. The text is one sentence for the member."""


@dataclass(frozen=True)
class Asset:
    data: bytes
    width: int
    height: int
    #: The 64 hex digits of the SHA-256 of :attr:`data`.
    stamp: str


def _open(raw: bytes):  # noqa: ANN202 - a PIL image
    if not isinstance(raw, bytes | bytearray) or not raw:
        raise AssetRefused("Choose an image file.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AssetRefused("The image is too large. Use one under 4 MB.")
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(bytes(raw)))
        if image.format not in _FORMATS:
            raise AssetRefused("Use a PNG, a JPEG or a WebP image.")
        width, height = image.size
        if width < 16 or height < 16:
            raise AssetRefused("The image is too small. Use one of at least 16 by 16 pixels.")
        if width * height > MAX_PIXELS:
            raise AssetRefused("The image has too many pixels. Use a smaller one.")
        image = ImageOps.exif_transpose(image) or image
        return image.convert("RGBA")
    except AssetRefused:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise AssetRefused("The file is not an image that the app can read.") from None


def make_asset(raw: bytes, kind: str) -> Asset:
    """One WebP of the size of *kind*, cropped at the middle of the picture *raw*."""
    size = KINDS.get(kind)
    if size is None:
        raise AssetRefused("The kind is icon, illustration, banner or cover.")
    from PIL import Image, ImageOps

    image = ImageOps.fit(_open(raw), size, method=Image.Resampling.LANCZOS)
    for quality in _QUALITIES:
        out = io.BytesIO()
        image.save(out, format="WEBP", quality=quality, method=6)
        data = out.getvalue()
        if len(data) <= MAX_ASSET_BYTES:
            return Asset(data=data, width=size[0], height=size[1],
                         stamp=hashlib.sha256(data).hexdigest())
    raise AssetRefused("The image has too much detail to keep. Use a simpler one.")


def palette(png: bytes, count: int = 3) -> list[str]:
    """Up to *count* main colours of the picture *png* as ``#rrggbb``, most used first.

    Near-white and near-black do not count, because each picture has a plain ground.
    A picture that cannot be read gives an empty list, and the prompt then names none."""
    try:
        image = _open(png)
    except AssetRefused:
        return []
    small = image.convert("RGB").resize((64, 64))
    reduced = small.quantize(colors=8)
    raw_palette = reduced.getpalette() or []
    found: list[str] = []
    for _, index in sorted(reduced.getcolors() or [], reverse=True):
        r, g, b = raw_palette[index * 3:index * 3 + 3]
        if min(r, g, b) > 232 or max(r, g, b) < 28:
            continue
        colour = f"#{r:02x}{g:02x}{b:02x}"
        if colour not in found:
            found.append(colour)
        if len(found) >= count:
            break
    return found


#: The house style of a graphic, one sentence for each kind.
_STYLES = {
    "icon": "A flat icon of one object: simple geometric shapes, centred, a plain background.",
    "illustration": ("A flat spot illustration for an empty screen: simple geometric shapes, "
                     "a lot of free space, a plain background."),
    "banner": ("A flat wide banner: simple geometric shapes, the subject in the middle third, "
               "free space at the top and the bottom."),
    "cover": "A flat cover picture: simple geometric shapes, a calm composition, a plain background.",
}
_NO_TEXT = "No text, no letters, no numbers, no border, no shadow, no photograph."


def art_prompt(app_name: str, app_purpose: str, kind: str, name: str, subject: str = "",
               colours: list[str] | None = None) -> str:
    """The prompt of one graphic. *colours* are the colours of the logo of the app."""
    clean = " ".join(str(subject or "").split())[:_MAX_HINT]
    about = " ".join(str(app_purpose or "").split())[:240]
    parts = [_STYLES.get(kind, _STYLES["icon"]), _NO_TEXT,
             f"It is part of an app called {' '.join(str(app_name).split())[:80]}."]
    if about:
        parts.append(f"The app is for: {about}")
    parts.append(f"It shows: {clean or str(name).replace('_', ' ')}")
    if colours:
        parts.append("Use these colours, the colours of the app logo: " + ", ".join(colours) + ".")
    return " ".join(parts)
