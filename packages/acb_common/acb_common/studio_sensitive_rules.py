"""The words for a sensitive field of a Studio app (SHARE-2c-2c, task 6729): the ONE text.

Two readers build an app, and both read this text:

* The guide for an outside coding agent, the playbook topic ``studio-app``. The file holds
  :data:`SENSITIVE_MARKER`, and ``acb_playbook.loader.parse_topic`` puts the text in its place.
* Mira, in the part ``fields`` of ``studio_describe`` (``acb_skills/studio_tools.py``), only for an
  org on ``STUDIO_FIELD_SENSITIVITY_ORGS``. :data:`MIRA_SENSITIVE_RULES` is the one line of her
  prompt that sends her there (``acb_skills/tool_packs.py``, ``pack_rules``). It holds no rule of a key.

They live here because both packages depend on ``acb_common`` and not on each other. The rules of the
server are in ``studio_sensitivity.py`` and ``studio_access.py``. Fence:
``tests/unit/test_studio_sensitive_words.py``.
"""

from __future__ import annotations

#: The line of the topic ``studio-app`` that :func:`sensitive_section` replaces.
SENSITIVE_MARKER = "<!-- studio-kit:sensitive-fields -->"

SENSITIVE_RULES: tuple[str, ...] = (
    "Give a field a `sensitivity` when only some people may read its value. Use `restricted` for a salary, "
    "a bank account, an identity number or a health note. Use `personal` for a private phone number, a home "
    "address or a birth date. Mark only such a field, never each field.",
    "A role reads the field in the app only when its grant in `access` names the field in `reveal`. The owner "
    "of the app always reads it. With no `access` on the object, each member who can use the app reads a "
    "`personal` field.",
    "A `restricted` field needs `access` on its object, and it cannot be `hot`. A role with no grant there "
    "reads no record. So give a grant to each role that uses the records, and a `reveal` only to a role that "
    "the member named.",
    "A field that a formula, a roll-up or a lookup fills takes the highest level of its inputs. A role reads "
    "it only when it can read each input too.",
    "No title of a card or a record may come from a sensitive field. Put a normal field first, such as a name "
    "or a number.",
    "A sensitive value can be absent from a row, or it can be `[restricted]`. Show that as hidden, never as "
    "empty. Never send it back in a write.",
    "A `restricted` field takes no filter, sort, group or measure in a view, and a publish refuses one. No "
    "member can save a view that filters on a sensitive field.",
    "Each viewer and the chat can read a limit or a constant of a rule. Put no sensitive value there.",
    "A level goes down only when a person decides it, so ask the member before you lower one. A publish "
    "refuses a lower level when the object holds records.",
)

#: One object with both levels, as its JSON.
SENSITIVE_EXAMPLE = """{
  "fields": [
    {"key": "name", "type": "text"},
    {"key": "salary", "type": "number", "sensitivity": "restricted"},
    {"key": "home_phone", "type": "phone", "sensitivity": "personal"}
  ],
  "access": [
    {"role": "hr", "read": "all", "write": "all", "reveal": ["salary", "home_phone"]},
    {"role": "team_lead", "read": "all"}
  ]
}"""

#: The line of Mira. At most 90 words, because each Studio turn pays for it.
MIRA_SENSITIVE_RULES = """- SENSITIVE FIELDS. When a record holds a salary, a bank account, an identity number, a health
  note or a private phone number, mark that field as sensitive, also when the member does not ask.
  First read "sensitive" in studio_describe part "fields", and follow it. Mark no other field. Ask
  no question about a new level, a key or JSON. In your answer, say in plain words who can read
  each marked field, such as: "Only you and HR can read the salary."
"""


def sensitive_section() -> str:
    """The rules as a numbered list, then the example. The guide holds this text."""
    rows = [f"{n}. {rule}" for n, rule in enumerate(SENSITIVE_RULES, 1)]
    return "\n".join([*rows, "", "```json", SENSITIVE_EXAMPLE, "```"])
