"""The look rubric of an app, as a pure function (LOOK-4a, ``specs/studio_layouts.md`` section 11.6).

``check_look`` reads a manifest (a dict) and a layout report from the browser. It gives one
verdict for each of the eight checks. It does no I/O, reads no env var and calls no model.
Checks 1, 4 and 7 read the manifest. Checks 2, 3, 5 and 6 read the report. Check 8 and the
image half of check 7 need a person or a vision model, so they are ``not_measured`` here.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from acb_common.studio_manifest import NAV_ICONS

Audience = Literal["field", "manager", "clerk", "pipeline", "requests", "record"]
Status = Literal["pass", "fail", "not_measured"]

#: The cap of the rubric (check 3). It equals the `kpis` cap of the `app_home` preset.
MAX_STAT_TILES = 4
#: Check 4 allows one main action and one other action on a page.
MAX_PAGE_ACTIONS = 2
#: An empty state has one sentence and one next action (check 6).
EMPTY_SENTENCES = 1
EMPTY_ACTIONS = 1

CHECK_NAMES: dict[int, str] = {
    1: "first screen is not a bare table",
    2: "first thing to read is a sentence or a number",
    3: "at most 4 numbers, each with a label",
    4: "At most 2 actions on a page",
    5: "no overflow at 390 px",
    6: "each empty state has one sentence and one action",
    7: "icons come from the icon list",
    8: "sample data looks real",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FirstElement(_Strict):
    kind: Literal["text", "number", "table", "other"]
    text: str | None = None


class EmptyState(_Strict):
    view_id: str
    sentences: int = Field(ge=0)
    actions: int = Field(ge=0)


class ViewportReport(_Strict):
    #: Text runs that sit outside the box of their parent.
    overflow_nodes: int = Field(ge=0)
    scroll_x: bool
    #: The page scrolls sideways and the scroller is not a table strip.
    scroll_x_outside_table: bool
    stat_tiles: int = Field(ge=0)
    first_element: FirstElement
    #: The browser opened the empty state of each view on the page. Check 6 reads the list
    #: only when this is true. An empty list with no probe is not a pass.
    empty_states_probed: bool
    empty_states: list[EmptyState] = Field(default_factory=list)


class LayoutReport(_Strict):
    mobile_390: ViewportReport
    desktop: ViewportReport


class CheckResult(_Strict):
    n: int = Field(ge=1, le=8)
    name: str
    status: Status
    evidence: str
    #: One plain sentence for a failed check. Empty for any other status.
    fix: str = ""


class LookVerdict(_Strict):
    checks: list[CheckResult]
    failed: list[int]


def _res(n: int, status: Status, evidence: str, fix: str = "") -> CheckResult:
    return CheckResult(n=n, name=CHECK_NAMES[n], status=status, evidence=evidence,
                       fix=fix if status == "fail" else "")


def _dicts(v: Any) -> list[dict[str, Any]]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _views_by_id(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(v.get("id")): v for v in _dicts(manifest.get("views"))}


def _page_view_ids(page: dict[str, Any]) -> list[str]:
    """The view ids of a page, in reading order."""
    ids: list[str] = []
    regions = page.get("regions")
    if isinstance(regions, dict):
        for lst in regions.values():
            ids += [str(x) for x in lst] if isinstance(lst, list) else []
    cells = list(_dicts(page.get("cells")))
    for tab in _dicts(page.get("tabs")):
        cells += _dicts(tab.get("cells"))
    for sec in _dicts(page.get("sections")):
        cells += _dicts(sec.get("cells"))
    ids += [str(c.get("view")) for c in cells]
    side = page.get("side")
    if isinstance(side, dict) and side.get("view"):
        ids.append(str(side["view"]))
    return ids


def _pages(manifest: dict[str, Any]) -> list[list[dict[str, Any]]]:
    """Each page as the list of its view dicts. An app with no page is one page of all views."""
    views = _views_by_id(manifest)
    pages = _dicts(manifest.get("pages"))
    if not pages:
        return [list(views.values())] if views else []
    return [[views[i] for i in _page_view_ids(p) if i in views] for p in pages]


def landing_page(manifest: dict[str, Any]) -> dict[str, Any] | None:
    """The page that the app opens on (task 6781): the page of the first menu row that
    names a page, else the first page. None with no page. The frame uses the same rule
    (``lib/studio/railModel.ts`` ``landingPage``), and it also skips a page that the member
    cannot read."""
    pages = _dicts(manifest.get("pages"))
    by_id = {p["id"]: p for p in reversed(pages) if isinstance(p.get("id"), str)}
    for section in _dicts(manifest.get("nav")):
        for row in _dicts(section.get("rows")):
            page = row.get("page")
            if isinstance(page, str) and page in by_id:
                return by_id[page]
    return pages[0] if pages else None


def _first_page(manifest: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The views of the page that the app opens on. With no page, each view."""
    views = _views_by_id(manifest)
    target = landing_page(manifest)
    if target is None:
        return list(views.values()) if views else None
    return [views[i] for i in _page_view_ids(target) if i in views]


def _check1(manifest: dict[str, Any], audience: Audience | None) -> CheckResult:
    first = _first_page(manifest)
    if not first:
        return _res(1, "fail", "The first page has no view.",
                    "Add a page that opens on a sentence, a number or a board, before any table.")
    bare = all(v.get("block") == "table" for v in first)
    if not bare:
        return _res(1, "pass", "The first page holds more than a table.")
    if audience == "clerk":
        return _res(1, "pass", "The first page is a bare table and the audience is a clerk.")
    return _res(1, "fail", "The first page holds only table views.",
                "Put a stat strip, a board or a Home page before the table.")


def _viewports(report: LayoutReport) -> list[tuple[str, ViewportReport]]:
    return [("mobile_390", report.mobile_390), ("desktop", report.desktop)]


def _check2(report: LayoutReport) -> CheckResult:
    bad: list[str] = []
    for name, vp in _viewports(report):
        fe = vp.first_element
        if fe.kind not in ("text", "number") or (fe.kind == "text" and not (fe.text or "").strip()):
            bad.append(f"{name}: first element is {fe.kind}")
    if bad:
        return _res(2, "fail", "; ".join(bad),
                    "Start the first page with one sentence or one number for the member.")
    return _res(2, "pass", "Both viewports open on a sentence or a number.")


def _check3(manifest: dict[str, Any], report: LayoutReport) -> CheckResult:
    over = [f"{n}: {vp.stat_tiles} tiles" for n, vp in _viewports(report)
            if vp.stat_tiles > MAX_STAT_TILES]
    first = _first_page(manifest) or []
    blank = [str(v.get("id")) for v in first
             if v.get("block") == "stat" and not str(v.get("title") or "").strip()]
    if over or blank:
        ev = "; ".join(over + ([f"stat views with no label: {', '.join(blank)}"] if blank else []))
        return _res(3, "fail", ev,
                    "Show at most 4 numbers on the first page, and give each one a label.")
    return _res(3, "pass", f"At most {MAX_STAT_TILES} tiles, and each tile has a label.")


def _page_actions(views: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for v in views:
        ids = [str(a) for a in v.get("actions") or []]
        if v.get("block") == "form" and v.get("submit"):
            ids.append(str(v["submit"]))
        seen += [a for a in ids if a not in seen]
    return seen


def _check4(manifest: dict[str, Any]) -> CheckResult:
    crowded = [i for i, p in enumerate(_pages(manifest), 1)
               if len(_page_actions(p)) > MAX_PAGE_ACTIONS]
    if crowded:
        return _res(4, "fail", f"Pages with more than {MAX_PAGE_ACTIONS} actions: {crowded}. The main action and its place are not measured from the manifest.",
                    "Keep one main action on each page and move the others into a row menu.")
    return _res(4, "pass", f"No page lists more than {MAX_PAGE_ACTIONS} actions. "
                "The main action and its place are not measured from the manifest.")


def _check5(report: LayoutReport) -> CheckResult:
    m = report.mobile_390
    if m.overflow_nodes or m.scroll_x_outside_table:
        return _res(5, "fail",
                    f"mobile_390: {m.overflow_nodes} overflow nodes, "
                    f"sideways scroll outside a table: {m.scroll_x_outside_table}.",
                    "Shorten the labels and titles so that no text leaves its box at 390 px.")
    return _res(5, "pass", "No text overflow and no sideways scroll outside a table at 390 px.")


def _check6(report: LayoutReport) -> CheckResult:
    unprobed = [n for n, vp in _viewports(report) if not vp.empty_states_probed]
    if unprobed:
        return _nm(6, f"The browser did not open the empty states at: {', '.join(unprobed)}.")
    bad = [f"{n}:{e.view_id}" for n, vp in _viewports(report) for e in vp.empty_states
           if e.sentences != EMPTY_SENTENCES or e.actions != EMPTY_ACTIONS]
    if bad:
        return _res(6, "fail", f"Empty states off the rule: {', '.join(bad)}.",
                    "Give each empty state one sentence and one next action.")
    return _res(6, "pass", "Each empty state in the report has one sentence and one action.")


def _icons(manifest: dict[str, Any]) -> list[str]:
    found = [str(v["icon"]) for v in _dicts(manifest.get("views")) if v.get("icon") is not None]
    for sec in _dicts(manifest.get("nav")):
        found += [str(r["icon"]) for r in _dicts(sec.get("rows")) if r.get("icon") is not None]
    return found


def _check7(manifest: dict[str, Any]) -> CheckResult:
    bad = sorted({i for i in _icons(manifest) if i not in NAV_ICONS})
    if bad:
        return _res(7, "fail", f"Icons outside the icon list: {', '.join(bad)}.",
                    "Use only names from the icon list for each view and each rail row.")
    return _res(7, "pass", "Each icon is in the icon list. The image half is not measured.")


def _nm(n: int, why: str) -> CheckResult:
    return _res(n, "not_measured", why)


def check_look(
    manifest: dict[str, Any],
    report: LayoutReport | None,
    audience: Audience | None = None,
) -> LookVerdict:
    """Run the eight checks. A missing report leaves checks 2, 3, 5 and 6 not measured."""
    none = "No layout report was given."
    checks = [
        _check1(manifest, audience),
        _check2(report) if report else _nm(2, none),
        _check3(manifest, report) if report else _nm(3, none),
        _check4(manifest),
        _check5(report) if report else _nm(5, none),
        _check6(report) if report else _nm(6, none),
        _check7(manifest),
        _nm(8, "Real-looking sample data needs a person or a vision check."),
    ]
    return LookVerdict(checks=checks, failed=[c.n for c in checks if c.status == "fail"])
