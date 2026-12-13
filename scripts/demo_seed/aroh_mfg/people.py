"""S1 people: fill in the directory rows of Kaveri Precision Industries.

SQL only. The foundation slice (S0) writes each member (``app_user``,
``user_identity``, ``org_membership``), and the trigger of migration 206/233
makes the bare ``people`` row. This module fills that row in: title, role,
department, phone, location, timezone, status, employment type, seniority,
manager and skills. It then writes one ``people_skills`` row for each skill.

Idempotency. Every write is an UPDATE of a row found by
``(organization_id, lower(email))``, or an upsert on the unique index
``(person_id, lower(skill))``. A second run writes the same values and gives
the same counts. ``reset`` deletes only the ``people_skills`` rows that this
module wrote (``updated_by = 'aroh-demo-s1'``) in the bound tenant, and it
empties ``people.skills`` on the rows that carry the same mark. It leaves the
other fields and the rows themselves to S0, because the rows belong to the
members.

Every statement names ``organization_id = <ctx.org_id>``. Nothing here reads
or writes another organization.
"""

from __future__ import annotations

from typing import Any

# ── Adapter: the only names this module takes from S0 ────────────────────
# world: OWNER, PEOPLE (Person: key, name, email, title, dept, manager, phone,
#        skills), department(key).name.
# ctx:   conn (psycopg, tenant bound), org_id.

MARK = "aroh-demo-s1"


def _world():
    from . import world

    return world


def _members(world) -> list[Any]:
    """The OWNER first, then PEOPLE, with no repeat address."""
    seen: set[str] = set()
    out = []
    for p in (world.OWNER, *world.PEOPLE):
        if p.email.lower() not in seen:
            seen.add(p.email.lower())
            out.append(p)
    return out


def _dept_name(world, key: str) -> str:
    try:
        return world.department(key).name
    except KeyError:
        return key


# ── Derived fields ───────────────────────────────────────────────────────

#: Where each department sits. The plant is in Hosur, and the trading arm and
#: the software team are in Bengaluru (``world.COMPANY.description``). The
#: buildings are fictional.
LOCATIONS = {
    "leadership": "Hosur Works, Unit 1",
    "production": "Hosur Works, Unit 1",
    "quality": "Hosur Works, Unit 1",
    "procurement": "Hosur Works, Unit 1",
    "stores": "Hosur Works, Stores Block",
    "finance": "Hosur Works, Admin Block",
    "hr": "Hosur Works, Admin Block",
    "sales_projects": "Hosur Works, Admin Block",
    "sales_trading": "Bengaluru Trading Office, Peenya",
    "software": "Bengaluru Software Studio, Koramangala",
}


#: Title words and their level, in order. The FIRST row with a match wins, so
#: "Assistant Manager" is mid, not lead, and "Key Account Manager" is senior.
SENIORITY_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("assistant manager", "deputy manager"), "mid"),
    (("assistant", "apprentice", "trainee"), "junior"),
    (("managing director", "director", "chief"), "principal"),
    (("key account",), "senior"),
    (("head", "manager", "lead"), "lead"),
    (("supervisor", "programmer", "engineer", "senior"), "senior"),
    (("coordinator", "administrator"), "junior"),
)


def seniority(title: str) -> str:
    """One of ``routes/tasks/core.SENIORITY_LEVELS``, from the job title."""
    t = title.lower()
    for words, level in SENIORITY_RULES:
        if any(w in t for w in words):
            return level
    return "mid"


def skill_level(i: int) -> str:
    return "expert" if i == 0 else ("proficient" if i < 3 else "working")


def skill_years(person_index: int, i: int) -> int:
    return 2 + (person_index * 3 + i * 2) % 12


# ── The statements ───────────────────────────────────────────────────────

UPDATE_PERSON = (
    "UPDATE people SET title = %s, role = %s, department = %s, phone = %s, "
    "location = %s, timezone = 'Asia/Kolkata', status = %s, "
    "employment_type = 'employee', seniority = %s, skills = %s, "
    "updated_by = %s, updated_at = now() "
    "WHERE organization_id = %s AND lower(email) = lower(%s)"
)

UPDATE_MANAGER = (
    "UPDATE people SET manager_id = m.id, reports_to = m.name "
    "FROM people m "
    "WHERE people.organization_id = %s AND lower(people.email) = lower(%s) "
    "AND m.organization_id = %s AND lower(m.email) = lower(%s)"
)

UPSERT_SKILL = (
    "INSERT INTO people_skills (organization_id, person_id, skill, level, years, "
    "evidence, updated_by) "
    "SELECT %s, p.id, %s, %s, %s, 'manual', %s FROM people p "
    "WHERE p.organization_id = %s AND lower(p.email) = lower(%s) "
    "ON CONFLICT (person_id, lower(skill)) DO UPDATE SET level = EXCLUDED.level, "
    "years = EXCLUDED.years, updated_by = EXCLUDED.updated_by, updated_at = now()"
)

DELETE_SKILLS = (
    "DELETE FROM people_skills WHERE organization_id = %s AND updated_by = %s"
)

#: The skills array of each row that this module filled. The rest of the row
#: (title, phone, manager) stays: the next seed writes it again, and a member
#: row with no title reads worse than a stale one in the gap.
CLEAR_SKILLS = (
    "UPDATE people SET skills = '{}' "
    "WHERE organization_id = %s AND updated_by = %s"
)


def _rowcount(cur: Any) -> int:
    n = getattr(cur, "rowcount", 0)
    return n if isinstance(n, int) and n > 0 else 0


def seed(ctx) -> dict[str, int]:
    world = _world()
    org = str(ctx.org_id)
    conn = ctx.conn
    by_key = {p.key: p for p in _members(world)}
    updated = skills = managers = 0
    for idx, p in enumerate(_members(world)):
        updated += _rowcount(conn.execute(UPDATE_PERSON, (
            p.title, p.title, _dept_name(world, p.dept), p.phone,
            LOCATIONS.get(p.dept, LOCATIONS["leadership"]), "active",
            seniority(p.title), list(p.skills), MARK, org, p.email,
        )))
        mgr = by_key.get(p.manager) if p.manager else None
        if mgr is not None:
            managers += _rowcount(conn.execute(
                UPDATE_MANAGER, (org, p.email, org, mgr.email)))
        for i, skill in enumerate(p.skills):
            skills += _rowcount(conn.execute(UPSERT_SKILL, (
                org, skill, skill_level(i), skill_years(idx, i), MARK, org, p.email,
            )))
    return {"people_updated": updated, "managers_set": managers,
            "skills_written": skills}


def reset(ctx) -> None:
    """Delete the skill rows that this module wrote, and empty the skills array
    of the people rows it filled, in the bound tenant only."""
    ctx.conn.execute(DELETE_SKILLS, (str(ctx.org_id), MARK))
    ctx.conn.execute(CLEAR_SKILLS, (str(ctx.org_id), MARK))


def verify(ctx) -> dict[str, int]:
    world = _world()
    org = str(ctx.org_id)
    emails = [p.email.lower() for p in _members(world)]
    people = ctx.conn.execute(
        "SELECT count(*) FROM people WHERE organization_id = %s "
        "AND lower(email) = ANY(%s) AND updated_by = %s",
        (org, emails, MARK),
    ).fetchone()[0]
    with_manager = ctx.conn.execute(
        "SELECT count(*) FROM people WHERE organization_id = %s "
        "AND lower(email) = ANY(%s) AND manager_id IS NOT NULL",
        (org, emails),
    ).fetchone()[0]
    skills = ctx.conn.execute(
        "SELECT count(*) FROM people_skills WHERE organization_id = %s "
        "AND updated_by = %s",
        (org, MARK),
    ).fetchone()[0]
    return {"people": int(people), "people_with_manager": int(with_manager),
            "skills": int(skills)}
