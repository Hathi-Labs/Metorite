"""The mail measurement (WS-MIQ MIQ-1, task 5654).

Spec: ``project-docs/specs/mail_intelligence.md`` §7. Pure: no database, no
gateway and no model. The fixture is built from a seed, so one seed gives one
set, byte for byte. Every name, address and amount is made up (R-MIQ-7), and
every address ends in ``.example``.

The fixture holds 400 mails over 2 years, 20 counterparts and 120 generated
files. Some files are scans: the mail says nothing of them, and only a read of
the file (OCR) gives the text. A few replies carry no ``In-Reply-To``.

The set holds 40 questions in six classes. :func:`score` scores the answers of
a reader and returns the metrics of §7. A later slice runs the same seed and
writes the change on its task (R-MIQ-1).
"""
from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

SEED = 20261221
MAILS, FILES, COUNTERPARTS = 400, 120, 20
#: The cut of recall at 5.
TOP = 5
CLASSES = {
    "meaning": 8, "file": 8, "count": 8, "followup": 6, "customer": 6, "zero": 4,
}
START = datetime(2024, 12, 1, 9, 0, tzinfo=UTC)
#: The date of "today" for the questions ("since 1 March", "this year").
TODAY = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)

_NAMES = [
    "Alder", "Birch", "Cedar", "Dune", "Ember", "Fjord", "Garnet", "Harbor", "Iris",
    "Juniper", "Kestrel", "Lumen", "Meadow", "Nimbus", "Onyx", "Pine", "Quarry",
    "Raven", "Sable", "Thistle",
]
_SUFFIX = ["Tools", "Works", "Supply", "Metals", "Traders"]
_PARTS = [
    ("blade", "BLD"), ("bearing", "BRG"), ("gasket", "GSK"), ("spindle", "SPN"),
    ("coupling", "CPL"), ("valve", "VLV"), ("bracket", "BRK"), ("chuck", "CHK"),
]
#: A part that the fixture never sells. The honest-zero questions name it.
NEVER_SOLD = ("turbine", "TRB")
_FILLER = [
    "Thanks for the update, we will look at it this week.",
    "Please find the schedule for the next visit below.",
    "We will confirm the delivery window for next month.",
    "The meeting moved to Thursday, same room.",
    "We received the parcel and everything looked fine.",
    "Reminder: the holiday calendar is attached to the portal.",
]


@dataclass(frozen=True)
class Counterpart:
    key: str
    name: str
    domain: str
    person: str


@dataclass(frozen=True)
class File:
    key: str
    name: str
    #: The text of each page. A scan keeps its text here, and no mail repeats it.
    pages: tuple[str, ...]
    scan: bool
    kind: str


@dataclass(frozen=True)
class Mail:
    key: str
    thread: str
    folder: str  # "inbox" or "sent"
    counterpart: str
    sender: str
    recipient: str
    subject: str
    body: str
    received_at: str  # ISO 8601, UTC
    in_reply_to: str | None
    files: tuple[str, ...] = ()
    #: What the mail is, for the scorer only. A reader never sees it.
    kind: str = "chat"
    amount: int | None = None


@dataclass(frozen=True)
class Question:
    id: str
    cls: str
    text: str
    #: The words that a careful caller sends to the keyword search.
    keywords: str
    #: Gold mail keys (meaning, file, followup), or empty.
    gold_mails: tuple[str, ...] = ()
    #: Gold (file key, page) for a ``file`` question.
    gold_file: tuple[str, int] | None = None
    #: The exact number for a ``count`` question. -1 means not asked.
    number: int = -1
    #: Facts that a ``customer`` answer must hold, each a lowercase substring.
    checklist: tuple[str, ...] = ()
    #: For ``zero`` the right answer is no mail at all.
    expect_none: bool = False


@dataclass(frozen=True)
class Fixture:
    counterparts: tuple[Counterpart, ...]
    files: tuple[File, ...]
    mails: tuple[Mail, ...]
    questions: tuple[Question, ...]

    def digest(self) -> str:
        """A hash of the whole set. The same seed gives the same hash."""
        blob = json.dumps(asdict(self), sort_keys=True, ensure_ascii=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def build(seed: int = SEED) -> Fixture:
    """Build the fixture and its questions from *seed*. Deterministic."""
    rng = random.Random(seed)
    cps = tuple(
        Counterpart(
            key=f"cp{i:02d}", name=f"{n} {_SUFFIX[i % len(_SUFFIX)]}",
            domain=f"{n.lower()}.example", person=f"buyer{i:02d}@{n.lower()}.example")
        for i, n in enumerate(_NAMES))
    me = "sales@ourshop.example"
    mails: list[Mail] = []
    files: list[File] = []
    span = (TODAY - START).days

    def when(day: int) -> datetime:
        return START + timedelta(days=day, minutes=rng.randrange(0, 480))

    def add_file(kind: str, cp: Counterpart, part: tuple[str, str], qty: int, price: int,
                 scan: bool) -> File:
        n = len(files) + 1
        num = f"{kind[:3].upper()}-{1000 + n}"
        text = (f"{kind.title()} {num}. Customer {cp.name}. Item: {part[0]} {part[1]}-{n:03d}. "
                f"Quantity {qty}. Unit price {price}. Total {qty * price}.")
        pages = (f"{kind.title()} {num} for {cp.name}", text)
        f = File(key=f"f{n:03d}", name=f"{num}.pdf", pages=pages, scan=scan, kind=kind)
        files.append(f)
        return f

    # Counted deal mails first: each of the 20 counterparts gets quotes, orders and
    # invoices. The files carry the amounts. A scan keeps its text out of the body.
    thread_no = 0
    per_cp_orders: dict[str, list[Mail]] = {c.key: [] for c in cps}
    while len(files) < FILES:
        cp = cps[len(files) % COUNTERPARTS]
        part = _PARTS[rng.randrange(len(_PARTS))]
        qty, price = rng.randrange(2, 40), rng.randrange(20, 400)
        day = rng.randrange(0, span)
        thread_no += 1
        th = f"t{thread_no:03d}"
        scan = rng.random() < 0.25
        q = add_file("quote", cp, part, qty, price, scan)
        qb = (f"Dear {cp.name}, our offer is attached." if scan
              else f"Dear {cp.name}, we offer {part[0]} {part[1]} at {price} each.")
        m1 = Mail(f"m{len(mails) + 1:03d}", th, "sent", cp.key, me, cp.person,
                  f"Quote for {part[0]}", qb, _iso(when(day)), None, (q.key,), "quote",
                  qty * price)
        mails.append(m1)
        if len(files) >= FILES:
            break
        scan2 = rng.random() < 0.25
        o = add_file("order", cp, part, qty, price, scan2)
        ob = ("Please see our order attached." if scan2
              else f"We order {qty} of {part[0]} {part[1]}.")
        m2 = Mail(f"m{len(mails) + 1:03d}", th, "inbox", cp.key, cp.person, me,
                  f"Re: Quote for {part[0]}", ob, _iso(when(day + 3)),
                  None if rng.random() < 0.15 else m1.key, (o.key,), "order", qty * price)
        mails.append(m2)
        per_cp_orders[cp.key].append(m2)
        if len(files) >= FILES:
            break
        inv = add_file("invoice", cp, part, qty, price, rng.random() < 0.25)
        m3 = Mail(f"m{len(mails) + 1:03d}", th, "sent", cp.key, me, cp.person,
                  f"Invoice for {part[0]}", "Invoice attached, payable in 30 days.",
                  _iso(when(day + 10)), m2.key, (inv.key,), "invoice", qty * price)
        mails.append(m3)

    # One complaint that no keyword of the question names.
    cp0 = cps[3]
    complaint = Mail(
        f"m{len(mails) + 1:03d}", "t900", "inbox", cp0.key, cp0.person, me,
        "Quality of last delivery",
        "The cutting edges of the knives we got were chipped and dull after two weeks. "
        "Please advise what we should do.", _iso(when(400)), None, (), "complaint")
    mails.append(complaint)
    # Sent mails that wait for a reply: no mail of the counterpart follows them.
    waiting: list[Mail] = []
    for i in range(6):
        cp = cps[10 + i]
        m = Mail(f"m{len(mails) + 1:03d}", f"t95{i}", "sent", cp.key, me, cp.person,
                 f"Question about delivery {i + 1}", "Can you confirm the date?",
                 _iso(when(span - 20 - i)), None, (), "waiting")
        mails.append(m)
        waiting.append(m)
    # Filler, to 400 mails.
    while len(mails) < MAILS:
        cp = cps[rng.randrange(COUNTERPARTS)]
        inbound = rng.random() < 0.5
        thread_no += 1
        m = Mail(f"m{len(mails) + 1:03d}", f"t{thread_no:03d}", "inbox" if inbound else "sent",
                 cp.key, cp.person if inbound else me, me if inbound else cp.person,
                 f"Note {len(mails) + 1}", _FILLER[rng.randrange(len(_FILLER))],
                 _iso(when(rng.randrange(0, span))), None, (), "chat")
        mails.append(m)
    mails.sort(key=lambda m: (m.received_at, m.key))
    new = {m.key: f"m{i + 1:03d}" for i, m in enumerate(mails)}
    mails = [Mail(**{**asdict(m), "key": new[m.key],
                     "in_reply_to": new.get(m.in_reply_to) if m.in_reply_to else None})
             for m in mails]
    return _finish(cps, tuple(files), tuple(mails), rng)


def _finish(cps: tuple[Counterpart, ...], files: tuple[File, ...], mails: tuple[Mail, ...],
            rng: random.Random) -> Fixture:
    """Resolve the keys after the sort and write the 40 questions."""
    cp_name = {c.key: c.name for c in cps}
    orders = [m for m in mails if m.kind == "order"]
    qs: list[Question] = []

    def n(cls: str) -> str:
        return f"q-{cls}-{sum(1 for q in qs if q.cls == cls) + 1:02d}"

    complaint = next(m for m in mails if m.kind == "complaint")
    # meaning (8): the first has no shared word with its gold mail.
    qs.append(Question(n("meaning"), "meaning",
                       "the mail where the customer complained about blade edges",
                       "blade edges", (complaint.key,)))
    quotes = [m for m in mails if m.kind == "quote" and not _file_scan(files, m)]
    seen: set[tuple[str, str]] = set()
    picked: list[Mail] = []
    for m in quotes:
        pair = (m.subject, m.counterpart)
        twin = sum(1 for x in mails if x.kind == "quote"
                   and (x.subject, x.counterpart) == pair)
        if twin == 1 and pair not in seen:
            seen.add(pair)
            picked.append(m)
    for m in picked[:7]:
        part = m.subject.removeprefix("Quote for ")
        qs.append(Question(n("meaning"), "meaning",
                           f"the mail where we offered a {part} to {cp_name[m.counterpart]}",
                           f"{part} {cp_name[m.counterpart].split()[0]}", (m.key,)))
    # file (8): the scan or the PDF holds the amount. Gold is the file and the page 2.
    pdfs = [m for m in mails if m.kind in ("quote", "order", "invoice")]
    for m in pdfs[:8]:
        f = next(x for x in files if x.key == m.files[0])
        qs.append(Question(n("file"), "file",
                           f"the {f.kind} for {cp_name[m.counterpart]} with total {m.amount}",
                           f"{f.kind} {cp_name[m.counterpart].split()[0]} {m.amount}",
                           (m.key,), (f.key, 2)))
    # count and sum (8): orders of a counterpart since a date.
    since = datetime(2025, 3, 1, tzinfo=UTC)
    for c in cps[:8]:
        mine = [m for m in orders if m.counterpart == c.key
                and datetime.fromisoformat(m.received_at) >= since]
        qs.append(Question(n("count"), "count",
                           f"how many orders did {c.name} send since 1 March 2025",
                           f"order {c.name.split()[0]}", number=len(mine)))
    # follow-up (6): our sent mails with no later mail of the counterpart.
    waiting = tuple(m.key for m in mails if m.kind == "waiting")
    qs.append(Question(n("followup"), "followup",
                       "which of my sent mails that ask a question still wait for a reply",
                       "question delivery", waiting))
    for m in [x for x in mails if x.kind == "waiting"][:5]:
        qs.append(Question(n("followup"), "followup",
                           f"does {cp_name[m.counterpart]} still owe me a reply",
                           f"{cp_name[m.counterpart].split()[0]} delivery", (m.key,)))
    # a customer (6): the checklist is the count of mails and a part word.
    made = 0
    for c in cps:
        mine = [m for m in mails if m.counterpart == c.key]
        deals = [m for m in mine if m.kind in ("quote", "order", "invoice")
                 and m.received_at.startswith("2026")]
        sums = sorted({str(m.amount) for m in deals if m.amount})[:3]
        if not sums or made == 6:
            continue
        made += 1
        qs.append(Question(n("customer"), "customer",
                           f"what is going on with {c.name} this year",
                           c.name.split()[0],
                           checklist=tuple(sums)))
    # an honest zero (4).
    never, code = NEVER_SOLD
    for word in (never, f"{never} order", f"{code} invoice", f"{never} quote"):
        qs.append(Question(n("zero"), "zero", f"the mail about a {word} that we sold",
                           word, expect_none=True))
    return Fixture(cps, files, mails, tuple(qs))


def _file_scan(files: Sequence[File], m: Mail) -> bool:
    return any(f.scan for f in files if f.key in m.files)


def _followup_faults(fx: Fixture) -> list[str]:
    """The gold of the first follow-up question: sent mails that ask and get no reply."""
    asking = {m.key for m in fx.mails if m.folder == "sent" and "?" in m.body
              and not any(x.folder == "inbox" and x.counterpart == m.counterpart
                          and x.received_at > m.received_at for x in fx.mails)}
    gold1 = next((q for q in fx.questions if q.id == "q-followup-01"), None)
    if gold1 is not None and asking != set(gold1.gold_mails):
        return ["the follow-up gold is not the sent mails that ask and get no reply"]
    return []


def _question_faults(fx: Fixture, keys: set[str]) -> list[str]:
    """The faults of single questions: gold, checklist and one-mail meaning."""
    out: list[str] = []
    names = {c.key: c.name for c in fx.counterparts}
    for q in fx.questions:
        if any(k not in keys for k in q.gold_mails):
            out.append(f"{q.id}: gold is not a mail")
        if q.cls in ("meaning", "file", "followup") and not q.gold_mails:
            out.append(f"{q.id}: no gold")
        if q.cls == "customer" and not q.checklist:
            out.append(f"{q.id}: an empty checklist")
        if q.cls == "meaning" and q.id != "q-meaning-01":
            twins = [m for m in fx.mails if m.kind == "quote"
                     and f"a {m.subject.removeprefix('Quote for ')} to "
                     f"{names[m.counterpart]}" in q.text]
            if len(twins) != 1:
                out.append(f"{q.id}: the text matches {len(twins)} mails, not one")
    return out


def problems(fx: Fixture) -> list[str]:
    """The faults of the set. Empty when it is whole."""
    found: list[str] = []
    if len(fx.mails) != MAILS:
        found.append(f"{len(fx.mails)} mails, not {MAILS}")
    if len(fx.files) != FILES:
        found.append(f"{len(fx.files)} files, not {FILES}")
    if len(fx.counterparts) != COUNTERPARTS:
        found.append("the counterparts are not 20")
    keys = {m.key for m in fx.mails}
    if len(keys) != len(fx.mails):
        found.append("a mail key repeats")
    fkeys = {f.key for f in fx.files}
    if not any(f.scan for f in fx.files):
        found.append("no scan")
    if not any(m.in_reply_to is None and m.subject.startswith("Re:") for m in fx.mails):
        found.append("no reply without In-Reply-To")
    for m in fx.mails:
        if not m.sender.endswith(".example") or not m.recipient.endswith(".example"):
            found.append(f"{m.key}: an address is not made up")
        if any(f not in fkeys for f in m.files):
            found.append(f"{m.key}: an unknown file")
    found.extend(_followup_faults(fx))
    for cls, count in CLASSES.items():
        got = sum(1 for q in fx.questions if q.cls == cls)
        if got != count:
            found.append(f"{cls} has {got} questions, not {count}")
    ids = [q.id for q in fx.questions]
    if len(set(ids)) != len(ids):
        found.append("a question id repeats")
    found.extend(_question_faults(fx, keys))
    return found


@dataclass(frozen=True)
class Answer:
    """What a reader gives for one question."""

    mails: tuple[str, ...] = ()  # mail keys, best first
    files: tuple[tuple[str, int], ...] = ()  # (file key, page)
    number: int | None = None
    text: str = ""
    tokens: int = 0
    millis: int = 0


@dataclass(frozen=True)
class Score:
    questions: int
    recall_at_5: float  # meaning
    file_exact: float  # the file and the page are right
    count_exact: float  # the exact number
    followup_precision: float
    followup_recall: float
    customer_checklist: float
    zero_correct: float
    #: A cited answer names a gold mail. Over the classes that have one.
    citation: float
    tokens_per_turn: float
    millis_p50: int
    per_class: dict[str, float] = field(default_factory=dict)


def _ratio(a: float, b: float) -> float:
    return round(a / b, 4) if b else 0.0


def score(fx: Fixture, answers: Mapping[str, Answer]) -> Score:
    """Score *answers* (question id to answer). A missing answer is a miss and
    an unknown id raises. The result holds no clock and no random value, so the
    same answers give the same score."""
    known = {q.id for q in fx.questions}
    unknown = sorted(set(answers) - known)
    if unknown:
        raise ValueError(f"answers for unknown questions: {unknown}")
    blank = Answer()
    hits = {"meaning": 0, "file": 0, "count": 0, "customer": 0.0, "zero": 0}
    cited = cited_of = 0
    tp = fp = fn = 0
    for q in fx.questions:
        a = answers.get(q.id, blank)
        gold = set(q.gold_mails)
        if q.cls == "meaning":
            hits["meaning"] += bool(gold & set(a.mails[:TOP]))
        elif q.cls == "file":
            hits["file"] += q.gold_file in a.files
        elif q.cls == "count":
            hits["count"] += a.number == q.number
        elif q.cls == "followup":
            got = set(a.mails)
            tp += len(got & gold)
            fp += len(got - gold)
            fn += len(gold - got)
        elif q.cls == "customer":
            low = a.text.lower()
            hits["customer"] += _ratio(sum(c in low for c in q.checklist), len(q.checklist))
        elif q.cls == "zero":
            hits["zero"] += not a.mails and not a.text and a.number in (None, 0)
        if gold:
            cited_of += 1
            cited += bool(gold & set(a.mails))
    n = {c: sum(1 for q in fx.questions if q.cls == c) for c in CLASSES}
    millis = sorted(answers[q].millis for q in answers)
    p50 = millis[max(0, -(-len(millis) // 2) - 1)] if millis else 0
    per = {
        "meaning": _ratio(hits["meaning"], n["meaning"]),
        "file": _ratio(hits["file"], n["file"]),
        "count": _ratio(hits["count"], n["count"]),
        "followup": _ratio(2 * tp, 2 * tp + fp + fn),
        "customer": _ratio(hits["customer"], n["customer"]),
        "zero": _ratio(hits["zero"], n["zero"]),
    }
    return Score(
        questions=len(fx.questions), recall_at_5=per["meaning"], file_exact=per["file"],
        count_exact=per["count"], followup_precision=_ratio(tp, tp + fp),
        followup_recall=_ratio(tp, tp + fn), customer_checklist=per["customer"],
        zero_correct=per["zero"], citation=_ratio(cited, cited_of),
        tokens_per_turn=_ratio(sum(a.tokens for a in answers.values()), len(answers)),
        millis_p50=p50, per_class=per)


def report(s: Score) -> str:
    """The text of a run, for the task comment."""
    rows = [f"{k:9s} {v:.3f}" for k, v in s.per_class.items()]
    return "\n".join([
        f"MIQ-1 mail measurement, {s.questions} questions",
        *rows,
        f"recall@5 {s.recall_at_5:.3f}  file+page {s.file_exact:.3f}  "
        f"exact {s.count_exact:.3f}  citation {s.citation:.3f}",
        f"follow-up precision {s.followup_precision:.3f}  recall {s.followup_recall:.3f}",
        f"tokens/turn {s.tokens_per_turn:.0f}  p50 {s.millis_p50} ms",
    ])


if __name__ == "__main__":  # python -m evals.search_company.mail_intel
    fx = build()
    bad = problems(fx)
    print(f"mails={len(fx.mails)} files={len(fx.files)} questions={len(fx.questions)} "
          f"sha256={fx.digest()[:16]}")
    for line in bad:
        print("FAULT:", line)
    raise SystemExit(1 if bad else 0)
