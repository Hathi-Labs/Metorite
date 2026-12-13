"""The map tool of the chat: ``show_map`` (STU-MAPS MAPS-1b-i, task 6256).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1b, D1 to D3 and D5.
The tool is the one tool of the pack ``maps`` (``tool_packs.py``). Its owner is
``org-admin``, a pack-only owner, so the pack changes no hand-off. The pack is
hidden from an org off ``MAPS_ORGS`` (``tool_packs.hidden_packs``).

**What it does.** It checks the points, the regions and the basemap of a map. It
puts ONE CUSTOM event :data:`EVENT` on the run stream, and the chat draws the card
``MapToolCard.tsx`` from it with the one ``MapView``. ``chat_fold.py`` keeps the
event on the message, so the card draws again after a reload. The answer of a tool
is cut at 2,000 characters on the stream, so the points do not go in the answer.
The answer to the model holds counts and keys only.

**Where a point comes from (D1a).**

* ``source: {entity, ids}`` reads the points of CRM records through
  ``GET /crm/map/points`` (``routes/crm/map_points.py``) as the member, with
  ``crm_tools._get``, the one CRM client. Row level security holds the org of the
  session, and the CRM router holds the access rule. An id with no point, an id
  that does not exist and an id of another org give ONE count. No point comes from
  an address: MAPS-3 brings the address lookup.
* ``markers`` from the model need their numbers in the member's own words of this
  turn (``member_message`` of the run context). Else the call is refused, so the
  model cannot invent a point.

**The cap (D1b).** More than :data:`MAX_MARKERS` points is a clear refusal, never a
silent cut. The card joins near points into clusters.

**Privacy (D1c).** The tool takes no org and no member. Both come from the run
binding, through the headers of ``crm_tools``. No log line holds a coordinate, and
no coordinate goes into a URL. A shared room reads no CRM
(``crm_tools.CRM_SHARED_ROOM``).

It reads only, writes nothing and calls no outside host: ``read_only``,
``idempotent`` and ``open_world=False``. It draws a card, so it is in
``subagent_contract.DISPLAY_TOOLS``, and WhatsApp withholds it
(``whatsapp_ui.WITHHELD_TOOLS``).

Fences: ``tests/unit/test_map_tools.py``, ``tests/unit/test_map_tools_r8.py`` (R8),
``tests/unit/test_map_pack_words.py`` and ``tests/unit/test_maps_pack_dark.py``.
"""

from __future__ import annotations

import json
import re
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from acb_common import get_logger

from acb_skills.hidden_text import strip_hidden
from acb_skills.map_regions import region_name, resolve_regions
from acb_skills.tool_annotations import annotate

__all__ = [
    "BASEMAPS",
    "EVENT",
    "MAP_TOOLS",
    "MAX_MARKERS",
    "REFUSALS",
    "SOURCE_PATH",
    "show_map",
]

_log = get_logger("acb_skills.map_tools")

#: The CUSTOM event of the card. ``MapToolCard.tsx`` reads it (``MAP_CARD_EVENT``).
EVENT = "map_card"
#: The route of the points of named records (``routes/crm/map_points.py``).
SOURCE_PATH = "/crm/map/points"
#: The most points of one map. It equals ``POINTS_MAX_IDS`` of the route.
MAX_MARKERS = 200
#: The longest label of a point, and the longest title.
LABEL_CHARS = 80
TITLE_CHARS = 80
#: The most regions of one map: each state of India and each country.
MAX_REGIONS = 300
#: The two basemaps. ``outline`` draws no street and asks for no tile.
BASEMAPS = ("street", "outline")

#: The entity names that ``source`` takes, and the slug of the route for each.
ENTITIES: dict[str, str] = {
    "lead": "leads", "leads": "leads",
    "deal": "deals", "deals": "deals",
    "contact": "contacts", "contacts": "contacts",
    "company": "organizations", "companies": "organizations",
    "organization": "organizations", "organizations": "organizations",
    "account": "organizations", "accounts": "organizations",
}

#: The refusals. Each starts with ``Refused:``, so the stream marks the call as
#: refused, and each says what the model does next.
REFUSALS: dict[str, str] = {
    "nothing": ("Refused: the map has nothing to show. Give source (the ids of CRM records), "
                "markers, or regions."),
    "too_many": ("Refused: a map shows {cap} points at most, and this call asks for {count}. "
                 "Use regions, or narrow the list. Nothing was cut."),
    "bad_markers": ("Refused: markers is a JSON list of points. Each point is "
                    '{{"label": "…", "lat": 12.97, "lng": 77.59}}.'),
    "bad_point": ("Refused: point {number} has no valid lat and lng. lat is from -90 to 90, and "
                  "lng is from -180 to 180."),
    "invented": ("Refused: the member did not give the coordinates of point {number}. Never make "
                 "up a coordinate. For CRM records, pass their ids in source, and the tool reads "
                 "their points. Else ask the member for the place."),
    "bad_source": ('Refused: source is {{"entity": "leads", "ids": ["<id>", …]}}. The entity is '
                   "leads, deals, contacts or companies, and each id is the id of a CRM record."),
    "bad_regions": ('Refused: regions is a JSON object of a name and a number, such as '
                    '{{"Karnataka": 120, "Kerala": 40}}.'),
    "mixed_regions": ("Refused: regions mix states of India and countries. Show the states on one "
                      "map and the countries on another."),
    "bad_basemap": "Refused: basemap is street or outline.",
    "no_member": "Refused: it is not clear who asks here, so no CRM record was read.",
    "points_off": ("Refused: the map of the chat or the places of the CRM are not on for this "
                   "company. Say the places in a text list."),
    "points_mirror": ("Refused: this CRM is a mirror of Zoho, and the mirror holds no places yet. "
                      "Say the places in a text list."),
    "no_answer": "Refused: the CRM did not answer. Call the same tool again, one time.",
}

_NUMBER = re.compile(r"(?<![\w.])-?\d{1,3}\.\d{1,8}(?![\w.])")


def _refusal(code: str, **values: Any) -> str:
    _log.info("map_tools.refused", code=code)
    return REFUSALS[code].format(**values)


def _parsed(raw: Any, kind: type) -> Any:
    """A JSON text or a value already parsed. None when empty, ``...`` when bad."""
    if raw is None or raw == "" or raw == [] or raw == {}:
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return ...
    return raw if isinstance(raw, kind) else ...


def _clean(text: Any, most: int) -> str:
    """One line of plain text, with no hidden character, cut at *most*."""
    words = " ".join(strip_hidden(str(text or "")).split())
    return words if len(words) <= most else words[: most - 1].rstrip() + "…"


def _member_words() -> str:
    """The member's own words of this turn, from the run context (CRM-Q29). A
    delegated run takes the words of its parent, never its payload."""
    try:
        from acb_skills.write_artifact import artifact_context
    except ImportError:  # pragma: no cover - the package is always there
        return ""
    return str(artifact_context().get("member_message") or "")


def member_numbers(words: str) -> list[tuple[Decimal, int]]:
    """Each decimal number of *words* that can be a coordinate, with its count of
    decimals. A number with no decimal point is never a coordinate here."""
    out: list[tuple[Decimal, int]] = []
    for match in _NUMBER.finditer(words or ""):
        text = match.group(0)
        try:
            out.append((abs(Decimal(text)), len(text.split(".", 1)[1])))
        except InvalidOperation:  # pragma: no cover - the pattern holds a number
            continue
    return out


def grounded(value: float, numbers: list[tuple[Decimal, int]]) -> bool:
    """True when *value* is a number of the member, to the decimals that the member
    gave. The sign does not count, because "12.97 S" is -12.97."""
    try:
        v = abs(Decimal(repr(float(value))))
    except (InvalidOperation, ValueError):
        return False
    return any(abs(v - n) <= Decimal(5) * Decimal(10) ** -(d + 1) for n, d in numbers)


def _coordinate(raw: Any, low: float, high: float) -> float | None:
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if low <= value <= high and value == value else None


def _model_markers(raw: Any) -> list[dict[str, Any]] | str:
    """The points of the model, checked, or a refusal."""
    items = _parsed(raw, list)
    if items is None:
        return []
    if items is ... or not all(isinstance(p, dict) for p in items):
        return _refusal("bad_markers")
    if len(items) > MAX_MARKERS:
        return _refusal("too_many", cap=MAX_MARKERS, count=len(items))
    numbers = member_numbers(_member_words())
    out: list[dict[str, Any]] = []
    for number, point in enumerate(items, start=1):
        lat = _coordinate(point.get("lat"), -90.0, 90.0)
        lng = _coordinate(point.get("lng", point.get("lon")), -180.0, 180.0)
        if lat is None or lng is None:
            return _refusal("bad_point", number=number)
        if not (grounded(lat, numbers) and grounded(lng, numbers)):
            return _refusal("invented", number=number)
        out.append({"id": f"m{number}", "lat": lat, "lng": lng,
                    "label": _clean(point.get("label") or point.get("name"), LABEL_CHARS)})
    return out


def _source_ask(raw: Any) -> tuple[str, list[str]] | str | None:
    """``(slug, ids)`` of ``source``, None for no source, or a refusal."""
    ask = _parsed(raw, dict)
    if ask is None:
        return None
    if ask is ... or set(ask) - {"entity", "ids"}:
        return _refusal("bad_source")
    slug = ENTITIES.get(str(ask.get("entity") or "").strip().lower())
    ids = ask.get("ids")
    if isinstance(ids, str):
        ids = [part for part in ids.split(",") if part.strip()]
    if slug is None or not isinstance(ids, list) or not ids:
        return _refusal("bad_source")
    clean: list[str] = []
    for item in ids:
        value = str(item or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", value):
            return _refusal("bad_source")
        if value not in clean:
            clean.append(value)
    if len(clean) > MAX_MARKERS:
        return _refusal("too_many", cap=MAX_MARKERS, count=len(clean))
    return slug, clean


async def _read_source(slug: str, ids: list[str]) -> tuple[list[dict[str, Any]], int] | str:
    """The points of the records *ids*, as the member, or a refusal. The org and
    the member come from the run binding (``crm_tools._headers``)."""
    from acb_common.tool_refusals import GatewayRefusal

    from acb_skills import crm_tools

    try:
        body = await crm_tools._get(SOURCE_PATH, {"entity": slug, "ids": ",".join(ids)})
    except crm_tools._Refused as exc:
        _log.info("map_tools.refused", code="crm_refused")
        return f"Refused: {exc}"
    except GatewayRefusal as exc:
        if exc.status == 404 and getattr(exc, "code", None) == "map_points_mirror":
            return _refusal("points_mirror")
        if exc.status == 404:
            return _refusal("points_off")
        _log.info("map_tools.refused", code="crm_failed", status=exc.status)
        return _refusal("no_answer")
    except (httpx.HTTPError, TimeoutError):
        # Fix round 2 (P3): the gateway is down or slow. ``crm_tools`` catches the same pair.
        _log.info("map_tools.refused", code="crm_unreachable")
        return _refusal("no_answer")
    except RuntimeError:
        return _refusal("no_member")
    if not isinstance(body, dict):
        return _refusal("no_answer")
    markers: list[dict[str, Any]] = []
    for row in body.get("points") or ():
        if not isinstance(row, dict):
            continue
        lat = _coordinate(row.get("lat"), -90.0, 90.0)
        lng = _coordinate(row.get("lng"), -180.0, 180.0)
        record = str(row.get("id") or "")
        if lat is None or lng is None or record not in ids:
            continue
        marker: dict[str, Any] = {
            "id": record, "lat": lat, "lng": lng, "label": _clean(row.get("name"), LABEL_CHARS),
            "approximate": row.get("precision") != "pin",
            "props": {"kind": str(row.get("kind") or ""), "owner": str(row.get("owner") or "")},
        }
        # The stage of a lead or a deal: the card gives the pin the hue of its stage, as the
        # Map layout of the CRM does (``stageHue``).
        if row.get("status_id"):
            marker["stage"] = {"color": _clean(row.get("status_color"), 40),
                               "name": _clean(row.get("status_name"), LABEL_CHARS)}
        markers.append(marker)
    return markers, len(ids) - len(markers)


def _regions(raw: Any) -> tuple[dict[str, float], list[str]] | str:
    """The regions by key, and the words of each name that was left out.

    A bare code that is both a state of India and a country (``MH``, ``TN``) takes the
    kind of the other names of the map (``map_regions.resolve_regions``). The CRM
    stores the bare code of a state. A map of states and countries together is
    refused."""
    values = _parsed(raw, dict)
    if values is None:
        return {}, []
    if values is ...:
        return _refusal("bad_regions")
    if len(values) > MAX_REGIONS:
        return _refusal("bad_regions")
    keys, mixed = resolve_regions([str(name) for name in values])
    if mixed:
        return _refusal("mixed_regions")
    out: dict[str, float] = {}
    left: list[str] = []
    for name, value in values.items():
        shown = _clean(name, 40)
        key = keys.get(str(name))
        number = None if isinstance(value, bool) else value
        try:
            number = float(number)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            number = None
        if key is None:
            left.append(f"«{shown}» (not a state of India or a country)")
        elif number is None or number != number or number in (float("inf"), float("-inf")):
            left.append(f"«{shown}» (the value is not a number)")
        else:
            out[key] = out.get(key, 0.0) + number
    return out, left


#: The most names of filled regions that the answer lists.
_FILLED_NAMES = 40


def _named(label: str, keys: list[str]) -> str:
    """One line of the answer that names the regions *keys*, at most ``_FILLED_NAMES``."""
    names = [region_name(key) for key in keys]
    shown = ", ".join(names[:_FILLED_NAMES])
    more = len(names) - _FILLED_NAMES
    return f"- {label}: {shown}" + (f", and {more} more." if more > 0 else ".")


def _filled_lines(region_values: dict[str, float]) -> list[str]:
    """The names of the filled regions, so the model sees which region each name became.

    Fix round 2 (P2-3): the map fills a region only for a value above 0 (``regionLayers``
    of the web app). So a region of 0 or less is "not filled", never "filled"."""
    filled = [key for key, value in region_values.items() if value > 0]
    empty = [key for key, value in region_values.items() if value <= 0]
    lines = [f"- Regions filled: {len(filled)}."]
    if filled:
        lines.append(_named("Filled", filled))
    if empty:
        lines.append(_named("Not filled, the value is 0 or less", empty))
    return lines


def _emit(card: dict[str, Any]) -> bool:
    """Put the card on the run stream. False when this run has no stream."""
    try:
        from orchestrator.executor import resolve_run_queue

        from acb_skills.write_artifact import artifact_context

        queue = resolve_run_queue(artifact_context().get("session_id"))
    except Exception:  # no platform in this process: no card
        return False
    if queue is None:
        return False
    queue.put_nowait({"type": "CUSTOM", "name": EVENT, "value": card})
    return True


@annotate(read_only=True, destructive=False, idempotent=True, open_world=False)
async def show_map(markers: str = "", title: str = "", basemap: str = "", regions: str = "",
                   source: str = "") -> str:
    """Show a map card in the chat: points, or regions filled by a value.

    Call it when the member asks where things are: sites, customers by place, a
    region, a map. A question with no place gets no map.

    - source: CRM records whose points the map shows, as JSON
      {"entity": "leads", "ids": ["<id>", ...]}. The entity is leads, deals,
      contacts or companies. Get the ids from a CRM read first. Never make up a
      coordinate: the tool reads the points.
    - markers: points that the member gave in words, as a JSON list
      [{"label": "Pune office", "lat": 18.52, "lng": 73.86}]. Their numbers must
      be in the member's message.
    - regions: figures by region, as JSON {"Karnataka": 120, "Kerala": 40}. A name
      is a state of India or a country. Do not mix states and countries.
    - basemap: "street" for points, "outline" for figures by region. Empty picks
      outline for regions with no point, else street.
    - title: a short title of the card.

    At most 200 points. Past that, use regions or narrow the list.
    """
    picked = str(basemap or "").strip().lower()
    if picked and picked not in BASEMAPS:
        return _refusal("bad_basemap")
    own = _model_markers(markers)
    if isinstance(own, str):
        return own
    ask = _source_ask(source)
    if isinstance(ask, str):
        return ask
    filled = _regions(regions)
    if isinstance(filled, str):
        return filled
    region_values, left = filled
    if not own and ask is None and not region_values:
        if left:
            return (_refusal("nothing") + " These regions were left out: "
                    + ", ".join(left) + ".")
        return _refusal("nothing")
    if ask is not None and len(own) + len(ask[1]) > MAX_MARKERS:
        return _refusal("too_many", cap=MAX_MARKERS, count=len(own) + len(ask[1]))
    entity = ""
    read: list[dict[str, Any]] = []
    missing = 0
    if ask is not None:
        got = await _read_source(*ask)
        if isinstance(got, str):
            return got
        read, missing = got
        entity = ask[0]
    points = [*own, *read]
    chosen = picked or ("outline" if region_values and not points else "street")
    card = {
        "id": uuid.uuid4().hex,
        "title": _clean(title, TITLE_CHARS),
        "basemap": chosen,
        "markers": points,
        "regions": region_values,
        "region_names": {key: region_name(key) for key in region_values},
        "entity": entity,
        "not_on_map": missing,
        # Fix round 2 (P2-4): the card tells the member, not only the model, that a name was left out.
        "left_out": len(left),
    }
    shown = _emit(card)
    _log.info("map_tools.shown", points=len(points), regions=len(region_values),
              not_on_map=missing, left_out=len(left), basemap=chosen, card=shown,
              source=entity or "none")
    lines = [
        "Map shown in the chat." if shown else
        "No map card can show in this chat. Say the places in a text list.",
        f"- Basemap: {chosen}.",
        f"- Points: {len(points)}"
        + (f" ({len(read)} of {len(ask[1])} CRM records)" if ask is not None else "") + ".",
    ]
    if missing:
        lines.append(
            f"- Not on the map: {missing} of {len(ask[1]) if ask else missing} records have no "
            "point, or were not found. The tool finds no point from an address.")
    if region_values:
        lines.extend(_filled_lines(region_values))
    if left:
        lines.append("- Left out: " + ", ".join(left) + ".")
    lines.append("Say in one line what the map shows. Never list the coordinates.")
    return "\n".join(lines)


#: The tools of the pack ``maps``. ``agent-org-admin`` registers them.
MAP_TOOLS = [show_map]
