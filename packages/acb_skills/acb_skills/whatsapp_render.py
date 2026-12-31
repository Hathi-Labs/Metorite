"""Chart and table images for the WhatsApp channel (WS-47 WAC-10a).

WhatsApp cannot draw a chart or a table. So the bot sends a picture of one.
Each function here builds an SVG and turns it into a PNG with ``pymupdf``,
which the gateway already holds. No new dependency.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §12.

The colours are the LIGHT values of ``workbench/control_plane/src/app/
globals.css`` (``--primary``, ``--foreground``, ``--cat-1…8``). A phone shows a
chat image on its own background, so one light card reads in both modes.

Fence: ``tests/unit/test_wac_native_ui.py``.
"""

from __future__ import annotations

import colorsys
import math
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from xml.sax.saxutils import escape

from acb_common.brand import branded
from acb_common.number_system import big_band, compact_number

# ── The look (light values of globals.css) ──────────────────────────────────


def _hsl(h: float, s: float, l: float) -> str:  # noqa: E741 - the CSS name
    r, g, b = colorsys.hls_to_rgb(h / 360, l / 100, s / 100)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


BACKGROUND = "#ffffff"
FOREGROUND = _hsl(222.2, 84, 4.9)
MUTED = _hsl(215.4, 16.3, 46.9)
BORDER = _hsl(214.3, 31.8, 91.4)
STRIPE = "#f6f8fa"
PRIMARY = _hsl(198, 89, 35)
SUCCESS = _hsl(142, 72, 28)
WARNING = _hsl(36, 92, 29)
DANGER = _hsl(0, 72, 45)
#: ``--cat-1…8`` (light), for a series that needs more than one hue.
CATEGORICAL = (
    _hsl(215, 85, 47), _hsl(27, 85, 36), _hsl(142, 85, 26), _hsl(264, 85, 59),
    _hsl(358, 85, 54), _hsl(182, 85, 26), _hsl(324, 85, 50), _hsl(66, 85, 25),
)

#: The SVG width. The PNG is ``SCALE`` times wider, which stays sharp on a
#: phone and small on the wire.
WIDTH = 640
SCALE = 1.5
PAD = 28
FONT = "Helvetica, Arial, sans-serif"

#: What one image can hold. More would be unreadable on a phone.
MAX_BARS = 12
MAX_POINTS = 60
MAX_COLUMNS = 6
MAX_ROWS = 20


class RenderError(ValueError):
    """The data cannot make this image. The message is for the model."""


#: PyMuPDF is not safe to call from two threads at once, and the tool draws
#: in a worker thread (``whatsapp_ui``). Every call into it holds this lock.
_LOCK = threading.Lock()

#: No line of an image is wider than this many characters at the smallest
#: size, so longer text is cut BEFORE it is measured. A 4096-character label
#: measured as it shrank once took minutes (WAC-10a review).
TEXT_MAX = 160

#: An image for PRINT (a PDF) cuts no text: it wraps, and the card grows
#: (task 7357). The cap stays, so one string cannot take the render's time.
WHOLE_TEXT_MAX = 2000
_WHOLE: ContextVar[bool] = ContextVar("whatsapp_render_whole_text", default=False)


@contextmanager
def whole_text() -> Iterator[None]:
    """Draw every text inside whole, on as many lines as it needs."""
    token = _WHOLE.set(True)
    try:
        yield
    finally:
        _WHOLE.reset(token)


def whole() -> bool:
    return _WHOLE.get()


def text_cap() -> int:
    """The most characters of one string in an image."""
    return WHOLE_TEXT_MAX if _WHOLE.get() else TEXT_MAX


def _text_width(text: str, size: float, *, bold: bool = False) -> float:
    try:
        import pymupdf

        with _LOCK:
            return float(pymupdf.get_text_length(
                text, fontname="hebo" if bold else "helv", fontsize=size))
    except Exception:  # an approximation is enough for layout
        return len(text) * size * 0.55


def _fit(text: str, size: float, width: float, *, bold: bool = False) -> str:
    """*text* cut with an ellipsis so it fits *width* at *size*.

    A binary search over the length, so a cut costs about 8 measurements.
    """
    text = " ".join(str(text).split())[:text_cap()]
    if _text_width(text, size, bold=bold) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _text_width(text[:mid] + "…", size, bold=bold) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


def _wrap_all(text: str, size: float, width: float, *, bold: bool = False) -> list[str]:
    """Every word of *text*, on lines no wider than *width*. A word wider than
    a line breaks by letter."""
    lines: list[str] = []
    cur = ""
    for word in " ".join(str(text).split())[:WHOLE_TEXT_MAX].split(" "):
        trial = f"{cur} {word}" if cur else word
        if _text_width(trial, size, bold=bold) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        while len(word) > 1 and _text_width(word, size, bold=bold) > width:
            lo, hi = 1, len(word) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if _text_width(word[:mid], size, bold=bold) <= width:
                    lo = mid
                else:
                    hi = mid - 1
            lines.append(word[:lo])
            word = word[lo:]
        cur = word
    lines.append(cur)
    return lines


def lines_of(text: str, size: float, width: float, *, bold: bool = False) -> list[str]:
    """The lines of one string of an image: all of them in print, and one line
    cut with "…" in a chat image."""
    if _WHOLE.get():
        return _wrap_all(text, size, width, bold=bold)
    return [_fit(text, size, width, bold=bold)]


def _lines(x: float, y: float, lines: list[str], lh: float, **style: Any) -> list[str]:
    """One ``<text>`` for each line, *lh* apart, from the baseline *y*."""
    return [_t(x, y + i * lh, line, **style) for i, line in enumerate(lines)]


def _t(x: float, y: float, text: str, *, size: float = 15, fill: str = FOREGROUND,
       bold: bool = False, anchor: str = "start") -> str:
    weight = ' font-weight="bold"' if bold else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" '
            f'font-size="{size}"{weight} fill="{fill}" text-anchor="{anchor}">'
            f"{escape(text)}</text>")


def _header(title: str, subtitle: str | None) -> tuple[list[str], float]:
    """The title block. Returns the parts and the y where the body starts."""
    head = lines_of(title, 24, WIDTH - 2 * PAD, bold=True)
    parts = _lines(PAD, PAD + 22, head, 30, size=24, bold=True)
    y = PAD + 34 + 30 * (len(head) - 1)
    if subtitle:
        sub = lines_of(subtitle, 15, WIDTH - 2 * PAD)
        parts += _lines(PAD, y + 18, sub, 20, size=15, fill=MUTED)
        y += 26 + 20 * (len(sub) - 1)
    return parts, y + 18


def _footer(height: float) -> str:
    return _t(WIDTH - PAD, height - 14, branded("Metorite"), size=12, fill=MUTED,
              anchor="end")


def _svg(parts: list[str], height: float) -> str:
    h = math.ceil(height)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
            f'height="{h}" viewBox="0 0 {WIDTH} {h}">'
            f'<rect width="{WIDTH}" height="{h}" fill="{BACKGROUND}"/>'
            + "".join(parts) + "</svg>")


def _number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RenderError(f"{field} must be numbers")
    try:
        number = float(value)
    except OverflowError as exc:  # an int too large for a float
        raise RenderError(f"{field} must be finite numbers") from exc
    if not math.isfinite(number) or abs(number) > 1e15:
        raise RenderError(f"{field} must be finite numbers below 10^15")
    return number


#: The number system of the image being drawn, or None for the old rule.
#: ``whatsapp_ui._chart`` sets it from the chart spec's stamped ``numbering``
#: (``whatsapp_assistant_channel.md`` §13.10). A ContextVar, so two charts
#: drawn at once on two threads never read each other's system.
_NUMBERING: ContextVar[str | None] = ContextVar("whatsapp_render_numbering", default=None)


@contextmanager
def numbering(system: Any) -> Iterator[None]:
    """Draw every number inside in *system* (resolved: a bad value is
    "indian")."""
    from acb_common.number_system import resolve

    token = _NUMBERING.set(resolve(None, system))
    try:
        yield
    finally:
        _NUMBERING.reset(token)


def fmt(value: float, unit: str = "") -> str:
    """A short number: 1234 → 1,234, 12.5 → 12.5, with the unit after it.

    Inside :func:`numbering`, a number from the system's big band up is short
    in that system: 12.5 L and 1.35 Cr, or 12.5M and 1.35B, with its own
    digit grouping. Below the band every digit stays, as before.
    """
    system = _NUMBERING.get()
    if system is not None and abs(float(value)) >= big_band(system):
        text = compact_number(value, system)
    else:
        text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"
    if not unit:
        return text
    return f"{unit}{text}" if unit in {"₹", "$", "€", "£"} else f"{text} {unit}"


# ── The charts ──────────────────────────────────────────────────────────────


def bar_svg(title: str, labels: list[str], values: list[float], *,
            subtitle: str | None = None, unit: str = "") -> str:
    """Horizontal bars, which keep long labels readable on a phone."""
    if not labels or len(labels) != len(values):
        raise RenderError("labels and values must be two lists of the same length")
    if len(labels) > MAX_BARS:
        raise RenderError(f"a bar chart holds at most {MAX_BARS} bars")
    nums = [_number(v, "values") for v in values]
    top = max(max(nums), 0.0)
    low = min(min(nums), 0.0)
    span = (top - low) or 1.0

    parts, y = _header(title, subtitle)
    label_w = 170
    value_w = 90
    x0 = PAD + label_w + 12
    track = WIDTH - PAD - value_w - x0
    zero = x0 + track * (-low / span)
    row = 34
    cy = y
    for label, v in zip(labels, nums, strict=False):
        name = lines_of(str(label), 15, label_w)
        parts += _lines(PAD, cy + 20, name, 19, size=15)
        w = track * abs(v) / span
        x = zero if v >= 0 else zero - w
        parts.append(f'<rect x="{x:.1f}" y="{cy + 6:.1f}" width="{max(w, 2):.1f}" '
                     f'height="20" rx="4" fill="{PRIMARY if v >= 0 else DANGER}"/>')
        parts.append(_t(WIDTH - PAD, cy + 20, fmt(v, unit), size=15, bold=True,
                        anchor="end"))
        cy += row + 19 * (len(name) - 1)
    height = cy + 40
    return _svg([*parts, _footer(height)], height)


def line_svg(title: str, labels: list[str], values: list[float], *,
             subtitle: str | None = None, unit: str = "") -> str:
    """A trend: a line with a soft fill, the first and last labels, and the
    last value called out."""
    if len(values) < 2 or len(labels) != len(values):
        raise RenderError("a line chart needs at least 2 values and one label each")
    if len(values) > MAX_POINTS:
        raise RenderError(f"a line chart holds at most {MAX_POINTS} points")
    nums = [_number(v, "values") for v in values]
    parts, y = _header(title, subtitle)
    left, right = PAD + 56, WIDTH - PAD - 8
    top, bottom = y + 10, y + 230
    lo, hi = min(nums), max(nums)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    pad = (hi - lo) * 0.1
    lo, hi = lo - pad, hi + pad

    def px(i: int) -> float:
        return left + (right - left) * i / (len(nums) - 1)

    def py(v: float) -> float:
        return bottom - (bottom - top) * (v - lo) / (hi - lo)

    for k in range(5):
        gv = lo + (hi - lo) * k / 4
        gy = py(gv)
        parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" '
                     f'stroke="{BORDER}" stroke-width="1"/>')
        parts.append(_t(left - 8, gy + 5, fmt(gv), size=12, fill=MUTED, anchor="end"))
    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(nums))
    area = f"{left:.1f},{bottom:.1f} {pts} {right:.1f},{bottom:.1f}"
    parts.append(f'<polygon points="{area}" fill="{PRIMARY}" fill-opacity="0.12"/>')
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{PRIMARY}" '
                 f'stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>')
    lx, ly = px(len(nums) - 1), py(nums[-1])
    parts.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="5" fill="{PRIMARY}"/>')
    parts.append(_t(min(lx, right), max(ly - 12, top + 12), fmt(nums[-1], unit),
                    size=15, bold=True, anchor="end"))
    first, final = lines_of(str(labels[0]), 13, 200), lines_of(str(labels[-1]), 13, 200)
    parts += _lines(left, bottom + 22, first, 16, size=13, fill=MUTED)
    parts += _lines(right, bottom + 22, final, 16, size=13, fill=MUTED, anchor="end")
    height = bottom + 60 + 16 * (max(len(first), len(final)) - 1)
    return _svg([*parts, _footer(height)], height)


def progress_svg(title: str, labels: list[str], values: list[float], *,
                 subtitle: str | None = None, totals: list[float] | None = None) -> str:
    """One bar per item. Each value is a percent, or a count of its total."""
    if not labels or len(labels) != len(values):
        raise RenderError("labels and values must be two lists of the same length")
    if len(labels) > MAX_BARS:
        raise RenderError(f"a progress card holds at most {MAX_BARS} items")
    if totals is not None and len(totals) != len(values):
        raise RenderError("totals must have one number for each value")
    nums = [_number(v, "values") for v in values]
    tots = [_number(t, "totals") for t in totals] if totals is not None else None

    parts, y = _header(title, subtitle)
    row = 52
    track = WIDTH - 2 * PAD
    cy = y
    for i, label in enumerate(labels):
        if tots is not None:
            pct = 100 * nums[i] / tots[i] if tots[i] else 0.0
            right = f"{fmt(nums[i])} / {fmt(tots[i])}"
        else:
            pct = nums[i]
            right = f"{pct:.0f}%"
        pct = max(0.0, min(pct, 100.0))
        colour = SUCCESS if pct >= 100 else PRIMARY
        name = lines_of(str(label), 15, track - 120)
        extra = 19 * (len(name) - 1)
        parts += _lines(PAD, cy + 16, name, 19, size=15)
        parts.append(_t(WIDTH - PAD, cy + 16, right, size=15, bold=True, anchor="end"))
        cy += extra
        parts.append(f'<rect x="{PAD}" y="{cy + 26}" width="{track}" height="12" '
                     f'rx="6" fill="{BORDER}"/>')
        if pct > 0:
            parts.append(f'<rect x="{PAD}" y="{cy + 26}" width="{max(track * pct / 100, 12):.1f}" '
                         f'height="12" rx="6" fill="{colour}"/>')
        cy += row
    height = cy + 36
    return _svg([*parts, _footer(height)], height)


#: A cell that reads as a number: digits with an optional sign, separators,
#: a leading "#" (an id), or a dash that stands for "none".
_NUMBERISH = re.compile(r"[#+-]?[0-9][0-9,.]*%?|[-–—]")


def _is_numberish(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    return isinstance(value, str) and bool(_NUMBERISH.fullmatch(value.strip()))


def table_cells(columns: list[Any], rows: list[Any], cap: int) -> list[list[str]]:
    """The rows of a table as text, one cell for each column. A number is
    written as :func:`fmt` writes it, and a cell is cut at *cap*."""
    cells: list[list[str]] = []
    for r in rows:
        if not isinstance(r, (list, tuple)) or len(r) != len(columns):
            raise RenderError("each row must be a list with one cell per column")
        cells.append([("" if c is None else (fmt(_number(c, "cells"))
                                             if isinstance(c, (int, float))
                                             and not isinstance(c, bool) else str(c)))[:cap]
                      for c in r])
    return cells


def column_widths(need: list[float], numeric: list[bool], avail: float) -> list[float]:
    """Widths for table columns that NEED these widths, in *avail*.

    A narrow column (an id, a priority, a number) keeps what it needs. When
    the columns are too wide, the wide ones share one cap ("water filling"):
    each column gets ``min(need, cap)``, and the cap makes the sum exactly
    *avail*. When there is room to spare, the widest TEXT column takes it, so
    a task title never sits far right of a short id (the owner's "Due today"
    image, 2026-10-10). The sum is *avail* in every case (WAC-10c review).
    """
    n = len(need)
    floor = min(48.0, avail / n)
    widths = [max(floor, w) for w in need]
    if sum(widths) > avail:
        lo, hi = floor, max(widths)
        for _ in range(60):  # bisect the cap: sum(min(w, cap)) == avail
            cap = (lo + hi) / 2
            if sum(min(w, cap) for w in widths) > avail:
                hi = cap
            else:
                lo = cap
        widths = [min(w, lo) for w in widths]
        short = avail - sum(widths)
        wide = [j for j in range(n) if widths[j] >= lo - 1e-6]
        for j in wide:  # the rounding remainder, shared by the capped columns
            widths[j] += short / len(wide)
        return widths
    text_cols = [j for j in range(n) if not numeric[j]] or list(range(n))
    widest = max(text_cols, key=lambda j: need[j])
    widths[widest] += avail - sum(widths)
    return widths


def table_svg(title: str, columns: list[str], rows: list[list[object]], *,
              subtitle: str | None = None) -> str:
    """A striped table. A column of numbers aligns right."""
    if not columns or len(columns) > MAX_COLUMNS:
        raise RenderError(f"a table needs 1 to {MAX_COLUMNS} columns")
    if not rows:
        raise RenderError("a table needs at least one row")
    if len(rows) > MAX_ROWS:
        raise RenderError(f"a table image holds at most {MAX_ROWS} rows")
    cells = table_cells(columns, rows, TEXT_MAX)
    columns = [str(c)[:TEXT_MAX] for c in columns]
    numeric = [all(_is_numberish(r[j]) for r in rows if r[j] is not None)
               for j in range(len(columns))]

    # Each column gets width in proportion to its longest text, with a floor.
    need = [max([_text_width(str(columns[j]), 14, bold=True)]
                + [_text_width(r[j], 14) for r in cells]) + 20
            for j in range(len(columns))]
    avail = WIDTH - 2 * PAD
    widths = column_widths(need, numeric, avail)

    parts, y = _header(title, subtitle)
    row_h = 34

    def _row(cy: float, values: list[str], *, bold: bool, fill: str) -> None:
        x = PAD
        for j, value in enumerate(values):
            inner = max(widths[j] - 20, 12.0)
            text = _fit(value, 14, inner, bold=bold)
            if numeric[j]:
                parts.append(_t(x + widths[j] - 10, cy + 22, text, size=14,
                                bold=bold, fill=fill, anchor="end"))
            else:
                parts.append(_t(x + 10, cy + 22, text, size=14, bold=bold, fill=fill))
            x += widths[j]

    _row(y, [str(c) for c in columns], bold=True, fill=MUTED)
    parts.append(f'<line x1="{PAD}" y1="{y + row_h:.1f}" x2="{WIDTH - PAD}" '
                 f'y2="{y + row_h:.1f}" stroke="{BORDER}" stroke-width="2"/>')
    for i, values in enumerate(cells):
        cy = y + row_h * (i + 1)
        if i % 2 == 1:
            parts.append(f'<rect x="{PAD}" y="{cy:.1f}" width="{avail}" '
                         f'height="{row_h}" fill="{STRIPE}"/>')
        _row(cy, values, bold=False, fill=FOREGROUND)
    height = y + row_h * (len(cells) + 1) + 40
    return _svg([*parts, _footer(height)], height)


# ── To a PNG ────────────────────────────────────────────────────────────────


def to_png(svg: str) -> bytes:
    """Rasterise *svg* at ``SCALE``. Raises :class:`RenderError` when the
    renderer is missing or fails, so the tool can tell the model."""
    try:
        import pymupdf
    except ImportError as exc:  # the gateway holds it, a bare install may not
        raise RenderError("this server cannot draw images") from exc
    try:
        with _LOCK:
            doc = pymupdf.open(stream=svg.encode("utf-8"), filetype="svg")
            try:
                pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(SCALE, SCALE), alpha=False)
                return bytes(pix.tobytes("png"))
            finally:
                doc.close()
    except Exception as exc:
        raise RenderError("the image could not be drawn") from exc
