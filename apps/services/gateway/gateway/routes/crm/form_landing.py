"""CRM · the landing page of a web form (CRM-FORMS WF-4, slice LP-1, task 5900).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build
notes". Column: ``crm_forms.landing`` (migration 690). Epic 4933.

A landing page is a form with parts around it. It is the same row, the same
token, the same answers and the same submit route. This module is the one
reader, writer and renderer of ``landing``. ``form_page`` draws the form in it,
so the fields, the consent texts and the script are the ones of the plain page.

**The value.** ``{"parts": [...]}``, or NULL for a plain form. There are 1 to
:data:`PARTS_MAX` parts in the order of the page, and exactly one has the kind
``form``. The other kinds are ``points``, ``text``, ``quote``, ``questions`` and
``picture`` (LP-3). The top of the page takes the headline, the intro and the
button of ``design``. A page that starts with ``form`` or with ``picture`` shows
it beside the headline on a wide screen.

**A picture** is the id of a row of ``form_pictures``, the words for a person who
cannot see it, and a line under it. The caller reads the rows and gives them to
:class:`Page`. A picture that is gone draws nothing. A page stays under
:data:`PAGE_MAX` bytes: the logo leaves first, and then the last picture.

**A part of a later release.** :func:`landing_out` gives a member each stored
part, also one of a kind that this release does not know. :func:`set_aside` and
:func:`put_back` let a save carry it. So an old browser, the chat or an old
server never deletes it.

**The security rules.**

* No part takes an address, HTML, CSS or a script. Each value is text, and
  :func:`esc` escapes it. So ``#form`` is the only link that a part brings.
* The style is constants of this module. A colour comes from ``form_design``,
  which checks it. There is no ``style=`` attribute, because the CSP of the
  page stops one. The CSP is the one of the plain page.
* :func:`landing_of` checks each part again on each read. It never raises,
  because a public page calls it. A part that is not valid is left out, and a
  page with no form gets one.
* The foot of the page is the server's own: the name of the organization, and
  :data:`FOOT_NOTE`. :func:`secret_label` stops a publish of a landing page
  that asks for a password or a card number.

**When it shows** (:func:`shown`). The org is on ``CRM_FORM_LANDING_ORGS``, the
form is open, and the page is not inside the frame of a website (``embed=1``).
Else the page is the plain form, byte for byte. With the flag off, the member
routes read a plain form too, and a save keeps the stored page
(``forms.landing_value``).

**After a post** the form hides. The CSS then hides each other part, so the
thank-you is on the screen.

Fences: ``tests/unit/test_crm_form_landing.py`` and
``tests/unit/test_crm_form_landing_r8.py`` (R8).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Annotated, Any, Literal, Protocol

from gateway.routes.crm import flags, form_design, form_page
from gateway.routes.crm.form_page import esc
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

#: The most parts of a page, the form with them.
PARTS_MAX = 8
#: The most letters of each text.
TITLE_MAX = 80
POINT_MAX = 60
POINT_TEXT_MAX = 200
TEXT_MAX = 1200
QUOTE_MAX = 300
NAME_MAX = 80
QUESTION_MAX = 120
ANSWER_MAX = 600
ALT_MAX = 160
CAPTION_MAX = 160
#: The most pictures of one page.
PICTURES_MAX = 3
#: How many points and how many questions one part holds.
POINTS_MIN = 2
POINTS_MAX = 6
QUESTIONS_MAX = 8
#: The most letters of the whole value as Postgres writes it. The CHECK of
#: migration 690 stops at 16384, and this stops first.
LANDING_MAX = 16000

#: The most bytes of a page with its pictures.
PAGE_MAX = 750 * 1024

#: The fixed line at the foot of each landing page.
FOOT_NOTE = "Never type a password or a card number here."
#: The button at the top of a page whose form has no button words.
GO_WORD = "Go to the form"

#: A control character but the line feed, or a lone UTF-16 surrogate.
_BAD_TEXT_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]")
#: The marks that turn the letters around a text. They go out of each text, so a
#: part of a page reads in the order that a person typed it.
_BIDI_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")
_BAD_TEXT = "This text has a character that a page cannot show."
_EMPTY = "This text is empty."


# ── The value ───────────────────────────────────────────────────────────────


def seen_text(value: Any) -> str:
    """*value* with no character that a person cannot see, as a name or a
    reason of one line must be."""
    return "".join(" " if c.isspace() else c for c in unicodedata.normalize("NFC", str(value or ""))
                   if c.isspace() or unicodedata.category(c)[0] != "C")


def _line(value: str) -> str:
    """*value* as one line."""
    value = " ".join(_BIDI_RE.sub("", value).split())
    if _BAD_TEXT_RE.search(value):
        raise ValueError(_BAD_TEXT)
    return value


def _lines(value: str) -> str:
    """*value* as paragraphs: one line feed is a new line, two are a new one."""
    value = re.sub(r"\r\n?", "\n", _BIDI_RE.sub("", value))
    value = "\n".join(" ".join(line.split()) for line in value.split("\n"))
    value = re.sub(r"\n{3,}", "\n\n", value).strip("\n")
    if _BAD_TEXT_RE.search(value):
        raise ValueError(_BAD_TEXT)
    return value


def _full(value: str) -> str:
    if not value:
        raise ValueError(_EMPTY)
    return value


def _none_is_empty(value: Any) -> Any:
    return "" if value is None else value


def _text(limit: int, clean: Any, *, needed: bool) -> Any:
    """The type of one text. An optional text takes null as empty."""
    if needed:
        return Annotated[str, Field(max_length=limit), AfterValidator(clean), AfterValidator(_full)]
    return Annotated[str, BeforeValidator(_none_is_empty), Field(max_length=limit),
                     AfterValidator(clean)]


_Title = _text(TITLE_MAX, _line, needed=False)
_Point = _text(POINT_MAX, _line, needed=True)
_PointText = _text(POINT_TEXT_MAX, _line, needed=False)
_Text = _text(TEXT_MAX, _lines, needed=True)
_Quote = _text(QUOTE_MAX, _line, needed=True)
_Name = _text(NAME_MAX, _line, needed=True)
_Role = _text(NAME_MAX, _line, needed=False)
_Question = _text(QUESTION_MAX, _line, needed=True)
_Answer = _text(ANSWER_MAX, _lines, needed=True)
_Alt = _text(ALT_MAX, _line, needed=True)
_Caption = _text(CAPTION_MAX, _line, needed=False)

_ID_RE = re.compile(r"\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


def _id(value: str) -> str:
    """The id of a picture, in small letters."""
    value = value.lower()
    if not _ID_RE.match(value):
        raise ValueError("This is not the id of a picture.")
    return value


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FormPart(_Part):
    kind: Literal["form"]
    title: _Title = ""


class Point(_Part):
    title: _Point
    text: _PointText = ""


class PointsPart(_Part):
    kind: Literal["points"]
    title: _Title = ""
    items: list[Point] = Field(min_length=POINTS_MIN, max_length=POINTS_MAX)


class TextPart(_Part):
    kind: Literal["text"]
    title: _Title = ""
    text: _Text


class QuotePart(_Part):
    kind: Literal["quote"]
    text: _Quote
    name: _Name
    role: _Role = ""


class Question(_Part):
    question: _Question
    answer: _Answer


class QuestionsPart(_Part):
    kind: Literal["questions"]
    title: _Title = ""
    items: list[Question] = Field(min_length=1, max_length=QUESTIONS_MAX)


class PicturePart(_Part):
    """A picture. *id* names a row of ``crm_form_pictures``, and never an address."""

    kind: Literal["picture"]
    id: Annotated[str, Field(max_length=36), AfterValidator(_id)]
    alt: _Alt
    caption: _Caption = ""


Part = Annotated[FormPart | PointsPart | TextPart | QuotePart | QuestionsPart | PicturePart,
                 Field(discriminator="kind")]

#: The kinds of a part.
KINDS: tuple[str, ...] = ("form", "points", "text", "quote", "questions", "picture")

_PART: TypeAdapter[Any] = TypeAdapter(Part)


class Landing(_Part):
    """The landing page of a form, as a member or the chat sends it."""

    parts: list[Part] = Field(min_length=1, max_length=PARTS_MAX)

    @model_validator(mode="after")
    def _whole(self) -> Landing:
        if sum(p.kind == "form" for p in self.parts) != 1:
            raise ValueError("A landing page has one part of the kind form.")
        if sum(p.kind == "picture" for p in self.parts) > PICTURES_MAX:
            raise ValueError(f"A landing page has {PICTURES_MAX} pictures at most.")
        if _size(stored(self)) > LANDING_MAX:
            raise ValueError("This page is too long. Make its texts shorter.")
        return self


def _size(value: Any) -> int:
    """The letters of *value* as Postgres writes a jsonb: ``", "`` and ``": "``."""
    return len(json.dumps(value, ensure_ascii=False))


def stored(landing: Landing | None) -> dict[str, Any] | None:
    """The page as ``crm_forms.landing`` stores it: an empty text is no key."""
    return landing.model_dump(exclude_defaults=True) if landing is not None else None


def stored_json(landing: Landing | None) -> str | None:
    """:func:`stored` as the JSON text of a save, or None for a plain form."""
    value = stored(landing)
    return None if value is None else json.dumps(value)


def _read(raw: Any) -> list[Any]:
    """The parts of a stored value or of a draft, as they are. It never raises."""
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            return []
    given = raw.get("parts") if isinstance(raw, dict) else None
    return given[: PARTS_MAX * 2] if isinstance(given, list) else []


def _later(part: Any) -> bool:
    """True for a part of a kind that this release does not know."""
    return isinstance(part, dict) and isinstance(part.get("kind"), str) and part["kind"] not in KINDS


def picture_ids(raw: Any) -> list[str]:
    """The id of each picture of a page, once, in the order of the page."""
    return ids_of(p.get("id") for p in _read(raw)
                  if isinstance(p, dict) and p.get("kind") == "picture")


def ids_of(given: Iterable[Any]) -> list[str]:
    """Each id of a picture in *given*, once and in order. Other values leave."""
    good = [i.lower() for i in given if isinstance(i, str) and _ID_RE.match(i.lower())]
    return list(dict.fromkeys(good))


def landing_out(raw: Any) -> dict[str, Any] | None:
    """The page that a member reads: :func:`landing_of`, with each part of a
    later release in its place."""
    page = landing_of(raw)
    if page is None:
        return None
    later = [(at, part) for at, part in enumerate(_read(raw)) if _later(part)]
    return put_back(page, later)


def set_aside(given: Any, kept: Any) -> tuple[Any, list[tuple[int, dict[str, Any]]]]:
    """The page *given* of a save with no part of a later release, and each such
    part with its place. Only a part that the stored page *kept* holds, letter
    for letter, goes aside. The model refuses any other, so nothing new comes in
    this way."""
    held = [p for p in _read(kept) if _later(p)]
    if not held or not isinstance(given, dict) or not isinstance(given.get("parts"), list):
        return given, []
    later = [(at, p) for at, p in enumerate(given["parts"]) if p in held]
    rest = [p for p in given["parts"] if p not in held]
    return ({**given, "parts": rest}, later) if later else (given, [])


def put_back(page: dict[str, Any], later: Sequence[tuple[int, dict[str, Any]]]) -> dict[str, Any]:
    """*page* with each part of *later* at its place again."""
    parts = list(page["parts"])
    for at, part in later:
        parts.insert(min(at, len(parts)), part)
    return {**page, "parts": parts}


def landing_of(raw: Any) -> dict[str, Any] | None:
    """The page that the server draws of a stored value or of a draft, or None
    for a plain form. A part that is not valid is left out, and so are a second
    form and a fourth picture. A page with no form gets one at its end. It
    never raises."""
    given = _read(raw)
    if not given:
        return None
    most = {"form": 1, "picture": PICTURES_MAX}
    parts: list[dict[str, Any]] = []
    for item in given:
        try:
            part = _PART.validate_python(item).model_dump(exclude_defaults=True)
        except ValidationError:
            continue
        kind = part["kind"]
        if sum(p["kind"] == kind for p in parts) < most.get(kind, PARTS_MAX):
            parts.append(part)
    parts = parts[:PARTS_MAX]
    if not any(p["kind"] == "form" for p in parts):
        parts = [*parts[: PARTS_MAX - 1], {"kind": "form"}]
    return {"parts": parts}


def shown(raw: Any, org: str | None, *, embedded: bool = False) -> dict[str, Any] | None:
    """The page that a visitor sees of a stored value, or None for the plain
    form: the flag of *org* is off, or the page is in the frame of a website."""
    if embedded or not flags.form_landing_allowed(org):
        return None
    return landing_of(raw)


# ── The words that a landing page must not ask for ──────────────────────────

#: A password, a one-time code, a PIN of a bank, the code of a card or its
#: number. "PIN code" is a postal code in India, so it passes, and so does "PWD",
#: a person with a disability.
_SECRET_RE = re.compile(
    r"\bpass ?(?:word|code|phrase|key)s?\b|\botps?\b|\bone ?time (?:pass\w*|pin|code)s?\b"
    r"|\b[mt] ?pins?\b|\b(?:upi|atm|bank|card|debit|credit|wallet|net ?banking|login) pins?\b"
    r"|\bcv[vc]2?s?\b"
    r"|(?P<kind>\b[a-z]+ )?\bcard ?(?:numbers?|num|nos?(?= ?$| [0-9]| (?:on|of|as|in)\b))\b"
)
#: The kinds of a card that is no payment card, so a form may ask for its number.
_SAFE_CARDS = frozenset((
    "pan", "aadhaar", "aadhar", "adhaar", "adhar", "id", "identity", "loyalty", "member",
    "membership", "rewards", "business", "visiting", "employee", "student", "voter", "ration",
    "health", "library", "job", "sim", "warranty"))
#: The digits and the signs that stand for a letter, as in "Passw0rd". Only the
#: word password is read so, because a "7 pin socket" is no T-PIN.
_LEET = str.maketrans("013457@$!", "oieastasi")
_LEET_RE = re.compile(r"\bpass ?(?:word|code|phrase)s?\b")


def _plain(value: Any) -> str:
    """*value* in small letters, with one space for each run of other
    characters, no accent and no character that a person cannot see. Letters
    that stand alone, as in "O.T.P.", make one word."""
    folded = unicodedata.normalize("NFKD", str(value or ""))
    seen = "".join(c for c in folded if unicodedata.category(c) not in ("Cf", "Mn"))
    words = " ".join(re.sub(r"[^a-z0-9]+", " ", seen.casefold()).split())
    return re.sub(r"\b[a-z](?: [a-z]\b){2,}", lambda m: m.group().replace(" ", ""), words)


def _asks_for_secret(value: Any) -> bool:
    """True when a text asks for a secret. The number of an identity card or of
    a loyalty card is no secret."""
    raw = str(value or "")
    if _LEET_RE.search(_plain(raw.translate(_LEET))):
        return True
    return any((found.group("kind") or "").strip() not in _SAFE_CARDS
               for found in _SECRET_RE.finditer(_plain(raw)))


def secret_label(fields: Sequence[Mapping[str, Any]]) -> str | None:
    """The first label or hint of *fields* that asks for a secret, or None."""
    for field in fields:
        for key in ("label", "placeholder"):
            if _asks_for_secret(field.get(key)):
                return str(field.get(key))
    return None


# ── The colours ─────────────────────────────────────────────────────────────


def _mix(over: str, under: str, share: float) -> str:
    """*share* of the colour *over* on the colour *under*."""
    pairs = zip(form_design._rgb(over), form_design._rgb(under), strict=True)
    return "#" + "".join(f"{round(a * share + b * (1 - share)):02x}" for a, b in pairs)


def page_vars(design: Mapping[str, Any]) -> dict[str, str]:
    """The CSS variables of a landing page. ``form_design`` gives the ones of
    the form. ``lh``, ``lhf`` and ``lhm`` are the ground, the text and the small
    text of the top. ``lcb``, ``lcf`` and ``lcl`` are its button. ``lf`` is the
    ground of the form, ``ld`` the ground of a card, ``lac`` the accent, ``lq``
    the mark of a quote, ``lln`` a thin line, and ``lr``, ``lb`` and ``ls`` the
    corners, the border and the shadow of a picture. Each ink reaches 4.5:1 on its ground."""
    look = design.get("look") if design.get("look") in form_design.LOOKS else "clean"
    v = form_design.page_vars(design)
    main = v["fg"] if v["mbg"] == "transparent" else v["mbg"]
    hero, ink, small, ground = v["bg"], v["fg"], v["mut"], v["bg"]
    frame = {"soft": ("28px", "0", "none"),
             "bold": ("0", "3px solid #111111", "8px 8px 0 #111111"),
             "quiet": ("0", "0", "none"),
             "night": ("16px", "1px solid #2b3742", "none")}.get(
        look, ("16px", "0", "0 24px 48px -24px rgba(16,24,40,.35)"))
    button = (v["mbg"], v["mfg"], v["bb"])
    card, line = v["bg"], "#dfe3e8"
    if look == "clean":
        hero = ground = form_design.tint(main, 0.08)
    elif look == "soft":
        hero = ground = v["pg"]
        small, card, line = v["fg"], "#ffffff", form_design.tint(main, 0.2)
    elif look == "bold":
        hero = ground = main
        ink = small = form_design.ink_on(main)
        button = (ink, main, f"3px solid {ink}")
        line = "#111111"
    elif look == "night":
        hero = _mix(main, v["bg"], 0.16)
        ground, card, line = v["pg"], v["fbg"], "#2b3742"
    accent = v["mfg"] if look == "quiet" else main
    if min(form_design.contrast(accent, g) for g in (v["bg"], card)) < 4.5:
        accent = v["fg"]
    # The mark of a quote in the look ``bold``, which has a dark band.
    mark = main if form_design.contrast(main, "#111111") >= 4.5 else "#ffffff"
    return {"lq": mark, "lh": hero, "lhf": ink, "lhm": small, "lcb": button[0], "lcf": button[1],
            "lcl": button[2], "lf": ground, "ld": card, "lac": accent, "lln": line,
            "lr": frame[0], "lb": frame[1], "ls": frame[2]}


# ── The style ───────────────────────────────────────────────────────────────

#: The rules of each landing page. They come after the rules of the form. A
#: class of this page starts with ``l``, so no rule reaches a plain page.
_STYLE = (
    ":root{background:var(--bg)}"
    "@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}"
    ".l{padding:0;font-size:17px;line-height:1.6;overflow-wrap:anywhere}"
    ".l main{max-width:none;margin:0}"
    ".l-in{max-width:1120px;margin:0 auto;padding:0 24px}"
    ".l h1,.l h2,.l h3{text-wrap:balance}"
    ".l h2{font-family:var(--hf);font-weight:var(--hw);font-size:clamp(27px,3.4vw,40px);"
    "line-height:1.15;letter-spacing:var(--ht);margin:0 0 clamp(24px,3vw,44px)}"
    # The bar at the top, and the headline.
    ".l-top{background:var(--lh);color:var(--lhf)}"
    ".l-top .l-in{display:flex;align-items:center;justify-content:space-between;gap:24px;"
    "min-height:76px}"
    ".l .logo{margin:0;max-height:40px}"
    ".l-org{margin:0;font-weight:700;font-size:18px;line-height:1.3;letter-spacing:-.01em}"
    ".l-top a{flex:none;padding:12px 0;font-size:15px;font-weight:600;color:inherit;"
    "text-underline-offset:5px}"
    ".l-top a:focus-visible,.l-cta:focus-visible{outline-color:var(--lhf)}"
    ".l-hero{background:var(--lh);color:var(--lhf);"
    "padding:clamp(40px,7vw,96px) 0 clamp(56px,9vw,128px)}"
    ".l-lead{text-align:center}"
    ".l h1{max-width:15em;margin:0 auto;font-size:clamp(37px,6.2vw,72px);line-height:1.05;"
    "letter-spacing:-.03em}"
    ".l .intro{max-width:34em;margin:22px auto 0;font-size:clamp(18px,1.7vw,21px);line-height:1.5;"
    "color:var(--lhm)}"
    ".l-act{margin:34px 0 0}"
    ".l-cta{display:inline-flex;align-items:center;justify-content:center;text-align:center;min-height:56px;"
    "padding:12px 34px;border:var(--lcl);border-radius:var(--br);background:var(--lcb);"
    "color:var(--lcf);font-size:18px;font-weight:600;line-height:1.3;text-decoration:none}"
    ".l-cta:hover{filter:brightness(.93)}"
    # The parts.
    ".l-p{padding:clamp(56px,8vw,112px) 0}"
    ".l-p+.l-p{padding-top:0}"
    ".l-points ul{display:grid;gap:clamp(28px,3.4vw,44px);margin:0;padding:0;list-style:none}"
    ".l-points li{padding:22px 0 0;border-top:3px solid var(--lac)}"
    ".l-points .l-n{margin:0;font-family:inherit;font-size:21px;font-weight:700;line-height:1.3;"
    "letter-spacing:-.01em}"
    ".l-points li p{margin:8px 0 0;color:var(--mut)}"
    ".l-big .l-n{font-size:clamp(30px,3.6vw,44px);line-height:1.1;letter-spacing:-.025em;"
    "color:var(--lac)}"
    ".l-say p{max-width:36em;margin:0;font-size:clamp(17px,1.6vw,20px);line-height:1.65}"
    ".l-say p+p{margin-top:1em}"
    ".l-quote figure{max-width:840px;margin:0 auto;text-align:center}"
    ".l-quote blockquote{margin:0;font-family:var(--hf);font-size:clamp(24px,3vw,36px);"
    "line-height:1.32;letter-spacing:-.015em;text-wrap:balance}"
    ".l-quote blockquote::before{content:\"\\201C\";display:block;height:.62em;margin:0 0 12px;"
    "font:700 clamp(72px,8vw,104px)/1 Georgia,'Times New Roman',serif;color:var(--lac)}"
    ".l-quote figcaption{margin:26px 0 0;font-size:16px;color:var(--mut)}"
    ".l-quote b{display:block;color:var(--fg)}"
    ".l-q details{border-top:1px solid var(--lln)}"
    ".l-q details:last-child{border-bottom:1px solid var(--lln)}"
    ".l-q summary{display:flex;align-items:center;justify-content:space-between;gap:24px;"
    "min-height:64px;padding:16px 0;font-size:18px;font-weight:600;line-height:1.4;cursor:pointer;"
    "list-style:none}"
    ".l-q summary::-webkit-details-marker{display:none}"
    ".l-q summary::after{content:\"+\";flex:none;font-size:28px;font-weight:300;line-height:1;"
    "color:var(--lac)}"
    ".l-q [open] summary::after{content:\"\\2212\"}"
    ".l-a{padding:0 0 22px;color:var(--mut)}"
    ".l-a p{max-width:44em;margin:0}.l-a p+p{margin-top:.8em}"
    # A picture. It never grows past its own size, and its line is small text.
    ".l-pic figure{max-width:100%;margin:0 auto}"
    ".l img.l-img{display:block;max-width:100%;height:auto;max-height:min(84vh,820px);"
    "width:auto;margin:0 auto;border-radius:var(--lr);border:var(--lb);box-shadow:var(--ls)}"
    ".l-pic figcaption,.l-shot figcaption{margin:14px 0 0;font-size:15px;line-height:1.5;"
    "text-align:center;color:var(--mut)}"
    ".l-shot{margin:44px 0 0}"
    ".l-shot figcaption{color:var(--lhm)}"
    # The form.
    ".l-form{padding:clamp(56px,8vw,112px) 0;background:var(--lf)}"
    ".l-form .l-in{padding:0 16px}"
    ".l-card{max-width:620px;margin:0 auto;padding:28px 20px 24px;background:var(--bg);"
    "color:var(--fg);border:var(--cb);border-radius:var(--cr);box-shadow:var(--cs)}"
    ".l-card h2{margin:0 0 24px;font-size:clamp(24px,2.6vw,30px)}"
    ".l-card label{font-size:16px}"
    "#form{scroll-margin-top:112px}"
    ".l-with .l-card{margin-top:44px}"
    # The foot.
    ".l-foot{padding:32px 0 44px;border-top:1px solid var(--lln);background:var(--bg);"
    "color:var(--mut);font-size:14px}"
    ".l-foot .l-in{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 32px}"
    ".l-foot p{margin:0;font-size:14px}"
    # The sizes of the screen.
    "@media (max-width:519px){.l-top a{display:none}}"
    "@media (min-width:640px){.l-card{padding:44px 48px 36px}"
    ".l-points ul{grid-template-columns:repeat(2,minmax(0,1fr))}}"
    # Two columns: the last point of an odd number takes the whole row.
    "@media (min-width:640px) and (max-width:959px){"
    ".l-points li:last-child:nth-child(odd){grid-column:1/-1}}"
    "@media (min-width:960px){.l-3 ul{grid-template-columns:repeat(3,minmax(0,1fr))}"
    ".l-4 ul{grid-template-columns:repeat(4,minmax(0,1fr))}"
    ".l-half .l-in{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.55fr);gap:72px}"
    ".l-half h2{margin:0}"
    ".l-with .l-in{display:grid;grid-template-columns:minmax(0,1.08fr) minmax(0,.92fr);gap:72px;"
    "align-items:start}"
    # The headline stays beside a long form.
    ".l-with .l-lead{position:sticky;top:32px;padding-top:clamp(8px,3vw,48px);text-align:start}"
    ".l-with h1{margin:0;font-size:clamp(40px,4.5vw,60px)}.l-with .intro{margin-inline:0}"
    ".l-ask .l-act{display:none}.l-with .l-card{width:100%;margin-top:0}"
    ".l-show .l-in{align-items:center}.l-show .l-lead{position:static;padding:0}"
    ".l-show .l-shot{margin:0}}"
    # After a post the form hides. Then the thank-you is the page.
    ".l:has(form[hidden]) .l-p,.l:has(form[hidden]) .l-act,.l:has(form[hidden]) .l-top a,"
    ".l:has(form[hidden]) .l-shot,.l:has(form[hidden]) .l-card h2{display:none}"
    ".l:has(form[hidden]) .l-hero{padding:32px 0}"
    ".l:has(form[hidden]) .l-form{padding:32px 0 72px}"
)

#: The rules of each look that a variable cannot say.
_LOOK_CSS: dict[str, str] = {
    "picture": "",
    "clean": (
        ".l-hero{padding-bottom:clamp(24px,4vw,56px);"
        "background:linear-gradient(var(--lh),var(--bg))}"),
    "soft": (
        ".l-hero{border-radius:0 0 44px 44px}"
        ".l-points li{padding:30px 28px;border:0;border-radius:24px;background:var(--ld)}"
        ".l-quote figure{padding:clamp(32px,5vw,64px) clamp(22px,5vw,64px);border-radius:28px;"
        "background:var(--ld)}"
        ".l-q details,.l-q details:last-child{margin:0 0 12px;border:0;border-radius:20px;"
        "background:var(--ld)}"
        ".l-q summary{padding:16px 24px}.l-a{padding:0 24px 22px}"),
    "bold": (
        ".l-lead{text-align:start}"
        ".l h1{margin:0;font-size:clamp(42px,8vw,104px);line-height:.96;letter-spacing:-.045em}"
        ".l .intro{margin-inline:0;font-weight:500}"
        ".l-hero{border-bottom:3px solid #111111}"
        ".l-p+.l-p{padding-top:clamp(56px,8vw,112px);border-top:3px solid #111111}"
        ".l-points li{padding:24px;border:3px solid #111111;box-shadow:8px 8px 0 #111111}"
        ".l-points ul{padding:0 8px 8px 0}"
        ".l-quote{background:#111111;color:#ffffff}"
        ".l-quote figure{max-width:none;text-align:start}"
        ".l-quote blockquote{max-width:24em;font-weight:700;font-size:clamp(26px,4vw,48px);"
        "line-height:1.15}"
        ".l-quote blockquote::before{color:var(--lq)}.l-quote b,.l-quote figcaption{color:#ffffff}"
        ".l-q details,.l-q details:last-child{border-width:3px 0 0}"
        ".l-q details:last-child{border-bottom-width:3px}"
        ".l-form,.l-foot{border-top:3px solid #111111}.l-hero+.l-form{border-top:0}"
        "@media (min-width:960px){.l-with h1{font-size:clamp(44px,5.2vw,72px);line-height:1}}"),
    "quiet": (
        ".l-in{max-width:960px}"
        ".l-lead{text-align:start}"
        ".l h1{margin:0;font-size:clamp(38px,5.6vw,66px);line-height:1.1;letter-spacing:-.01em}"
        ".l .intro{margin-inline:0}"
        ".l-hero{padding-bottom:clamp(48px,6vw,80px)}"
        ".l-cta{padding:8px 2px;border-bottom:2px solid currentColor;border-radius:0}"
        # A thin line above each part, as wide as the text.
        ".l-p,.l-p+.l-p,.l-form{padding:clamp(48px,6vw,80px) 0;background:"
        "linear-gradient(var(--lln),var(--lln)) 50% 0/min(912px,calc(100% - 48px)) 1px no-repeat}"
        ".l-points li{border-top-width:1px}"
        ".l-points .l-n{font-family:var(--hf);font-size:24px;font-weight:400}"
        ".l-big .l-n{font-size:clamp(32px,4vw,46px)}"
        ".l-quote figure{margin:0;text-align:start}"
        ".l-quote blockquote{font-style:italic}"
        ".l-q summary{font-weight:400}"
        ".l-form .l-in{padding:0 24px}.l-card{margin:0;padding:0}"
        "@media (min-width:640px){.l-card{padding:0}}"
        "@media (min-width:960px){.l-with .l-card{padding:40px;border:1px solid var(--lln)}}"),
    "night": (
        ":root{color-scheme:dark}"
        ".l{background:radial-gradient(100% 720px at 50% 0,var(--lh),var(--bg)) no-repeat var(--bg)}"
        ".l-top,.l-hero{background:none}.l-hero{padding-bottom:clamp(24px,4vw,56px)}"
        ".l-points li{padding:28px 26px;border:1px solid var(--lln);border-radius:16px;"
        "background:var(--ld)}"),
}


def page_css(design: Mapping[str, Any]) -> str:
    """The style of a landing page. Each rule is a constant of this module."""
    look = design.get("look") if design.get("look") in form_design.LOOKS else "clean"
    values = ";".join(f"--{k}:{v}" for k, v in page_vars(design).items())
    wide = (".l-card{max-width:760px}" if design.get("columns") == 2
            or design.get("layout") == "line" else "")
    return f":root{{{values}}}{_STYLE}{_LOOK_CSS[look]}{wide}"


# ── The page ────────────────────────────────────────────────────────────────


def _tag(tag: str, value: Any, cls: str = "") -> str:
    """One text of a member as an element, or nothing for an empty text."""
    if not value:
        return ""
    name = f' class="{cls}"' if cls else ""
    return f'<{tag}{name} dir="auto">{esc(value)}</{tag}>'


def _paragraphs(value: Any) -> str:
    """A text with one ``<p>`` for each paragraph. A single line feed is a
    ``<br>``."""
    return "".join(
        f'<p dir="auto">{"<br>".join(esc(line) for line in block.split(chr(10)))}</p>'
        for block in str(value or "").split("\n\n") if block.strip())


def _section(cls: str, inner: str) -> str:
    return f'<section class="l-p {cls}"><div class="l-in">{inner}</div></section>'


def _points(part: Mapping[str, Any]) -> str:
    items = part["items"]
    cols = {2: "2", 4: "4"}.get(len(items), "3")
    # Short titles, such as "1,200 mm", show as large figures.
    big = " l-big" if all(len(i["title"]) <= 14 for i in items) else ""
    name = "h3" if part.get("title") else "h2"
    rows = "".join(f'<li>{_tag(name, i["title"], "l-n")}{_tag("p", i.get("text"))}</li>'
                   for i in items)
    return _section(f"l-points l-{cols}{big}", f'{_tag("h2", part.get("title"))}<ul>{rows}</ul>')


def _words(part: Mapping[str, Any]) -> str:
    head = _tag("h2", part.get("title"))
    return _section("l-say l-half" if head else "l-say",
                    f'{head}<div>{_paragraphs(part["text"])}</div>')


def _quote(part: Mapping[str, Any]) -> str:
    return _section("l-quote", (
        f'<figure><blockquote dir="auto">{esc(part["text"])}</blockquote>'
        f'<figcaption>{_tag("b", part["name"])}{_tag("span", part.get("role"))}</figcaption>'
        "</figure>"))


def _questions(part: Mapping[str, Any]) -> str:
    head = _tag("h2", part.get("title"))
    rows = "".join(
        f'<details>{_tag("summary", i["question"])}<div class="l-a">{_paragraphs(i["answer"])}'
        "</div></details>" for i in part["items"])
    return _section("l-q l-half" if head else "l-q", f"{head}<div>{rows}</div>")


def _meta(look: Mapping[str, Any]) -> str:
    """The tags of the head. The line under the headline describes the page. A
    phone must not turn a number, a date or a place in a text into a link."""
    out = '<meta name="format-detection" content="telephone=no, date=no, address=no, email=no">'
    if look.get("intro"):
        out += f'<meta name="description" content="{esc(look["intro"])}">'
    return out


def _figure(part: Mapping[str, Any], pictures: Mapping[str, Drawn], cls: str = "") -> str:
    """A picture with its line, or nothing when the picture is gone."""
    picture = pictures.get(part["id"])
    if picture is None:
        return ""
    name = f' class="{cls}"' if cls else ""
    return (f'<figure{name}><img class="l-img" src="{esc(picture.src)}" alt="{esc(part["alt"])}" '
            f'width="{int(picture.width)}" height="{int(picture.height)}">'
            f'{_tag("figcaption", part.get("caption"))}</figure>')


#: How each kind draws. The form and a picture draw in :meth:`Page.draw`.
_DRAW = {"points": _points, "text": _words, "quote": _quote, "questions": _questions}


class Drawn(Protocol):
    """A ``form_pictures.Picture``."""

    src: str
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Page:
    """A landing page that ``form_page.render_form`` draws. *landing* is a
    value of :func:`landing_of`, *org_name* the name of the organization, and
    *pictures* the pictures that ``form_pictures.read`` found, by id."""

    landing: Mapping[str, Any]
    org_name: str
    pictures: Mapping[str, Drawn] = dataclass_field(default_factory=dict)

    def draw(self, name: str, fields: Sequence[Mapping[str, Any]], nonce: str,
             config: Mapping[str, Any] | None, *, notice: str | None, box: str | None,
             design: Mapping[str, Any] | None, logo: form_design.Logo | None) -> bytes:
        """The page, with the arguments of ``form_page.render_form``. With no
        *config*, it is the preview: no script, no link and the button is off.
        A page over :data:`PAGE_MAX` loses its logo, and then its last picture."""
        pictures = {i: self.pictures[i] for i in picture_ids(self.landing) if i in self.pictures}
        while True:
            page = self._html(name, fields, nonce, config, notice, box, design, logo, pictures)
            if len(page) <= PAGE_MAX or (logo is None and not pictures):
                return page
            if logo is not None:
                logo = None
            else:
                pictures.popitem()

    def _html(self, name: str, fields: Sequence[Mapping[str, Any]], nonce: str,
              config: Mapping[str, Any] | None, notice: str | None, box: str | None,
              design: Mapping[str, Any] | None, logo: form_design.Logo | None,
              pictures: Mapping[str, Drawn]) -> bytes:
        # A landing page is never in the page of somebody else, so it has a ground.
        look = {k: v for k, v in (design or {}).items() if k != "background"}
        live = config is not None
        title = form_design.headline(look, name)
        parts = self.landing["parts"]
        go = look.get("button") or GO_WORD
        # The preview shows in a frame, where a link of the page leads nowhere.
        href = ' href="#form"' if live else ""
        if logo is not None:
            cls = "logo plate" if logo.plate else "logo"
            brand = f'<img class="{cls}" src="{esc(logo.src)}" alt="{esc(logo.alt)}">'
        else:
            brand = _tag("p", self.org_name, "l-org") or "<span></span>"
        first = ('<div class="l-lead">'
                 f'<h1 dir="auto">{esc(title)}</h1>{_tag("p", look.get("intro"), "intro")}'
                 f'<p class="l-act"><a class="l-cta"{href} dir="auto">{esc(go)}</a></p></div>')
        block = form_page.form_block(fields, look, live=live, notice=notice, box=box)
        # The first part stands beside the headline when it is the form, or a
        # picture that the page has.
        shot = (_figure(parts[0], pictures, "l-shot") if parts[0]["kind"] == "picture" else "")
        beside = parts[0]["kind"] == "form"
        first += shot
        body = ""
        for n, part in enumerate(parts):
            if part["kind"] == "picture":
                figure = "" if n == 0 else _figure(part, pictures)
                body += _section("l-pic", figure) if figure else ""
                continue
            if part["kind"] != "form":
                body += _DRAW[part["kind"]](part)
                continue
            card = f'<div class="l-card">{_tag("h2", part.get("title"))}{block}</div>'
            if beside and n == 0:
                first += card
            else:
                body += f'<section class="l-form"><div class="l-in">{card}</div></section>'
        top = "" if beside else f"<a{href}>{esc(go)}</a>"
        hero = "l-hero l-with l-ask" if beside else "l-hero l-with l-show" if shot else "l-hero"
        page = (
            form_page._head(title, nonce, look, preview=not live,
                            image=logo is not None or bool(pictures),
                            css=form_page.page_css(fields, look) + page_css(look),
                            tags=_meta(look))
            + f'<body class="l"><header class="l-top"><div class="l-in">{brand}{top}</div></header>'
            + f'<main><section class="{hero}"><div class="l-in">{first}</div></section>{body}</main>'
            + f'<footer class="l-foot"><div class="l-in">{_tag("p", self.org_name)}'
            + f"<p>{esc(FOOT_NOTE)}</p></div></footer>"
            + f"{form_page.script_tag(nonce, config)}</body></html>"
        )
        return page.encode("utf-8", "replace")


__all__ = [
    "FOOT_NOTE",
    "GO_WORD",
    "KINDS",
    "LANDING_MAX",
    "PARTS_MAX",
    "Landing",
    "Page",
    "landing_of",
    "landing_out",
    "page_css",
    "page_vars",
    "picture_ids",
    "put_back",
    "secret_label",
    "set_aside",
    "shown",
    "stored",
    "stored_json",
]
