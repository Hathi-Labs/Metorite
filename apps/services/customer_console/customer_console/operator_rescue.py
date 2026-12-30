"""The lock-out script: six urgent acts with the shared operator key.

Spec: ``operator_signin_and_record.md`` §5.4 · §7.1 done-when 14. Task 6969.
Runbook: ``docs/operator_break_glass.md``. Read it first.

🔴 **A person runs this on the box, never an agent** (gate G6). It is for the
hour when no admin can sign in. Each act raises the alarm of
:mod:`customer_console.operator_breakglass`, and its record says ``breakglass``.

It gives no power that the key does not have. It calls the routes that the
Operator Console calls, so each guard and each record of those routes holds.

* It reads the key from ``CUSTOMER_CONSOLE_OPERATOR_TOKEN`` and never from an
  argument, because an argument shows in the process list and in the shell
  history. It never prints the key.
* Each act needs a reason, and it asks you to type the target again. ``add``
  can make an admin, and one wrong letter would name a stranger.
* ``add`` cannot START a staff list while ``OPERATOR_PASSKEY_SIGNIN`` is on. The
  Console answers 409, because only ``OPERATOR_BOOTSTRAP_EMAIL`` starts it.
* ``reset-passkeys`` works only while ``OPERATOR_PASSKEY_SIGNIN`` is on. Else the
  Console answers 404, and the person signs in as before.
* It reads the result back. "Add" for a deactivated address answers 200 and
  changes nothing, and a revoke that found no key answers 200 too.

Commands::

    uv run python -m customer_console.operator_rescue add --email a@b.c --role admin --reason "..."
    uv run python -m customer_console.operator_rescue promote --email a@b.c --role admin --reason "..."
    uv run python -m customer_console.operator_rescue reactivate --email a@b.c --reason "..."
    uv run python -m customer_console.operator_rescue reset-passkeys --email a@b.c --reason "..."
    uv run python -m customer_console.operator_rescue suspend --org acme --reason "..."
    uv run python -m customer_console.operator_rescue revoke-key --org acme --prefix cc_live_... --reason "..."

Exit codes: 0 done and read back, 2 refused or not proven, 3 the write was
accepted and the read-back failed.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from typing import Any, TextIO
from urllib.parse import urlsplit

import httpx

from customer_console.keys import is_org_key_prefix, without_keys
from customer_console.operator_roles import rank
from customer_console.operators import ROLES, SUPER_ADMIN, normalise_email

__all__ = ["RescueRefused", "main"]

KEY_ENV = "CUSTOMER_CONSOLE_OPERATOR_TOKEN"
URL_ENV = "CUSTOMER_CONSOLE_URL"
#: Where the Console listens on each box (``acb-customer-console.service``).
DEFAULT_URL = "http://127.0.0.1:8090"


class RescueRefused(Exception):
    """The act did not happen, or the read-back does not prove it."""


class ReadBackFailed(Exception):
    """The write got a 200, and nobody could read the result.

    Not a :class:`RescueRefused`: "refused" would say that the change is not
    there, and it probably is.
    """


def _client() -> httpx.Client:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise RescueRefused(f"{KEY_ENV} is not set. The runbook says how to set it")
    url = os.environ.get(URL_ENV, "").strip() or DEFAULT_URL
    parts = urlsplit(url)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise RescueRefused(f"{URL_ENV} must be https, or this box. The key would travel in clear")
    return httpx.Client(base_url=url, headers={"Authorization": f"Bearer {key}"}, timeout=30.0)


def _call(client: httpx.Client, method: str, path: str, **body: Any) -> dict[str, Any]:
    try:
        r = client.request(method, path, json=body or None)
    except httpx.HTTPError as exc:
        # ⚠️ A write whose answer got lost can have landed. Do not say "no".
        raise RescueRefused(
            f"{method} {path}: no answer ({type(exc).__name__}). "
            "Read the state before you try again"
        ) from exc
    if r.status_code != 200:
        try:
            why = r.json().get("detail")
        except (ValueError, AttributeError):
            why = without_keys(r.text)[:300]
        raise RescueRefused(f"{method} {path}: {r.status_code} {why}")
    try:
        got = r.json()
    except ValueError:
        got = None
    if not isinstance(got, dict):
        # A proxy can answer 200 with a page. A write can have landed.
        why = f"{method} {path}: 200, and the body is not the answer of the Console"
        raise RescueRefused(why) if method == "GET" else ReadBackFailed(why)
    return got


def _staff(client: httpx.Client) -> list[dict[str, Any]]:
    rows = _call(client, "GET", "/operators").get("operators")
    if not isinstance(rows, list) or not all(
        isinstance(o, dict)
        and all(isinstance(o.get(k), str) for k in ("id", "email", "role", "status"))
        for o in rows
    ):
        raise RescueRefused("GET /operators: 200, and the body holds no staff list")
    return rows


def _pick(rows: list[dict[str, Any]], email: str) -> dict[str, Any]:
    row = next((o for o in rows if normalise_email(o["email"]) == email), None)
    if row is None:
        raise RescueRefused(f"{email} is not on the staff list. Use `add`")
    return row


def _confirm(ask: Callable[[str], str], what: str, target: str) -> None:
    try:
        typed = ask(f"{what}\nType {target} again to go on: ")
    except EOFError:
        typed = ""
    if typed.strip() != target:
        raise RescueRefused("the two do not match. Nothing changed")


def _prove(
    client: httpx.Client, email: str, *, role: str | None = None, signed_out: bool = False
) -> str:
    """Read the row back. A 200 is not proof (gap M11 of the spec)."""
    try:
        rows = _staff(client)
    except RescueRefused as exc:
        raise ReadBackFailed(str(exc)) from exc
    row = _pick(rows, email)
    if row["status"] != "active":
        raise RescueRefused(f"{email} is {row['status']}, and cannot sign in. Use `reactivate`")
    if role is not None and row["role"] != role:
        raise RescueRefused(f"{email} is {row['role']}, not {role}")
    if signed_out and row.get("live_sessions") != 0:
        raise RescueRefused(f"{email} still has a session. Read the state before you try again")
    return f"{email} is active, with the role {row['role']}"


def _run(args: argparse.Namespace, client: httpx.Client, ask: Callable[[str], str]) -> str:
    reason = args.reason.strip()
    if not reason:
        raise RescueRefused("give a reason")

    if args.command in ("add", "promote", "reactivate", "reset-passkeys"):
        email = normalise_email(args.email)
        if args.command == "add":
            _confirm(ask, f"Add {email} as {args.role}.", email)
            _call(client, "POST", "/operators", email=email, role=args.role)
            return _prove(client, email, role=args.role)

        row = _pick(_staff(client), email)
        if args.command == "reactivate":
            _confirm(ask, f"Reactivate {email}, with the role {row['role']}.", email)
            _call(client, "PATCH", f"/operators/{row['id']}", status="active", reason=reason)
            return _prove(client, email)

        if row["status"] != "active":
            raise RescueRefused(f"{email} is {row['status']}. Use `reactivate` first")
        if args.command == "reset-passkeys":
            _confirm(ask, f"Remove each passkey of {email}, and end each session.", email)
            path = f"/operators/{row['id']}/passkeys/reset"
            got = _call(client, "POST", path, reason=reason)
            until, removed = got.get("setup_open_until"), got.get("removed")
            if not isinstance(until, str) or not isinstance(removed, int):
                raise ReadBackFailed(f"POST {path}: 200, and the body is not the answer of a reset")
            proof = _prove(client, email, signed_out=True)
            return f"{proof}. {removed} passkeys removed. A code by mail works until {until}"
        if rank(args.role) <= rank(row["role"]):
            raise RescueRefused(f"{email} is {row['role']} already. This is not a promotion")
        _confirm(ask, f"Change {email} from {row['role']} to {args.role}.", email)
        _call(client, "PATCH", f"/operators/{row['id']}", role=args.role, reason=reason)
        return _prove(client, email, role=args.role)

    if args.command == "suspend":
        _confirm(ask, f"Suspend the customer {args.org}. Its people lose the features.", args.org)
        got = _call(
            client, "POST", "/orgs/lifecycle",
            org_slug=args.org, target="suspended", reason=reason,
        )
        if got.get("to") != "suspended":
            raise RescueRefused(f"the Console answered {got.get('to')!r}, not suspended")
        return f"{args.org} went from {got.get('from')} to suspended"

    # A full key here is in the shell history already. Never repeat it.
    if not is_org_key_prefix(args.prefix):
        raise RescueRefused(
            "that is not a key prefix. Give `cc_live_` and its 12 characters, and no more. "
            "If you typed a whole key, treat it as leaked"
        )
    _confirm(ask, f"Revoke the key {args.prefix} of {args.org}. It stops at once.", args.prefix)
    got = _call(
        client, "POST", "/keys/revoke",
        org_slug=args.org, prefix=args.prefix, reason=reason,
    )
    if got.get("revoked") is not True:
        raise RescueRefused(f"{args.org} has no live key {args.prefix}. Nothing changed")
    return f"the key {args.prefix} of {args.org} is revoked"


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python -m customer_console.operator_rescue",
        description="Six urgent acts with the shared operator key. "
        "Read docs/operator_break_glass.md first.",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    def act(name: str, words: str, *, email: bool = False, org: bool = False) -> Any:
        p = sub.add_parser(name, help=words)
        if email:
            p.add_argument("--email", required=True)
        if org:
            p.add_argument("--org", required=True, help="the slug of the customer")
        p.add_argument("--reason", required=True, help="why, for the record and the task")
        return p

    # The Console never takes `super_admin` from the shared key (D277).
    roles = sorted(set(ROLES) - {SUPER_ADMIN}, key=rank)
    act("add", "add a person to the staff list", email=True).add_argument(
        "--role", required=True, choices=roles
    )
    act("promote", "give a person a higher role", email=True).add_argument(
        "--role", required=True, choices=roles
    )
    act("reactivate", "open a deactivated person again", email=True)
    act("reset-passkeys", "a lost device: the next code by mail sets up a new passkey", email=True)
    act("suspend", "suspend a customer", org=True)
    act("revoke-key", "revoke one API key of a customer", org=True).add_argument(
        "--prefix", required=True, help="cc_live_<prefix>, never the whole key"
    )
    return ap


def main(
    argv: list[str] | None = None,
    *,
    client: httpx.Client | None = None,
    ask: Callable[[str], str] = input,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """Run one act, and return the exit code of the module note."""
    args = _parser().parse_args(argv)

    def for_the_task(what: str) -> None:
        # The record of an `add` holds no reason, so the task must hold it.
        print("Now write on the task: who ran this, when, and why:", file=out)
        # ⚠️ A person copies this line, so it holds no key (task 7040).
        line = f"  {args.command}: {what}. Reason: {args.reason.strip()}"
        print(without_keys(line), file=out)
        print("Then change the shared key (docs/operator_break_glass.md).", file=out)

    try:
        done = _run(args, client if client is not None else _client(), ask)
    except RescueRefused as exc:
        print(without_keys(f"refused: {exc}"), file=err)
        return 2
    except ReadBackFailed as exc:
        print(f"The write was accepted, and the read-back failed: {exc}", file=err)
        target = normalise_email(args.email) if "email" in args else f"the customer {args.org}"
        for_the_task(f"{target}, accepted and not read back")
        return 3
    print(f"done: {done}", file=out)
    for_the_task(done)
    return 0


if __name__ == "__main__":  # pragma: no cover - the shell entry point
    raise SystemExit(main())
