"""FO-70a: the WhatsApp group trial shares nothing, and it sends nothing.

Spec: ``project-docs/specs/front_office_apps.md`` section 2.7, TR3, TR5 and
TR6. The service is Go (``apps/services/wa_group_trial``), so these tests read
its text. Its own ``go test`` proves the behaviour, and pr-check runs both.

``sources.txt`` of the service names each of its Go files, and a Go test keeps
that list whole. So this file lists no folder by itself.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps/services/wa_group_trial"
UNIT = ROOT / "deploy/hostinger/acb-wa-group-trial.service"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _code(text: str, comment: str) -> str:
    """The text with no comment, so that a comment may name a banned word."""
    return re.sub(rf"(?m)(?:^|(?<=\s)){re.escape(comment)}.*$", "", text)


SOURCES = {
    name: _code(_read(SERVICE / name), "//") for name in _read(SERVICE / "sources.txt").split()
}
#: What runs. A test file may name a banned call to prove that it is banned.
RUNS = {name: text for name, text in SOURCES.items() if not name.endswith("_test.go")}
GO_MOD = _read(SERVICE / "go.mod")
UNIT_LINES = [ln.strip() for ln in _code(_read(UNIT), "#").splitlines() if ln.strip()]


def _unit(key: str) -> list[str]:
    return [ln.split("=", 1)[1] for ln in UNIT_LINES if ln.startswith(f"{key}=")]


def test_the_scan_reads_the_service() -> None:
    """The companion: a scan of nothing passes each test below."""
    assert {"main.go", "config.go", "gateway.go", "relay.go", "whatsapp.go", "store.go"} <= set(
        RUNS
    )
    assert "whatsmeow.NewClient(" in RUNS["whatsapp.go"]


# ── TR3: the four assertions ─────────────────────────────────────────────


def test_it_never_names_the_env_file_of_the_app() -> None:
    texts = {
        **SOURCES,
        "go.mod": GO_MOD,
        "README.md": _read(SERVICE / "README.md"),
        "the unit": _read(UNIT),
    }
    for name, text in texts.items():
        assert "app/.env" not in text, name
    assert _unit("EnvironmentFile") == ["/etc/acb-wa-group-trial/env"]
    # The unit names the app tree once, to hide it.
    assert [ln for ln in UNIT_LINES if "/opt/acb" in ln] == [
        "InaccessiblePaths=-/opt/acb -/etc/acb -/etc/sudoers.d"
    ]


def test_it_imports_nothing_of_the_old_bridge_or_of_the_meta_app() -> None:
    banned = re.compile(
        r"routes[/.]whatsapp|whatsapp_bridge|whatsapp_ingestion|graph\.facebook\.com|1026010120498250|\bWHATSAPP_"
    )
    for name, text in {**SOURCES, "go.mod": GO_MOD}.items():
        assert not banned.search(text), f"{name}: {banned.search(text)}"
    # A local path in go.mod is a way to import from the rest of the repo.
    assert not re.search(r"^\s*replace\b", GO_MOD, re.MULTILINE)


def test_it_writes_no_wa_table() -> None:
    for name, text in SOURCES.items():
        tables = re.findall(r"\bwa_(?!group_trial\b)[a-z_]+", text)
        assert not tables, f"{name} names {tables}"
    # It has one table of its own, in its own file. whatsmeow makes the others.
    statement = re.compile(
        r"\b(?:INSERT INTO|UPDATE|DELETE FROM|FROM|TABLE IF NOT EXISTS|TABLE)\s+(\w+)"
    )
    assert {t for text in RUNS.values() for t in statement.findall(text)} == {"stopped_groups"}
    assert not re.search(r"postgres|pgx|lib/pq", GO_MOD + "".join(RUNS.values()), re.IGNORECASE)


def test_a_missing_secret_stops_the_start() -> None:
    """The behaviour is TestAMissingOrUnsafeSettingRefusesTheStart of
    config_test.go. This test keeps its cases, and the check itself."""
    config = RUNS["config.go"]
    assert re.search(r"minSecretChars\s*=\s*32\b", config)
    assert 'getenv("WA_GROUP_TRIAL_SECRET"); len(c.secret) < minSecretChars' in config
    for case in (
        "no secret",
        "a short secret",
        "no gateway",
        "a gateway outside",
        "a gateway on the LAN",
        "no key file",
        "a key open to the world",
    ):
        assert f'"{case}":' in SOURCES["config_test.go"], case


# ── TR5: it sends nothing ────────────────────────────────────────────────

#: Each name is a call of the whatsmeow client that reaches other people, or
#: that changes the account. listen_test.go bans every call that is not on its
#: short list, so this one is the second lock.
SENDS = re.compile(
    r"\.(?:Send(?!er)\w+|MarkRead|SubscribePresence|JoinGroup\w+|SetGroup\w+|CreateGroup|LeaveGroup|UpdateGroup\w+"
    r"|LinkGroup|UnlinkGroup|RevokeMessage|Build\w+|SetForceActiveDeliveryReceipts|SetStatusMessage"
    r"|SetPrivacySetting|SetDefaultDisappearingTimer|SetDisappearingTimer|UpdateBlocklist|RejectCall"
    r"|Upload\w*|Download\w*|NewsletterMarkViewed|NewsletterSendReaction|NewsletterSubscribeLiveUpdates|NewsletterToggleMute|FollowNewsletter|CreateNewsletter|AcceptTOSNotice|PairPhone"
    r"|Encrypt\w+|MarkNotDirty|Logout|DangerousInternals)\b"
)


def test_the_source_sends_nothing() -> None:
    for name, text in RUNS.items():
        assert not SENDS.search(text), f"{name}: {SENDS.search(text)}"


@pytest.mark.parametrize(
    "call",
    [
        "client.SendMessage(",
        "wa.MarkRead(",
        "c.SendPresence",
        "c.JoinGroupWithLink(",
        "client.BuildEdit(",
        "client.DangerousInternals()",
    ],
)
def test_the_scan_sees_a_call_that_sends(call: str) -> None:
    assert SENDS.search(f"	_ = {call}x")


def test_the_acknowledgement_waits_for_the_gateway() -> None:
    """The behaviour is TestWhatsmeowHoldsBackTheAcknowledgement of ack_test.go."""
    assert "client.SynchronousAck = true" in RUNS["whatsapp.go"]
    assert "client.EnableDecryptedEventBuffer = true" in RUNS["whatsapp.go"]
    assert "func TestWhatsmeowHoldsBackTheAcknowledgement(" in SOURCES["ack_test.go"]


# ── TR6, TR10 and the unit ───────────────────────────────────────────────


def test_the_key_of_the_store_is_a_credential_of_its_own() -> None:
    assert _unit("LoadCredential") == ["store-key:/etc/acb-wa-group-trial/store.key"]
    assert "WA_GROUP_TRIAL_KEY_FILE=%d/store-key" in _unit("Environment")
    assert 'RawQuery: "vfs=xts"' in RUNS["store.go"]


def test_the_keys_never_reach_swap_or_a_core_file() -> None:
    """Fix 8 of the review. The keys sit in the memory of the process, and no
    key protects swap or a core file (TR6)."""
    assert _unit("MemorySwapMax") == ["0"]
    assert _unit("LimitCORE") == ["0"]


def test_systemd_never_restarts_after_a_ban() -> None:
    codes = dict(re.findall(r"^\s*(exit\w+)\s*=\s*(\d+)", RUNS["main.go"], re.MULTILINE))
    assert _unit("RestartPreventExitStatus") == [f"{codes['exitEnded']} {codes['exitRefused']}"]
    assert codes["exitFailed"] not in (codes["exitEnded"], codes["exitRefused"])
    assert _unit("Restart") == ["on-failure"] and _unit("RestartSec") == ["60"]
    assert _unit("StartLimitIntervalSec") == ["3600"] and _unit("StartLimitBurst") == ["5"]


def test_no_script_starts_the_trial() -> None:
    """The pairing and the first start are owner acts (TR10). The apply copies
    each unit file of the repo, and that is all it may do with this one."""
    for script in (
        "scripts/vps_apply.sh",
        "deploy/hostinger/deploy.sh",
        "deploy/hostinger/bootstrap.sh",
        "deploy/gcp/bootstrap.sh",
        "deploy/gcp/deploy.sh",
    ):
        text = _read(ROOT / script)
        assert "wa-group-trial" not in text and "wa_group_trial" not in text, script


OWNER_SCRIPT = ROOT / "deploy/hostinger/wa_group_trial.sh"


def test_the_owner_script_starts_only_on_purpose() -> None:
    """Step 4 of the slice: one command starts the service once the SIM is
    paired. It refuses with no pairing or with the door closed, it never
    enables the unit, and it prints no secret."""
    text = _code(_read(OWNER_SCRIPT), "#")
    start = text[text.index("  start)"):text.index("  stop)")]
    assert start.index('session.db" ] || die') < start.index("systemctl start")
    assert start.index("door_open || die") < start.index("systemctl start")
    # The owner may enable it by hand. The script never does.
    assert not re.search(r"^\s*systemctl (?:enable|--now)|enable --now", text, re.MULTILINE)
    # A key or a secret is never written to the screen.
    assert not re.search(r"cat [^\n]*\$ETC|echo [^\n]*\$secret|printf [^\n]*store\.key", text)
    assert "MemorySwapMax=0" in text and "LimitCORE=0" in text
    # The install puts the org line in the app env EMPTY: the door stays closed.
    assert "\\nWA_GROUP_TRIAL_ORG=\\nWA_GROUP_TRIAL_SECRET=%s\\n" in _read(OWNER_SCRIPT)


# ── The wire contract with FO-71a ────────────────────────────────────────

EXAMPLE = json.loads(_read(SERVICE / "contract/example.json"))
SCHEMA = json.loads(_read(SERVICE / "contract/ingest.schema.json"))


def _valid(body: dict) -> bool:
    return jsonschema.Draft202012Validator(SCHEMA).is_valid(body)


def test_the_example_matches_the_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    jsonschema.Draft202012Validator(SCHEMA).validate(EXAMPLE)
    assert [m["op"] for m in EXAMPLE["messages"]] == ["new", "edit", "delete"]


@pytest.mark.parametrize(
    "change",
    [
        {"sender_phone": "777000111222333@lid"},
        {"sender_phone": "+919800000002"},
        {"op": "react"},
        {"target_id": "3EB0X"},
        {"op": "edit"},
        {"kind": "system"},
        {"by_admin": True},
        {"sent_at": "2026-12-10T18:30:00+05:30"},
        {"body": "x" * 65537},
        {"organization_id": "7d0c"},
    ],
)
def test_the_schema_refuses_a_wrong_message(change: dict) -> None:
    body = copy.deepcopy(EXAMPLE)
    body["messages"][0].update(change)
    assert _valid(EXAMPLE) and not _valid(body)


@pytest.mark.parametrize(
    "change",
    [
        {"organization_id": "7d0c"},
        {"messages": []},
        {"group_id": "919800000002@s.whatsapp.net"},
    ],
)
def test_the_schema_refuses_a_wrong_batch(change: dict) -> None:
    assert not _valid({**EXAMPLE, **change})


GAPS = json.loads(_read(SERVICE / "contract/gap.example.json"))


def test_the_gap_examples_match_the_schema() -> None:
    """Fix 3 of the review: the contract reports a hole."""
    assert [g["gap"]["reason"] for g in GAPS] == ["offline", "undecryptable"]
    for body in GAPS:
        jsonschema.Draft202012Validator(SCHEMA).validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"gap": {"reason": "offline", "from": "2026-12-10T13:00:00Z", "to": "2026-12-10T13:00:00Z", "message_id": "X"}},
        {"group_id": "1@g.us", "gap": {"reason": "offline", "from": "2026-12-10T13:00:00Z",
                                       "to": "2026-12-10T13:00:00Z", "message_id": ""}},
        {"gap": {"reason": "undecryptable", "from": "2026-12-10T13:00:00Z", "to": "2026-12-10T13:00:00Z",
                 "message_id": "X"}},
        {"gap": {"reason": "lost", "from": "2026-12-10T13:00:00Z", "to": "2026-12-10T13:00:00Z", "message_id": ""}},
        {**EXAMPLE, "gap": GAPS[0]["gap"]},
    ],
)
def test_the_schema_refuses_a_wrong_gap(body: dict) -> None:
    assert not _valid(body)


def test_each_message_of_the_contract_fits_the_one_writer() -> None:
    """The service feeds ``ingest_messages`` on main (team_chats.md §5), and no
    second store. FO-71a maps each field of the wire to one field of
    ``SourceMessage``. This proves that the map exists and that the writer
    takes each value of the contract."""
    from datetime import datetime

    from gateway.team_channels import ingest

    assert "trial" in ingest.SOURCES
    props = SCHEMA["$defs"]["message"]["properties"]
    assert set(props["kind"]["enum"]) - {"system"} <= set(ingest.KINDS)
    assert props["body"]["maxLength"] == ingest.MAX_BODY
    assert props["sender_name"]["maxLength"] == ingest.MAX_LABEL
    assert props["media_name"]["maxLength"] <= ingest.MAX_MEDIA_NAME
    assert props["id"]["maxLength"] <= 255
    for m in EXAMPLE["messages"]:
        if m["op"] == "delete":
            continue
        row = ingest._row(ingest.SourceMessage(
            source_key=m["id"],
            sent_at=datetime.fromisoformat(m["sent_at"].replace("Z", "+00:00")),
            kind=m["kind"], sender_label=m["sender_name"] or None,
            sender_address=m["sender_phone"] or None, sender_id=m["sender_id"],
            body=m["body"], media_name=m["media_name"] or None,
            edited=m["op"] == "edit", reply_to_key=m["reply_to_id"] or None,
        ))
        assert row["source_key"] == m["id"]
        # A LID is never stored as a phone.
        assert ingest._digits(m["sender_id"]) is None or m["sender_id"].endswith("@s.whatsapp.net")
        assert row["sender_address"] == (m["sender_phone"] or None)


# ── CI ───────────────────────────────────────────────────────────────────


def test_the_go_job_is_not_a_required_check() -> None:
    """Fix 9 of the review. An outage of the Go image must not stop a merge of
    the rest of the repo. The merge bot and branch protection name the same
    seven checks."""
    text = _read(ROOT / ".github/workflows/pr-check.yml")
    jobs = yaml.safe_load(text)["jobs"]
    name = jobs["wa-group-trial"]["name"]
    for job_id, job in jobs.items():
        needs = job.get("needs", [])
        assert "wa-group-trial" not in ([needs] if isinstance(needs, str) else needs), job_id
    stated = re.search(r"Required checks: ([^\"]+)\.", text)
    assert stated and "Secret scan" in stated.group(1)
    assert "WhatsApp" not in stated.group(1)
    bot = _read(ROOT / "tests/unit/test_merge_bot.py")
    assert '"Secret scan"' in bot and name not in bot


def test_pr_check_runs_the_go_tests() -> None:
    jobs = yaml.safe_load(_read(ROOT / ".github/workflows/pr-check.yml"))["jobs"]
    job = jobs["wa-group-trial"]
    run = job["steps"][-1]["run"]
    assert '-v "$PWD/apps/services/wa_group_trial:/src:ro" -w /src golang:1.26' in run
    assert "go vet ./... && go test ./..." in run
    changes = jobs["changes"]["steps"][-1]["run"]
    assert "hit '^apps/services/wa_group_trial/'" in changes
    # A diff that cannot be read must run this job too.
    assert re.search(r"for a in [a-z_ ]*\bwa_group_trial\b", changes)
