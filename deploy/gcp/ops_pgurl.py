"""Run psql on the Console database of an Aroh box (task 6400, AROH-GEMINI 13).

ops_sql.sh runs this as acb, for a ``router_*`` template only. The Router
writes one ``usage_event`` row for each model call: the served model, the
tier, the rank of the model in the fallback chain, and the tokens in, out and
cached. That table is in the Console database, not in the app database, so
the app's PG* names cannot reach it.

The env holds ``CUSTOMER_CONSOLE_DATABASE_URL`` (export_names reads it from the
Console .env). This file turns it into the PG* names that psql reads, removes
the URL from the env, and then runs psql with the arguments that it got. The
password goes only into the env of psql, never onto a command line (another
user can read a command line in ps) and never onto stdout or stderr. A URL
that does not parse stops the run with one fixed line.

Fence: tests/unit/test_aroh_log_parity.py.
"""

from __future__ import annotations

import os
import sys
from urllib.parse import parse_qs, unquote, urlsplit

PSQL = "psql"


def pg_env(url: str) -> dict[str, str] | None:
    """The PG* names of a ``postgresql[+driver]://`` URL, or None."""
    try:
        parts = urlsplit(url.strip())
        scheme = parts.scheme.split("+", 1)[0]
        if scheme not in ("postgresql", "postgres"):
            return None
        host, port = parts.hostname, parts.port
        database = unquote(parts.path.lstrip("/"))
        user = unquote(parts.username or "")
    except ValueError:
        return None
    if not host or not database or not user:
        return None
    env = {"PGHOST": host, "PGPORT": str(port or 5432), "PGUSER": user, "PGDATABASE": database}
    if parts.password is not None:
        env["PGPASSWORD"] = unquote(parts.password)
    mode = parse_qs(parts.query).get("sslmode")
    if mode and mode[0]:
        env["PGSSLMODE"] = mode[0]
    return env


def main(argv: list[str]) -> int:
    url = os.environ.pop("CUSTOMER_CONSOLE_DATABASE_URL", "")
    env = pg_env(url) if url else None
    if env is None:
        print("!! the Console database URL is missing or does not parse", file=sys.stderr)
        return 2
    # Only the names of this URL decide the login. A PG* name of the caller's
    # env (other than the ones below) could point psql at another database.
    keep = {"PGSSLROOTCERT", "PGOPTIONS", "PGCONNECT_TIMEOUT"}
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PG") or k in keep}
    clean.update(env)
    try:
        os.execvpe(PSQL, [PSQL, *argv], clean)
    except OSError:
        print("!! psql did not start", file=sys.stderr)
        return 2
    return 0  # not reached


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
