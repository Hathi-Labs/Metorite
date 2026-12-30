"""The WhatsApp link service shares nothing, and it sends two things only.

Spec: ``project-docs/specs/front_office_apps.md`` section 2.7, TR3, TR5 and
TR6, and ``project-docs/specs/team_chats.md`` section 7.12 (D272, TC-WA-2):
one linked device for each org. The service is Go
(``apps/services/wa_group_trial``), so these tests read its text. Its own
``go test`` proves the behaviour, and pr-check runs both.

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

from tests.unit._shell_text import shell_code

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps/services/wa_group_trial"
UNIT = ROOT / "deploy/hostinger/acb-wa-group-trial.service"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _code(text: str, comment: str) -> str:
    """The text with no comment, so that a comment may name a banned word.
    For a shell script, use ``_sh``: this strip does not see quotes."""
    return re.sub(rf"(?m)(?:^|(?<=\s)){re.escape(comment)}.*$", "", text)


def _sh(text: str) -> str:
    """A shell script with no comment. One pass from left to right reads the
    quotes and the comments together. So a ``#`` in a string is not a
    comment, and ``note "step #2"; systemctl start x`` keeps the start."""
    return shell_code(text)


def _is_shell(path: Path) -> bool:
    if path.suffix == ".sh":
        return True
    with path.open("rb") as f:
        return re.match(rb"#![^\n]*\b(?:ba|da|z)?sh\b", f.read(64)) is not None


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
    assert {
        "main.go", "config.go", "gateway.go", "relay.go", "whatsapp.go", "store.go",
        "seal.go", "control.go", "devices.go", "adopt.go", "send.go", "direct.go", "direct_store.go",
    } <= set(RUNS)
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
    # It has six tables of its own, in its own file: the stopped groups, the
    # org that the store records (TC-WA-2), the messages that Mira answered
    # (FO-71b part 3), and the mark, the people and the sent ids of the direct
    # messages (WN-10). whatsmeow makes the others.
    statement = re.compile(
        r"\b(?:INSERT INTO|UPDATE|DELETE FROM|FROM|TABLE IF NOT EXISTS|TABLE)\s+(\w+)"
    )
    assert {t for text in RUNS.values() for t in statement.findall(text)} == {
        "stopped_groups",
        "device_org",
        "answered",
        "direct_on",
        "direct_people",
        "direct_sent",
    }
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


# ── TR5: it sends two things ────────────────────────────────────────────────

#: Each name is a call of the whatsmeow client that reaches other people, or
#: that changes the account. listen_test.go bans every call that is not on its
#: short list, so this one is the second lock.
SENDS = re.compile(
    r"\.(?:Send(?!er)\w+|MarkRead|SubscribePresence|JoinGroup\w+|SetGroup\w+|CreateGroup|LeaveGroup|UpdateGroup\w+"
    r"|LinkGroup|UnlinkGroup|RevokeMessage|Build\w+|SetForceActiveDeliveryReceipts|SetStatusMessage"
    r"|SetPrivacySetting|SetDefaultDisappearingTimer|SetDisappearingTimer|UpdateBlocklist|RejectCall"
    r"|Upload\w*|Download(?!ableMessage)\w+|NewsletterMarkViewed|NewsletterSendReaction|NewsletterSubscribeLiveUpdates|NewsletterToggleMute|FollowNewsletter|CreateNewsletter|AcceptTOSNotice|PairPhone"
    r"|Encrypt\w+|MarkNotDirty|DangerousInternals)\b"
)


#: The two sends: the answer of Mira to a message that tagged her (FO-71b part
#: 3), and the direct message to a linked member (WN-10, D286).
SEND_ANSWER = "device.SendMessage(ctx, a.group, &waE2E.Message{ExtendedTextMessage:"
SEND_DIRECT = "device.SendMessage(ctx, to, &waE2E.Message{ExtendedTextMessage:"


def test_the_source_sends_two_things_and_nothing_else() -> None:
    for send in (SEND_ANSWER, SEND_DIRECT):
        assert {n: t.count(send) for n, t in RUNS.items() if send in t} == {"whatsapp.go": 1}
    for name, text in RUNS.items():
        rest = text.replace(SEND_ANSWER, "").replace(SEND_DIRECT, "")
        rest = re.sub(r"whatsmeow\.Send(?:RequestExtra|Response)\b", "", rest)
        assert not SENDS.search(rest), f"{name}: {SENDS.search(rest)}"


def _callers(function: str) -> dict[str, int]:
    call = rf"(?<!func )(?<!\*sessionStore\) ){function}\("  # not its definition
    return {n: len(re.findall(call, t)) for n, t in RUNS.items() if re.search(call, t)}


def _in_order(body: str, steps: list[str]) -> None:
    at = [body.index(step) for step in steps]
    assert at == sorted(at), steps


def test_one_call_reaches_the_send_and_the_rules_come_first() -> None:
    """``send.go`` holds its own rules, so the gateway cannot make it post freely."""
    assert _callers("postAnswer") == {"send.go": 1}
    _in_order(RUNS["send.go"].split("func (f *fleet) answer(", 1)[1],
              ["answering.TryLock()", "heard.find(", "heardFor", "GetJoinedGroups(", "facts.timer",
               "markAnswered(", "postAnswer("])
    # No list of the mentioned people, so "@all" in a text is only text.
    for name, text in RUNS.items():
        assert not re.search(r"MentionedJID:|NonJIDMentions:|GroupMentions:", text), name


def test_the_direct_send_goes_to_a_linked_person_only() -> None:
    """WN-10 (D286): ``direct.go`` checks the switch and takes the lock, and one
    transaction of ``direct_store.go`` then checks the id, the person and the
    limits before it writes the mark. The address comes from that list, and
    never from the request. The behaviour is in ``direct_test.go``."""
    assert _callers("postDirect") == {"direct.go": 1}
    body = RUNS["direct.go"].split("func (f *fleet) sendDirect(", 1)[1]
    _in_order(body, ["isConnected()", "direct.on.Load()", "direct.busy.TryLock()",
                     "s.markDirect(", "types.ParseJID(to)", "postDirect(ctx, client, address, ask)"])
    assert _callers("markDirect") == {"direct.go": 1}
    _in_order(RUNS["direct_store.go"].split("markDirect(", 1)[1],
              ['why = "sent"', "FROM direct_people WHERE phone = ?", 'why = "not_linked"',
               'why = "no_message"', 'why = "day_limit"', 'why = "too_soon"',
               "INSERT INTO direct_sent"])
    # The list grows in one place: after the gateway said `linked`.
    assert _callers("keepDirectPerson") == {"direct.go": 1}
    _in_order(RUNS["direct.go"], ['if said.Person == "linked" {', "keepDirectPerson("])


def test_the_direct_messages_start_off() -> None:
    """A release restarts the service while each switch is off. Only the mark of
    the store turns the direct messages on, and only ``/v2/direct-mode`` sets it."""
    assert "directLine" in RUNS["relay.go"]
    stores = {n: re.findall(r"direct\.on\.Store\(([^\n]*)\)", t) for n, t in RUNS.items()}
    assert {n: v for n, v in stores.items() if v} == {
        "devices.go": ["d.store.isDirectOn(ctx)"], "direct.go": ["false", "false", "on"]}
    assert "if r.direct.on.Load() {" in RUNS["relay.go"].split("func (r *relay) onMessage(", 1)[1][:80]


def test_only_the_voice_path_downloads() -> None:
    """TC-8c and FILES-1b: one call gets a voice note or a file that the
    gateway asked for (team_chats.md §7.11 item 2, §7.15.3)."""
    calls = {name: len(re.findall(r"\.Download\(", text)) for name, text in RUNS.items()}
    assert {name: n for name, n in calls.items() if n} == {"voice.go": 1}


def test_the_limits_of_a_note_are_the_ones_of_the_gateway() -> None:
    """TC-8c: the two halves hold the same numbers, or a note gets a 503, a 413
    or a refusal that nobody asks about again (team_chats.md §7.11)."""
    from acb_skills import voice_note
    from gateway.routes.team_chats import wa_door
    from gateway.team_channels import files

    go = {name: eval(value.replace("<<", "* 2 **"))
          for text in (RUNS["voice.go"], RUNS["gateway.go"])
          for name, value in re.findall(r"^\s*(\w+)\s+= (\d+(?: << \d+)?)\s*$", text, re.MULTILINE)}
    assert go["voiceSlots"] == wa_door.VOICE_SLOTS
    assert go["maxVoiceRequest"] == wa_door.MAX_VOICE
    assert go["maxVoiceBytes"] == voice_note.MAX_BYTES == files.MAX_BYTES
    assert go["maxVoiceSeconds"] == voice_note.MAX_SECONDS


def test_the_logout_is_the_only_new_act() -> None:
    """TC-WA-2 (D272): the pairing and the logout are the only acts of the
    service at WhatsApp, beside the two sends. One call of ``Logout`` stands in ``devices.go``, the
    control path of ``/v2/logout``, and ``listen_test.go`` allows that one
    name beside the pairing."""
    calls = {name: len(re.findall(r"\.Logout\(", text)) for name, text in RUNS.items()}
    assert {name: n for name, n in calls.items() if n} == {"devices.go": 1}
    allowed = re.search(r"var allowed = \[\]string\{(.*?)\}", SOURCES["listen_test.go"], re.DOTALL)
    assert allowed and set(re.findall(r'"(\w+)"', allowed.group(1))) == {
        "AddEventHandlerWithSuccessStatus", "Connect", "DecryptSecretEncryptedMessage",
        "Disconnect", "Download", "GetJoinedGroups", "GetQRChannel", "Logout", "SendMessage",
        "SetMediaHTTPClient",
    }


@pytest.mark.parametrize(
    "call",
    [
        "client.SendMessage(",
        "wa.MarkRead(",
        "c.SendPresence",
        "c.JoinGroupWithLink(",
        "client.BuildEdit(",
        "client.DangerousInternals()",
        "client.DownloadAny(",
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


def test_systemd_restarts_on_a_failure_only() -> None:
    """TC-WA-2: a logout or a ban stops one device, never the process. So the
    one code that stops a restart is a missing or unsafe setting."""
    codes = dict(re.findall(r"^\s*(exit\w+)\s*=\s*(\d+)", RUNS["main.go"], re.MULTILINE))
    assert "exitEnded" not in codes
    assert _unit("RestartPreventExitStatus") == [codes["exitRefused"]]
    assert codes["exitFailed"] != codes["exitRefused"]
    assert _unit("Restart") == ["on-failure"] and _unit("RestartSec") == ["60"]
    assert _unit("StartLimitIntervalSec") == ["3600"] and _unit("StartLimitBurst") == ["5"]


OWNER_SCRIPT = ROOT / "deploy/hostinger/wa_group_trial.sh"
APPLY = ROOT / "scripts/vps_apply.sh"


def test_the_release_starts_the_unit_only_when_it_is_enabled() -> None:
    """TC-WA-2 done-when 10 (it replaces ``test_no_script_starts_the_trial``).
    On Metorite production, the owner's first ``enable --now`` is the last
    TR10 act. After it, the apply builds and restarts the unit on each
    release, and only when the unit is enabled. On Aroh (task 6398), the TR10
    act is ``AROH_WA_LINK=on`` and ``infra.sh configure``, and
    ``deploy/gcp/wa_link.sh`` is the ONE script that enables or starts the
    unit, after the switch reads ``on``. No other deploy script names the
    service (the ops agent of Aroh lists it for ``status`` only)."""
    for script in (
        "deploy/hostinger/deploy.sh",
        "deploy/hostinger/bootstrap.sh",
        "deploy/gcp/bootstrap.sh",
        "deploy/gcp/deploy.sh",
    ):
        text = _read(ROOT / script)
        assert "wa-group-trial" not in text and "wa_group_trial" not in text, script
    apply = _sh(_read(APPLY))
    block = apply[apply.index('wa_unit="acb-wa-group-trial"'):]
    block = block[: block.index("\nfi\n") + 4]
    outside = apply.replace(block, "")
    assert "wa-group-trial" not in outside and "wa_group_trial" not in outside
    gate = block.index('if systemctl is-enabled --quiet "$wa_unit"')
    assert gate < block.index("wa_group_trial.sh\" release")
    assert not re.search(r"systemctl (?:enable|start|restart)", block)
    assert not _starts(block), _starts(block)
    # `release` checks the same gate again before it builds or restarts.
    owner = _sh(_read(OWNER_SCRIPT))
    release = owner[owner.index("  release)"):]
    assert release.index('systemctl is-enabled --quiet "$unit"') < release.index("build_binary")
    # try-restart: a unit that the owner stopped stays stopped.
    assert 'systemctl try-restart "$unit"' in release
    assert not re.search(r"systemctl (?:restart|start|enable)\b", release)
    assert [verb for _, verb in _starts(release)] == ["try-restart"]

    # Aroh: the one starter, behind its switch.
    _aroh_has_one_starter_behind_its_switch()


#: The files of deploy/gcp that may name the service. Any other file, of any
#: type, must not name it in its code: no unit, no Wants=, no Python and no
#: other script.
AROH_NAMERS = {"wa_link.sh", "aroh-ops-agent.sh"}
#: The systemctl verbs that never start, enable or pull in a unit. Every
#: other verb is a start: reenable, preset, link, try-reload-or-restart, a
#: verb in a variable, and a verb that no one wrote yet. A new safe verb
#: fails the fence until a review adds it here.
NOT_STARTS = frozenset(
    {"cat", "daemon-reload", "disable", "is-active", "is-enabled", "is-failed", "show",
     "status", "stop"}
)  # fmt: skip
#: One call of systemctl: its options, its verb, and the rest of the command.
#: The verb is the first word that is not an option. So an option with a
#: value (`-p X start`) or a line break (`systemctl \`) gives a verb that is
#: not in NOT_STARTS, and the fence fails closed.
SYSTEMCTL_CALL = re.compile(r"(?<![\w-])systemctl(?![\w-])((?:[ \t]+-\S*)*)[ \t]*(\S*)([^\n;&|]*)")


def _starts(text: str) -> list[tuple[int, str]]:
    """Each systemctl call in ``text`` that can start or enable a unit, as
    (offset, verb). A call is a start when its verb is not in NOT_STARTS, or
    when it has ``--now`` in any place and its verb is not ``disable``."""
    found = []
    for m in SYSTEMCTL_CALL.finditer(text):
        opts, verb, rest = m.groups()
        now = "--now" in (opts + " " + rest).split()
        if verb not in NOT_STARTS or (now and verb != "disable"):
            found.append((m.start(), verb))
    return found


def _aroh_has_one_starter_behind_its_switch() -> None:
    """TR10 on Aroh (task 6398, Ishaan 2026-12-17): ``deploy/gcp/wa_link.sh``
    is the ONE Aroh file that enables or starts the unit, and only in the
    ``on`` part of ``cmd_apply``, after the switch reads ``on``. It calls
    the shared script only with ``files`` and ``install``, which start
    nothing. A systemctl call counts as a start unless its verb is in
    NOT_STARTS, so a verb in a variable (``systemctl "$verb"``) is a start
    too. ADVISORY: a text fence cannot see a name that a script builds from
    parts (``"wa-group-""trial"``), or systemctl through a variable
    (``"$SYSTEMCTL"``). It also does not see a start that does not use
    systemctl: ``service``, ``systemd-run``, a ``StartUnit`` call through
    ``busctl`` or ``dbus-send``, an ``ln`` into a ``.wants`` folder, a run
    of ``"$WA_BIN"`` itself, or an ``eval`` of a built name. Review catches
    those."""
    gcp = ROOT / "deploy/gcp"
    dropins = gcp / "units" / "acb-wa-group-trial.service.d"
    for path in sorted(p for p in gcp.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(gcp)
        if path.suffix == ".md" or dropins in path.parents or path.name in AROH_NAMERS:
            continue
        text = _sh(_read(path)) if _is_shell(path) else _code(_read(path), "#")
        assert "wa-group-trial" not in text and "wa_group_trial" not in text, str(rel)
    # The ops agent names the unit only on its UNITS= line, for `status`.
    agent = _sh(_read(gcp / "aroh-ops-agent.sh"))
    named = [ln for ln in agent.splitlines() if "wa-group-trial" in ln or "wa_group_trial" in ln]
    assert len(named) == 1 and named[0].startswith("UNITS="), named
    assert not _starts(named[0])
    # The drop-ins add no [Install] section: they never pull the unit in.
    for conf in dropins.glob("*.conf"):
        assert "[Install]" not in _read(conf), conf.name

    link = _sh(_read(gcp / "wa_link.sh"))
    apply_ = link.index("cmd_apply() {")
    apply_end = link.index("\n}\n", apply_)
    read_at = link.index('sw="$(switch)"', apply_)
    off_at = link.index('if [ "$sw" = off ]; then', read_at)
    on_from = link.index("return 0", off_at)
    # Every systemctl call in the file, in any function (cmd_secret runs at
    # each render, with the switch off too). Only three calls may start the
    # unit: enable, start and restart, in the `on` part of cmd_apply.
    starts = _starts(link)
    assert sorted(verb for _, verb in starts) == ["enable", "restart", "start"], starts
    for at, _ in starts:
        assert on_from < at < apply_end, link[at : link.index("\n", at)]
    for act in ("enable", "start", "restart"):
        assert len(re.findall(rf'\bsystemctl {act} "\$WA_UNIT"', link)) == 1, act
    # The shared script: `files` and `install` only, and only through shared().
    calls = re.findall(r"\bshared\s+(\S+)", link)
    assert sorted(set(calls)) == ["files", "install"], calls
    assert link.count('"$WA_SHARED"') == 1 and link.count("$HOSTINGER_DIR") == 1
    assert link.index("shared install", apply_) > on_from
    assert "aroh-wa-link" in link[link.index("switch() {") :]


def test_the_owner_script_starts_only_on_purpose() -> None:
    """The script never enables the unit, it backs up the state folder before
    ``adopt``, and it prints no secret. The flag TEAM_CHATS_CONNECT_ORGS opens
    the door of the gateway, so the script writes no org (D272)."""
    text = _sh(_read(OWNER_SCRIPT))
    # The owner enables it by hand, once. The script never does.
    assert not re.search(r"^\s*systemctl (?:enable|--now)|enable --now", text, re.MULTILINE)
    # A key or a secret is never written to the screen.
    assert not re.search(r"cat [^\n]*\$etc|echo [^\n]*\$secret|printf [^\n]*store\.key", text)
    assert "MemorySwapMax=0" in text and "LimitCORE=0" in text
    assert "WA_GROUP_TRIAL_ORG" not in _read(OWNER_SCRIPT) and "door_open" not in text
    adopt = text[text.index("  adopt)"):text.index("  resume)")]
    assert adopt.index("backup_state") < adopt.index("as_service adopt")
    assert adopt.index("systemctl is-active --quiet") < adopt.index("backup_state")
    backup = text[text.index("backup_state() {"):]
    backup = backup[: backup.index("\n}\n")]
    assert "umask 077" in backup and 'chmod 0600 "$to"' in backup
    # It keeps the mode of /var/backups, and writes in a folder of its own.
    assert 'install -d -o root -g root -m 0700 "$own"' in backup
    assert not re.search(r'(?:install -d|chmod)[^\n]*"\$backups"', backup)


# ── The wire contract, version 2 (team_chats.md §7.12.2) ─────────────────

VECTORS = json.loads(_read(SERVICE / "contract/v2/vectors.json"))
SCHEMA = json.loads(_read(SERVICE / "contract/v2/ingest.schema.json"))
INGEST = [json.loads(c["plaintext"]) for c in VECTORS["cases"] if c["request_schema"] == "ingest"]
EXAMPLE = next(b for b in INGEST if "messages" in b)


def _valid(body: dict) -> bool:
    return jsonschema.Draft202012Validator(SCHEMA).is_valid(body)


def test_the_example_matches_the_schema() -> None:
    """Version 1 is gone (TC-WA-2): ``contract/v2`` is the one contract."""
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    for body in INGEST:
        jsonschema.Draft202012Validator(SCHEMA).validate(body)
    assert not (SERVICE / "contract/example.json").exists()
    assert not (SERVICE / "contract/ingest.schema.json").exists()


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
        {"mentions_me": "yes"},
        {"op": "edit", "target_id": "3EB0X", "mentions_me": True},
        {"mentioned": ["919800000002@s.whatsapp.net"]},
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
        {"device": ""},
        {"device": "777000111222333@lid"},
        {"messages": [EXAMPLE["messages"][0]] * 101},
    ],
)
def test_the_schema_refuses_a_wrong_batch(change: dict) -> None:
    assert not _valid({**EXAMPLE, **change})


DEVICE = EXAMPLE["device"]
GAPS = [
    next(b for b in INGEST if "gap" in b),
    {"device": DEVICE, "group_id": "120363000000000001@g.us", "gap": {
        "reason": "undecryptable", "from": "2026-12-10T13:10:00Z", "to": "2026-12-10T13:10:00Z",
        "message_id": "3EB0A1B2C3D4E5F60009"}},
]


def test_the_gap_examples_match_the_schema() -> None:
    """Fix 3 of the review: the contract reports a hole."""
    assert [g["gap"]["reason"] for g in GAPS] == ["offline", "undecryptable"]
    for body in GAPS:
        jsonschema.Draft202012Validator(SCHEMA).validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {"device": DEVICE, "gap": {"reason": "offline", "from": "2026-12-10T13:00:00Z",
                                   "to": "2026-12-10T13:00:00Z", "message_id": "X"}},
        {"device": DEVICE, "group_id": "1@g.us", "gap": {"reason": "offline", "from": "2026-12-10T13:00:00Z",
                                                         "to": "2026-12-10T13:00:00Z", "message_id": ""}},
        {"device": DEVICE, "gap": {"reason": "undecryptable", "from": "2026-12-10T13:00:00Z",
                                   "to": "2026-12-10T13:00:00Z", "message_id": "X"}},
        {"device": DEVICE, "gap": {"reason": "lost", "from": "2026-12-10T13:00:00Z",
                                   "to": "2026-12-10T13:00:00Z", "message_id": ""}},
        {"gap": GAPS[0]["gap"]},
        {**EXAMPLE, "gap": GAPS[0]["gap"]},
    ],
)
def test_the_schema_refuses_a_wrong_gap(body: dict) -> None:
    assert not _valid(body)


def test_each_message_of_the_contract_fits_the_one_writer() -> None:
    """The service feeds ``ingest_messages`` on main (team_chats.md §5), and no
    second store. The door (FO-71a, TC-WA-1) maps each field of the wire to one field of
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
