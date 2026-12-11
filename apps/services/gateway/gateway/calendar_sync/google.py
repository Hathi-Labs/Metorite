"""The Google Calendar provider (WS-CAL CE-10a, CE-13).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1 and §8.2.

Metorite owns ONE Google OAuth client (D-EM-5). Mail, Drive and the calendar
use it. The route reads the client id and secret and passes them in as an
:class:`OAuthClientConfig`. This module reads no settings.

Rules that bind this module:

* **Two calendar scopes.** ``calendar.readonly`` reads the events.
  ``calendar.app.created`` lets Metorite make its own "Metorite" calendar
  (CE-13) and write only inside calendars that it made. Metorite never writes
  to the calendars of the member.
* **Incremental consent (D215 point 1).** The consent URL sends
  ``include_granted_scopes=true``, so the calendar grant adds to the Gmail
  grant of the same account. The grant may then list other scopes. The check
  needs the read scope and a refresh token.
* **One redirect URI (D215 point 2).** The flow reuses the mail redirect URI
  ``<workbench>/api/email/oauth/gmail/callback``. The mail callback hands a
  calendar state over to ``routes/tasks/calendar_connections.finish_consent``.
* **The primary calendar only** (audit G4).
* **A sync token cannot go with a time window** (audit G3). The first read
  lists the window (30 days back, 180 ahead) with ``timeMin`` and ``timeMax``.
  The next reads send the ``syncToken`` alone. A 410 means the token is dead,
  and the engine lists the window again.
* **No revoke.** A revoke ends the WHOLE Google grant, the Gmail grant of the
  same account included. A disconnect here deletes the token and revokes
  nothing; the member may remove the app in the Google account page.
* **Instances.** ``singleEvents=true`` gives each instance of a series its
  own event, with ``recurringEventId`` set.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from acb_common.ical import norm_uid, recurrence_id_date, recurrence_id_timed
from acb_common.invite import address

from gateway.calendar_sync.http import CalendarHttp, Http, log_forbidden
from gateway.calendar_sync.provider import (
    FIELDS_PROPERTY,
    FULL_PROPERTY,
    METORITE_CALENDAR_NAME,
    AccountIdentity,
    CalendarInfo,
    CursorExpired,
    NeedsReconnect,
    OutEvent,
    OutMeeting,
    OutResult,
    ProviderError,
    RateLimited,
    RemoteEvent,
    SyncResult,
    Window,
    sent_notes,
    sent_place,
)
from gateway.crm_sources.base import OAuthClientConfig, SourceCredential
from gateway.kb_sources.google_drive import auth as google_auth

PROVIDER = "google_calendar"
SOURCE = "google"

SCOPE_READ = "https://www.googleapis.com/auth/calendar.readonly"
SCOPE_APP = "https://www.googleapis.com/auth/calendar.app.created"
SCOPES: tuple[str, ...] = ("openid", "email", SCOPE_READ, SCOPE_APP)
#: MEET-1 (§8.5 rule 8). Write events to the calendars that the member OWNS,
#: so a meeting goes out of the member's own calendar and not "Metorite". The
#: connect asks it only for an org that ``CALENDAR_SEND_INVITES_ORGS`` names.
SCOPE_SEND = "https://www.googleapis.com/auth/calendar.events.owned"
#: Any of these lets Metorite write a meeting to the primary calendar. The
#: two wider ones come from another app of the same Google client.
SEND_SCOPES: frozenset[str] = frozenset({
    SCOPE_SEND,
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar",
})

#: The scopes a calendar grant is expected to carry. The check refuses a grant
#: only for a missing read scope or refresh token (D215 point 1 allows more).
ALLOWED_SCOPES: frozenset[str] = frozenset({
    SCOPE_READ, SCOPE_APP, SCOPE_SEND, "openid", "email", "profile",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
})

HOSTS: frozenset[str] = frozenset({
    "accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"})

API = "https://www.googleapis.com/calendar/v3"
PAGE_SIZE = 100
#: The guard reads at most 64 KiB of an answer. A page that was cut is asked
#: again with half the events, down to this size, and then the read fails. A
#: cut page is NEVER used: it would look like an empty feed and the writer
#: would prune every row of the connection.
MIN_PAGE_SIZE = 10
#: Only the fields the mapper reads, so a page is small.
EVENT_FIELDS = (
    "nextPageToken,nextSyncToken,items(id,etag,updated,status,htmlLink,summary,"
    "description,location,start,end,transparency,eventType,recurringEventId,iCalUID,organizer(email),"
    "originalStartTime,hangoutLink,conferenceData/entryPoints(entryPointType,uri),"
    "attendeesOmitted,attendees(email,self,organizer,resource,responseStatus),"
    "extendedProperties/private)")
#: A safety stop: 100 pages of up to 100 events in one read.
MAX_PAGES = 100

#: Event types the calendar does not show as a time of the member.
_SKIP_TYPES = frozenset({"workingLocation"})


class _FormShim:
    """``google_auth`` posts with ``http.post(url, form=)``. The door names it
    ``post_form``, so this shim lends the one call."""

    def __init__(self, http: Http) -> None:
        self._http = http

    async def post(self, url: str, *, form: Mapping[str, str], headers: Any = None) -> Any:
        return await self._http.post_form(url, form=form, headers=headers)


def can_send(scopes: Any) -> bool:
    """True when a grant may write a meeting to the member's own calendar."""
    return bool(SEND_SCOPES & {str(x) for x in (scopes or ())})


def grant_refusal(cred: SourceCredential) -> str | None:
    """The bounce reason when a grant cannot serve the calendar, else ``None``."""
    granted = set(cred.scopes)
    if SCOPE_READ not in granted:
        return "scope_missing"
    if not cred.refresh_token:
        return "no_refresh_token"
    return None


# ── Mapping ─────────────────────────────────────────────────────────────────

_RSVP = {"needsAction": "needs_action", "accepted": "accepted",
         "tentative": "tentative", "declined": "declined"}


def _my_rsvp(item: Mapping[str, Any]) -> str | None:
    """The answer of the connected account, from its own attendee row."""
    for who in item.get("attendees") or ():
        if isinstance(who, Mapping) and who.get("self") is True:
            return _RSVP.get(str(who.get("responseStatus")))
    return None


def _guests(item: Mapping[str, Any]) -> tuple[str, ...] | None:
    """MEET-3. The guest addresses, or ``None`` when Google cut the list
    (``attendeesOmitted``, the ``maxAttendees`` of the sync)."""
    if item.get("attendeesOmitted") is True:
        return None
    out: list[str] = []
    for who in item.get("attendees") or ():
        if not isinstance(who, Mapping) or who.get("self") is True:
            continue
        if who.get("organizer") is True or who.get("resource") is True:
            continue
        email = address(who.get("email"))
        if email and email not in out:
            out.append(email)
    return tuple(out)


def _fields_hash(item: Mapping[str, Any], name: str = FIELDS_PROPERTY) -> str | None:
    props = item.get("extendedProperties")
    private = props.get("private") if isinstance(props, Mapping) else None
    value = private.get(name) if isinstance(private, Mapping) else None
    return _text(value, 200)


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def _conference(item: Mapping[str, Any]) -> str | None:
    link = _text(item.get("hangoutLink"), 2000)
    if link:
        return link
    data = item.get("conferenceData")
    if isinstance(data, Mapping):
        for entry in data.get("entryPoints") or ():
            if isinstance(entry, Mapping) and entry.get("entryPointType") == "video":
                return _text(entry.get("uri"), 2000)
    return None


def _updated(value: Any) -> datetime | None:
    try:
        return _utc(str(value)) if value else None
    except (ValueError, TypeError):
        return None


def map_event(item: Mapping[str, Any]) -> RemoteEvent | None:
    """One Google event as a :class:`RemoteEvent`, or ``None`` to skip it.

    A cancelled event with no times (the short form of a change feed) comes
    back ``deleted``. A cancelled event that still has times keeps
    ``status='cancelled'``.
    """
    ext_id = _text(item.get("id"), 1024)
    if not ext_id or item.get("eventType") in _SKIP_TYPES:
        return None
    start, end = item.get("start"), item.get("end")
    cancelled = item.get("status") == "cancelled"
    if not isinstance(start, Mapping) or not isinstance(end, Mapping):
        return RemoteEvent(external_id=ext_id, deleted=True) if cancelled else None
    common: dict[str, Any] = dict(
        external_id=ext_id,
        etag=_text(item.get("etag"), 200),
        url=_text(item.get("htmlLink"), 2000),
        title=str(item.get("summary") or ""),
        notes=_text(item.get("description"), 20000),
        location=_text(item.get("location"), 1000),
        busy=item.get("transparency") != "transparent",
        status=("cancelled" if cancelled
                else "tentative" if item.get("status") == "tentative" else "confirmed"),
        conference_url=_conference(item),
        external_series_id=_text(item.get("recurringEventId"), 1024),
        updated=_updated(item.get("updated")),
        ical_uid=norm_uid(item.get("iCalUID")),
        organizer_email=address((item.get("organizer") or {}).get("email")
                                if isinstance(item.get("organizer"), Mapping) else None),
        my_rsvp=_my_rsvp(item),
        guests=_guests(item),
        fields_hash=_fields_hash(item),
        full_hash=_fields_hash(item, FULL_PROPERTY),
    )
    original = item.get("originalStartTime")
    instance = common["external_series_id"] is not None
    try:
        if "date" in start:
            first = date.fromisoformat(str(start["date"]))
            last = date.fromisoformat(str(end.get("date") or start["date"]))
            if last <= first:
                last = first + timedelta(days=1)
            if isinstance(original, Mapping) and "date" in original:
                common["original_start_date"] = date.fromisoformat(str(original["date"]))
                if instance:
                    common["recurrence_id"] = recurrence_id_date(common["original_start_date"])
            return RemoteEvent(start_date=first, end_date=last, **common)
        begins = _utc(str(start["dateTime"]))
        ends = _utc(str(end["dateTime"]))
        if ends < begins:
            ends = begins
        if isinstance(original, Mapping) and "dateTime" in original:
            common["original_start"] = _utc(str(original["dateTime"]))
            if instance:
                common["recurrence_id"] = recurrence_id_timed(common["original_start"])
        return RemoteEvent(starts_at=begins, ends_at=ends,
                           tz=_text(start.get("timeZone"), 100), **common)
    except (KeyError, ValueError, TypeError):
        return None  # a malformed time never fails the batch


def _out_body(event: OutEvent) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": event.title,
        "transparency": "opaque" if event.busy else "transparent",
    }
    if event.revive:
        # Google keeps the id of a deleted event as a CANCELLED event. A create
        # that reuses our client id adopts it by PATCH, and only this revives it.
        body["status"] = "confirmed"
    if event.notes:
        body["description"] = event.notes
    if event.location:
        body["location"] = event.location
    if event.task_url:
        body["source"] = {"title": METORITE_CALENDAR_NAME, "url": event.task_url}
    if event.start_date and event.end_date:
        body["start"] = {"date": event.start_date.isoformat()}
        body["end"] = {"date": event.end_date.isoformat()}
    elif event.starts_at and event.ends_at:
        zone = {"timeZone": event.tz} if event.tz else {}
        body["start"] = {"dateTime": event.starts_at.astimezone(UTC).isoformat(), **zone}
        body["end"] = {"dateTime": event.ends_at.astimezone(UTC).isoformat(), **zone}
    else:
        raise ValueError("an out event has a time")
    return body


#: MEET-1. A meeting goes to the member's own main calendar.
MEETING_CALENDAR = "primary"


def _meeting_body(meeting: OutMeeting) -> dict[str, Any]:
    """The Google body of a meeting. The member's own link goes into the
    place and the notes, because Google has no field for a link of another
    service."""
    body = _meeting_fields(meeting)
    body["id"] = meeting.client_id
    if meeting.call == "meet":
        body["conferenceData"] = {"createRequest": {
            "requestId": meeting.client_id,
            "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
    return body


def _meeting_fields(meeting: OutMeeting) -> dict[str, Any]:
    """The fields of a meeting that a create and an update both send: the
    title, the time, the place, the notes, the guests and the hash (MEET-3).
    An update sends the whole guest list, so a removed guest goes."""
    body = _out_body(OutEvent(
        title=meeting.title, notes=sent_notes(meeting), location=sent_place(meeting),
        starts_at=meeting.starts_at, ends_at=meeting.ends_at,
        start_date=meeting.start_date, end_date=meeting.end_date, tz=meeting.tz,
        busy=meeting.busy))
    body["attendees"] = [
        {"email": g.email, **({"displayName": g.name} if g.name else {})}
        for g in meeting.guests]
    private = {k: v for k, v in ((FIELDS_PROPERTY, meeting.fields_hash),
                                 (FULL_PROPERTY, meeting.full_hash)) if v}
    if private:
        body["extendedProperties"] = {"private": private}
    return body


def _meeting_result(answer: Any, wants_call: bool) -> OutResult:
    if not isinstance(answer, Mapping) or not answer.get("id"):
        raise ProviderError("no_event_id")
    link = _conference(answer)
    status = ""
    data = answer.get("conferenceData")
    if isinstance(data, Mapping):
        req = data.get("createRequest")
        if isinstance(req, Mapping) and isinstance(req.get("status"), Mapping):
            status = str(req["status"].get("statusCode") or "")
    return OutResult(
        external_id=str(answer["id"]), etag=_text(answer.get("etag"), 200),
        url=_text(answer.get("htmlLink"), 2000), conference_url=link,
        call_pending=wants_call and link is None and status == "pending",
        event=map_event(answer))


# ── The provider ────────────────────────────────────────────────────────────


class GoogleCalendar:
    provider = PROVIDER
    #: The client id of an insert IS the event id, so the writer may adopt or
    #: delete an event by it (a create whose answer was lost).
    client_id_is_event_id = True
    source = SOURCE

    def __init__(self, client: OAuthClientConfig, http: Http | None = None) -> None:
        self._client = client
        self._http: Http = http or CalendarHttp(HOSTS)

    # OAuth

    def consent_url(
        self, *, state: str, login_hint: str | None = None, send: bool = False,
    ) -> str:
        """The consent URL. *send* adds ``calendar.events.owned`` (MEET-1). The
        route passes it only for an org that the send flag names."""
        params = {
            "client_id": self._client.client_id,
            "redirect_uri": self._client.redirect_uri,
            "response_type": "code",
            "scope": " ".join((*SCOPES, SCOPE_SEND) if send else SCOPES),
            "access_type": "offline",
            # consent: a new refresh token on each consent. With no hint, the
            # member chooses the account (CE-10i-3).
            "prompt": "consent" if login_hint else "consent select_account",
            "include_granted_scopes": "true",
            "state": state,
        }
        if login_hint:
            params["login_hint"] = login_hint
        return f"{google_auth.CONSENT_URL}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> SourceCredential:
        cred = await google_auth.exchange_code(
            self._client, _FormShim(self._http), code=code)  # type: ignore[arg-type]
        refusal = grant_refusal(cred)
        if refusal is not None:
            raise ProviderError(refusal)
        return cred

    def needs_refresh(self, cred: SourceCredential, now: datetime) -> bool:
        return google_auth.needs_refresh(cred, now)

    async def refresh(self, cred: SourceCredential) -> SourceCredential:
        return await google_auth.refresh(self._client, _FormShim(self._http), cred)  # type: ignore[arg-type]

    async def revoke(self, cred: SourceCredential) -> bool:
        """Never revokes (module doc). Always ``False``."""
        return False

    # Reads

    async def _call(
        self, cred: SourceCredential, method: str, path: str, *,
        params: Mapping[str, str] | None = None, body: Any = None,
        if_match: str | None = None,
    ) -> Any:
        headers = {"Authorization": f"Bearer {cred.access_token}"}
        if if_match:
            headers["If-Match"] = if_match
        url = f"{API}/{path}"
        if method == "GET":
            answer = await self._http.get(url, params=params, headers=headers)
        else:
            if params:
                url = f"{url}?{urlencode(dict(params))}"
            answer = await self._http.send_json(method, url, body=body, headers=headers)
        status = answer.status_code
        if 200 <= status < 300:
            if answer.truncated:
                raise PageTooLarge("the answer was cut by the size cap")
            body_json = answer.json()
            if answer.body and not isinstance(body_json, Mapping):
                raise ProviderError("bad_answer")
            return body_json
        reason = _reason(answer.json())
        if status == 410:
            raise CursorExpired("The Google sync token is dead")
        if status == 401:
            raise NeedsReconnect("Google refused the access token")
        if status == 429 or (status == 403 and reason in _RATE_REASONS):
            exc = RateLimited("Google limited the calendar call", tries=1)
            exc.code = "rate_limited"
            raise exc
        if status == 404:
            raise ProviderError("not_found")
        if status == 409:
            raise ProviderError("exists")
        if status == 412:
            # MEET-3: only a request with If-Match gets it. The event changed.
            raise ProviderError("conflict")
        if status == 403:
            # Task 5844. Each 403 logs its reason word, and an API that is
            # switched off in OUR Google project is not the member's fault.
            off = bool(_reasons(answer.json()) & _SERVICE_OFF)
            log_forbidden(PROVIDER, reason, path, service_off=off)
            raise ProviderError("service_off" if off else "forbidden")
        raise ProviderError("server_error" if status >= 500 else "bad_request")

    async def account_identity(self, cred: SourceCredential) -> AccountIdentity:
        body = await self._call(cred, "GET", "calendars/primary")
        email = str(body.get("id") or "").strip().lower() if isinstance(body, Mapping) else ""
        if not email:
            raise ProviderError("account_unreadable")
        return AccountIdentity(email=email[:320], account_id=email[:200])

    async def list_calendars(self, cred: SourceCredential) -> list[CalendarInfo]:
        out: list[CalendarInfo] = []
        token = ""
        for _ in range(MAX_PAGES):
            # showHidden: a "Metorite" calendar the member hid must still be found
            # by name on a reconnect, or a second one is made.
            params = {"maxResults": "250", "showHidden": "true",
                      **({"pageToken": token} if token else {})}
            body = await self._call(cred, "GET", "users/me/calendarList", params=params)
            for item in body.get("items") or ():
                if isinstance(item, Mapping) and item.get("id"):
                    out.append(CalendarInfo(
                        id=str(item["id"]), name=str(item.get("summary") or ""),
                        primary=bool(item.get("primary")),
                        writable=item.get("accessRole") in ("owner", "writer"),
                        special=_special_calendar(str(item["id"]))))
            token = str(body.get("nextPageToken") or "")
            if not token:
                break
        return out

    async def sync(
        self, cred: SourceCredential, cursor: str | None, window: Window,
        *, calendar_id: str | None = None,
    ) -> SyncResult:
        cal = quote(calendar_id, safe="") if calendar_id else "primary"
        base: dict[str, str] = {
            "singleEvents": "true", "showDeleted": "true", "fields": EVENT_FIELDS,
            # CE-18. With more guests than this, Google sends only my own row,
            # so a big meeting never pushes a page past the size cap.
            "maxAttendees": "1"}
        if cursor:
            base["syncToken"] = cursor
        else:
            base["timeMin"] = window.start.astimezone(UTC).isoformat().replace("+00:00", "Z")
            base["timeMax"] = window.end.astimezone(UTC).isoformat().replace("+00:00", "Z")
        changes: list[RemoteEvent] = []
        page = ""
        size = PAGE_SIZE
        next_sync: str | None = None
        for _ in range(MAX_PAGES):
            params = {**base, "maxResults": str(size)}
            if page:
                params["pageToken"] = page
            try:
                body = await self._call(cred, "GET", f"calendars/{cal}/events", params=params)
            except PageTooLarge:
                if size <= MIN_PAGE_SIZE:
                    raise
                size = max(MIN_PAGE_SIZE, size // 2)
                continue  # the same page again, with fewer events
            for item in body.get("items") or ():
                if isinstance(item, Mapping):
                    mapped = map_event(item)
                    if mapped is not None:
                        changes.append(mapped)
            page = str(body.get("nextPageToken") or "")
            if not page:
                next_sync = _text(body.get("nextSyncToken"), 2000)
                break
        else:
            raise ProviderError("too_many_pages")
        if next_sync is None:
            # The read did not finish: never hand a half read to the writer,
            # whose full-list prune would delete the rows it did not see.
            raise ProviderError("no_sync_token")
        return SyncResult(changes=changes, next_cursor=next_sync, full=not cursor)

    # Writes (CE-13)

    async def create_calendar(self, cred: SourceCredential, name: str) -> str:
        body = await self._call(cred, "POST", "calendars", body={"summary": name})
        cal_id = str(body.get("id") or "") if isinstance(body, Mapping) else ""
        if not cal_id:
            raise ProviderError("no_calendar_id")
        return cal_id

    async def upsert_event(
        self, cred: SourceCredential, calendar_id: str, event: OutEvent,
        external_id: str | None,
    ) -> OutResult:
        cal = quote(calendar_id, safe="")
        if external_id:
            path, method = f"calendars/{cal}/events/{quote(external_id, safe='')}", "PATCH"
        else:
            path, method = f"calendars/{cal}/events", "POST"
        out = _out_body(event)
        if not external_id and event.client_id:
            out["id"] = event.client_id  # a 409 on a retry means the create landed
        body = await self._call(
            cred, method, path, params={"sendUpdates": "none"}, body=out)
        new_id = str(body.get("id") or "") if isinstance(body, Mapping) else ""
        if not new_id:
            raise ProviderError("no_event_id")
        return OutResult(external_id=new_id, etag=_text(body.get("etag"), 200),
                         url=_text(body.get("htmlLink"), 2000))

    # Meetings (MEET-1, §8.5 rules 7 and 8)

    async def create_meeting(self, cred: SourceCredential, meeting: OutMeeting) -> OutResult:
        """Write *meeting* to the calendar ``primary`` of the account, never to
        "Metorite", and let Google send each invite (``sendUpdates=all``).

        The event id is ``meeting.client_id``. A 409 means an earlier create
        landed and its answer was lost: the event is read and adopted, and no
        second invite goes."""
        if not can_send(cred.scopes):
            raise ProviderError("needs_permission")
        body = _meeting_body(meeting)
        try:
            answer = await self._call(
                cred, "POST", f"calendars/{MEETING_CALENDAR}/events",
                params={"conferenceDataVersion": "1", "sendUpdates": "all"}, body=body)
        except ProviderError as exc:
            if exc.code != "exists":
                raise
            found = await self.find_meeting(cred, meeting.client_id)
            if found is None:
                raise
            return found
        return _meeting_result(answer, meeting.call == "meet")

    async def find_meeting(self, cred: SourceCredential, event_id: str) -> OutResult | None:
        """The event with *event_id* on the calendar ``primary``, or ``None``.
        A Try again reads it before any create (§8.5 rule 7)."""
        if not can_send(cred.scopes):
            raise ProviderError("needs_permission")
        try:
            answer = await self._call(
                cred, "GET",
                f"calendars/{MEETING_CALENDAR}/events/{quote(event_id, safe='')}",
                params={"conferenceDataVersion": "1"})
        except ProviderError as exc:
            if exc.code == "not_found":
                return None
            raise
        except CursorExpired:  # 410: the id is gone
            return None
        if isinstance(answer, Mapping) and answer.get("status") == "cancelled":
            # The member deleted it at Google. Never adopt it as sent, and
            # never make it again: the id is taken (audit P2-1).
            raise ProviderError("deleted_at_provider")
        return _meeting_result(answer, True)

    # Change or cancel a meeting (MEET-3, §8.5 rules 16 to 18)

    def _meeting_path(self, event_id: str) -> str:
        return f"calendars/{MEETING_CALENDAR}/events/{quote(event_id, safe='')}"

    async def update_meeting(
        self, cred: SourceCredential, event_id: str, meeting: OutMeeting,
        etag: str | None,
    ) -> OutResult:
        """Change the meeting on the calendar ``primary``, never through
        :meth:`upsert_event`, which sends ``sendUpdates=none``. Google mails
        each guest, a removed guest too (``sendUpdates=all``).

        *etag* goes as ``If-Match``. A 412 raises ``conflict``. A 404 or a 410
        raises ``gone``. The call link is not sent, so Google keeps it."""
        if not can_send(cred.scopes):
            raise ProviderError("needs_permission")
        body = _meeting_fields(meeting)
        # A place or notes that the member cleared is cleared at Google too.
        body.setdefault("location", "")
        body.setdefault("description", "")
        try:
            answer = await self._call(
                cred, "PATCH", self._meeting_path(event_id),
                params={"conferenceDataVersion": "1", "sendUpdates": "all"},
                body=body, if_match=etag)
        except ProviderError as exc:
            if exc.code == "not_found":
                raise ProviderError("gone") from None
            raise
        except CursorExpired:
            raise ProviderError("gone") from None
        return _meeting_result(answer, False)

    async def cancel_meeting(self, cred: SourceCredential, event_id: str) -> None:
        """Delete the meeting, with no ``If-Match``. Google mails the cancel
        to each guest. A 404 or a 410 means that it is already gone."""
        if not can_send(cred.scopes):
            raise ProviderError("needs_permission")
        try:
            await self._call(cred, "DELETE", self._meeting_path(event_id),
                             params={"sendUpdates": "all"})
        except ProviderError as exc:
            if exc.code != "not_found":
                raise
        except CursorExpired:
            return

    async def read_meeting(self, cred: SourceCredential, event_id: str) -> RemoteEvent | None:
        """The meeting as Google holds it now, with every guest and the hash,
        or ``None`` when it is gone. A deleted event comes back with the
        status ``cancelled``."""
        if not can_send(cred.scopes):
            raise ProviderError("needs_permission")
        try:
            answer = await self._call(cred, "GET", self._meeting_path(event_id))
        except ProviderError as exc:
            if exc.code == "not_found":
                return None
            raise
        except CursorExpired:
            return None
        if not isinstance(answer, Mapping):
            return None
        if answer.get("status") == "cancelled":
            return RemoteEvent(external_id=event_id, status="cancelled", deleted=True)
        return map_event(answer)

    async def delete_event(
        self, cred: SourceCredential, calendar_id: str, external_id: str,
    ) -> None:
        path = f"calendars/{quote(calendar_id, safe='')}/events/{quote(external_id, safe='')}"
        try:
            await self._call(cred, "DELETE", path, params={"sendUpdates": "none"})
        except (ProviderError, CursorExpired) as exc:
            if getattr(exc, "code", "") in ("not_found", "cursor_expired"):
                return  # 404 and 410 mean the event is gone
            raise


#: CE-10e. Google's own holiday and birthday calendars (their ids end so).
_SPECIAL_SUFFIXES = ("#holiday@group.v.calendar.google.com",
                     "#contacts@group.v.calendar.google.com",
                     "#birthday@group.v.calendar.google.com")


def _special_calendar(cal_id: str) -> bool:
    low = cal_id.lower()
    return low.endswith(_SPECIAL_SUFFIXES) or "#holiday@" in low


class PageTooLarge(ProviderError):
    """A page passed the size cap of the guard. The caller asks for less."""

    def __init__(self, message: str) -> None:
        super().__init__("page_too_large", message)


_RATE_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})


#: Task 5844. The Calendar API is off in the Google Cloud project of the app.
#: The old body says the first word, and ``error.details`` the second.
_SERVICE_OFF = frozenset({"accessNotConfigured", "SERVICE_DISABLED"})


def _reasons(body: Any) -> set[str]:
    """Each reason word of a Google error, from ``errors`` and ``details``."""
    err = body.get("error") if isinstance(body, Mapping) else None
    if not isinstance(err, Mapping):
        return set()
    return {str(item["reason"]) for key in ("errors", "details")
            for item in (err.get(key) if isinstance(err.get(key), list) else ())
            if isinstance(item, Mapping) and item.get("reason")}


def _reason(body: Any) -> str:
    err = body.get("error") if isinstance(body, Mapping) else None
    if isinstance(err, Mapping):
        for item in err.get("errors") or ():
            if isinstance(item, Mapping) and item.get("reason"):
                return str(item["reason"])
    return ""


def factory() -> GoogleCalendar | None:
    """The provider on the one Google client, or ``None`` when it is unset."""
    from email_ingestion.providers.app_credentials import oauth_app

    from gateway.routes.email.transport.oauth import _build_redirect_uri

    app = oauth_app("gmail")
    if not app.configured:
        return None
    return GoogleCalendar(OAuthClientConfig(
        client_id=app.client_id, client_secret=app.client_secret,
        redirect_uri=_build_redirect_uri("gmail")))
