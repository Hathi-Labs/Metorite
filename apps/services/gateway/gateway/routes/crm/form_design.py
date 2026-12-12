"""CRM · the look of a web form (CRM-FORMS WF-1a and UX-6, tasks 5891 and 5016).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-1a and UX-6
build notes". Column: ``crm_forms.design`` (migration 679). Epic 4933.

``form_page.py`` draws each page with this module. ``forms.py`` saves with it.

**The keys.** Each one is optional. ``headline``, ``intro`` and ``button`` are
the words that a visitor reads. ``look``, ``columns``, ``corners``, ``color``,
``background`` and ``logo`` are the look. No key at all is the plain page.
``layout``, ``picture`` (the id of a ``crm_form_pictures`` row) and ``picture_alt``
are of WF-3e (task 6094): ``form_layout`` draws them, and a save needs
``CRM_FORM_KIT_ORGS``.

**The security rule.** No stored value reaches the CSS as it is.

* A look, the corners, the columns and the background are picks of a closed
  list. Each one picks constants of this module.
* A colour must match :data:`COLOR_RE`, ``#rrggbb`` and nothing else. The save
  checks it, and :func:`design_of` checks it again on each read. So a row that
  some other code wrote cannot put a ``;`` or a ``</style>`` into the page.
* The three texts are HTML text. ``form_page.esc`` escapes each one.
* A logo is a PNG, JPEG or WebP ``data:`` URL whose bytes say the same type
  (:func:`safe_image`). Any other value shows no logo.

**The contrast rule.** A member picks one colour, and the server picks each
ink. The text of a filled button is black or white, the one that reaches
4.5:1. The text button of ``quiet`` takes the colour only when it reaches
4.5:1 on white. A button that does not stand out from the page gets a border.
So no choice makes a page that a person cannot read. ``background: clear``
shows the page of the customer's website, and the server cannot see that
colour. It reads it as white.

``night`` keeps its dark background with ``clear``. A hosted link opens in a
tab with a white canvas, and light text on it would be lost.

Fence: ``tests/unit/test_crm_form_design.py``.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from acb_common import get_logger
from acb_common.image_probe import UnsupportedImage, probe_image
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import text

_log = get_logger("gateway.crm.form_design")

LOOKS: tuple[str, ...] = ("clean", "soft", "bold", "quiet", "night", "picture")
CORNERS: tuple[str, ...] = ("square", "soft", "round")

HEADLINE_MAX = 80
INTRO_MAX = 240
BUTTON_MAX = 30
PICTURE_ALT_MAX = 160

#: The look and the keys that ``CRM_FORM_KIT_ORGS`` holds back (WF-3e, task 6094).
KIT_LOOK = "picture"
KIT_KEYS: tuple[str, ...] = ("layout", "picture", "picture_alt")

#: A main colour: ``#`` and six hex digits, and nothing else.
COLOR_RE = re.compile(r"\A#[0-9a-fA-F]{6}\Z")
#: The id of a row of ``crm_form_pictures``, and never an address.
_ID_RE = re.compile(r"\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
#: A control character, or a lone UTF-16 surrogate. Postgres stores neither.
_BAD_TEXT_RE = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


class FormDesign(BaseModel):
    """The look of a form, as a member sends it. Each key is optional."""

    model_config = ConfigDict(extra="forbid", strict=True)

    headline: str | None = Field(default=None, max_length=HEADLINE_MAX)
    intro: str | None = Field(default=None, max_length=INTRO_MAX)
    button: str | None = Field(default=None, max_length=BUTTON_MAX)
    look: Literal["clean", "soft", "bold", "quiet", "night", "picture"] | None = None
    columns: Literal[1, 2] | None = None
    corners: Literal["square", "soft", "round"] | None = None
    color: str | None = None
    background: Literal["auto", "clear"] | None = None
    logo: bool | None = None
    layout: Literal["whole", "line", "steps"] | None = None
    picture: str | None = None
    picture_alt: str | None = Field(default=None, max_length=PICTURE_ALT_MAX)

    @field_validator("headline", "intro", "button", "picture_alt")
    @classmethod
    def _words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if _BAD_TEXT_RE.search(value):
            raise ValueError("This text has a character that a page cannot show.")
        return value

    @field_validator("color")
    @classmethod
    def _color(cls, value: str | None) -> str | None:
        if not value:
            return None
        if not COLOR_RE.match(value):
            raise ValueError("A colour is # and six of 0 to 9 and a to f, for example #1a7f5a.")
        return value.lower()

    @field_validator("picture")
    @classmethod
    def _picture(cls, value: str | None) -> str | None:
        if not value:
            return None
        if not _ID_RE.match(value.lower()):
            raise ValueError("This is not the id of a picture.")
        return value.lower()


#: The keys of :class:`FormDesign`, in the order of the model.
DESIGN_KEYS: tuple[str, ...] = tuple(FormDesign.model_fields)

#: A value that says the same as no key.
_DEFAULTS: dict[str, Any] = {"look": "clean", "columns": 1, "background": "auto", "logo": False,
                             "layout": "whole"}


def stored_design(design: FormDesign | None) -> dict[str, Any]:
    """The design as ``crm_forms.design`` stores it: only the keys that
    change the page, so a form with no choice stores ``{}``."""
    out: dict[str, Any] = {}
    if design is None:
        return out
    for key in DESIGN_KEYS:
        value = getattr(design, key)
        if value is None or value == "" or (key in _DEFAULTS and value == _DEFAULTS[key]):
            continue
        out[key] = value
    return out


def design_of(raw: Any) -> dict[str, Any]:
    """The design of a stored value or of a draft, key by key. A key that is
    not valid is left out. It never raises, because a public page calls it."""
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key in DESIGN_KEYS:
        if key not in raw:
            continue
        try:
            out.update(stored_design(FormDesign.model_validate({key: raw[key]})))
        except ValidationError:
            continue
    return out


def picture_id(design: Mapping[str, Any]) -> str | None:
    """The picture that the page of *design* draws, or None. The id stays in the
    design of another look, so a member who comes back to it finds it."""
    return design.get("picture") if design.get("look") == KIT_LOOK else None


def adds_kit(new: Mapping[str, Any], old: Mapping[str, Any]) -> bool:
    """True when *new* has a look or a layout of WF-3e that *old* does not have."""
    return (new.get("look") == KIT_LOOK != old.get("look")) or any(
        new.get(k) and new[k] != old.get(k) for k in KIT_KEYS)


def headline(design: Mapping[str, Any], name: Any) -> str:
    """The title that a visitor reads: the headline, else the form name."""
    return str(design.get("headline") or name or "")


# ── The colours ─────────────────────────────────────────────────────────────


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def luminance(color: str) -> float:
    """The relative luminance of ``#rrggbb`` (WCAG 2)."""
    def part(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (part(v) for v in _rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """The contrast of two colours, from 1 to 21 (WCAG 2)."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ink_on(color: str) -> str:
    """Black or white, the one that reaches 4.5:1 on *color*. One of the two
    always does, because the lowest best case is 4.58:1."""
    return "#ffffff" if contrast("#ffffff", color) >= 4.5 else "#000000"


def tint(color: str, share: float = 0.1) -> str:
    """*color* mixed into white."""
    return "#" + "".join(f"{round(255 - (255 - v) * share):02x}" for v in _rgb(color))


# ── The looks ───────────────────────────────────────────────────────────────

#: The main colour of a form with no colour: the button of the plain page.
_MAIN = "#1f2328"
SANS = "system-ui,-apple-system,'Segoe UI',sans-serif"

#: The variables of the plain page. Each look starts from them. The names:
#: ``bg`` the page, ``fg`` the text, ``mut`` the small text, ``fbg`` a field,
#: ``fbd`` and ``fbw`` its border, ``fp`` its padding, ``fr`` and ``tr`` the
#: corners of a field and of a text area, ``lw`` the label, ``err`` an error,
#: ``ring`` the focus, ``h*`` the headline, ``b*`` the button. ``pg``, ``cr``,
#: ``cs`` and ``cb`` are the hosted page: the ground behind the card, and the
#: corners, the shadow and the border of the card. An embed has no card.
_CLEAN: dict[str, str] = {
    "bg": "#ffffff", "fg": "#1f2328", "mut": "#57606a", "err": "#cf222e", "ring": "#0969da",
    "fbg": "#ffffff", "fbd": "#8c959f", "fbw": "1px", "fp": "10px 14px", "lw": "600",
    "hf": "inherit", "hs": "28px", "hw": "700", "hl": "1.2", "ht": "-.015em",
    "bp": "8px 28px", "bw": "auto",
    "pg": "#f1f3f5", "cr": "16px", "cb": "0",
    "cs": "0 1px 2px rgba(16,24,40,.06),0 16px 40px -16px rgba(16,24,40,.22)",
}

_LOOK_VARS: dict[str, dict[str, str]] = {
    "clean": {},
    "soft": {"mut": "#4b535c", "err": "#a40e26", "fbd": "#6e7781", "fp": "10px 18px",
             "bw": "100%", "cr": "28px", "cs": "none"},
    "bold": {"fg": "#111111", "fbd": "#111111", "fbw": "3px", "hs": "clamp(32px,9vw,52px)",
             "hw": "800", "hl": "1", "ht": "-.03em", "bp": "10px 28px",
             "cr": "0", "cb": "3px solid #111111", "cs": "12px 12px 0 #111111"},
    "quiet": {"mut": "#4b535c", "fbg": "transparent", "fbd": "#6e7781", "fbw": "0 0 2px",
              "fp": "8px 2px", "lw": "400", "hf": "Georgia,'Times New Roman',serif",
              "hs": "32px", "hw": "400", "hl": "1.2", "ht": "normal", "bp": "8px 2px",
              "pg": "#ffffff", "cr": "0", "cs": "none"},
    "night": {"bg": "#10161d", "fg": "#f0f3f6", "mut": "#a9b4c0", "err": "#ffa198",
              "ring": "#79c0ff", "fbg": "#1b242e", "fbd": "#7d8996",
              "pg": "#070b0f", "cb": "1px solid #26313c", "cs": "none"},
    # The colours of ``clean``. ``form_layout`` puts the picture beside the form.
    "picture": {},
}

#: The corners that a look has when the member picks none.
_LOOK_CORNERS: dict[str, str] = {
    "clean": "soft", "soft": "round", "bold": "square", "quiet": "square", "night": "soft",
    "picture": "soft"}
#: The corners: of a field, of a text area, of a button.
_CORNERS: dict[str, tuple[str, str, str]] = {
    "square": ("0", "0", "0"), "soft": ("10px", "10px", "10px"), "round": ("24px", "20px", "999px")}

#: The rules of each look that a variable cannot say.
_LOOK_CSS: dict[str, str] = {
    "clean": "",
    "soft": "", "bold": "",
    "quiet": ("button{border-bottom:2px solid currentColor}"
              "textarea{border-width:1px;padding:8px 10px}"),
    "night": "input,select,textarea{color-scheme:dark}",
    "picture": "",
}

#: Two columns, from 520 px. ``:not([hidden])`` keeps the form hidden after a
#: post: ``display:grid`` alone beats the rule of the browser for ``hidden``.
_TWO_COLUMNS = (
    "main,.h main{max-width:720px}"
    "@media (min-width:520px){form:not([hidden]){display:grid;column-gap:16px;"
    "grid-template-columns:repeat(2,minmax(0,1fr))}"
    ".w,.notice,#send{grid-column:1/-1}#send{justify-self:start}}"
)


def page_vars(design: Mapping[str, Any], *, opaque: bool = False) -> dict[str, str]:
    """The CSS variables of a page. *design* is a value of :func:`design_of`.
    *opaque* draws a see-through page as white, for the preview in the app."""
    look = design.get("look") if design.get("look") in LOOKS else "clean"
    chosen = design.get("color")
    color = chosen if isinstance(chosen, str) and COLOR_RE.match(chosen) else None
    out = {**_CLEAN, **_LOOK_VARS[look]}
    main = color or (out["fg"] if look == "night" else _MAIN)
    if look == "soft":
        out["bg"] = tint(main)
    # Only a member who asks for it gets a see-through page. The words are
    # dark, so nobody could read them on a dark website.
    see_through = design.get("background") == "clear" and look != "night"
    ground = "#ffffff" if see_through else out["bg"]
    if see_through:
        out["bg"] = ground if opaque else "transparent"
        # A see-through form has no card: it sits on the page that shows it.
        out.update(pg=out["bg"], cs="none", cb="0")
    elif look == "soft":
        out["pg"] = tint(main, 0.26)
    elif look == "bold":
        out["pg"] = main

    corners = design.get("corners") if design.get("corners") in CORNERS else _LOOK_CORNERS[look]
    out["fr"], out["tr"], out["br"] = _CORNERS[corners]
    stands_out = contrast(main, ground) >= 3
    if look == "quiet":
        # A field of this look is a line under the words, so it has no corner.
        out["fr"] = out["tr"] = out["br"] = "0"
        out["mbg"] = "transparent"
        out["mfg"] = main if contrast(main, ground) >= 4.5 else out["fg"]
        out["bb"] = "0"
    else:
        out["mbg"] = main
        out["mfg"] = ink_on(main)
        out["bb"] = "3px solid #111111" if look == "bold" else (
            "0" if stands_out else f"1px solid {out['fg']}")
    out["acc"] = main if stands_out else out["fg"]
    return out


def page_css(design: Mapping[str, Any], *, opaque: bool = False) -> str:
    """The variables of one look. They come before the rules of every look."""
    values = page_vars(design, opaque=opaque)
    return ":root{" + ";".join(f"--{k}:{v}" for k, v in values.items()) + "}"


def look_css(design: Mapping[str, Any]) -> str:
    """The rules of one look that the plain page does not have. They come
    after the rules of every look. Each one is a constant of this module."""
    look = design.get("look") if design.get("look") in LOOKS else "clean"
    out = ""
    if look != "clean":
        out += "a{color:inherit}::placeholder{color:var(--mut);opacity:1}" + _LOOK_CSS[look]
    if look != "clean" or design.get("color"):
        out += "input[type=checkbox]{accent-color:var(--acc)}"
    if design.get("columns") == 2 and design.get("layout") not in ("line", "steps"):
        out += _TWO_COLUMNS
    return out


# ── The logo ────────────────────────────────────────────────────────────────

#: The most bytes of a logo (``routes/settings.py`` ``_LOGO_MAX_BYTES``).
LOGO_MAX_BYTES = 128 * 1024
_IMAGE_RE = re.compile(r"\Adata:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]+={0,2})\Z")

#: The branding blob of the org (``GET /settings/branding``). The session of
#: the caller binds the tenant, and the statement names the org too.
_BRANDING_SQL = (
    # Only the images that a page can draw: the row also holds the mark.
    "SELECT jsonb_build_object('darkStyle', value->'darkStyle', 'logo', value->'logo', "
    "'logoDark', CASE WHEN CAST(:dark AS boolean) THEN value->'logoDark' END) "
    "FROM org_settings WHERE organization_id = CAST(:org AS uuid) "
    "AND key = 'branding'"
)


@dataclass(frozen=True)
class Logo:
    """A logo that a page may draw. *plate* asks for a light card under it."""

    src: str
    alt: str = ""
    plate: bool = False


def safe_image(uri: Any) -> str | None:
    """*uri* when it is a PNG, JPEG or WebP ``data:`` URL whose bytes say the
    same type, else None. An SVG is refused, because it can hold a script."""
    if not isinstance(uri, str) or len(uri) > LOGO_MAX_BYTES * 4 // 3 + 64:
        return None
    found = _IMAGE_RE.match(uri)
    if found is None:
        return None
    try:
        data = base64.b64decode(found.group(2), validate=True)
        mime = probe_image(data).mime
    except (binascii.Error, ValueError, UnsupportedImage):
        return None
    return uri if mime == found.group(1) else None


def pick_logo(blob: Any, alt: str, *, dark: bool) -> Logo | None:
    """The logo of a branding blob, or None. *dark* takes the version for a
    dark background when the organization has one."""
    if isinstance(blob, str | bytes):
        try:
            blob = json.loads(blob)
        except (ValueError, RecursionError):
            return None
    if not isinstance(blob, dict):
        return None
    style = blob.get("darkStyle")

    def image(key: str) -> str | None:
        stored = blob.get(key)
        return safe_image(stored.get("dataUri")) if isinstance(stored, dict) else None

    if dark and style in ("white", "own"):
        src = image("logoDark")
        if src:
            return Logo(src=src, alt=alt)
    src = image("logo")
    return Logo(src=src, alt=alt, plate=dark and style == "plate") if src else None


async def read_logo(db: Any, org: str | None, alt: str, design: Mapping[str, Any]) -> Logo | None:
    """The logo of *org* for a form that shows it, or None. *db* is the
    session that binds *org*. It reads in a savepoint and never raises: a
    page with no logo is better than no page."""
    if not org or not design.get("logo"):
        return None
    dark = design.get("look") == "night"
    try:
        async with db.begin_nested():
            blob = (await db.execute(text(_BRANDING_SQL),
                                     {"org": org, "dark": dark})).scalar_one_or_none()
        return pick_logo(blob, alt, dark=dark)
    except Exception as exc:  # the page matters more than its logo
        _log.warning("crm.form_design.logo_failed", error_class=type(exc).__name__)
        return None


__all__ = [
    "BUTTON_MAX",
    "CORNERS",
    "DESIGN_KEYS",
    "HEADLINE_MAX",
    "INTRO_MAX",
    "KIT_KEYS",
    "KIT_LOOK",
    "LOOKS",
    "PICTURE_ALT_MAX",
    "SANS",
    "FormDesign",
    "Logo",
    "adds_kit",
    "contrast",
    "design_of",
    "headline",
    "ink_on",
    "look_css",
    "page_css",
    "page_vars",
    "pick_logo",
    "picture_id",
    "read_logo",
    "safe_image",
    "stored_design",
    "tint",
]
