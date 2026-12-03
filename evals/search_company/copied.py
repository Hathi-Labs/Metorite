"""The questions for a copied source: Books (SEM-VM part 2, task 4969).

Spec: ``project-docs/specs/semantic_model.md`` §15.7, the rows SEM-V6 and
KG-V2. Pure: no database, no gateway and no model.

No table holds a copy of the rows of a connection today, and a Books node of
the graph holds no name. So nothing seeds ``fixtures/copied.json``, and the
baseline is zero by construction. SEM-V6 and KG-V2 add the seed and score
their answers with :func:`score`.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
COPIED = HERE / "fixtures" / "copied.json"
BASELINE = HERE / "fixtures" / "copied_baseline.json"

SOURCE = "connections"
#: The kinds of a question, with the count of each. The two name kinds are the
#: Books questions of KG-V2. All four are the questions of SEM-V6.
KINDS = {"legal_name": 10, "short_name": 10, "invoice_number": 5, "row_text": 5}
NAME_KINDS = ("legal_name", "short_name")
#: The cut of recall@5: the rank of the gold among the hits of the
#: ``connections`` source only, as KG-1 ranks a source (``score.locate``).
TOP = 5
#: The words before the name in a ``short_name`` question.
ASK = "what do we know about "
#: The gate of KG-V2 on the name questions (§15.7). A proposal.
KG_V2_RECALL = 0.8


def load(path: Path = COPIED) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path: Path = COPIED) -> str:
    return hashlib.sha256(path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()


def _question_fault(q: Mapping[str, Any], records: Mapping[str, Any]) -> str:
    """The fault of one question, or ``""``."""
    kind, text = q.get("kind"), str(q.get("text") or "")
    gold = [records.get(key) for key in q.get("gold") or []]
    if kind not in KINDS or len(gold) != 1 or gold[0] is None:
        return "a question needs a known kind and one seeded gold"
    fields = gold[0]["fields"]
    wanted = "customer" if kind in NAME_KINDS else "invoice"
    if fields.get("record") != wanted:
        return f"the gold is not a {wanted}"
    if kind == "legal_name" and text != fields["name"]:
        return "the text is not the legal name"
    if kind == "short_name" and not (
            text.startswith(ASK) and fields["name"].startswith(text[len(ASK):])):
        return "the text is not a short form of the name"
    if kind == "invoice_number" and text != fields["number"]:
        return "the text is not the invoice number"
    if kind == "row_text" and fields["item"] not in text:
        return "the text does not name the item of the row"
    return ""


def problems(data: Mapping[str, Any]) -> list[str]:
    """The faults of the set. Empty when it is whole."""
    found: list[str] = []
    records = {r["key"]: r for r in data["records"]}
    if len(records) != len(data["records"]):
        found.append("a record key repeats")
    ids = [q["id"] for q in data["questions"]]
    if len(set(ids)) != len(ids):
        found.append("a question id repeats")
    for kind, count in KINDS.items():
        n = sum(1 for q in data["questions"] if q.get("kind") == kind)
        if n != count:
            found.append(f"{kind} has {n} questions, not {count}")
    for record in records.values():
        fields = record["fields"]
        if record["source"] != SOURCE:
            found.append(f"{record['key']}: another source")
        if fields.get("record") == "invoice" and fields.get("customer") not in records:
            found.append(f"{record['key']}: the customer is not seeded")
    for field in ("name", "number", "item"):
        values = [r["fields"][field] for r in records.values() if field in r["fields"]]
        if len(set(values)) != len(values):
            found.append(f"two records share one {field}, so a question has two answers")
    for q in data["questions"]:
        fault = _question_fault(q, records)
        if fault:
            found.append(f"{q['id']}: {fault}")
    return found


@dataclass(frozen=True)
class Score:
    questions: int
    hits: int
    recall_at_5: float
    #: recall@5 of the name questions only (KG-V2).
    name_recall_at_5: float
    #: Name questions with the gold FIRST. recall@5 alone cannot show that a
    #: search tells two customers with one first word apart.
    name_recall_at_1: float
    #: Customers that some name question found (SEM-V6, "names that resolve").
    names_resolved: int
    names: int

    @property
    def passes_kg_v2(self) -> bool:
        return self.name_recall_at_5 >= KG_V2_RECALL


def score(data: Mapping[str, Any], answers: Mapping[str, Sequence[str]]) -> Score:
    """Score *answers*: question id to the record keys that came back, best
    first. A missing question is a miss. An unknown question id raises."""
    questions = data["questions"]
    unknown = sorted(set(answers) - {q["id"] for q in questions})
    if unknown:
        raise ValueError(f"answers for unknown questions: {unknown}")
    hit = {q["id"]: bool(set(q["gold"]) & set(list(answers.get(q["id"]) or [])[:TOP]))
           for q in questions}
    named = [q for q in questions if q["kind"] in NAME_KINDS]
    asked = {q["gold"][0] for q in named}
    resolved = {q["gold"][0] for q in named if hit[q["id"]]}
    hits = sum(hit.values())
    return Score(questions=len(questions), hits=hits, recall_at_5=hits / len(questions),
                 name_recall_at_5=sum(hit[q["id"]] for q in named) / len(named),
                 name_recall_at_1=sum(
                     list(answers.get(q["id"]) or [])[:1] == q["gold"] for q in named
                 ) / len(named),
                 names_resolved=len(resolved), names=len(asked))


def check() -> list[str]:
    """The set is whole, and the recorded baseline belongs to it."""
    data = load()
    found = problems(data)
    recorded = json.loads(BASELINE.read_text(encoding="utf-8"))
    if recorded["set_sha256"] != digest() or recorded["score"] != asdict(score(data, {})):
        found.append("copied_baseline.json belongs to another set or another score")
    return found
