"""The action door of AI Studio (STU-B2a, B2b-1, B2b-2b, B2c-1, B2c-2a and D4b, ``ai_studio.md`` §3.2).

``POST /studio/apps/{app_id}/actions/{action}`` runs one action that a Studio
package declares. The route registers on the router of ``actions.py``, as
``skills.py`` does, so ``main.py`` mounts no second router. The gate
``require_feature_router("studio")`` and the prefix ``/studio`` hold here (J1).

**The order of the checks.** Each check runs before the next one:

1. The switch. An org outside ``STUDIO_ORGS`` gets 404 ``Not found``, for
   each body. The route takes the raw request, so FastAPI parses no body
   before this check.
2. The shape of the action. An ``action`` that is not an A2 action id
   (``OP_PATTERN``, at most 48 characters) names nothing, so it gets 404
   ``Not found`` before any read.
3. The package. ``packages_store.get_package`` reads it for the caller. A
   package of another member or of another org, an App Workshop app and an id
   that names nothing all get 404 ``Not found``. The answer names nothing.
   STU-RUN-2 (task 6019): the owner too runs the PUBLISHED version. The door
   reads its number from the ``apps`` row (``studio/reach.live_package``), and
   no query key picks a version. A draft action never runs. A package with no
   published version gets 409 ``not_published``. One exception: the live read
   of I11a, a ``preview=1`` call of an ``mcp:`` action of the draft.
   J2a: while ``PACKAGE_HOST_ORGS`` holds the org, a member who owns no such
   package reads the INSTALLED version that the member sees
   (``package_host/viewer.py``), and the declarations are those of that
   version. A draft, a paused, an archived and an expired install get the
   same 404.
   J3a: a package of the caller that an admin paused (``apps.paused_at``)
   gets 423 ``package_paused`` for each action, before the declaration. The
   row of the call holds the code. A viewer of a paused package reads no
   install of it, so a viewer gets the same 404.
   I1a: while ``STUDIO_CONNECTION_GATE_ORGS`` holds the org, a manifest
   that names a connection that the caller does not have now gets 409
   ``needs_connection`` for each action, before the declaration. With the
   org off the list, the door is as before I1a and reads no connection. The published version decides for the owner, and the installed version
   for a viewer. The connections are the org rows of the bound org and the
   caller's own member rows (``package_host/resolve.met_connections``). A
   ``preview=1`` object action stays open. The row of the call holds the code.
4. The declaration. The path names an ``actions[].id`` of the manifest. An
   id that the manifest does not declare gets 403 ``not_declared``.
5. The class. An ``object:<name>.<op>`` action takes its class from
   :data:`~acb_common.studio_manifest.OBJECT_OP_CLASSES`. Each other source
   takes its class from the B1 catalog, ``actions.catalog_rows``. Those two
   are the only sources of a class. Class X gets 403 ``class_x``, and an id
   that the catalog does not serve gets 403 ``not_in_catalog``. A catalog
   that fails gets 503 ``catalog_unavailable``.
6. The approval. Class B and class C get 403 ``approval_required``. Two
   exceptions open the create, the update and the delete of an object
   (:data:`DIRECT_EXECUTORS`). A DIRECT call of a member runs them at once
   (B2c-1). A DELEGATED call waits for the member's card (B2c-2a, below). A
   call is delegated only while ``APP_REQUESTS_ORGS`` holds the org AND its
   query holds ``ask=1`` or a ``request_id``. Each other call gets
   ``approval_required`` at the first check, a run with no person present
   too. A delegated call of a run with no person present gets 403
   ``no_person_present`` (AUTO-7a) after the first check, before the body.
   A viewer (J2a) gets 403 ``read_only`` for each class B and C action, with
   a proof, an ``ask=1`` or a ``preview=1`` (G4) too, before the body.
   SHARE-1a opens one case, while ``STUDIO_APP_ROLES_ORGS`` holds the org: a
   DIRECT create, update or delete of an object that a role of the member
   writes. SHARE-1c-1: it runs the ask and the spend of such a write too. Each
   other call of a viewer keeps ``read_only``.
7. The body. Only a call that an open or a direct executor runs, or that
   asks for a card, reads the body. So a non-owner and a refused action read
   no byte. The resend of an approved request reads no byte either. No session
   is open during the read, because a wait on a slow client must not hold a
   pool connection. The read stops past :data:`MAX_BODY_BYTES`, and the
   answer is 413 ``body_too_large``.
8. The second check, in a new session. :func:`_check` runs again: it reads
   the package as this member, then checks the declaration and the class on
   that fresh manifest. A slow client can pass the first check and hold the
   read open. Without this check, it reads after it lost access or after the
   package changed. A viewer of J2a can lose access during the read: an
   admin pauses the install, or the member leaves the group. C8 (row rules)
   builds on this door too. A miss gets the same 404, and a
   declaration that is gone gets the same 403. An action that now names
   another source gets 403 ``source_not_open``. A read of a viewer takes a
   slot of :data:`READERS_PER_ORG` before this session, and a call past the
   cap gets 503 ``store_busy`` with ``Retry-After`` and opens no session. A
   read of the owner takes no slot.
9. The executor, in that session. The door opens five reads:
   ``object:<name>.get`` (B2a), ``object:<name>.list`` (B2b-1),
   ``object:<name>.aggregate`` (D4b), ``object:<name>.tree`` (D18-2a) and
   ``object:<name>.history`` (C4a-2), and ``object:<name>.runs`` (D22c-1).
   For a direct call it also runs
   the create, the update and the delete of an object (B2c-1). Each one
   parses the body here, and only here. An object name that the package does not hold gets 404
   ``object_missing``, and a record id that names nothing gets 404 ``Not
   found``. A class A door op runs too, while ``STUDIO_DOOR_OPS_ORGS`` holds
   the org (B2b-2b, below). Each other class A action gets 403
   ``source_not_open`` (B2b-3 names the next executor).

**A door op (B2b-2b).** A class A ``<app>.<op>`` action runs the op of that
app as the caller, through ``door_op.py``. Its class comes from the catalog.
A signed outside agent gets 403 ``outside_agent``, and a route under
``/studio`` gets 403 ``source_not_open``, both before the body read. The body
is the args of the op. The second check must find the same ``uses``. Then
the session closes, and the door holds none while the app runs the call. A
body that ``build_call`` cannot use is 422 ``bad_args`` with the key. A 4xx
of the app is the app's own refusal, unchanged. A 5xx is 503
``app_unavailable``. The audit row holds the status of the app and no data of
its answer. Class B and C keep ``approval_required``, and an ``off_door`` row
stays out of the catalog (``not_in_catalog``).

**The list.** An empty body means ``{}``. The door accepts only the keys of
:data:`LIST_INPUT_KEYS`, and ``limit`` and ``offset`` must each be an ``int``.
So a refused body reads nothing, and ``Infinity`` never reaches
``paging.bounds``, which raises ``OverflowError`` on it. Then
``objects_store.query_records`` checks the rest, and it is the one grammar. A
:class:`~acb_common.studio_query.QueryError` gets 422 ``{code, message,
field}``. ``query_timeout`` gets 503 with ``Retry-After``. The store leaves
the session usable after each refusal.

**The aggregate (D4b).** It is one more class A read, so it takes each check
above and the same audit row. An empty body means ``{}``. The door accepts
only the keys of :data:`AGGREGATE_INPUT_KEYS`: ``filter``, ``group_by`` and
``measures``. Then it runs ``studio_query.check_aggregate_shape`` BEFORE it
reads the object, so a bad key, a bad op and too many measures read nothing.
``objects_store.aggregate_records`` is the one reader, and it applies the
rest: the type of each field, the hot rule, the cap of 50 groups and the
currency of a money sum. Its errors map as the list maps them. The answer is
the one row that ``aggregateModel.parseAggregate`` reads: ``measures`` (each
``{op, field}``, the field as its key), ``currencies``, ``groups``, ``other``,
``folded`` and ``total``. Each group is ``{key, count, values}``. A
``Decimal`` goes on the wire as exact text with no exponent, and a money sum
is an ``int`` of minor units with its currency. The grammar refuses an
average of money with ``query_op_not_allowed`` (C2b). The store sends the
currency of a money average too, so no average of money can reach the
client without its unit.

**The history (C4a-2).** It is one more class A read, with each check above
and the same audit row. The body is ``{id, after?, limit?}`` and no other key
(:data:`HISTORY_INPUT_KEYS`). ``after`` (a history id) and ``limit`` must each
be an ``int``, and a bad body is 422 ``query_value_invalid``.
``objects_store.list_record_changes`` is the one reader. It reads through the
gate of a get, so a record that the viewer cannot read is 404, as a get is.
Only the owner reads the history of a deleted record. Each key that the
viewer may not read leaves ``changes``. A viewer of an install (J2a) reads
only the keys of the installed version, with no actor and no ``via``. The
answer is ``{history: [{id, op, actor, via_kind, via_id, changes, at}],
next}``, oldest first. ``next`` is the ``after`` of the next page, or None.

**The runs (D22c-1).** It is one more class A read, with each check above
and the same audit row. The body is ``{id, after?, limit?}``, as for the
history (:data:`RUNS_INPUT_KEYS`). ``after`` is a run id. A bad body, and an
``after`` that is not a run of this record, are 422 ``query_value_invalid``.
``objects_store.record_gate`` is the gate of a get, so a record that the
viewer cannot read is 404. Only the owner reads the runs of a deleted record.
``routes/workflows/record_runs.py`` holds the one statement. The answer is
``{runs: [{id, workflow_name, status, trigger, started_at, finished_at}],
next}``, oldest first. It holds no data of a run and no ``started_by``.

**The tree (D18-2a).** It is one more class A read, so it takes each check
above and the same audit row. An empty body means ``{}``, the whole forest.
The door accepts only the keys of :data:`TREE_INPUT_KEYS`. A ``root_id`` must
be a UUID, ``depth`` an ``int`` from 1 to 20, and ``limit`` an ``int`` from 1
to 2,000. Each other value is 422 ``query_value_invalid`` before any read, and
the door never clamps a value. ``objects_store.read_tree`` is the one reader.
It takes the viewer of the session, so the row rules bind each step of the
walk, and the subtree below a record that the viewer cannot read is cut. An
object with no hierarchy is 422 ``query_op_not_allowed``. A ``root_id`` that
names no record that the viewer reads is 404 ``Not found``, never an empty
tree. The answer is ``{nodes, truncated}``, and each node is ``{record, level,
parent_id}``. Unlike the aggregate, a viewer of an install (J2a) reads a tree,
with the values of the installed fields only, because the reader applies the
row rules and the hidden keys.

**An export of another app (BRAIN-9a, ``ai_studio_rows/BRAIN-9.md``).** One more
class A read: ``app:<package id>.<object>.list`` or ``.get``. After each check of
this app, ``studio/app_exports.py`` finds the other app for the same member. Each
miss there is the one 404. The audit row names both apps and holds no record data.
An agent, a run with no person present and a run with no viewer get no export.

**The write of a viewer (SHARE-1a).** The door resolves the roles of the member
from the install that the member sees, at each of the two checks. The write
runs through the same path as a write of the owner, with three more rules. A
body key, a line key or an object that the installed version does not declare
is 422 with ONE text. A refusal that would name such a key or rule gets one
plain text too. The answer goes through ``project_record``, so it names no
member. When the access of an object changed after the install, each read and
each write of the viewer gets 409 ``app_changed``.

**Tenancy and the member (R5).** The org is the bound session
(``_tenant_session()``), and the member is ``user.email``. No check reads an
org, a member or a package from the path, the query or the body. A key such
as ``organization_id`` in a body changes nothing.

**The audit.** Each call that reaches a package of the caller, and that the
door serves or refuses, writes one ``app_audit`` row (kind ``action``) through
``record_app_audit_bound``. The row holds the action id, its ``uses``, its
class and the outcome, and no record data. The row of a direct write also
names its record by ``record_id`` (B2c-1). The row of a viewer (J2a) holds
``viewer: true`` and the installed ``version``. Each text in it has at most
:data:`MAX_AUDIT_TEXT` characters. A 404 at either read of the package writes
no row. A refused query gives the row its code in ``reason``, and never its
input. A raw
fault, such as a failed statement, gets 500 and writes no row, because the
session is not safe to write on.

⚠️ **The audit is best-effort, on purpose, for a class A read only.** It
opens its own session after the read, and a failed audit logs and never
fails the read. A read changes nothing, so a lost row loses no change. B2c
must not copy this: it writes its audit row in the same transaction as the
write, and a failed audit fails the write.

**The lines (C13).** The data of a create or an update can hold the key of a
lines field of the object: a list of lines, each ``{data}`` for a new line or
``{id, data}`` for a changed line. :func:`_split_lines` takes them out of the
record data before any write, and refuses more than
:data:`~acb_common.studio_rules.MAX_LINES_PER_SAVE` lines (``too_many_lines``)
or a line of another shape (``bad_lines``), each with a 422. The ask of a
delegated write runs the same check, so it opens no card for such a list. The
record is write 0 of ONE ``apply_writes`` call, and each line is a write
linked to it, so the record and its lines are saved all or none. A refusal of
a line names its place. A line is not removed through its record, because a
delete is class C, and the save of a record is class B.

**A delegated write (B2c-2a).** The approval store of MCP-P1b-1
(``gateway/app_requests.py``) holds the card, and the door builds no second
store.

* Only an explicit call is delegated (fix round 1). The query must hold the
  ask marker ``ask=1`` (:data:`ASK_MARKER`), or name a ``request_id``. Each
  other call that is not direct keeps 403 ``approval_required``. So an
  unsigned Save of the member's own screen never gets a 202 that reads as
  saved. The marker is in no digest and no binding.
* The ask. A delegated call with ``ask=1`` reads the body, checks its keys,
  and calls ``open_request`` in the session of the second check. The source
  and the app are ``studio``, the subject is the package id, the op is the
  action id, and the class comes from ``OBJECT_OP_CLASSES``. The call is
  :func:`_door_call`: the door path, the ``uses`` of the action in the query,
  and the body. The answer is 202 ``{state, request_id, expires_at}``, and
  nothing runs.
* The open request (fix round 2). ``app_requests.open_studio_request``
  takes the lock of ``open_request`` for the member and the app, then reads
  ONCE: the newest open request (awaiting, or approved and not spent, and
  live) of this binding and digest. A found request is the answer, so a
  retry gives it. Else the door opens a new request with a fresh key
  (:func:`_ask_key`). So an ask after a close opens ONE new request, also
  when two asks race: the second waits on the lock, then finds the first
  one. The cost is one lock and one read, whatever the history.
* The resend. A delegated call with ``request_id`` reads no byte of its body.
  In ONE session it reads the stored call with ``read_request``, computes the
  digest of :func:`_door_call` from it, calls ``spend``, runs the stored write
  with :func:`_do_object_write`, then writes the audit row with
  ``record_app_audit_in``. The spend and the write sit in one SAVEPOINT. A
  write that does not run rolls the spend back, so the request stays
  approved. A failed audit rolls the whole transaction back.
* A refused spend answers the code of ``classify_refusal``
  (:data:`SPEND_REFUSALS`). A refused write answers 422 ``{code, message,
  rule, fieldErrors}``, as a direct write does.

**A core write (BRAIN-8c, ``ai_studio_rows/BRAIN-8c.md``).** Two class B ops of
other apps, ``crm.update_deal`` and ``projects.create_task``, for an org that
``flags.core_writes_allowed`` holds. Card only: an ask or a resend of the door
above, for the owner and for a viewer (owner answer of 2026-12-23, task 6612).
A direct call, a click and a preview send nothing. The rule that an app which
reads the core saves no record in its OWN store for a viewer stays as it is
(:func:`_check`).

* The ask (:func:`_ask_core_write`) checks the keys, reads the record as the
  member with no session open, then opens the card. The refusal of the CRM or of
  Projects comes first, and then no card opens.
* The resend (:func:`_spend_core_write`) spends and COMMITS first. Then it sends
  the stored call one time, with no session open, and records the answer. The
  app commits in its own session, so one SAVEPOINT cannot hold both. A 4xx gives
  the state ``refused``. A timeout, a 5xx and a crash give ``unknown`` and 409
  ``result_unknown``. Before the spend of a new task it reads the place of the
  project again, and a place that is not the one of the card spends nothing. No
  state after a write that did not run is ``done``.
* Two audit rows: ``sent`` commits with the spend, and the second one holds the
  answer. Neither holds a value.

**A click write (STU-L1e, ``ai_studio_rows/L1.md``, task 6191).** The parent
page of a custom screen posts a create or an update that a real click of the
member started as a DIRECT call with the query key ``click=<uuid>``
(``click_write.MARKER``). :func:`_mark_click` runs after the first check, so
another org got the one 404 and a viewer got ``read_only`` first. The key opens
only a direct, non-preview create or update of an object, for an org on
``STUDIO_SCREEN_CLICK_WRITES_ORGS``. Each other such call gets 403
``approval_required``, a delete and a door op too. :func:`_run_click` then
counts the member (429 ``click_capped``) and claims the key (409
``click_repeated``), with no session open, through ``click_write.admit``. A
Redis fault is 503 ``store_busy``. The write is the direct write of B2c-1, and
its audit row holds ``click: true`` and never the key. A write that did not run
gives its key back. A direct call with no key runs as before.

**The preview (G4, ``ai_studio.md`` §6.2 step 4).** A call with the query
mark ``preview=1`` (:data:`PREVIEW_MARKER`) changes nothing outside its
answer. Any other value of ``preview`` gets 422 ``bad_preview``, so a typo
never falls through to a live write.

* A read runs as before, with its audit row. A read changes nothing.
* A create, an update or a delete of an object runs the SAME write path
  (:func:`_do_object_write`, the checks of each field and rule, and the
  lines) in a SAVEPOINT that ALWAYS rolls back (:func:`_run_preview_write`).
  So the answer shows what the write would give, and no row of the object
  store changes. Each other session sees nothing at any time, because the
  write never commits. The call opens no request and spends none. SHARE-2c:
  it needs the direct proof, as a write does, because a refusal of a rule
  tells a bit of a sensitive value. With no proof it is 403
  ``approval_required``, and so is the preview of a logic module.
* A class B or C action of another source (a workflow, a door op such as a
  send, an integration) runs NO executor. The answer is 200
  ``{preview, simulated: {action, uses, class}}``. No sender, no workflow
  and no event hook is called.
* The audit row of a preview write or send has the outcome ``simulated`` and
  the key ``preview``. So no row says that a write ran. A preview create
  names no record, because its id was never stored.
* The call runs inside ``studio.preview.preview_scope``. A record event (C3)
  goes out only through ``studio.preview.emit_record_event``, which emits
  nothing in that scope.

**A logic module (B4a, ``ai_studio.md`` §3.7).** A ``logic:<name>`` action runs
a first-party module of ``gateway/studio/logic`` and applies the writes that it
proposes in ONE ``apply_writes`` call, all or none. It is dark behind
``STUDIO_LOGIC_ORGS`` (``flags.logic_allowed``): a dark org gets 403
``source_not_open``. The class is B (:data:`gateway.studio.logic.LOGIC_CLASS`).
Only a DIRECT call runs it, also as a preview (G4). Each other call gets 403
``approval_required``, and the door builds NO card, because the card of a batch
is B4b. A viewer gets 403 ``read_only``. The module reads as the caller (C8a),
and it has no session. One audit row for each write holds the object name, the
op and the record id, in the transaction of the batch. A preview rolls the whole
batch back and fires no record event. A real batch fires the C3 event of each
applied write, once, after the commit, through ``emit_record_event``. The
refusals are in ``gateway/studio/logic/apply.py``, and each comes before a write.

**The render of a record (D13c, ``ai_studio_rows/D13c.md``).** An
``object:<name>.render`` action makes one PDF of one record and puts it in one
``file`` field of that record. It is class B, dark behind
``STUDIO_DOCUMENTS_ORGS`` (``flags.documents_allowed``): a dark org gets 403
``source_not_open``, and the catalog lists no render row. A viewer gets 403
``read_only``. Only a DIRECT call runs it. A preview answers ``{preview,
simulated}``, reads no body and starts no child process. Each other call, an
``ask=1`` too, gets 403 ``approval_required``, and the door builds no card.
BRAIN-3 opens one more way behind ``STUDIO_CHAT_RENDER_ORGS``: see below.
The render is in no executor set, so a workflow write never reaches it.

* The body is ``{id, field}`` and no other key (422 ``bad_input``). The field
  is one ``file`` field with no ``many`` (422 ``field_invalid``).
* :func:`_run_render` has its own flow, because ``_run_executor`` holds the
  writer slot around its whole session. Session A runs ``_check`` again and
  reads the object, the record and its relation titles. Then, with NO session
  and NO writer slot, ``record_document`` builds the layout and reads the
  logo, and ``render_pdf`` runs (up to 13 s). Then a writer slot, and session
  B runs ``_check`` again with the same ``uses``.
* Session B takes the locks in the one order through
  ``objects_store.lock_record``: the ``apps`` row ``FOR KEY SHARE``, the org
  lock, the object row, the record row. A record that changed after session
  A gets 409 ``record_changed``. Then ``files_store.put_file`` and the update
  (:func:`_do_object_write`) run in ONE SAVEPOINT, and each refusal rolls the
  file row back. The audit row holds ``file_id`` and ``size_bytes``, and no
  value. The C3 event of the update goes out once, after the commit.
* D13c-3: in the same SAVEPOINT, after the update, ``files_store.drop_replaced``
  deletes each older file row of the same record and field. So a field holds
  one file row, and a refused render keeps the old row. The audit row holds
  the count as ``replaced``. A render needs a live version that holds the
  object: else 409 ``not_published``, in session A, before any child process.
* An append-only object and an object with a ``writer`` get 422
  ``access_denied`` in session A, before any child process starts.
* A failed render answers the status of the renderer with ``render_failed``.
* Round 2 (P0): one PDF serves every reader of the file field, so it holds
  only what every reader may see. Session A projects the record onto the live
  version (``resolve.live_version``), leaves out each key of
  ``objects_store.reader_hidden_keys``, and reads the relation titles as
  ``objects_store.ANY_READER``. A hidden title field gives the record id as
  the title. Session B answers 409 ``app_changed`` when a publish came
  between the two sessions. The serve route adds the other half: a viewer
  reads a file only at the live version, and only a file whose row holds that
  version (``app_version``, D13c-3, ``routes/studio/files.py``). A row with
  no version is closed to each viewer.
* D13c-2 (``ai_studio_rows/D13c-2.md``): the PDF prints the lines of the
  first lines field in one table. Session A reads them after the parent, as
  ``objects_store.ANY_READER``, through ``objects_store.read_lines`` with a
  limit of 501 (:func:`_render_lines`). 501 lines are 413
  ``render_too_large``, and a line object with ``access`` is 422
  ``lines_restricted``, each before any child process. Session B reads the
  lines again after the locks, with a budget of 1 s, before the SAVEPOINT
  (:func:`_lines_unchanged`). A different stamp is 409 ``record_changed``.
  The audit row holds ``line_rows`` and ``line_columns`` only.

Fences: ``test_studio_document_render.py``, ``test_studio_document_render_r8.py``
and ``test_studio_document_render_logs.py``.

**The render from the chat (BRAIN-3, ``ai_studio_rows/BRAIN-3.md``).** For an
org on ``STUDIO_CHAT_RENDER_ORGS``, a delegated call (``ask=1`` or a
``request_id``) of the owner may ask for one render and then spend it.

* Only :func:`invoke_action` sets ``out.chat_render``, and only then does
  :func:`_check` open the render (:func:`_chat_render_open`). So a workflow
  write and a run with no viewer keep ``approval_required``.
* The ask (:func:`_run_render_ask`) runs each check of :func:`_render_read` and
  opens one class B card. It starts no child process and writes no file. The
  stored call holds the stamp of the record in ``if_match``.
* The spend (:func:`_render_spend_steps`) reads no body. Session A checks that
  the approval can be spent, and rolls that check back. It then reads the record
  again and compares the stamp. The PDF is made with NO session and NO writer
  slot. Session B spends the request, writes the file and the field, and writes
  the audit row in one transaction. A refused write rolls the spend back.
* A refusal that a second try keeps closes the request (:func:`_closes_request`).
  A 429 or a 5xx leaves it approved.

Fences: ``test_studio_chat_render.py`` and ``test_studio_chat_render_r8.py``.

OPM-1c: a module with a ``flag`` gets ``source_not_open`` for an org that the
flag leaves out, at each run of :func:`_check` and again in :func:`_run_logic`.
So a copy of a listing under another id does not open it. A module with
``lock="org"`` runs under the org lock: :func:`_run_logic` takes
``objects_store.lock_org`` first, and a busy lock is 503 ``store_busy``. The
module then has :data:`gateway.studio.logic.LOCK_DEADLINE_S` from the lock.
Each read gets the time that is left, and a run past it is 503 ``store_busy``
before any write. A module refusal (``ModuleRefused``) is 422 with its code.

OPM-1e-1: a module may return a ``ModuleResult`` with a reply. The answer is
``{"writes": [...], **reply}``, for a live call and for a preview. A replay of
a posting key answers ``writes: []`` and ``replayed: true``. It writes one
call-level audit row with ``writes: 0`` and ``replayed: true``, and no event.

**A form submit (E3-2a, ``ai_studio_rows/E3.md``).** A form view sends its view
id in the header ``direct_proof.VIEW_HEADER``, and the BFF signs it into a
``v2`` direct proof. A ``v2`` proof makes a call direct, as a ``v1`` proof
does. :func:`_bound_view` reads the view id only when the proof binds it and
``STUDIO_PRESS_ORGS`` holds the org (``flags.press_allowed``). Else the door ignores the view, and
the call stays a direct call as before. With a bound view, the door runs
``studio.form_view.press_refused``: once on the manifest of the first check,
for the view and the action only, and again in the session of the second
check, on its manifest and the body. A miss answers 422 ``view_mismatch``, and
the door writes nothing and emits nothing. After the commit, a submit that ran
emits ``studio.form.submitted`` one time, through
``studio.preview.emit_form_event`` (:func:`_emit_form_event`). The payload is
``package_id``, ``view``, ``action``, ``actor``, and ``record_id`` for a record
form. It holds no field value and no client key. A refusal, a fault, a
preview, a viewer, a call with no bound view and a logic answer with
``replayed: true`` emit no form event. The record events of the write go out as
before. Fence: ``tests/unit/test_studio_form_submit_event.py``.

**An MCP tool (B1b-1, ``ai_studio.md`` §3.2 source 3).** An ``mcp:<server>.<tool>``
action takes its class from the catalog, as each other source does. One that
the catalog does not list gets 403 ``not_in_catalog``. One that it lists gets
403 ``source_not_open`` for each class but X (:func:`refusal_for`). No
preview of it is simulated.

**The live preview read (I11a).** One exception opens: a class A MCP tool in
a ``preview=1`` call of the owner, while ``STUDIO_LIVE_PREVIEW_ORGS`` holds
the org (``studio_flags.live_preview_on``). :func:`_run_live` reads the
body, then runs the second check in a new session. There
:func:`_held_live_read` needs the same ``uses``, no viewer, the switch, and
``mcp:<server>`` in the ``connections`` of the manifest. Each miss is
``source_not_open``. The member must hold each named connection now
(``resolve.connections_met``), else 409 ``needs_connection``, with the I1a
gate off too. The session closes, then ``mcp_tools.call_read_tool`` runs:
the one path of the door that calls a tool. It checks the class again on a
fresh list and passes the gate, and its refusal is ``source_not_open``. The
answer is ``{preview, result, truncated, live_from}``. A failed server or an
error of the tool is 502 ``mcp_<reason>``, and a cache that does not answer
is 503 ``mcp_cache_unavailable``. A member without ``integrations:use:mcp-<server>``
gets ``source_not_open`` before any read. A read over a limit is 429
``mcp_rate_limited``. The audit row holds ``live``: ``called``,
``cached`` or the code of the refusal, and no data of the answer. Outside a
preview, an MCP action stays ``source_not_open``, unless the next paragraph
opens it.

**The connection read (CONN-1, task 7421).** While
``STUDIO_CONNECTION_READS_ORGS`` holds the org, a person at a screen reads a
class A MCP tool in the PUBLISHED app (:func:`_run_connection_read`). The call
needs the direct proof, so Mira, an agent, a sandbox call and a workflow get
``source_not_open``. The app must be an approved ORG install, and an admin must
have approved the org account for its version, with the I1a gate off too
(:func:`_held_connection_read`). The read gets the id and the consent of that
account, so another server with the same name gets no call. The member needs
``integrations:use:mcp-<server>`` too. A missing approval is 409
``needs_connection``, and each other closed read is 403
``connection_not_open``. Each answer has one plain sentence of
``connection_read.py``, and none is an empty list. In such an org, with the query marker
``connection=1`` the door runs an ``mcp:`` action and no other, but for the next paragraph.

**The read of an "Add API" connection (CONN-3, task 7440).** With
``API_CONNECTIONS_ORGS`` too, the same path reads ``integration:<name>.<op>``
of the connection ``api:<name>`` (:func:`_run_api_read`). The checks, the
approval and the pin are those of CONN-1. ``api_connections.read_for`` is the
one seam that calls the API. A viewer needs the grant of that seam, so today
only a member with ``integrations:manage`` reads. A refusal shows a fixed
sentence and never the words of the API. Each code of a failed read starts
with ``api_``. An id that a tool of a workflow holds means that tool.

**The write of a workflow node (B2c-2d).** :func:`run_workflow_write` is the
one internal path, and the HTTP route does not reach it. A workflow node of
type ``studio_write`` calls it after the AUTO-7b parked decision of the
workflow owner said yes. That decision is the ONE approval, so this path opens
no card. ``workflows.service._studio_writer`` checks the run, the flags and
the decision first. Here the door runs :func:`_check` as the owner, the class
check of :data:`DELEGATED_EXECUTORS`, :func:`_do_object_write` and the audit
row, in one session. Fix round 1: the door needs ``feature:studio`` for the
owner in the run's org, and it writes only when the write has the digest that
the decision bound at the park (:func:`workflow_write_digest`). The audit row
names the run, the node, the decision and the approver. Fence:
``tests/unit/test_studio_workflow_write_r8.py``.

**A run with no viewer (B6a, ``ai_studio.md`` B6a).** :func:`run_as_read`
is the one internal path of a scheduled or an event run of an install, and
the HTTP route does not reach it. It reads only. The install names one
member in ``package_install.run_as``, and the run reads as that member,
through that install. The order:

1. The org of the caller is present, and both switches hold it
   (``STUDIO_ORGS`` and ``PACKAGE_HOST_ORGS``).
2. The install is an install of that org with a member (``no_run_as`` else).
   WS-STU B6c-2 (D248.3): the member consented (``run_as_unconsented``
   else). A member who named self has the stamp. A member that another
   person named consents through ``POST .../install/run-as/consent``. The
   session of step 4 reads the consent again, so a withdraw stops the run.
3. The member holds ``feature:studio`` and is an active member of the org
   (:func:`may_run_as`). Each call checks it again, so a run stops at its next
   call when the member leaves (``run_as_lost``).
4. In one session, under a reader slot: the member is the same, and the
   member sees THIS install now (``resolve.install_seen_by``). A paused or
   an archived install, a paused app and a group that the member left each
   give ``run_as_lost``. While ``STUDIO_CONNECTION_GATE_ORGS`` holds the
   org, a pinned manifest that names a connection that the member does not
   have gives ``needs_connection`` (I1a). The connections are the member's,
   never a caller's.
5. The declaration and the class come from the manifest of the version that
   the install pins (``viewer.installed`` on that row), NEVER from the draft
   of the owner. :func:`_check` reads the draft for the owner, so the run does
   not call it. Only the object ``get`` and ``list`` run
   (:data:`RUN_AS_EXECUTORS`). A class B or C action gets ``reads_only``,
   and each other source gets ``source_not_open``.
6. The read takes the viewer of the member (``_row_viewer(member)``), so the
   row rules and the hidden keys of C8a bind the run as they bind that member.

The whole run sits inside ``no_person_scope``, so ``no_person_present()``
holds, and no seam that approves or asks lets it pass. The audit row goes in
the session of the read, through ``record_app_audit_in``. Its
``user_email`` is ``system:package:<package id>`` (:func:`run_as_actor`), and
its ``detail`` names the member, the install, the run and the outcome. A
refusal that reaches the install writes its row too. No production code
calls this path yet: E3 is the first caller. Fences:
``tests/unit/test_studio_run_as_r8.py`` and ``tests/unit/test_studio_run_as.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from types import MappingProxyType, SimpleNamespace
from typing import Any, NamedTuple

from acb_auth import UserContext, get_current_user
from acb_auth import app_requests as store
from acb_auth import direct_proof as _direct_proof
from acb_common import app_manifests, get_logger, studio_query
from acb_common.app_manifests.base import OP_PATTERN, DoorOp
from acb_common.brand import branded
from acb_common.db import current_tenant
from acb_common.no_person import no_person_present, no_person_scope
from acb_common.studio_access import (
    SURFACE_APP,
    SURFACE_CHAT,
    SURFACE_EXPORT,
    SURFACE_LOGIC,
    AccessChanged,
    Viewer,
    holds_mark,
)
from acb_common.studio_fields import (
    CORE_CRM_TARGETS,
    DEFAULT_RATING_MAX,
    DEFAULT_RATING_MIN,
    NAME_PATTERN,
    FieldError,
    FieldSpec,
    RecordError,
    core_kind_of,
    drop_unsaveable_blanks,
    title_key_of,
)
from acb_common.studio_flags import (
    api_reads_on,
    app_roles_on,
    chat_render_on,
    connection_gate_on,
    connection_reads_on,
    live_preview_on,
    record_sums_on,
)
from acb_common.studio_manifest import (
    EXPORT_OPS,
    OBJECT_OP_CLASSES,
    RENDER_OP,
    UsesRef,
    parse_uses,
)
from acb_common.studio_rules import (
    COMPUTED_FIELD,
    HIERARCHY,
    MAX_LINES_PER_SAVE,
    MAX_TREE_DEPTH,
    FormulaError,
    RuleViolation,
)
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from gateway import app_requests, pdf_render
from gateway.connections import mcp_tools
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import resolve as _resolve
from gateway.package_host import store as host_store
from gateway.package_host import viewer as _viewer
from gateway.package_host.flags import package_host_allowed
from gateway.routes.apps._common import record_app_audit_bound, record_app_audit_in
from gateway.routes.studio import actions, click_write, connection_read, core_write, door_op, flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.studio import app_exports, files_store, objects_store, packages_store, record_document
from gateway.studio import logic as _logic
from gateway.studio.form_view import press_refused
from gateway.studio.logic import apply as logic_apply
from gateway.studio.preview import emit_form_event, emit_record_event, preview_scope
from gateway.studio.reach import live_package
from gateway.studio.search import _reads_declared, _stop_if_cancelled
from sqlalchemy.exc import DBAPIError, ProgrammingError, SQLAlchemyError

__all__ = [
    "AGGREGATE_INPUT_KEYS",
    "ASK_MARKER",
    "CONNECTION_STATUS",
    "CONNECTION_TEXT",
    "DELEGATED_EXECUTORS",
    "DIRECT_EXECUTORS",
    "DOOR_OP",
    "DOOR_TEMPLATE",
    "HISTORY_INPUT_KEYS",
    "LIST_INPUT_KEYS",
    "MAX_AUDIT_TEXT",
    "MAX_BODY_BYTES",
    "NEEDS_CONNECTION",
    "OPEN_EXECUTORS",
    "PACKAGE_PAUSED",
    "PAUSED_STATUS",
    "PAUSED_TEXT",
    "PREVIEW_MARKER",
    "READERS_PER_ORG",
    "READERS_TOTAL",
    "REFUSALS",
    "REQUEST_APP",
    "REQUEST_VIA",
    "RUNS_INPUT_KEYS",
    "RUN_AS_EXECUTORS",
    "RUN_AS_VIA",
    "SPEND_REFUSALS",
    "TREE_INPUT_KEYS",
    "WORKFLOW_VIA",
    "WRITERS_PER_ORG",
    "WRITERS_TOTAL",
    "connection_text",
    "may_run_as",
    "plan_workflow_write",
    "router",
    "run_as_actor",
    "run_as_read",
    "run_workflow_write",
    "workflow_write_digest",
]

_log = get_logger("gateway.studio.invoke")

#: The key of a door op in :data:`OPEN_EXECUTORS` (STU-B2b-2b): each class A
#: ``<app>.<op>`` action. It runs only while ``STUDIO_DOOR_OPS_ORGS`` holds
#: the org (``flags.door_ops_allowed``), and the executor is ``door_op.py``.
DOOR_OP: tuple[str, str | None] = ("manifest", None)

#: The source of a read of an export of another app (BRAIN-9a). It runs only
#: while ``STUDIO_APP_EXPORTS_ORGS`` holds the org, in :func:`_run_export`.
APP_EXPORT = "app_export"

#: The executors that the door opens, as (source, op): the object ``get`` of
#: B2a, the object ``list`` of B2b-1, the object ``aggregate`` of D4b, the
#: object ``tree`` of D18-2a, the object ``history`` of C4a-2, the object
#: ``runs`` of D22c-1, the door op of B2b-2b, and the ``list`` and the ``get`` of
#: an export of another app (BRAIN-9a).
OPEN_EXECUTORS: frozenset[tuple[str, str | None]] = frozenset(
    {("object", "get"), ("object", "list"), ("object", "aggregate"), ("object", "tree"),
     ("object", "history"), ("object", "runs"),
     *((APP_EXPORT, op) for op in EXPORT_OPS),
     DOOR_OP})

#: The mode of :func:`_run_executor` for a door op (B2b-2b).
DOOR_OP_MODE = "door_op"

#: The executors that run for a DIRECT call only (STU-B2c-1): the create, the
#: update and the delete of an object. A call is direct when the BFF signed it
#: for the member (``acb_auth.direct_proof``). Any other call gets
#: ``approval_required`` for these, as before.
DIRECT_EXECUTORS: frozenset[tuple[str, str | None]] = frozenset(
    {("object", "create"), ("object", "update"), ("object", "delete")})

#: The executors that a DELEGATED call runs, after the member's card
#: (STU-B2c-2a): the same three writes of an object. A call that is not direct
#: is delegated. It asks first, and it runs only the stored call of a request
#: that the member approved.
DELEGATED_EXECUTORS: frozenset[tuple[str, str | None]] = DIRECT_EXECUTORS

#: ⚠️ BRAIN-8c. A core write (``crm.update_deal``, ``projects.create_task``) is in
#: NO set above. ``plan_workflow_write`` and ``run_workflow_write`` read
#: :data:`DELEGATED_EXECUTORS`, so an entry there would open it to a workflow with
#: no card. :func:`refusal_for` opens it for a delegated call only (``core_write``),
#: and :func:`_run_core_write` is its one executor.

#: The app, the client stamp and the path template of a Studio request
#: (B2c-2a). The spend binds a request to ``session:<member>:studio:<package>``.
REQUEST_APP = "studio"
REQUEST_VIA = "studio:door"
DOOR_TEMPLATE = "/studio/apps/{app_id}/actions/{action}"

#: The kind of ``via`` of a history row of a delegated write (C4a-1).
AGENT_VIA = "agent"
#: The modes of a delegated call: ``ask`` opens a card, and ``spend`` runs the
#: stored call of an approved request.
_DELEGATED_MODES = ("ask", "spend")

#: The query marker of an ask (fix round 1): ``ask=1``. A call with no proof
#: opens a card only with it. B2c-2b's tools send it, and the member's own
#: screen never does. It is in no digest and no binding.
ASK_MARKER = ("ask", "1")

#: The query marker of a preview (G4): ``preview=1``. A preview call commits
#: no write and runs no send. Any other value of the key is 422.
PREVIEW_MARKER = ("preview", "1")
BAD_PREVIEW = "bad_preview"
BAD_PREVIEW_TEXT = "Send preview=1 to preview this action, or send no preview key."

#: The most writes in flight for one org, and in the process (B2c-1). The door
#: counts them BEFORE it opens a session, so a call past the cap holds no
#: connection. The gateway runs one uvicorn worker, so a count in the process
#: is the count of the box. ⚠️ The total binds only the second and later
#: writers of an org. The first writer of an org always gets a slot, so two
#: busy orgs cannot shut out every other org (fix round 1).
WRITERS_PER_ORG = 3
WRITERS_TOTAL = 6

#: The most reads of a viewer in flight for one org, and in the process (WS-STU
#: J2a). A viewer reads an app that another member owns, through an install.
#: Each read can hold a pool connection for up to 5 seconds
#: (``studio_query.TIMEOUT_MS``), so the door counts them BEFORE it opens the
#: session of the read, in the shape of the writers. The first reader of an
#: org always gets a slot. The reads of the owner take no slot, so the answers
#: to the owner do not change. A default, and the owner confirms the numbers
#: at the preview of J2a.
READERS_PER_ORG = 3
READERS_TOTAL = 6

#: The keys of the body of a list. The one input schema is their only source.
LIST_INPUT_KEYS: frozenset[str] = frozenset(studio_query.list_input_schema()["properties"])

#: The keys of the body of an aggregate (D4b): the one input schema of C2b.
AGGREGATE_INPUT_KEYS: frozenset[str] = frozenset(
    studio_query.aggregate_input_schema()["properties"])

#: The keys of the body of a history (C4a-2): the record id, and the page.
HISTORY_INPUT_KEYS: frozenset[str] = frozenset({"id", "after", "limit"})

#: The keys of the body of a runs read (D22c-1): the record id, and the page.
#: ``after`` is a run id.
RUNS_INPUT_KEYS: frozenset[str] = frozenset({"id", "after", "limit"})

#: The keys of the body of a tree read (D18-2a). Each is optional: ``root_id``
#: names the top record, ``depth`` the most levels (1 to 20) and ``limit`` the
#: most nodes (1 to 2,000). A value outside a range is refused, never clamped.
TREE_INPUT_KEYS: frozenset[str] = frozenset({"root_id", "depth", "limit"})

#: The keys of the body of a render (D13c): the record id and the key of one
#: ``file`` field with no ``many``. The body always names the field, also when
#: the object has one file field, so a later second file field does not move
#: the write.
RENDER_INPUT_KEYS: frozenset[str] = frozenset({"id", "field"})

#: The mode of a direct render (D13c). :func:`_run_render` runs it.
RENDER_MODE = "render"

#: The A2 action id (``ActionDef.id``). A path ``action`` of another shape
#: names nothing, so the door reads nothing for it.
_ACTION_ID = re.compile(OP_PATTERN)

#: The most characters of one text in an audit row.
MAX_AUDIT_TEXT = 200

#: The most bytes of one body (1 MiB). The grammar caps a list body far below
#: this. B2c may raise it for writes.
MAX_BODY_BYTES = 1024 * 1024

NOT_DECLARED = "not_declared"
CLASS_X = "class_x"
NOT_IN_CATALOG = "not_in_catalog"
APPROVAL_REQUIRED = "approval_required"
SOURCE_NOT_OPEN = "source_not_open"
CATALOG_UNAVAILABLE = "catalog_unavailable"
OBJECT_MISSING = "object_missing"
BODY_TOO_LARGE = "body_too_large"
#: AUTO-7a: the named error of a run with no person present.
NO_PERSON = "no_person_present"
#: J2a: a write of a viewer, a member who reads an app through an install.
READ_ONLY = "read_only"
#: B2b-2b: a door op of a signed outside agent. Row B3 owns that caller.
OUTSIDE_AGENT = "outside_agent"
#: STU-RUN-2 (task 6019): no version of the app is published, so nothing runs.
#: The code and the status are those of ``routes/studio/packages.py``.
NOT_PUBLISHED = "not_published"
NOT_PUBLISHED_STATUS = 409
NOT_PUBLISHED_TEXT = "This app is not published yet, so publish it first, then try again."
#: STU-RUN-2. The words of ``not_declared`` when only the draft of the owner
#: holds the action. The code stays ``not_declared``.
DRAFT_ONLY_TEXT = (
    "Only the draft of this app holds this action, so publish the app first, then try again.")

#: The code of each 403 and one sentence that a model can act on.
REFUSALS: dict[str, str] = {
    NOT_DECLARED: "This app declares no action with this id, so use an id from its manifest.",
    CLASS_X: "This action is class X, so no app can run it.",
    NOT_IN_CATALOG: (
        "The catalog does not serve this action now, so change the action in the manifest."),
    APPROVAL_REQUIRED: (
        "This action writes data and needs an approval, which this door cannot ask for yet."),
    SOURCE_NOT_OPEN: (
        branded("This door runs get, list, aggregate, tree, history, create, update and delete on an "
        "object, and a read of another app that Metorite allows.")),
    NO_PERSON: "This run has no person present, so it cannot ask a member to approve a write.",
    READ_ONLY: "This app is shared with you to read, so you cannot change its records.",
    OUTSIDE_AGENT: (
        "An outside agent reads another app through its own app door, so this door does "
        "not run it."),
    connection_read.CONNECTION_NOT_OPEN: (
        "This app cannot read from this connection now, so ask an admin."),
}

#: B1b-3 review: the words of ``source_not_open`` when the live read refused
#: an MCP tool that waits for the approval of its text (``tool_changed``).
#: The code stays ``source_not_open``. The words name the action and the
#: server, which the member already reads in the manifest, and the right that
#: approves. The grant check of the live read comes first, so a member who
#: may not use the server gets the plain words.
TOOL_WAITS_TEXT = (
    "The tool {uses} of the server {server} waits for an approval of its text. "
    "An admin who may connect integrations (integrations:manage) approves it in the "
    "catalog, then try again.")


def _refusal_words(out: Any) -> str:
    """The words of a 403 of *out*: :data:`TOOL_WAITS_TEXT` for a tool that
    waits for its approval, :data:`DRAFT_ONLY_TEXT` for an action that only
    the draft of the owner holds, else ``REFUSALS`` of the code."""
    if out.refusal == NOT_DECLARED and out.draft_only:
        return DRAFT_ONLY_TEXT
    if out.refusal == connection_read.CONNECTION_NOT_OPEN:
        found = parse_uses(str(out.uses or ""))
        if found is not None and found.source == "mcp":
            return connection_read.closed_text(out.live_note, found.server, found.tool)
        if found is not None and found.connection is not None:
            return connection_read.closed_text(out.live_note, found.connection, found.op)
    if out.refusal == SOURCE_NOT_OPEN and out.live_note == mcp_tools.LIVE_TOOL_CHANGED:
        ref = parse_uses(str(out.uses or ""))
        if ref is not None and ref.source == "mcp":
            return TOOL_WAITS_TEXT.format(uses=f"mcp:{ref.server}.{ref.tool}", server=ref.server)
    return REFUSALS[out.refusal]


#: B2b-2b. The 422 of a body that ``build_call`` cannot use, the 503 of an
#: app that failed, and the audit reason of an app's own 4xx.
BAD_ARGS = "bad_args"
BAD_ARGS_TEXT = (
    "Send the args of this action as one JSON object, in the shape of its args schema "
    "in the catalog.")
APP_UNAVAILABLE = "app_unavailable"
APP_DOWN = "The app of this action is not available now, so try the action again later."
APP_REFUSED = "app_refused"
#: B2b-2b review: a door op whose request sends an identity header twice. It
#: is 400 with the code ``bad_input``, before the body read.
REPEATED_HEADERS = "Send each identity header of this request once, so the app reads one caller."

#: J3a: the one code of an action of a paused package, its status and its one
#: sentence. The door refuses each action and each class with it, before the
#: declaration, and a resend of an approved card too. 423 is not a 403,
#: because no right of the caller is missing: the package is stopped.
PACKAGE_PAUSED = "package_paused"
PAUSED_STATUS = 423
PAUSED_TEXT = "This app is paused, so it runs no action until someone resumes it."

#: WS-STU I1a: the one code of an action of a package whose manifest names a
#: connection that the caller does not have, its status and its one sentence.
#: The door refuses each action and each class with it, before the
#: declaration. A ``preview=1`` object action is the one exception, so the IDE
#: works while the member connects. 409 is not a 403, because no right of the
#: caller is missing: a setup step of the app is.
NEEDS_CONNECTION = "needs_connection"
CONNECTION_STATUS = 409
CONNECTION_TEXT = (
    "This app needs a connection that you do not have, so it runs no action until "
    "someone connects it.")

#: WS-STU I9b-1: the sentence of each reason of ``needs_connection``. ``missing``
#: keeps the sentence of I1a. The sentences name no other member and no scope.
RECONNECT_TEXT = "Reconnect {provider}: your connection does not grant what this app needs."
#: An ``org`` need of an APPROVED install whose org row lacks scopes: the viewer
#: does not own the org row, so the sentence asks an admin and offers no link.
RECONNECT_ORG_TEXT = "Ask an admin to reconnect {provider} with the scopes this app needs."
ORG_APPROVAL_TEXT = "An admin must approve this app before it can use the org account."


def _provider_label(provider: str) -> str:
    """The name that the IDE shows for *provider*: the connector list label,
    or the MCP server name. The one rule is ``connections/labels.provider_label``
    (WS-STU I10c-1), which ``connections._label`` calls too."""
    from gateway.connections.labels import provider_label

    return provider_label(provider)


def connection_text(reason: str | None, provider: str | None = None,
                    whose: str | None = None) -> str:
    """The one sentence for a reason of ``needs_connection`` (I9b-1)."""
    if reason == "reconnect" and provider:
        text = RECONNECT_ORG_TEXT if whose == "org" else RECONNECT_TEXT
        return text.format(provider=_provider_label(provider))
    if reason == "org_approval":
        return ORG_APPROVAL_TEXT
    return CONNECTION_TEXT


#: F10b-2a (decision 4). A declared action with a ``set`` on a verb that is
#: not a create or an update. The validator refuses that manifest now, and the
#: door refuses a stored package that an older validator passed. The refusal
#: names no ``uses`` reference, so no later step reads a class for it.
BAD_SET = "bad_set"
BAD_SET_STATUS = 422
BAD_SET_TEXT = (
    "This action sets fields, but only a create or an update can do that, so change "
    "the action in the manifest.")
#: F10b-2a. The verbs whose declared ``set`` the door merges into the data.
SET_VERBS = frozenset({"create", "update"})

#: The refusals that are not a 403 (J3a, I1a, F10b-2a and STU-RUN-2): the status and the
#: one sentence of each code. No code here is in :data:`REFUSALS`.
_NOT_A_403: dict[str, tuple[int, str]] = {
    PACKAGE_PAUSED: (PAUSED_STATUS, PAUSED_TEXT),
    NEEDS_CONNECTION: (CONNECTION_STATUS, CONNECTION_TEXT),
    BAD_SET: (BAD_SET_STATUS, BAD_SET_TEXT),
    NOT_PUBLISHED: (NOT_PUBLISHED_STATUS, NOT_PUBLISHED_TEXT),
}

#: The text of ``approval_required`` for a write of an object while
#: ``APP_REQUESTS_ORGS`` holds the org (fix round 2): an ask works there.
APPROVAL_ASK = (
    "This action writes data and needs an approval, so send the action again with ask=1 "
    "to ask the member.")

#: The answer of each refused spend (B2c-2a): the status, the code and one
#: sentence that a model can act on. The key is the reason that
#: ``acb_auth.app_requests.classify_refusal`` gives.
SPEND_REFUSALS: dict[str, tuple[int, str, str]] = {
    "not_found": (404, "request_not_found",
                  "This door finds no request of yours with this id, so send the action "
                  "again with ask=1 for a new approval."),
    "declined": (403, "request_declined",
                 "The member declined this change, so send the action again with ask=1 "
                 "only if the member wants it now."),
    "awaiting": (409, "request_awaiting",
                 "The member did not approve this change yet, so send it again with its "
                 "request_id after the approval."),
    "spent": (409, "request_spent",
              "This approval ran once already, so send the action again with ask=1 for a "
              "new approval."),
    "refused": (409, "request_closed",
                "The app refused this change when it ran, so nothing was saved, and a "
                "new ask=1 opens a new approval."),
    "expired": (409, "request_expired",
                "This approval expired, so send the action again with ask=1 for a new "
                "approval."),
    "mismatch": (409, "request_mismatch",
                 "This approval does not match this action, or its change cannot run as "
                 "stored (a value of 1e16 or more), so change the input."),
    # BRAIN-8c: the write of this approval left, and no answer came back.
    "unknown": (409, "result_unknown", branded(
        "Metorite does not know if this change ran, so look at the record before you "
        "send the action again with ask=1.")),
}

#: BRAIN-8c. The code of a write whose result nobody knows (:data:`SPEND_REFUSALS`).
#: It is 409 and never a 5xx, so no client sends the write again by itself.
RESULT_UNKNOWN = "result_unknown"

#: The answer of a refusal of ``open_request`` that names no code of its own.
ASK_REFUSED = "request_refused"
ASK_AGAIN = "The door cannot open this request now, so send the change again."

#: The title of the card of each delegated write. The server writes it from
#: the object name, so the card shows no text that the caller chose.
CARD_TITLES: dict[str, str] = {
    "create": "Add a record to {object}.",
    "update": "Change a record of {object}.",
    "delete": "Delete a record of {object}.",
}

#: BRAIN-3. The title of the card of a render. The object and the field are keys
#: of the manifest, never a text of the caller. A file name is a value, so it
#: goes in ``card.files`` and never in the title.
RENDER_CARD_TITLE = "Make the PDF of a record of {object} in its field {field}."
RENDER_CARD_REPLACES = "It replaces 1 file, and the old file is deleted."
#: The stamp of the ask covers the record and not its lines, so the card says it.
RENDER_CARD_LINES = "The PDF shows the record and its lines at the time it is made."
#: The class line of a render that replaces a file. The class stays B, but the
#: store deletes the old file, so "You can undo this" is false.
RENDER_CARD_CLASS_LINE = "You cannot undo this: the old file is deleted."

#: The 503 of a catalog that fails, and the 404 of an object that the package
#: does not hold. Each is one sentence that a model can act on.
CATALOG_DOWN = "The action catalog is not available now, so try the action again later."
NO_OBJECT = "This package holds no object for this action yet, so publish the package."

BODY_OVER_CAP = "This body is too large for this door, so send a smaller body."

BAD_LOGIC_INPUT = "Send a JSON object as the input of this logic module, or send no body."
BAD_RECORD_ID = "Send the record id as a UUID in the key id of a JSON object."
BAD_LIST_INPUT = (
    "Send a JSON object with only filter, sort, limit and offset, "
    "and whole numbers for limit and offset.")
BAD_AGGREGATE_INPUT = "Send a JSON object with only filter, group_by and measures."
BAD_HISTORY_INPUT = (
    "Send a JSON object with only id, after and limit, and whole numbers for after and limit.")
BAD_RUNS_INPUT = (
    "Send only id, after and limit: after is a run id of this record, and limit a whole "
    "number from 1 to 50.")
BAD_TREE_INPUT = (
    f"Send a JSON object with only root_id, depth and limit. The root_id is a record id, "
    f"depth is a whole number from 1 to {MAX_TREE_DEPTH}, and limit is a whole number "
    f"from 1 to {objects_store.MAX_TREE_NODES}.")
NO_TREE = "Object `{name}` holds no hierarchy, so it has no tree to read."

#: The header value of a 503 ``query_timeout``, in seconds.
RETRY_AFTER = "2"

#: The header value of a 503 ``store_busy``, in seconds (B2c-1).
BUSY_RETRY_AFTER = "1"

STORE_BUSY = "store_busy"
#: C8a. A write that the roles of the viewer do not give.
ACCESS_DENIED = "access_denied"
FIELD_INVALID = "field_invalid"
RULE_REFUSED = "rule_refused"
RECORD_INVALID = "record_invalid"
BAD_INPUT = "bad_input"
#: E3-2a. A form submit whose call does not fit its signed view.
VIEW_MISMATCH = "view_mismatch"
VIEW_MISMATCH_TEXT = "This form does not match the app now, so open the app again and resend."
#: C10a. A write that takes the org past a cap of its records or their bytes.
ORG_CAP_REACHED = objects_store.OrgCapReached.code

BUSY_MESSAGE = "This app is busy now, so try the write again in a moment."
#: J2a: the 503 of a viewer read past the cap of :data:`READERS_PER_ORG`.
READ_BUSY_MESSAGE = "This app is busy now, so try the read again in a moment."
BAD_WRITE_INPUT = (
    "Send a JSON object with only data for a create, id and data for an update, "
    "and id for a delete.")
STORE_REFUSED = "The store refuses this write, so check the id and the data."
#: F10b-2a (decision 2). A body that sends a key that the action sets itself.
SET_CONFLICT = "set_conflict"
SET_CONFLICT_TEXT = "This action sets these fields itself, so remove them from the data: {keys}."

#: D13c. The codes and the sentences of a render.
RECORD_CHANGED = objects_store.RecordChanged.code
RENDER_FAILED = "render_failed"
FILE_REFUSED = "file_refused"
BAD_RENDER_INPUT = (
    "Send a JSON object with only id and field: the record id as a UUID, and the key of "
    "one file field of the object.")
RENDER_FIELD_TEXT = (
    "Field `{key}` is not a file field of this object that holds one file. Name a file "
    "field with no many.")
RECORD_CHANGED_TEXT = "This record changed while its PDF was made, so make the PDF again."
#: Round 2 (P0). A publish of the package came between the read and the write.
APP_CHANGED = "app_changed"
APP_CHANGED_TEXT = "This app was published while the PDF was made, so make the PDF again."
#: BRAIN-F1. The same code for a publish between the card and the resend.
APP_CHANGED_ASK_TEXT = "This app was published after you were asked, so ask for the PDF again."
#: BRAIN-F1. The name of the live version in the stamps of the ask of a render.
VERSION_STAMP = "app_version"
#: SHARE-1a. The 409 of a viewer when the grants of an object of the newest publish differ
#: from the ones of the installed version. The code is :data:`APP_CHANGED`.
ACCESS_CHANGED_TEXT = (
    "The access rules of this app changed after it was installed. "
    "Ask the owner of the app to update it, then try again.")
#: SHARE-1c-1. The one text of a write that the roles of a member do not give, when a
#: chat sends it. The code is :data:`ACCESS_DENIED`. It names no role, key or object, so
#: each cause looks the same. At most 160 characters, because the chat tools cut there.
#: They also say that nothing was saved, so no text here does.
NO_ACCESS_TEXT = (
    "Your access to this app does not allow this change. The owner of the app can help.")
#: SHARE-1c-1. The two options of an object (OPM-1a) for the same chat. No access is at
#: fault, so neither says so. The text of the store names a module, and it can name a
#: parent that a roll-up writes. These name nothing.
#: Each is at most 90 characters, because the place of a line can stand before it.
APPEND_ONLY_TEXT = (
    "These records are append-only. Add a new record that corrects the old one.")
WRITER_ONLY_TEXT = (
    "Another part of this app writes these records. Use the app itself for this change.")
#: SHARE-1a. The one text of a viewer's body that names a field or an object
#: which the installed version does not declare. It echoes no name.
NOT_INSTALLED_TEXT = (
    "This save names a field that the installed version of this app does not have, "
    "so open the app again and resend.")
#: SHARE-1a. The one text of a refusal by a part of a newer version.
NEWER_RULE_TEXT = (
    "A newer version of this app refuses this save. Ask the owner of the app to update it.")
#: D13c-3. A render needs a live version that holds its object. The code and
#: the status are those of :data:`NOT_PUBLISHED`.
NO_LIVE_VERSION_TEXT = (
    "This app has no published version, so publish it first, then make the PDF again.")
NO_LIVE_OBJECT_TEXT = (
    "The published version of this app does not hold this object, so publish the app again, "
    "then make the PDF again.")
#: D13c-2. The code of a line object with ``access`` rules (owner choice Q1).
LINES_RESTRICTED = record_document.LINES_RESTRICTED
#: D13c-2 (hazard c3). Session B reads the lines again under the exclusive
#: org lock, so that read gets at most this many seconds. A timeout is 503.
LINES_RECHECK_BUDGET_S = 1.0
#: C19. The lookups of one batch passed their cap. The cap is of the whole
#: save, so the sentence names no line.
LOOKUP_BUDGET = (
    "This save needs more lookup reads than one save can run, so save fewer lines at a time.")

#: C13. The codes and the sentences of a refused list of lines.
TOO_MANY_LINES = "too_many_lines"
BAD_LINES = "bad_lines"
LINES_OVER_CAP = (
    "A save holds at most {cap} lines, and this save holds {n}. Save at most {cap} lines now, "
    "and add the rest in a second save.")
BAD_LINES_INPUT = (
    "Send the lines of `{key}` as a list. A new line is {{\"data\": {{...}}}}, and a changed "
    "line is {{\"id\": \"<line id>\", \"data\": {{...}}}}.")
NEW_RECORD_LINES = (
    "A new record has no lines yet, so each line of `{key}` takes data only, and no id.")
NO_SUCH_LINE = "This app holds no such line, so send the line with no id to add it."


@dataclasses.dataclass
class _Fail:
    """A refusal or a fault of a direct write that the door answers: the
    outcome and reason of its audit row, and the HTTP error. It is built
    inside the session and RAISED after the session closes, because an
    ``HTTPException`` inside the block would roll back the audit row."""

    outcome: str
    reason: str | None
    error: HTTPException


@dataclasses.dataclass
class _Outcome:
    """What one call did. The audit row and the answer come from it."""

    action: str
    uses: str | None = None
    cls: str | None = None
    refusal: str | None = None
    #: WS-STU I9a. The connection need behind a ``needs_connection`` refusal.
    unmet: _Unmet | None = None
    #: SHARE-2c. Where the answer goes, for each viewer of the call. Only
    #: :func:`invoke_action` sets it. None (a workflow, a run with no viewer)
    #: shows no sensitive value.
    surface: str | None = None
    record: objects_store.Record | None = None
    page: objects_store.RecordPage | None = None
    #: REL-R1. The titles of the records that the relation cells of a get or a list
    #: name: ``{id: title or None}``. None when the object has no relation to an
    #: object of its own app. REL-R4a: with ``STUDIO_CORE_NAMES_ORGS`` on, the ids
    #: of a relation to a CRM record are keys too.
    names: dict[str, str | None] | None = None
    #: Task 6781. ``{file id: {name, mime}}`` of the files that the record or the page
    #: shows. None when the flag is off, or when the object has no file field.
    files: dict[str, dict[str, str]] | None = None
    #: Task 6781. True when ``STUDIO_FILE_UPLOAD_ORGS`` holds the org and the call reads.
    file_names: bool = False
    #: REL-R4a. True when the door collects the CRM ids of a get or a list: the
    #: flag holds the org. :func:`_run_executor` sets it before the read.
    core_names: bool = False
    #: REL-R4a. The CRM ids of the page whose names wait until the door session
    #: closes, and the deadline of the names budget.
    core_pending: _CorePending | None = None
    #: The result of an aggregate (D4b).
    aggregate: objects_store.AggregateResult | None = None
    #: BRAIN-2b. True when ``STUDIO_RECORD_SUMS_ORGS`` holds the org, so an
    #: aggregate gives the names of its relation groups. :func:`_run_executor` sets it.
    sums: bool = False
    #: BRAIN-2b. True when a declared list ran as an aggregate.
    summed_list: bool = False
    #: One page of the history of a record (C4a-2).
    history: objects_store.ChangePage | None = None
    #: One page of the runs of a record (D22c-1). Typed loosely, because the
    #: module of the page loads late.
    runs: Any = None
    #: The nodes of a tree read (D18-2a).
    tree: objects_store.TreePage | None = None
    query_error: studio_query.QueryError | None = None
    missing: bool = False
    object_missing: bool = False
    invalid: bool = False
    catalog_down: bool = False
    too_large: bool = False
    #: The id of the record that a direct delete removed.
    deleted: str | None = None
    #: The record of a direct write, for its audit row: the new id of a
    #: create that ran, or the id in the body of an update or a delete when
    #: it is a UUID. It is an id and holds no record data.
    record_id: str | None = None
    #: The answer of a direct write that failed or was refused (B2c-1).
    fail: _Fail | None = None
    #: The request that a delegated call opened or found again (B2c-2a).
    asked: app_requests.Opened | None = None
    #: The request of a delegated call, for its audit row: a canonical UUID,
    #: or None.
    request_id: str | None = None
    #: BRAIN-8c. True while the audit row of a core write says that it leaves:
    #: the approval is spent, and the app did not answer yet.
    core_sent: bool = False
    #: True when an ask works for this call (fix round 2): the org flag holds,
    #: the action is a write of an object, and a person is present.
    can_ask: bool = False
    #: True when the call wrote its own audit row, in the session of the write,
    #: or wrote none because it held no connection.
    audited: bool = False
    #: The ids of the lines that a write saved with its record (C13), by the key
    #: of their lines field, each list in the order of the body. The audit row
    #: holds their count only.
    lines: dict[str, list[str]] | None = None
    #: BRAIN-3. True when a delegated HTTP call may ask for a render or spend
    #: one. Only :func:`invoke_action` sets it, so no workflow has it.
    chat_render: bool = False
    #: J2a. True when the last run of :func:`_check` read the app as a
    #: viewer, through an install, and not as its owner.
    viewer: bool = False
    #: J2a. The installed version that a viewer read, for the audit row.
    version: int | None = None
    #: STU-RUN-2. True when the last run of :func:`_check` refused an action of
    #: the owner that the draft declares and the published version does not.
    draft_only: bool = False
    #: C3: the record event of a write that ran, as ``(event_type, payload)``.
    #: The door emits it after the session commits, and never in a preview.
    event: tuple[str, dict[str, Any]] | None = None
    #: G4: True when the call is a preview write or a preview send. Its audit
    #: row says ``simulated`` and holds ``preview``.
    preview: bool = False
    #: G4: True when a preview of a class B or C action of another source
    #: answered a simulated result, and no executor ran.
    simulated: bool = False
    #: B4a. The writes that a logic module applied (or, in a preview, would
    #: apply), in order. None for each other call.
    logic_writes: list[logic_apply.AppliedWrite] | None = None
    #: B4a. The record events of a real logic batch, emitted after the commit.
    #: Each event with the history row id of its write (D22c-1 fix round 3).
    #: D22c-1 fix round 3. The history row id of the write of ``event``.
    event_change: int | None = None
    logic_events: list[tuple[str, dict[str, Any], int | None]] = dataclasses.field(
        default_factory=list)
    #: OPM-1e-1. The reply of a logic run that applied, checked by
    #: ``logic_apply.unwrap``: ids, names and flags, never a record value.
    logic_reply: dict[str, str | bool] = dataclasses.field(default_factory=dict)
    #: B2b-2b. The HTTP status of the app's answer to a door op, for the
    #: audit row. The row holds no data of the answer.
    door_status: int | None = None
    #: B2b-2b. The answer of a door op that ran: ``{result, truncated}``.
    door_result: dict[str, Any] | None = None
    #: B2b-2b. A 4xx of the app: that app's own refusal, unchanged.
    door_reply: Response | None = None
    #: BRAIN-9a. The app that the action reads, for the audit row: its UUID, and the
    #: version that the member reads. The version is None when the read found nothing.
    from_app: str | None = None
    from_version: int | None = None
    #: BRAIN-9a. The answer of a read of an export: a page, or one record.
    export_result: dict[str, Any] | None = None
    #: I11a. The answer of a live read of a class A MCP tool in a preview.
    live_result: dict[str, Any] | None = None
    #: I11a. What the live read did, for the audit row: ``called``,
    #: ``cached`` or the code of its refusal. It holds no data of the answer.
    live_note: str | None = None
    #: D13c. The id and the size of the PDF that a render wrote, for the audit
    #: row and the log. Set only after the file and the field are written.
    file_id: str | None = None
    file_size: int | None = None
    #: D13c-3. The count of the older file rows of the same field that a
    #: render deleted. Set only after the file and the field are written.
    replaced: int | None = None
    #: STU-FILE Q9. The staged uploads that a write claimed, and the uploads
    #: that it released, from ``objects_store.collect_file_counts``. None when
    #: the write claimed and released none.
    files_claimed: int | None = None
    files_released: int | None = None
    #: D13c-2. The count of the rows and the columns of the lines table of a
    #: render, for the audit row. ``lines`` stays the C13 count of a save.
    line_rows: int | None = None
    line_columns: int | None = None
    #: D13c. The answer of a render that wrote: ``{file, record}``.
    rendered: dict[str, Any] | None = None
    #: F10b-2a. The ``set`` of the declared action, from the manifest of the
    #: last run of :func:`_check`. None when the action sets nothing.
    set_values: dict[str, Any] | None = None
    #: E3-2a. The form view that a ``v2`` proof binds, while
    #: ``STUDIO_PRESS_ORGS`` holds the org. None for each other call.
    form_view: str | None = None
    #: STU-L1e. True when the query held a click key and the first check found
    #: the action. The audit row then holds ``click: true``, and never the key.
    click: bool = False
    click_key: str | None = None


#: What the door reads an action of: the package of its owner with the manifest
#: of the PUBLISHED version (STU-RUN-2), or the installed version that a viewer
#: reads (J2a). Both hold ``id`` and ``manifest``. A viewer's app reaches the read
#: executors, and since SHARE-1a the direct write of an object that a role writes.
_App = packages_store.Package | _viewer.InstalledApp


def _app_id(raw: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=422, detail="The app id must be a UUID") from None


def _cap(value: str | None) -> str | None:
    """A free text of an audit row, cut to :data:`MAX_AUDIT_TEXT`."""
    return None if value is None else value[:MAX_AUDIT_TEXT]


def _declared(manifest: dict[str, Any], action: str) -> dict[str, Any] | None:
    """The ``actions[]`` entry of *manifest* whose id is *action*, or None."""
    found = manifest.get("actions")
    if not isinstance(found, list):
        return None
    for entry in found:
        if isinstance(entry, dict) and entry.get("id") == action:
            return entry
    return None


def _bad_set(ref: UsesRef, value: Any) -> bool:
    """True when the declared ``set`` *value* of an object action of *ref*
    cannot run (F10b-2a, decision 4): a ``set`` that is not an object, or a
    ``set`` with a key on a verb outside :data:`SET_VERBS`. An empty ``set``
    sets nothing, so it passes on each verb."""
    if value is None or value == {}:
        return False
    # CONN-3: the operation of an API is a read, whatever its name says.
    return not isinstance(value, dict) or str(ref.op) not in SET_VERBS or ref.api is not None


def _merge_set(data: Any, values: dict[str, Any] | None) -> tuple[Any, list[str]]:
    """*data* with the declared *values* merged in, and the keys that both
    hold (F10b-2a). A conflict gives the keys and *data* as it was. No
    *data* means the *values* alone. A *data* that is not an object stays as
    it was, so the check of the body refuses it."""
    if not values:
        return data, []
    if data is None:
        return dict(values), []
    if not isinstance(data, dict):
        return data, []
    clash = sorted(set(data) & set(values))
    if clash:
        return data, clash
    return {**data, **values}, []


def _set_conflict(keys: list[str]) -> _Fail:
    """The 422 ``set_conflict`` of a body that sends *keys*, which the action
    sets itself (decision 2). It names each key, and it echoes no value."""
    names = ", ".join(f"`{k}`" for k in keys)
    message = SET_CONFLICT_TEXT.format(keys=names)
    return _Fail("refused", SET_CONFLICT, HTTPException(status_code=422, detail={
        "code": SET_CONFLICT, "message": message, "rule": None,
        "fieldErrors": [{"field": k, "message": message} for k in keys]}))


def _with_set(op: str, raw: bytes, out: _Outcome) -> bytes | None:
    """The body *raw* with the declared ``set`` of *out* merged into its
    ``data`` (F10b-2a, decision 3), or None after it set the refusal of a key
    conflict on *out*. A body of the wrong keys stays as it was, so the write
    path refuses it with ``bad_input``. With no ``set``, *raw* is the answer.
    A body with no ``data`` key merges into empty data, so ``{"id": ...}``
    alone runs a set-action of an update."""
    if not out.set_values:
        return raw
    parsed = _json_object(raw)
    filled = raw if parsed is None or "data" in parsed else json.dumps(
        {**parsed, "data": {}}).encode("utf-8")
    body = _write_input(op, filled)
    if body is None:
        return raw
    data, clash = _merge_set(body["data"], out.set_values)
    if clash:
        out.fail = _set_conflict(clash)
        return None
    return json.dumps({**body, "data": data}).encode("utf-8")


def _key(ref: UsesRef) -> tuple[str, str | None]:
    """The executor key of *ref*: :data:`DOOR_OP` for each door op, else the
    source and the verb."""
    return DOOR_OP if ref.source == "manifest" else (ref.source, ref.op)


def refusal_for(ref: UsesRef, cls: str | None, direct: bool = False,
                delegated: bool = False, viewer: bool = False,
                preview: bool = False, door_ops: bool = False,
                logic: bool = False, live: bool = False,
                documents: bool = False, writes: bool = False,
                core_write: bool = False, connection: bool = False) -> str | None:
    """The refusal code of an action of *ref* and class *cls*, or None when
    an executor runs it. *cls* is None when no source gives the action a
    class. A class B or C object action runs for a *direct* call when
    :data:`DIRECT_EXECUTORS` holds it (B2c-1). For a *delegated* call it asks
    the member first, when :data:`DELEGATED_EXECUTORS` holds it (B2c-2a). A
    *viewer* (J2a) runs no class B or C action, whatever the proof, and a
    preview does not change that. SHARE-1a: with *writes* (a role of the viewer
    writes the object), a *direct* call that is no *preview* runs a write of
    :data:`DIRECT_EXECUTORS`. SHARE-1c-1: a *delegated* call asks or spends such a
    write, and a call that is neither gets :data:`APPROVAL_REQUIRED`.
    For a *preview* (G4), each class B or C action passes: an object write
    runs and rolls back, and each other source gets a simulated result.
    SHARE-2c: an object write and a logic module need a *direct* call too. A
    rule over a sensitive value answers each try, so a preview with no proof
    would tell the value, one try at a time, with no card.
    Class X and an id outside the catalog stay refused. A class A door op
    runs only with *door_ops*, the switch of B2b-2b. A logic module (B4a) runs
    only with *logic*, the switch of ``STUDIO_LOGIC_ORGS``. It is class B, and
    it needs a *direct* call, also in a *preview*. It is never delegated.
    An MCP tool (B1b-1) gets :data:`SOURCE_NOT_OPEN` for each class but X.
    A preview of it is never simulated, so it sends nothing. One exception
    (I11a): a class A tool in a *preview* of a member who is no viewer, with
    *live*, the switch of ``STUDIO_LIVE_PREVIEW_ORGS``. That call goes to
    the live read, and the read checks the class again on a fresh list.
    CONN-1: with *connection*, the switch of ``STUDIO_CONNECTION_READS_ORGS``,
    a class A tool runs for a *direct* call that is no *preview*, for a viewer
    too. ``mcp_tools.call_read_tool`` takes the true class from a fresh list.
    CONN-3: the same holds for a read of an "Add API" connection, and
    ``api_connections.read_for`` takes its class from the template.
    A render of a record (D13c, ``object:<name>.render``) runs only with
    *documents*, the switch of ``STUDIO_DOCUMENTS_ORGS``. A viewer gets
    :data:`READ_ONLY`. Only a *direct* call runs it, and a *preview* gets a
    simulated answer. Each other call gets :data:`APPROVAL_REQUIRED`.
    :func:`_chat_render_open` (BRAIN-3) lifts that for a render of the chat.
    BRAIN-8c: *core_write* is true for a core write of an org whose flags are on.
    Only a *delegated* call runs it, for a viewer too (owner answer of
    2026-12-23, task 6612): the card and the member's own access decide. A
    direct call gets :data:`APPROVAL_REQUIRED`, and a preview sends nothing."""
    if cls is None:
        return NOT_IN_CATALOG
    if cls == "X":
        return CLASS_X
    if ref.source == "mcp" or (connection and ref.connection is not None):
        if live and preview and cls == "A" and not viewer and ref.source == "mcp":
            return None
        if connection and direct and cls == "A" and not preview:
            return None
        return SOURCE_NOT_OPEN
    if ref.source == "logic":
        return _switched_refusal(logic, viewer, direct, False)
    if ref.source == "object" and ref.op == RENDER_OP:
        return _switched_refusal(documents, viewer, direct, preview)
    if core_write and cls == "B" and ref.source == "manifest" and not preview:
        return None if delegated and not direct else APPROVAL_REQUIRED
    if cls in ("B", "C") and viewer:
        if not writes or preview or (ref.source, ref.op) not in DIRECT_EXECUTORS:
            return READ_ONLY
        return None if direct or delegated else APPROVAL_REQUIRED
    if cls in ("B", "C"):
        key = (ref.source, ref.op)
        if preview and ref.source != "object":
            return None
        if (direct and key in DIRECT_EXECUTORS) or (delegated and key in DELEGATED_EXECUTORS):
            return None
        return APPROVAL_REQUIRED
    if cls != "A" or _key(ref) not in OPEN_EXECUTORS or (_key(ref) == DOOR_OP and not door_ops):
        return SOURCE_NOT_OPEN
    return None


def _switched_refusal(on: bool, viewer: bool, direct: bool, preview: bool) -> str | None:
    """The refusal of a class B action behind its own switch: a logic module
    (B4a) and a render (D13c). With the switch *on* off it is
    :data:`SOURCE_NOT_OPEN`. A viewer gets :data:`READ_ONLY`. A direct call
    and a *preview* that runs nothing (the render) pass, and each other call
    gets :data:`APPROVAL_REQUIRED`."""
    if not on:
        return SOURCE_NOT_OPEN
    if viewer:
        return READ_ONLY
    return None if direct or preview else APPROVAL_REQUIRED


def _chat_render_open(ref: UsesRef, out: _Outcome, org: str | None) -> bool:
    """BRAIN-3. True when the only refusal of the render *ref* is the missing
    approval, the call is a delegated HTTP call, and the flag holds the org. So
    a viewer, a dark ``STUDIO_DOCUMENTS_ORGS`` and a workflow stay refused.
    :func:`_check` asks it at each run, so a flag that went off stops a spend."""
    return (out.chat_render and ref.op == RENDER_OP
            and out.refusal == APPROVAL_REQUIRED and chat_render_on(org))


def _door_op_of(ref: UsesRef, user: UserContext) -> tuple[str | None, DoorOp | None]:
    """The door op of the class A action *ref*, or its refusal (B2b-2b). It
    runs before the body read.

    A signed outside agent gets :data:`OUTSIDE_AGENT`: branch 0 binds the
    outer path, and row B3 owns that caller. A door op that no app manifest
    holds gets :data:`NOT_IN_CATALOG`. A route under ``/studio``, or a row
    that is not a GET of class A, gets :data:`SOURCE_NOT_OPEN`, so a call
    never comes back to this door."""
    if user.agent is not None:
        return OUTSIDE_AGENT, None
    door = app_manifests.door_op(ref.app, ref.op)
    if door is None and flags.core_reads_allowed(user.organization_id):
        # BRAIN-8a: a CRM record or a project task, as the caller.
        door = app_manifests.studio_read_op(ref.app, ref.op)
    if door is None:
        return NOT_IN_CATALOG, None
    path = door.route.path
    if (door.route.cls != "A" or door.route.method != "GET"
            or path == door_op.STUDIO_PREFIX or path.startswith(door_op.STUDIO_PREFIX + "/")):
        return SOURCE_NOT_OPEN, None
    return None, door


def _core_write_of(ref: UsesRef, organization_id: str | None) -> DoorOp | None:
    """The core write that *ref* names, while the flags of the org hold it
    (BRAIN-8c), or None."""
    if ref.source != "manifest" or not flags.core_writes_allowed(organization_id):
        return None
    return app_manifests.studio_write_op(ref.app, ref.op)


async def _catalog_class(uses: str, user: UserContext) -> str | None:
    """The class that the B1 catalog of the member *user* gives *uses*, or
    None. It opens its own session, so the caller runs it after its own
    session closes. STU-I11a-f1: the catalog holds only the MCP servers that
    the member may use. So an ``mcp:`` action of another server is None,
    and the door answers ``not_in_catalog``, as for a server that does not
    exist."""
    for row in await actions.catalog_rows(may_use=actions.member_check(user)):
        if row.get("id") == uses:
            return str(row.get("class"))
    return None


async def _read_body(request: Request) -> bytes | None:
    """The bytes of the body, or None past :data:`MAX_BODY_BYTES`. The read
    stops at the first chunk past the cap, so the door holds no more than one
    chunk over the cap. The executor parses the bytes."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _json_object(raw: bytes) -> dict[str, Any] | None:
    """The JSON object of the body *raw*, or None. The door parses the body
    here, after the switch and the package. A body that is not JSON, or that
    nests too deep to parse, gives None."""
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return payload if isinstance(payload, dict) else None


def _record_id(raw: bytes) -> str | None:
    """The record id of the body *raw*, or None."""
    found = (_json_object(raw) or {}).get("id")
    return found if isinstance(found, str) else None


def _list_input(raw: bytes) -> dict[str, Any]:
    """The input of a list, from the body *raw*. An empty body means ``{}``.

    It refuses a key outside :data:`LIST_INPUT_KEYS`, and a ``limit`` or an
    ``offset`` that is not an ``int``. So a bool, a null, a float and
    ``Infinity`` stop here. The sentence never echoes a key or a value.
    """
    if not raw:
        return {}
    payload = _json_object(raw)
    if (payload is None or not LIST_INPUT_KEYS.issuperset(payload)
            or any(type(payload[k]) is not int for k in ("limit", "offset") if k in payload)):
        raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_LIST_INPUT)
    return payload


def _row_viewer(member: str, package: _App | None = None, org: str | None = None,
                surface: str | None = None) -> Viewer:
    """The viewer of a call (C8a): the session's member, and never a body.

    The store reads the owner from the ``apps`` row, and the owner passes every
    row rule. SHARE-1a: for a viewer of an install, *package* holds the roles
    that the install gives the member. ``package_host.viewer.row_viewer`` is the
    one helper that turns them into a viewer, while ``STUDIO_APP_ROLES_ORGS``
    holds *org*. The door calls it with the package of the check that ran in
    this session, so the second check resolves the roles again.

    B6a: a run with no viewer (:func:`run_as_read`) calls it too, with the
    ``run_as`` member and the install that the row names. So the rules, and the
    roles of that install, bind the run.

    SHARE-2c: *surface* is ``out.surface`` for a call at the door
    (:func:`invoke_action`). A caller that passes none gets no sensitive value."""
    if isinstance(package, _viewer.InstalledApp):
        return _viewer.row_viewer(member, package, org, surface=surface)
    return Viewer(member, surface=surface)


def _installed_object(package: _App, name: str) -> bool:
    """True for the owner's package. For a viewer (J2a), True only when the
    installed version declares the object *name*."""
    return not isinstance(package, _viewer.InstalledApp) or name in package.object_names


#: REL-R1. The most seconds that the names read of one page takes, for each
#: target together. A read past it gives None, and the page still draws.
RELATION_NAMES_BUDGET_S = studio_query.TIMEOUT_MS / 1000


@dataclasses.dataclass
class _CorePending:
    """REL-R4a. The core cells of one page, as ``(ref kind, id)`` pairs in the
    order of the page, and the deadline of the names budget of the page. A ref
    kind is a kind of :data:`CORE_NAME_SOURCES`, such as ``company``,
    ``task`` (REL-R4c-1) or ``project`` (REL-R4c-2)."""

    cells: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    deadline: float = 0.0


#: REL-R4a, REL-R4c-1 and REL-R4c-2. Each core target that the door names,
#: mapped to the door key of its source (:func:`_core_source`) and to its ref
#: kind there. The CRM kinds go to ``crm``, a task to ``tasks``, a person to
#: ``people`` and a project to ``projects``. ``test_studio_core_names.py``
#: holds each ref kind equal to the kinds of its source.
CORE_NAME_SOURCES: Mapping[str, tuple[str, str]] = MappingProxyType({
    **{t: ("crm", t.partition(".")[2]) for t in CORE_CRM_TARGETS},
    "task": ("tasks", "task"),
    "person": ("people", "person"),
    "project": ("projects", "project"),
})


def _sources_of_kinds(targets: Mapping[str, tuple[str, str]]) -> Mapping[str, str]:
    """REL-R4c-2. The door key of each ref kind of *targets*. Two targets with
    one ref kind raise ``ValueError``, so no target overwrites another one."""
    out: dict[str, str] = {}
    for target, (key, kind) in targets.items():
        if kind in out:
            raise ValueError(f"The core target {target!r} takes the ref kind {kind!r} again.")
        out[kind] = key
    return MappingProxyType(out)


#: REL-R4c-1. The door key of each ref kind of :data:`CORE_NAME_SOURCES`. The
#: import fails when two targets share one ref kind (REL-R4c-2).
_CORE_SOURCE_OF_KIND: Mapping[str, str] = _sources_of_kinds(CORE_NAME_SOURCES)


def _core_source(key: str) -> Any:
    """REL-R4c-2. The source of the door key *key*. ``projects`` is
    ``retrieval.sources.PROJECTS_OPEN``, which ``REGISTRY`` does not hold (see
    there). Each other key is ``REGISTRY[key]``. The door reads it at call
    time, so a test that replaces a source sees its own."""
    from gateway.retrieval import sources

    if key == "projects":
        return sources.PROJECTS_OPEN
    return sources.REGISTRY[key]


#: REL-R4c-1. The mark of a core target in a pair of :func:`_relation_ids`. No
#: object name holds a colon (``NAME_PATTERN``). So a declared object named
#: ``task`` (pair target ``task``) and the core ``task`` (pair target
#: ``core:task``) never share a target.
_CORE_MARK = "core:"


def _relation_ids(fields: Any, records: Any, *, core: bool = False,
                  objects: Any = ()) -> list[tuple[str, str]] | None:
    """REL-R1. The cells of *records* that name a record, as ``(target, id)``
    pairs. The target is the object name of a relation field whose ``to`` is a
    bare name of the same app. REL-R4a: with *core*, it is also ``core:`` and
    the core target (an alias resolved) of a relation to a core record that
    :data:`CORE_NAME_SOURCES` names. The order is stable: record by record,
    then field by field. A pair is there once. None when no field is one. A
    lines relation holds no value.

    With *core* off (the flag is off), each bare ``to`` gets its pairs, as
    before REL-R4a. A bare name that is no declared object gets None later,
    because the door reads no object of that name.

    With *core* on, *objects* (the declared objects of the app) decides a bare
    name. A bare ``task``, ``person`` or ``project`` that it does not hold is
    a core target (``studio_fields.core_kind_of``), and its pair is
    ``core:task``, ``core:person`` or ``core:project`` (REL-R4c-1 and
    REL-R4c-2). A dotted target outside the CRM targets gets no pair with the
    flag on or off."""
    targets: list[tuple[Any, str]] = []
    for f in fields:
        if f.type != "relation" or f.lines is not None or not isinstance(f.to, str):
            continue
        kind = core_kind_of(f.to, objects) if core else None
        if kind in CORE_NAME_SOURCES:
            targets.append((f, _CORE_MARK + str(kind)))
        elif kind is None and "." not in f.to:
            targets.append((f, str(f.to)))
    if not targets:
        return None
    found: dict[tuple[str, str], None] = {}
    for rec in records:
        for f, target in targets:
            raw = rec.data.get(f.key)
            for one in (raw if isinstance(raw, list) else [raw]):
                rid = one.get("id") if isinstance(one, dict) else None
                if isinstance(rid, str):
                    found.setdefault((target, rid), None)
    return list(found)


def _declared_objects(package: _App) -> frozenset[str]:
    """REL-R4a. The object names that the manifest in effect declares: the
    installed version for a viewer (J2a), and the published version for the
    owner. The spelling rule of a bare core name reads it."""
    if isinstance(package, _viewer.InstalledApp):
        return package.object_names
    objects = package.manifest.get("objects") if isinstance(package.manifest, dict) else None
    return frozenset(o["name"] for o in objects or ()
                     if isinstance(o, dict) and isinstance(o.get("name"), str))


async def _relation_names(db: Any, package: _App, obj: Any, records: Any,
                          viewer: Viewer, *,
                          core: _CorePending | None = None) -> dict[str, str | None] | None:
    """REL-R1. The titles of the records that the relation cells of *records*
    (of *obj*) name, as *viewer* may read them. Each id answers None when the
    viewer may not read the record, when it is not there, or when it is no
    UUID. Each id also answers None when the manifest in effect declares no
    ``get`` or ``list`` of the target, the rule of the door (``_check``). The
    cases look the same.

    The manifest in effect is the installed version for a viewer (J2a), and
    the published version for the owner. A target that it does not read runs no
    statement. The first :data:`~objects_store.RELATION_NAMES_CAP` distinct
    ids of the page, in the order of :func:`_relation_ids`, get a read. The
    rest answer None.

    REL-R4a: with *core* (the flag holds the org), the ids of a relation to a
    core record count under the same cap, and each answers None here. The kept
    ones go into *core* as ``(ref kind, id)``, with the deadline of the page.
    The ref kind comes from the core target (:data:`CORE_NAME_SOURCES`),
    never from the text of ``to``: a bare ``task`` has no dot to split. The
    door reads their names after its session closes (:func:`_core_names`), so
    this function runs no read of another app. For a viewer, ``to`` comes
    from the installed fields."""
    installed = isinstance(package, _viewer.InstalledApp)
    fields = package.project(obj).fields if installed else obj.fields
    cells = _relation_ids(fields, records, core=core is not None,
                          objects=_declared_objects(package))
    if cells is None:
        return None
    names: dict[str, str | None] = dict.fromkeys(rid for _, rid in cells)
    kept = set(list(names)[:objects_store.RELATION_NAMES_CAP])
    wanted: dict[str, list[str]] = {}
    for target_name, rid in cells:
        if rid in kept:
            wanted.setdefault(target_name, []).append(rid)
    deadline = time.monotonic() + RELATION_NAMES_BUDGET_S
    manifest = package.manifest  # the manifest in effect, read by ``_check`` too
    if core is not None:
        core.deadline = deadline
    for target_name, ids in wanted.items():
        if target_name.startswith(_CORE_MARK):
            if core is not None:  # REL-R4a: read after the door session closes
                _, kind = CORE_NAME_SOURCES[target_name.removeprefix(_CORE_MARK)]
                core.cells.extend((kind, rid) for rid in ids)
            continue
        if not (_installed_object(package, target_name)
                and _reads_declared(manifest, target_name)):
            continue  # the door refuses a read of the target, so no name either
        titles = await _target_titles(db, package, target_name, ids, viewer,
                                      deadline - time.monotonic())
        for rid, title in titles.items():
            if names.get(rid) is None:
                names[rid] = title
    return names


async def _target_titles(db: Any, package: _App, target_name: str, ids: list[str],
                         viewer: Viewer, left: float) -> dict[str, str | None]:
    """REL-R1. The titles of *ids* in the object *target_name*, in a SAVEPOINT,
    with *left* seconds as the deadline of the store (``_time_limit``).

    A refusal of the store, a timeout and a database error give None for each
    id. The SAVEPOINT rolls back, so the session stays usable, and the page
    and the invocation record are written as before. A cancel, a
    ``ProgrammingError`` and each other error are not swallowed."""
    if left <= 0:
        return dict.fromkeys(ids)
    try:
        async with db.begin_nested():
            target = await objects_store.get_object_by_name(
                db, target_name, package_id=package.id)
            if target is None:
                return dict.fromkeys(ids)
            return await objects_store.record_titles(
                db, target.id, ids, package_id=package.id, viewer=viewer,
                only_keys=(package.field_keys(target.name)
                           if isinstance(package, _viewer.InstalledApp) else None),
                budget_s=left)
    except (objects_store.ObjectStoreError, studio_query.QueryError, DBAPIError,
            AccessChanged) as exc:
        # SHARE-1a: a target whose access changed after the install gives no title.
        _stop_if_cancelled(exc)
        if isinstance(exc, ProgrammingError):
            raise  # a fault of the statement itself, never a reason for None
        _log.warning("studio.invoke.relation_names_failed", error=type(exc).__name__,
                     timeout=getattr(exc, "code", None) == studio_query.TIMEOUT)
        return dict.fromkeys(ids)


async def _core_names(user: UserContext, out: _Outcome) -> None:
    """REL-R4a. Fill ``out.names`` with the core titles of the cells that the
    read of a get or a list left in ``out.core_pending``.

    The door calls it after its session closes, so the door never holds two
    pool connections. It asks the open reader of the owning app
    (``open_refs`` of :func:`_core_source`), as *user*: the caller, a viewer
    of an install too, and never the author of the app.
    :data:`CORE_NAME_SOURCES` gives the key of each ref kind. A CRM kind goes
    to ``crm``, a task to ``tasks`` and a person to ``people`` (REL-R4c-1). A
    project goes to ``projects``, the reader ``sources.PROJECTS_OPEN`` that
    ``REGISTRY`` does not hold (REL-R4c-2).

    Each reader checks its own gates: the feature, a switch, an access rule
    and the scope of an outside agent (``Source.reaches``). It gives no hit for
    a record that *user* may not open. The task reader keeps the visibility of
    Projects (``task_visibility_clause``), and the person reader keeps active
    people only. The project reader keeps ``Visibility.project_clause``, the
    rule of ``load_visible_project``. So each such id keeps None, the same
    None as a missing id, an id of another org and an id that is no UUID. A
    sandbox caller runs no read.

    **The chunks.** The CRM reader gives at most :data:`CORE_NAMES_CHUNK` rows
    of each kind in one call (``records.open_records`` reads one page of each
    kind). So the door asks in chunks, each with at most that many refs of
    each kind. The task and the project readers take at most
    ``search.MAX_OPEN`` (150) ids in one call, and the person reader has no
    cap. Inside a chunk the door calls
    one source after the other, never two at once. Each call opens and closes
    its own session, so the door holds at most one pool connection at a time.

    The calls share the budget of the page (``RELATION_NAMES_BUDGET_S``). A
    timeout stops the calls that are left, and their ids keep None. An
    ``HTTPException`` and a database error keep None for the ids of that one
    source in that one chunk. The other sources and the next chunk still run.
    The page still answers. A cancel and a ``ProgrammingError`` are not
    swallowed."""
    pending, names = out.core_pending, out.names
    out.core_pending = None
    if pending is None or names is None or not pending.cells or user.sandbox is not None:
        return
    asked: dict[str, list[str]] = {}
    for kind, rid in pending.cells:
        try:
            ref = f"{kind}:{uuid.UUID(rid)}"
        except (ValueError, TypeError, AttributeError):
            continue  # no UUID: None, and no statement
        asked.setdefault(ref, []).append(rid)
    for chunk in _core_chunks(list(asked)):
        for key, refs in _core_by_source(chunk).items():
            left = pending.deadline - time.monotonic()
            if left <= 0:
                return
            hits = await _core_read(_core_source(key), user, refs, left, key=key)
            if hits is None:
                return  # the budget is spent
            mine = set(refs)
            for hit in hits:
                ref = f"{hit.kind}:{hit.id}"
                for rid in asked.get(ref, ()) if ref in mine else ():
                    if names.get(rid) is None:
                        names[rid] = hit.title


def _core_by_source(chunk: list[str]) -> dict[str, list[str]]:
    """REL-R4c-1. The refs of *chunk* by the key of their source
    (:data:`_CORE_SOURCE_OF_KIND`), in the order of the chunk. A ref of a kind
    that no source opens is left out."""
    by_source: dict[str, list[str]] = {}
    for ref in chunk:
        key = _CORE_SOURCE_OF_KIND.get(ref.partition(":")[0])
        if key is not None:
            by_source.setdefault(key, []).append(ref)
    return by_source


async def _core_read(source: Any, user: UserContext, refs: list[str],
                     left: float, *, key: str) -> list[Any] | None:
    """REL-R4c-1. The hits of one source for *refs*, as *user*, within *left*
    seconds. A refusal and a database error give no hit, so only the ids of
    this source in this chunk keep None. A timeout gives None: the budget is
    spent. A cancel and a ``ProgrammingError`` are not swallowed. *key* is the
    door key of the source, for the log line: the project reader has the
    ``Source.key`` ``tasks`` (REL-R4c-2).

    BRAIN-12b: an id that a CRM merge took away gets the hit of the record that
    stayed, with the id that was asked (:func:`_kept_hits`). A fault there keeps
    the first hits, and a slow one leaves time for the other sources."""
    end = time.monotonic() + left
    hits = await _core_open(source, user, refs, left, key=key)
    if key != "crm" or not isinstance(hits, list):
        return None if hits is None else list(hits)
    # At most half of the time that is left, so the next sources keep the other half.
    now = time.monotonic()
    return hits + await _kept_hits(source, user, refs, hits, now + max(0.0, end - now) / 2)


async def _kept_hits(source: Any, user: UserContext, refs: list[str], hits: list[Any],
                     end: float) -> list[Any]:
    """BRAIN-12b. A hit for each ref of *refs* with no hit whose record a CRM merge took
    away: the hit of the live record that stayed, with the id of the ref. *source* reads that
    record as *user*, so a member who may not open it gets nothing. It opens no session for an
    org off ``CRM_MERGE_APP_LINKS_ORGS`` and for a caller that the source refuses. Each read
    closes its session before the next one."""
    from gateway.routes.crm import flags as crm_flags

    org = str(user.organization_id or "")
    if not crm_flags.app_links_allowed(org):
        return []
    have = {f"{h.kind}:{h.id}" for h in hits}
    lost = [r for r in refs if r not in have]
    if not lost or not source.reaches(user):
        return []

    async def ask() -> dict[tuple[str, str], str]:
        async with _tenant_session(org) as db:
            return await objects_store.kept_core_records(
                db, org, [(f"crm.{kind}", rid) for kind, _, rid in (r.partition(":") for r in lost)])

    try:
        kept = await asyncio.wait_for(ask(), timeout=max(0.0, end - time.monotonic()))
    except (TimeoutError, HTTPException, SQLAlchemyError) as exc:
        _stop_if_cancelled(exc)
        if isinstance(exc, ProgrammingError):
            raise  # a fault of the statement itself, never a reason for None
        _log.warning("studio.invoke.kept_names_failed", error=type(exc).__name__, refs=len(lost))
        return []
    left = end - time.monotonic()
    if not kept or left <= 0:
        return []
    asked: dict[str, list[str]] = {}
    for (target, gone), stays in kept.items():
        asked.setdefault(f"{target.partition('.')[2]}:{stays}", []).append(gone)
    found = await _core_open(source, user, list(asked), left, key="crm")
    return [dataclasses.replace(hit, id=gone) for hit in found or ()
            for gone in asked.get(f"{hit.kind}:{hit.id}", ())]


async def _core_open(source: Any, user: UserContext, refs: list[str],
                     left: float, *, key: str) -> list[Any] | tuple[()] | None:
    """One read of :func:`_core_read`. A refusal and a database error give the empty
    tuple, so the caller tells them from an answer with no hit. A timeout gives None."""
    try:
        return list(await asyncio.wait_for(source.open_refs(user, refs), timeout=left))
    except (TimeoutError, HTTPException, SQLAlchemyError) as exc:
        _stop_if_cancelled(exc)
        if isinstance(exc, ProgrammingError):
            raise  # a fault of the statement itself, never a reason for None
        _log.warning("studio.invoke.core_names_failed", error=type(exc).__name__,
                     source=key, timeout=isinstance(exc, TimeoutError),
                     refs=len(refs))
        return None if isinstance(exc, TimeoutError) else ()


#: REL-R4a. The most refs of one kind in one call of a core reader. It is the
#: page cap of the CRM lists (``routes/crm/core.MAX_PAGE_SIZE``), because
#: ``records.open_records`` reads one page of each kind.
#: ``test_studio_core_names.py`` holds the two equal. REL-R4c-1 and REL-R4c-2:
#: it is also below the cap of the task and the project readers
#: (``projects/search.MAX_OPEN``, 150), and a test holds that too.
CORE_NAMES_CHUNK = 100


def _core_chunks(refs: list[str]) -> list[list[str]]:
    """REL-R4a. *refs* (``<kind>:<id>``) in chunks with at most
    :data:`CORE_NAMES_CHUNK` refs of each kind. The order of the refs of one
    kind stays. A page with fewer refs of each kind gives one chunk."""
    by_kind: dict[str, list[str]] = {}
    for ref in refs:
        by_kind.setdefault(ref.partition(":")[0], []).append(ref)
    rounds = max((len(v) for v in by_kind.values()), default=0)
    return [[r for v in by_kind.values()
             for r in v[i * CORE_NAMES_CHUNK:(i + 1) * CORE_NAMES_CHUNK]]
            for i in range((rounds + CORE_NAMES_CHUNK - 1) // CORE_NAMES_CHUNK)]


def _get_action(manifest: dict[str, Any], object_name: str) -> str | None:
    """The id of the first action with ``uses`` of ``object:<object_name>.get``,
    or None. A viewer needs it, as the door needs it for a ``get`` of the
    object. The id feeds the I1a gate."""
    actions = manifest.get("actions")
    if not isinstance(actions, list):
        return None
    for entry in actions:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, dict) else None
        if ref is not None and ref.source == "object" and ref.object == object_name \
                and ref.op == "get" and isinstance(entry.get("id"), str):
            return str(entry["id"])
    return None


#: Task 6781. The most files of one page that get a name. A cell past it says that a
#: file is there, with no name.
FILE_NAMES_CAP = 500


async def _file_names(db: Any, package: _App, obj: Any, records: Any,
                      viewer: Viewer) -> dict[str, dict[str, str]] | None:
    """Task 6781. The name and the type of each file that a ``file`` cell of
    *records* names, as ``{id: {"name", "mime"}}``. None when no field is a file.

    *records* are the records of the ANSWER: the row rules ran, and for a viewer
    ``project_record`` too. So a key that the roles hide gives no name.

    The rules of the serve route (``routes/studio/files.py`` ``_read``) bind a
    viewer here too, so no name shows of a file that the route would refuse:

    * The installed version is the live version, unless the viewer carries the
      installed access (SHARE-1f), which the store compared already.
    * The installed version declares a ``get`` of the object, as the route asks.
    * A render gives no name to a viewer. Its version rule (D13c-3) belongs to
      the route, so this function does not copy it.

    The read runs in a SAVEPOINT. A database error gives no names, and the page
    answers as before."""
    installed = isinstance(package, _viewer.InstalledApp)
    keys = [f.key for f in (package.project(obj).fields if installed else obj.fields)
            if f.type == "file"]
    if not keys:
        return None
    if installed and _get_action(package.manifest, obj.name) is None:
        return {}
    wanted: dict[tuple[str, str, str], None] = {}
    for rec in records:
        for key in keys:
            raw = rec.data.get(key)
            for one in (raw if isinstance(raw, list) else [raw]):
                fid = one.get("id") if isinstance(one, dict) else None
                if isinstance(fid, str):
                    wanted.setdefault((str(rec.id), key, fid), None)
    if not wanted:
        return {}
    try:
        async with db.begin_nested():
            if installed and viewer.installed is None:
                live = await _resolve.live_version(db, app_id=package.id)
                if live is None or live.version != package.version:
                    return {}
            found = await files_store.shown_files(
                db, package_id=package.id, object_id=obj.id, wanted=list(wanted)[:FILE_NAMES_CAP])
    except DBAPIError as exc:
        _stop_if_cancelled(exc)
        if isinstance(exc, ProgrammingError):
            raise  # a fault of the statement itself
        _log.warning("studio.invoke.file_names_failed", error=type(exc).__name__)
        return {}
    return {f.id: {"name": f.name, "mime": f.mime} for f in found if f.upload or not installed}


async def _run_object_get(db: Any, package: _App, ref: UsesRef,
                          raw: bytes, out: _Outcome, viewer: Viewer, *,
                          names: bool = True) -> None:
    """Read one record of the object *ref* of *package*. The id comes from
    the body, checked by the id rule of C1. The row rules of *viewer* bind (C8a).
    REL-R1: with *names* False (a run with no viewer), no names read runs."""
    rid = _record_id(raw)
    if rid is None:
        out.invalid = True
        return
    try:
        # The store checks each id before its statement, so a refusal here
        # leaves the session usable.
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        rec = await objects_store.get_record(db, obj.id, rid, package_id=package.id,
                                             viewer=viewer)
    except objects_store.ObjectStoreError:
        out.invalid = True
        return
    if rec is None:
        out.missing = True
    elif isinstance(package, _viewer.InstalledApp):
        # J2a fix round 1: the values of the installed fields only, and no writer.
        out.record = package.project_record(obj.name, rec)
    else:
        out.record = rec
    if out.record is not None and names:
        core = _CorePending() if out.core_names else None
        out.names = await _relation_names(db, package, obj, [out.record], viewer, core=core)
        out.core_pending = core
        if out.file_names:
            out.files = await _file_names(db, package, obj, [out.record], viewer)


async def _run_object_list(db: Any, package: _App, ref: UsesRef,
                           raw: bytes, out: _Outcome, viewer: Viewer, *,
                           names: bool = True) -> None:
    """Read one page of the records of the object *ref* of *package*. The body
    is checked first, so a refused body reads nothing. The row rules of
    *viewer* bind (C8a). REL-R1: with *names* False, no names read runs."""
    try:
        body = _list_input(raw)
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        if isinstance(package, _viewer.InstalledApp):
            # J2a fix round 1: a viewer filters and sorts on the fields of the
            # installed version only. The one grammar refuses another key with
            # ``query_field_unknown``, before any read.
            studio_query.parse_query(package.project(obj).fields, body.get("filter"),
                                     body.get("sort"))
        # The store checks each id and the input before its first statement,
        # and a timeout rolls back its SAVEPOINT only. So a refusal here
        # leaves the session usable.
        page = await objects_store.query_records(
            db, package_id=package.id, object_id=obj.id, viewer=viewer, filter=body.get("filter"),
            sort=body.get("sort"), limit=body.get("limit"), offset=body.get("offset"))
        if page is not None and isinstance(package, _viewer.InstalledApp):
            page = dataclasses.replace(page, records=tuple(
                package.project_record(obj.name, r) for r in page.records))
    except studio_query.QueryError as exc:
        out.query_error = exc
        return
    except objects_store.ObjectStoreError as exc:
        # The body named no id, so this is a stored name or id that the store
        # refuses. The package holds no object that the action can read.
        _log.warning("studio.invoke.stored_value_refused", error=type(exc).__name__)
        out.object_missing = True
        return
    if page is None:
        out.object_missing = True
    else:
        out.page = page
        if names:
            core = _CorePending() if out.core_names else None
            out.names = await _relation_names(db, package, obj, page.records, viewer, core=core)
            out.core_pending = core
            if out.file_names:
                out.files = await _file_names(db, package, obj, page.records, viewer)


def _aggregate_input(raw: bytes) -> dict[str, Any]:
    """The input of an aggregate, from the body *raw* (D4b). An empty body
    means ``{}``. It refuses a key outside :data:`AGGREGATE_INPUT_KEYS`, then
    runs the shape check of C2b, so a bad op or too many measures stop here.
    The sentence of a refused key never echoes a key or a value."""
    payload = {} if not raw else _json_object(raw)
    if payload is None or not AGGREGATE_INPUT_KEYS.issuperset(payload):
        raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_AGGREGATE_INPUT)
    studio_query.check_aggregate_shape(
        payload.get("filter"), payload.get("group_by"), payload.get("measures"))
    return payload


async def _run_object_aggregate(db: Any, package: _App, ref: UsesRef,
                                raw: bytes, out: _Outcome, viewer: Viewer) -> None:
    """Group the records of the object *ref* of *package* (D4b). The body is
    checked first, so a refused body reads nothing. Then the path of the list:
    the object by its name in the package, then the one reader of C2b.

    C2d-a: a viewer of an install (J2a) aggregates too. The object must be in
    the installed version, and the one grammar runs on the installed fields
    first, so a field of a newer version is refused as unknown. The store then
    reads what ``query_records`` reads for *viewer*: the row rules bind (C8a),
    and a hidden key is refused. The answer holds field keys only."""
    try:
        body = _aggregate_input(raw)
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        if isinstance(package, _viewer.InstalledApp):
            studio_query.parse_aggregate(package.project(obj).fields, body.get("filter"),
                                         body.get("group_by"), body.get("measures"))
        result = await objects_store.aggregate_records(
            db, package_id=package.id, object_id=obj.id, viewer=viewer,
            filter=body.get("filter"), group_by=body.get("group_by"),
            measures=body.get("measures"))
    except studio_query.QueryError as exc:
        out.query_error = exc
        return
    except objects_store.ObjectStoreError as exc:
        # As for a list: the body named no id, so a stored value caused it.
        _log.warning("studio.invoke.stored_value_refused", error=type(exc).__name__)
        out.object_missing = True
        return
    if result is None:
        out.object_missing = True
        return
    out.aggregate = result
    if out.sums:
        core = _CorePending() if out.core_names else None
        out.names = await _relation_names(
            db, package, obj, _group_records(body.get("group_by"), result), viewer, core=core) or None
        out.core_pending = core


def _group_records(group_by: Any, result: objects_store.AggregateResult) -> list[Any]:
    """BRAIN-2b. The group keys of *result* as records with a cell for each
    group field, so :func:`_relation_names` reads their names under the rules
    of a list page. A key of a field that is no relation gives no name."""
    specs = group_by if isinstance(group_by, list) else [group_by]
    fields = [g["field"] for g in specs if isinstance(g, dict) and isinstance(g.get("field"), str)]
    keys = ([(c.key, c.key2) for c in result.cells] if result.cells
            else [(g.key,) for g in result.groups])
    return [SimpleNamespace(data={f: {"id": k} for f, k in zip(fields, row, strict=False)})
            for row in keys]


def _wants_sums(ref: UsesRef, raw: bytes, out: _Outcome) -> bool:
    """BRAIN-2b. True when a call of a declared list asks for an aggregate: the
    flag holds the org, and the body has ``measures`` or ``group_by``. A list
    gives the same rows under the same rules, so it needs no new right. Only
    :func:`_run_read` of the door asks this, so a run with ``run_as`` never sums a list."""
    if not out.sums or ref.op != "list" or not raw:
        return False
    body = _json_object(raw)
    return body is not None and ("measures" in body or "group_by" in body)


def _history_input(raw: bytes) -> tuple[str, int | None, int | None] | None:
    """The record id, ``after`` and ``limit`` of a history body *raw* (C4a-2).
    Answers None when the body names no record id, as a get does. A key
    outside :data:`HISTORY_INPUT_KEYS`, or an ``after`` or a ``limit`` that is
    not an ``int``, raises ``query_value_invalid``. So a bool, a null and a
    float stop here. The sentence never echoes a key or a value."""
    payload = _json_object(raw) if raw else None
    if payload is None:
        return None
    if (not HISTORY_INPUT_KEYS.issuperset(payload)
            or any(type(payload[k]) is not int for k in ("after", "limit") if k in payload)):
        raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_HISTORY_INPUT)
    rid = payload.get("id")
    if not isinstance(rid, str):
        return None
    return rid, payload.get("after"), payload.get("limit")


async def _run_object_history(db: Any, package: _App, ref: UsesRef,
                              raw: bytes, out: _Outcome, viewer: Viewer) -> None:
    """Read one page of the change history of one record of the object *ref*
    (C4a-2). The body is checked first. The store reads through the gate of a
    get, with the row rules of *viewer*. A viewer of an install (J2a) reads
    only the keys of the installed version, and no writer."""
    installed = isinstance(package, _viewer.InstalledApp)
    try:
        found = _history_input(raw)
        if found is None:
            out.invalid = True
            return
        rid, after, limit = found
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        page = await objects_store.list_record_changes(
            db, obj.id, rid, package_id=package.id, viewer=viewer, limit=limit, after=after,
            only=package.field_keys(obj.name) if installed else None)
    except studio_query.QueryError as exc:
        out.query_error = exc
        return
    except objects_store.ObjectStoreError:
        # A bad record id, or an after or a limit out of range. The store
        # checks each before its first statement, so the session stays usable.
        out.invalid = True
        return
    if page is None:
        out.missing = True
    else:
        # J2a: the store read only the installed keys. A viewer of an install
        # reads no writer, as ``project_record`` drops it.
        out.history = page.without_writer() if installed else page


def _tree_input(raw: bytes) -> dict[str, Any]:
    """The input of a tree read, from the body *raw* (D18-2a). An empty body
    means ``{}``, the whole forest to the caps.

    It refuses a key outside :data:`TREE_INPUT_KEYS`, a ``root_id`` that is
    not a UUID, and a ``depth`` or a ``limit`` that is not an ``int`` in its
    range. So a bool, a float, a text, a negative and a huge value stop here,
    before any read. A null ``root_id`` reads the whole forest. The sentence
    never echoes a key or a value."""
    payload = {} if not raw else _json_object(raw)
    if payload is None or not TREE_INPUT_KEYS.issuperset(payload):
        raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_TREE_INPUT)
    out: dict[str, Any] = {}
    root = payload.get("root_id")
    if root is not None:
        out["root_id"] = _uuid_or_none(root) if isinstance(root, str) else None
        if out["root_id"] is None:
            raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_TREE_INPUT, "root_id")
    for key, most in (("depth", MAX_TREE_DEPTH), ("limit", objects_store.MAX_TREE_NODES)):
        if key not in payload:
            continue
        value = payload[key]
        if type(value) is not int or not 1 <= value <= most:
            raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_TREE_INPUT, key)
        out[key] = value
    return out


def _installed_tree(package: _App, obj: objects_store.StudioObject) -> bool:
    """True when a viewer of an install (J2a) may read the tree of *obj*: the
    installed version declares the hierarchy of the stored rule, and its
    parent field. The owner reads the stored rule only."""
    if not isinstance(package, _viewer.InstalledApp):
        return True
    stored = next((r for r in obj.constraints if r.kind == HIERARCHY), None)
    mine = next((r for r in package.project(obj).constraints if r.kind == HIERARCHY), None)
    return (stored is not None and mine is not None and mine.field == stored.field
            and str(mine.field) in package.field_keys(obj.name))


async def _run_object_tree(db: Any, package: _App, ref: UsesRef,
                           raw: bytes, out: _Outcome, viewer: Viewer) -> None:
    """Read the tree of the object *ref* of *package* (D18-2a). The body is
    checked first, so a refused body reads nothing. Then the path of the list:
    the object by its name in the package, then the one reader of C18.

    The row rules of *viewer* bind (C8a): a node that the viewer cannot read
    is not in the answer, and its subtree is cut. A ``root_id`` that names no
    record that the viewer reads is 404 ``Not found``, the same answer for a
    record of another org, another package, another member and no record. A
    viewer of an install (J2a) reads only the values of the installed fields."""
    try:
        body = _tree_input(raw)
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        if not _installed_tree(package, obj):
            raise objects_store.NoTree(obj.name)
        page = await objects_store.read_tree(
            db, package_id=package.id, object_id=obj.id, viewer=viewer,
            root_id=body.get("root_id"), depth=body.get("depth", MAX_TREE_DEPTH),
            limit=body.get("limit", objects_store.MAX_TREE_NODES))
    except studio_query.QueryError as exc:
        out.query_error = exc
        return
    except objects_store.NoTree:
        out.query_error = studio_query.QueryError(studio_query.OP_NOT_ALLOWED,
                                                  NO_TREE.format(name=str(ref.object)))
        return
    except objects_store.ObjectStoreError as exc:
        # As for a list: the body ids passed the check, so a stored value caused it.
        _log.warning("studio.invoke.stored_value_refused", error=type(exc).__name__)
        out.object_missing = True
        return
    if page is None:
        out.object_missing = True
    elif "root_id" in body and not page.nodes:
        # The root is not a record that this viewer reads. No empty tree, so
        # the answer proves nothing about a record of another org or member.
        out.missing = True
    elif isinstance(package, _viewer.InstalledApp):
        out.tree = dataclasses.replace(page, nodes=tuple(
            dataclasses.replace(n, record=package.project_record(obj.name, n.record))
            for n in page.nodes))
    else:
        out.tree = page


def _runs_input(raw: bytes) -> tuple[str, str | None, int | None] | None:
    """The record id, ``after`` and ``limit`` of a runs body *raw* (D22c-1).
    Answers None when the body names no record id, as a history does. A key
    outside :data:`RUNS_INPUT_KEYS`, an ``after`` that is not a UUID, or a
    ``limit`` that is not an ``int`` from 1 to 50 raises ``query_value_invalid``. The
    sentence never echoes a key or a value. The import is late, as in
    :func:`_run_object_runs`."""
    from gateway.routes.workflows.record_runs import MAX_LIMIT

    payload = _json_object(raw) if raw else None
    if payload is None:
        return None
    after, limit = payload.get("after"), payload.get("limit")
    if (not RUNS_INPUT_KEYS.issuperset(payload)
            or ("limit" in payload and (type(limit) is not int or not 1 <= limit <= MAX_LIMIT))
            or ("after" in payload and (not isinstance(after, str)
                                        or _uuid_or_none(after) is None))):
        raise studio_query.QueryError(studio_query.VALUE_INVALID, BAD_RUNS_INPUT)
    rid = payload.get("id")
    if not isinstance(rid, str):
        return None
    return rid, None if after is None else _uuid_or_none(after), limit


async def _run_object_runs(db: Any, package: _App, ref: UsesRef,
                           raw: bytes, out: _Outcome, viewer: Viewer) -> None:
    """Read one page of the workflow runs of one record of the object *ref*
    (D22c-1). The body is checked first. ``objects_store.record_gate`` is the
    gate of a get, with the row rules of *viewer*, and the two cuts of the
    history on the history row that caused each run: a row that the history
    of the viewer hides, or no row, leaves the page. Only the owner of the package reads the runs
    of a deleted record. A viewer of an install (J2a) reads with the keys of
    the installed version, as for the history."""
    from gateway.routes.workflows import record_runs

    installed = isinstance(package, _viewer.InstalledApp)
    try:
        found = _runs_input(raw)
        if found is None:
            out.invalid = True
            return
        rid, after, limit = found
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
        if obj is None or not _installed_object(package, obj.name):
            out.object_missing = True
            return
        gate = await objects_store.record_gate(
            db, obj.id, rid, package_id=package.id, viewer=viewer,
            only=package.field_keys(obj.name) if installed else None)
        org = current_tenant()
        if gate is None or not org:
            out.missing = True
            return
        page = await record_runs.read_record_runs(
            db, organization_id=org, package_id=package.id, record_id=rid,
            after=after, limit=limit, strict=gate.strict, shown=gate.shown,
            timers=gate.timers, since=gate.since)
    except studio_query.QueryError as exc:
        out.query_error = exc
        return
    except record_runs.UnknownCursor:
        out.query_error = studio_query.QueryError(studio_query.VALUE_INVALID, BAD_RUNS_INPUT)
        return
    except objects_store.ObjectStoreError:
        # A bad record id. The store checks it before its first statement.
        out.invalid = True
        return
    if not gate.live and not page.runs and after is None:
        # The owner names a record that is gone and had no run: not found,
        # as a history of a record that never had a change.
        out.missing = True
    else:
        out.runs = page


#: The executor of each open read, by its verb.
_READS = {"get": _run_object_get, "list": _run_object_list, "aggregate": _run_object_aggregate,
          "tree": _run_object_tree,
          "history": _run_object_history, "runs": _run_object_runs}


def _object_action(manifest: dict[str, Any], action: str) -> bool:
    """True when *manifest* declares *action* as an ``object:`` action."""
    entry = _declared(manifest, action)
    ref = None if entry is None else parse_uses(entry.get("uses"))
    return ref is not None and ref.source == "object"


@dataclasses.dataclass(frozen=True)
class _Unmet:
    """The connection need that stopped a call (WS-STU I9a): the provider and
    the account, or None for each when the ``connections`` value is malformed.
    It is data only. It names no member and no row."""

    provider: str | None
    whose: str | None
    reason: str = "missing"
    #: CONN-1. The own sentence of a connection read, or None for the shared one.
    text: str | None = None


class _Held(NamedTuple):
    """BRAIN-6. The reads of :func:`_needs_connection` for many apps at once."""

    met: Any
    #: The approved org accounts, by ``(app id, version)``.
    pins: dict[tuple[str, int], Any]


async def connected_apps(db: Any, member: str, org: str | None, apps: list[Any]) -> list[Any]:
    """BRAIN-6. The apps of *apps* whose connections *member* meets, in order.

    Each entry is a live ``Package`` that the member owns, or an
    ``InstalledApp``. The rule is :func:`_needs_connection`, as at the door. The
    connections are read once for all apps, and so are the approved accounts.
    With the gate off, or with no app that names a connection, nothing is read."""
    if not connection_gate_on(org):
        return list(apps)
    held: _Held | None = None
    if any(_resolve.connection_names(a.manifest) for a in apps):
        from gateway.studio import account_approvals

        wanted = [(a.id, a.version) for a in apps if isinstance(a, _viewer.InstalledApp)
                  and _resolve.connection_names(a.manifest)
                  and _resolve.org_install_approved(a.scope_kind, a.review_status)]
        held = _Held(await _resolve.met_connections(db, viewer=member),
                     await account_approvals.pins_of_many(db, wanted) if wanted else {})
    return [a for a in apps if await _needs_connection(
        db, member, a.manifest, "", org=org, held=held,
        install=a if isinstance(a, _viewer.InstalledApp) else None) is None]


async def _needs_connection(db: Any, member: str, manifest: dict[str, Any], action: str,
                            preview: bool = False, *, org: str | None,
                            install: Any = None, may_use: Any = None,
                            held: _Held | None = None) -> _Unmet | None:
    """The first connection need of *manifest* that *member* does not meet now
    (WS-STU I1a, I9a), or None. A hit is the refusal :data:`NEEDS_CONNECTION`.

    It answers None with no read while ``STUDIO_CONNECTION_GATE_ORGS`` does
    not hold *org* (``studio_flags.connection_gate_on``), so the door is then
    as before I1a. *org* is the org of the session or the run, never request
    input. The rule is ``resolve.first_unmet_need``, the one rule of the
    resolve too. The met set comes from ``resolve.met_connections``: the org
    rows of the bound org and the member rows of *member*, never of another
    member. *install* is the ``viewer.InstalledApp`` that runs, and None for
    a draft or a preview, so an ``org`` need fails closed there. WS-STU
    I9b-2: for an approved ORG install, ``resolve.install_org_approval``
    reads the approved org accounts of its version, and the rule meets an
    ``org`` need only with the org row that the approval pins. The resolve
    reads the same rule. A manifest with no connection reads nothing, and a
    ``connections`` value of a wrong shape fails closed with no read. A
    *preview* of an object action stays open, so the IDE works while the
    member connects. WS-STU I9c: only for a *preview* with no *install* (the
    owner's own draft), ``resolve.preview_owner_names`` builds the
    ``preview_owner`` set from *may_use*, the ``has_permission`` of the
    session member. Each other call passes the empty set. *held* is what
    :func:`connected_apps` read for many apps, so this call reads nothing."""
    if not connection_gate_on(org):
        return None
    names = _resolve.connection_names(manifest)
    if names == () or (preview and _object_action(manifest, action)):
        return None
    if names is None:
        return _Unmet(None, None, "missing")
    met = held.met if held is not None else await _resolve.met_connections(db, viewer=member)
    approval: Any = False
    if install is not None and held is not None:
        approval = _resolve.org_approval(
            install.scope_kind, install.review_status,
            held.pins.get((str(install.id), int(install.version)), {}))
    elif install is not None:
        approval = await _resolve.install_org_approval(
            db, scope_kind=install.scope_kind, review_status=install.review_status,
            app_id=str(install.id), version=install.version)
    owner: frozenset[str] = frozenset()
    if preview and install is None:
        owner = _resolve.preview_owner_names(org, manifest, may_use)
    unmet = _resolve.first_unmet_need(manifest, met, approval, preview_owner=owner)
    return None if unmet is None else _Unmet(*unmet)


def _refusal_detail(out: _Outcome, message: str) -> dict[str, Any]:
    """The detail of a refusal that is not a 403. WS-STU I9a: a
    ``needs_connection`` adds the provider and the account kind (``as``) of the
    first unmet need. It is data only, and it names no other member and no row."""
    detail: dict[str, Any] = {"code": out.refusal, "message": message}
    if out.refusal == NEEDS_CONNECTION and out.unmet is not None and out.unmet.provider:
        detail["provider"], detail["as"] = out.unmet.provider, out.unmet.whose
        detail["reason"] = out.unmet.reason
        detail["message"] = out.unmet.text or connection_text(
            out.unmet.reason, out.unmet.provider, out.unmet.whose)
    return detail


def _draft_read(manifest: dict[str, Any], action: str) -> bool:
    """True when the draft *manifest* of the owner declares *action* with an
    ``mcp:`` source (STU-RUN-2). Only a ``preview=1`` call asks it: the live
    read of I11a, in the Draft of the Studio IDE. That read takes no record, runs
    no write and sends nothing (``mcp_tools.call_read_tool``, class A only). Each
    other preview reads the published version, as each real call does."""
    entry = _declared(manifest, action)
    ref = None if entry is None else parse_uses(entry.get("uses"))
    return ref is not None and ref.source == "mcp"


async def _owner_install(db: Any, member: str, package: _App,
                         org: str | None) -> _viewer.InstalledApp | None:
    """CONN-1. The ORG install of the app of the owner *member*, when it runs
    the live version, else None.

    The owner runs the published version with no install
    (``reach.live_package``), so :func:`_check` holds none. An org account is
    approved for an install, so the owner reads through the install of the org.
    An install of another version, a private and a group install give None, and
    the need then fails closed as ``org_approval``. *org* and *member* come
    from the session."""
    version = getattr(package, "live_version", None)
    if version is None or not package_host_allowed(org):
        return None
    found = await _viewer.installed_app(db, viewer=member, app_id=str(package.id))
    if found is None or found.scope_kind != "org" or int(found.version) != int(version):
        return None
    return found


async def _gate_install(db: Any, member: str, package: _App, preview: bool,
                        org: str | None) -> _viewer.InstalledApp | None:
    """CONN-1. The install that the I1a gate reads for the OWNER, or None.

    With ``STUDIO_CONNECTION_READS_ORGS`` on, a call of the live version reads
    the approval of the org install, so the gate opens for the owner as for a
    viewer. A preview keeps the rule of a draft. A workflow passes no *org*,
    so it keeps the rule of before too."""
    if (preview or not connection_reads_on(org) or not connection_gate_on(org)
            or not _resolve.connection_names(package.manifest)):
        return None
    return await _owner_install(db, member, package, org)


async def _check(db: Any, member: str, pid: str, action: str, out: _Outcome,
                 direct: bool = False, delegated: bool = False,
                 preview: bool = False, *,
                 org: str | None = None, may_use: Any = None) -> tuple[_App, UsesRef | None]:
    """One run of the checks on the session *db*: the package as *member*, the
    declaration, then the class of an object action. Each other source takes
    its class from the catalog, outside the session.

    The door runs this function twice: before the body read, and again after
    it, on the fresh manifest. So it sets each field of *out* that it decides.
    A package that *member* cannot read raises 404.

    J2a: when *member* owns no such package and ``PACKAGE_HOST_ORGS`` holds
    *org*, the member reads the INSTALLED version through
    ``package_host/viewer.py``, and the declarations are those of that
    version. A viewer runs no class B or C action (``read_only``), but for the
    object write that a role gives (SHARE-1a, :func:`refusal_for`). A draft, a
    paused, an archived and an expired install raise the same 404, at each run.

    J3a: a paused package of *member* refuses each action with
    :data:`PACKAGE_PAUSED`, before the declaration, at each run. The answer
    names no ``uses``, so no later step of the door reads a class for it.

    I1a: while ``STUDIO_CONNECTION_GATE_ORGS`` holds the org, a manifest
    that names a connection that *member* does not have now refuses each
    action with :data:`NEEDS_CONNECTION`, before the declaration, at each run
    (:func:`_needs_connection`). The manifest is the published version for the
    owner, and the installed version for a viewer. A *preview* of an object action stays
    open. The org of the gate is *org*, or the bound tenant for a workflow
    write, which passes no *org* and binds its run's org. WS-STU I9c:
    *may_use* is the ``has_permission`` of the session member, and only the
    three preview calls pass it. :func:`_needs_connection` reads it only for
    a *preview* of the owner.

    STU-RUN-2 (task 6019): the owner runs the PUBLISHED version too
    (``reach.live_package``), at each run. With none, each action refuses with
    :data:`NOT_PUBLISHED`. An action that only the draft holds is
    :data:`NOT_DECLARED`, and ``out.draft_only`` picks its words. The draft
    decides for one call only: a *preview* of an ``mcp:`` action
    (:func:`_draft_read`), the live read of I11a.

    F10b-2a: the ``set`` of an object action goes to ``out.set_values``, from
    the manifest of THIS run. A ``set`` on a verb that is not a create or an
    update refuses with :data:`BAD_SET`, and the answer names no reference.
    """
    out.uses, out.cls, out.refusal, out.unmet = None, None, None, None
    out.viewer, out.version, out.set_values = False, None, None
    out.draft_only = False
    out.from_app = None
    owned = await packages_store.get_package(db, member, pid)
    if owned is not None and owned.paused_at is not None:
        out.refusal = PACKAGE_PAUSED
        return owned, None
    package: _App | None = owned
    if owned is not None and not (preview and _draft_read(owned.manifest, action)):
        # STU-RUN-2: the published version, never the draft.
        package = await live_package(db, owned)
        if package is None:
            out.refusal = NOT_PUBLISHED
            return owned, None
    if package is None and package_host_allowed(org):
        package = await _viewer.installed_app(db, viewer=member, app_id=pid)
        if package is not None:
            out.viewer, out.version = True, package.version
    if package is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    # I9a: only an installed version of an ORG install, once approved, can meet
    # an `org` need, and I9b-2 only with the org account that an admin
    # approved. The owner's draft and a preview cannot.
    installed = package if isinstance(package, _viewer.InstalledApp) else None
    unmet = await _needs_connection(
        db, member, package.manifest, action, preview, org=org or current_tenant(),
        install=installed or await _gate_install(db, member, package, preview, org),
        may_use=may_use)
    if unmet is not None:
        out.unmet = unmet
        out.refusal = NEEDS_CONNECTION
        return package, None
    entry = _declared(package.manifest, action)
    ref = None if entry is None else parse_uses(entry.get("uses"))
    if entry is None or ref is None:
        out.refusal = NOT_DECLARED
        out.draft_only = (owned is not None and entry is None
                          and _declared(owned.manifest, action) is not None)
        return package, ref
    out.uses = str(entry["uses"])
    writes = False
    if ref.source == "object":
        # F10b-2a: the set of THIS manifest, read at each run of the check.
        declared_set = entry.get("set")
        if _bad_set(ref, declared_set):
            out.refusal = BAD_SET
            return package, None
        out.set_values = dict(declared_set) if declared_set else None
        out.cls = OBJECT_OP_CLASSES.get(str(ref.op))
        # BRAIN-8b: one answer for the door, the upload and ``can``. Only a write asks it.
        writes = installed is not None and out.cls in ("B", "C") and await _viewer.door_saves(
            db, installed, _row_viewer(member, installed, org), str(ref.object))
        # D13c: the render reads its switch here, at each run of the check.
        out.refusal = refusal_for(ref, out.cls, direct, delegated, out.viewer, preview,
                                  documents=flags.documents_allowed(org),
                                  writes=writes)
        if _chat_render_open(ref, out, org):
            out.refusal = None
    elif ref.source == "logic":
        # B4a: the class is fixed by the contract. A dark org gets source_not_open,
        # and a name that no module holds gets not_in_catalog.
        # OPM-1c: a module whose flag leaves the org out is source_not_open too.
        out.cls = _logic.LOGIC_CLASS
        module = _logic.MODULES.get(str(ref.logic))
        opened = flags.logic_allowed(org) and (
            module is None or flags.module_flag_allowed(module.flag, org))
        out.refusal = refusal_for(ref, out.cls, direct, delegated, out.viewer, preview,
                                  logic=opened)
        if out.refusal is None and module is None:
            out.refusal = NOT_IN_CATALOG
    elif ref.source == APP_EXPORT:
        # BRAIN-9a: each export is a read. A dark org gets not_in_catalog. The
        # other app decides later, in _run_export, as the member.
        out.from_app = ref.package
        out.cls = "A" if flags.app_exports_allowed(org) else None
        out.refusal = refusal_for(ref, out.cls, viewer=out.viewer)
    if (out.viewer and out.refusal is None and out.cls in ("B", "C")
            and not writes and await _viewer.reads_outside(db, package)):
        # BRAIN-8a, owner answer of 2026-12-23 on task 6541: an app that reads
        # CRM records or tasks as the viewer never saves for that viewer, and an
        # app that reads another app does not either (BRAIN-9a). A
        # saved copy would reach the owner of the app. BRAIN-8b: each version
        # counts, because an old tab can hold what an old version read.
        # ⚠️ BRAIN-9c: `door_saves` answers for an object write, and it knows the mark
        # of the other app. No other write reaches this line today. A new one gets the
        # strict rule, so a mark opens nothing that its row does not name.
        out.refusal = READ_ONLY
    return package, ref


#: The writes in flight, by org. An org with none has no entry.
_IN_FLIGHT: dict[str, int] = {}
#: J2a. The reads of a viewer in flight, by org, in the same shape.
_READS_IN_FLIGHT: dict[str, int] = {}

#: The keys that the body of each direct write takes, and no other.
_WRITE_KEYS: dict[str, frozenset[str]] = {
    "create": frozenset({"data"}),
    "update": frozenset({"id", "data"}),
    "delete": frozenset({"id"}),
}


@contextlib.contextmanager
def _slot(counts: dict[str, int], org: str, wanted: bool, per_org: int,
          total: int) -> Iterator[bool]:
    """Take one slot of *counts* for *org*, when *wanted*. Yields True when
    the call holds a slot. The count runs with no ``await``, so no other call
    interleaves. The door takes the slot BEFORE it opens a session, so a call
    past the cap holds no connection. The slot goes back in ``finally``, and an
    org with no call in flight has no entry.

    The first call of an org always gets a slot. A second or later call needs
    fewer than *per_org* of its org, and fewer than *total* in all."""
    mine = counts.get(org, 0)
    if not wanted or mine >= per_org or (mine > 0 and sum(counts.values()) >= total):
        yield False
        return
    counts[org] = counts.get(org, 0) + 1
    try:
        yield True
    finally:
        left = counts.get(org, 1) - 1
        if left > 0:
            counts[org] = left
        else:
            counts.pop(org, None)


def _writer_slot(org: str, wanted: bool) -> contextlib.AbstractContextManager[bool]:
    """One slot of the writers of *org* (B2c-1): :data:`WRITERS_PER_ORG` and
    :data:`WRITERS_TOTAL`."""
    return _slot(_IN_FLIGHT, org, wanted, WRITERS_PER_ORG, WRITERS_TOTAL)


def _reader_slot(org: str, wanted: bool) -> contextlib.AbstractContextManager[bool]:
    """One slot of the reads of a viewer of *org* (J2a):
    :data:`READERS_PER_ORG` and :data:`READERS_TOTAL`."""
    return _slot(_READS_IN_FLIGHT, org, wanted, READERS_PER_ORG, READERS_TOTAL)


def _busy(message: str = BUSY_MESSAGE) -> _Fail:
    return _Fail("failed", STORE_BUSY, HTTPException(
        status_code=503, detail={"code": STORE_BUSY, "message": message},
        headers={"Retry-After": BUSY_RETRY_AFTER}))


def _refused(code: str, message: str, rule: str | None = None,
             field: str | None = None) -> _Fail:
    """A 422 with the one shape: ``code``, ``message``, ``rule`` and
    ``fieldErrors``. The text never echoes a value."""
    errors = [] if field is None else [{"field": field, "message": message}]
    return _Fail("refused", code, HTTPException(status_code=422, detail={
        "code": code, "message": message, "rule": rule, "fieldErrors": errors}))


def _access_changed() -> _Fail:
    """SHARE-1a. The 409 of a viewer whose installed access is not the access of
    the newest publish. It names no object and no role."""
    return _Fail("refused", APP_CHANGED, HTTPException(status_code=409, detail={
        "code": APP_CHANGED, "message": ACCESS_CHANGED_TEXT}))


@dataclasses.dataclass(frozen=True)
class _Line:
    """One line of a save (C13): its lines field, its place in that list (from
    1), the id of a changed line, and its data."""

    key: str
    to: str
    place: int
    id: str | None
    data: dict[str, Any]


def _at(line: _Line | None, message: str) -> str:
    """*message*, with the place of *line* first when the error is of a line."""
    return message if line is None else f"Line {line.place} of `{line.key}`: {message}"


def _set_write_error(out: _Outcome, exc: Exception, line: _Line | None = None) -> bool:
    """Set the answer of *out* for the error *exc* of a direct write, and say
    whether it did. A fault that it does not know stays a fault (500). An error
    of a *line* (C13) names its place, and its field error names the lines field.

    ⚠️ The order is load-bearing. ``StoreBusy`` is a subclass of
    ``ObjectStoreError``, so it comes first. A busy org is a 503 that can work
    later, and not a refused write. ``OrgCapReached`` (C10a) is a subclass of
    ``ObjectStoreError`` too, so it comes before that branch. Its sentence
    names the cap, and it is never of one line. ``LookupBudgetExceeded`` (C19)
    is a subclass too. Its sentence is of the whole save, so it names no line."""
    if isinstance(exc, objects_store.StoreBusy):
        out.fail = _busy()
    elif isinstance(exc, AccessChanged):
        out.fail = _access_changed()
    elif isinstance(exc, objects_store.RecordNotFound) and line is None:
        out.missing = True
    elif isinstance(exc, objects_store.RecordNotFound):
        out.fail = _refused(BAD_LINES, _at(line, NO_SUCH_LINE), field=line.key)
    elif isinstance(exc, objects_store.AccessDenied):
        # C8a: the roles of the viewer give no such write. The owner never gets it.
        out.fail = _refused(ACCESS_DENIED, _at(line, str(exc)))
    elif isinstance(exc, FieldError):
        out.fail = _refused(FIELD_INVALID, _at(line, exc.message),
                            field=exc.field if line is None else line.key)
    elif isinstance(exc, RuleViolation):
        computed = isinstance(exc, FormulaError) and exc.code == COMPUTED_FIELD
        field = getattr(exc, "field", None)
        out.fail = _refused(COMPUTED_FIELD if computed else RULE_REFUSED, _at(line, exc.message),
                            rule=exc.rule, field=field if line is None or field is None
                            else line.key)
    elif isinstance(exc, studio_query.QueryError):
        out.fail = _Fail("failed" if exc.code == studio_query.TIMEOUT else "refused", exc.code,
                         _query_refusal(exc))
    elif isinstance(exc, RecordError):
        out.fail = _refused(RECORD_INVALID, _at(line, str(exc)))
    elif isinstance(exc, objects_store.OrgCapReached):
        out.fail = _refused(ORG_CAP_REACHED, str(exc))
    elif isinstance(exc, objects_store.LookupBudgetExceeded):
        out.fail = _refused(RECORD_INVALID, LOOKUP_BUDGET)
    elif isinstance(exc, objects_store.ObjectStoreError):
        out.fail = _refused(RECORD_INVALID, _at(line, STORE_REFUSED))
    else:
        return False
    return True


def _chat_write_error(out: _Outcome, exc: Exception, line: _Line | None = None) -> bool:
    """SHARE-1c-1. :func:`_set_write_error` for a write that a chat asks or spends for a
    viewer. Each refusal of the roles gives :data:`NO_ACCESS_TEXT`: the text of the store
    can name a key, an object or a parent. ⚠️ An append-only object and an object of a
    logic module come first, because they are subclasses of ``AccessDenied`` and no role
    opens them. Each other error keeps its own answer."""
    option = (APPEND_ONLY_TEXT if isinstance(exc, objects_store.AppendOnly) else
              WRITER_ONLY_TEXT if isinstance(exc, objects_store.WriterOnly) else None)
    if option is not None:
        out.fail = _refused(ACCESS_DENIED, _at(line, option))
        return True
    if isinstance(exc, (objects_store.AccessDenied, objects_store.ParentDenied)):
        out.fail = _refused(ACCESS_DENIED, NO_ACCESS_TEXT)
        return True
    return _set_write_error(out, exc, line)


def _uuid_or_none(value: str) -> str | None:
    """*value* as a canonical UUID, or None. An audit row names a record by
    its id only, so a text that is not a UUID never reaches the row."""
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _write_input(op: str, raw: bytes) -> dict[str, Any] | None:
    """The body of a direct write, or None. It takes exactly the keys of
    :data:`_WRITE_KEYS`, ``data`` is an object and ``id`` is a string. The
    store checks the id rule of C1."""
    body = _json_object(raw)
    if body is None or set(body) != _WRITE_KEYS[op]:
        return None
    if "data" in body and not isinstance(body["data"], dict):
        return None
    if "id" in body and not isinstance(body["id"], str):
        return None
    return body


def _split_lines(op: str, obj: objects_store.StudioObject,
                 body: dict[str, Any]) -> tuple[Any, list[_Line]] | _Fail:
    """The record data of *body* and its lines (C13), or the refusal of the
    lines. Each key of a lines field of *obj* holds a list of lines, and the
    record data keeps every other key. A new line is ``{data}``, and a
    changed line is ``{id, data}``. A new record takes new lines only. At most
    :data:`MAX_LINES_PER_SAVE` lines in all, so the record and its lines fit
    one batch. Pure: it runs no statement, and the text echoes no value."""
    if op == "delete":
        return None, []
    data = dict(body["data"])
    lists: list[tuple[FieldSpec, list[Any]]] = []
    for f in obj.fields:
        if f.lines is None or f.key not in data:
            continue
        items = data.pop(f.key)
        if not isinstance(items, list):
            return _refused(BAD_LINES, BAD_LINES_INPUT.format(key=f.key), field=f.key)
        lists.append((f, items))
    total = sum(len(items) for _f, items in lists)
    if total > MAX_LINES_PER_SAVE:
        return _refused(TOO_MANY_LINES, LINES_OVER_CAP.format(cap=MAX_LINES_PER_SAVE, n=total))
    lines: list[_Line] = []
    for f, items in lists:
        for place, item in enumerate(items, start=1):
            keys = set(item) if isinstance(item, dict) else set()
            if (keys not in ({"data"}, {"id", "data"}) or not isinstance(item["data"], dict)
                    or not isinstance(item.get("id", ""), str)):
                return _refused(BAD_LINES, BAD_LINES_INPUT.format(key=f.key), field=f.key)
            if op == "create" and "id" in item:
                return _refused(BAD_LINES, NEW_RECORD_LINES.format(key=f.key), field=f.key)
            lines.append(_Line(f.key, str(f.to), place, item.get("id"), item["data"]))
    return data, lines


def _not_installed(package: _App, object_name: str, data: Any, lines: list[_Line]) -> bool:
    """SHARE-1a. True when the save of a viewer names a key or a line object that
    the installed version does not declare. The owner is never refused here,
    because the owner writes the rows of the newest publish."""
    if not isinstance(package, _viewer.InstalledApp):
        return False
    if not set(data or {}) <= package.field_keys(object_name):
        return True
    return any(line.to not in package.object_names
               or not set(line.data) <= package.field_keys(line.to) for line in lines)


def _installed_save(package: _App, op: str, obj: objects_store.StudioObject,
                    body: dict[str, Any]) -> tuple[Any, list[_Line]] | _Fail:
    """:func:`_split_lines`, with the check of SHARE-1a on the body before it and
    on the lines after it. So a refusal of a line names no key of a newer version."""
    if _not_installed(package, obj.name, body.get("data"), []):
        return _refused(FIELD_INVALID, NOT_INSTALLED_TEXT)
    split = _split_lines(op, obj, body)
    if not isinstance(split, _Fail) and _not_installed(package, obj.name, None, split[1]):
        return _refused(FIELD_INVALID, NOT_INSTALLED_TEXT)
    return split


async def _newer_names(db: Any, package: _viewer.InstalledApp) -> frozenset[str]:
    """SHARE-1a. The names of the newest publish that the installed version does
    not hold: objects, field keys, and rules that are new or that changed."""
    out: set[str] = set()
    for obj in await objects_store.list_objects(db, package.id):
        if obj.name not in package.object_names:
            out.add(obj.name)
        out |= {f.key for f in obj.fields} - package.field_keys(obj.name)
        mine = {r.name: r for r in package.project(obj).constraints}
        out |= {r.name for r in obj.constraints if mine.get(r.name) != r}
    return frozenset(out)


async def _hide_newer(db: Any, package: _App, out: _Outcome, exc: Exception) -> None:
    """SHARE-1a. Replace the refusal *exc* of a viewer's write on *out* when it
    names a part of a newer version. The store checks the newest publish, so its
    text can name a key or a rule that the installed version never showed."""
    if not isinstance(package, _viewer.InstalledApp) or out.fail is None \
            or out.fail.error.status_code != 422:
        return
    newer = await _newer_names(db, package)
    named = {str(n) for n in (getattr(exc, "rule", None), getattr(exc, "field", None),
                              getattr(exc, "object", None)) if n is not None}
    named |= set(_TICKED.findall(str(exc)))
    if named & newer:
        out.fail = _refused(RECORD_INVALID, NEWER_RULE_TEXT)


#: A name that a text of the store puts in backticks.
_TICKED = re.compile(r"`([^`]+)`")


def _record_write(op: str, obj: objects_store.StudioObject, body: dict[str, Any],
                  data: Any) -> objects_store.Write:
    """The write of the record of a save. *data* is the record data of *body* without
    its lines (:func:`_split_lines`), and ``lines`` names the keys that it lost."""
    return objects_store.Write(op=op, object_id=obj.id, record_id=body.get("id"), data=data,
                               lines=tuple(sorted(set(body.get("data") or {}) - set(data or {}))))


async def _line_writes(db: Any, package: _App,
                       lines: list[_Line]) -> list[objects_store.Write] | None:
    """The writes of *lines*, each linked to the record write at place 0. None
    when the package holds no object that a lines field names."""
    ids: dict[str, str] = {}
    writes: list[objects_store.Write] = []
    for line in lines:
        if line.to not in ids:
            try:
                child = await objects_store.get_object_by_name(db, line.to, package_id=package.id)
            except objects_store.ObjectStoreError:
                child = None
            if child is None:
                return None
            ids[line.to] = child.id
        writes.append(objects_store.Write(
            op="create" if line.id is None else "update", object_id=ids[line.to],
            record_id=line.id, data=line.data, parent=0))
    return writes


def _saved_lines(lines: list[_Line], answers: list[Any]) -> dict[str, list[str]]:
    """The ids of the saved lines, by the key of their lines field, each list
    in the order of the body (C13)."""
    out: dict[str, list[str]] = {}
    for line, saved in zip(lines, answers, strict=True):
        if isinstance(saved, objects_store.Record):
            out.setdefault(line.key, []).append(saved.id)
    return out


#: The event type of each record write (C3). The source is ``studio``.
RECORD_EVENT_TYPES = {"create": "studio.record.created", "update": "studio.record.updated",
                      "delete": "studio.record.deleted"}


def _record_payload(package: _App, obj: Any, op: str, record_id: str,
                    member: str, changed: list[str]) -> dict[str, Any]:
    """The payload of a record event (C3). It holds ids, the object name and the
    keys of the changed fields. It holds no field value, so a restricted field
    never leaves the store through an event. The org id is added at emit."""
    return {"package_id": package.id, "object": str(obj.name), "object_id": obj.id,
            "record_id": record_id, "op": op, "actor": member, "changed": changed}


def _record_link(payload: dict[str, Any],
                 change_id: int | None = None) -> tuple[str, str, int | None] | None:
    """The package and the record of a payload of :func:`_record_payload`, as
    canonical UUIDs, and *change_id*, or None (D22c-1). The write ran, so each
    id names a row of this package. *change_id* is the history row of the
    write, from ``objects_store.collect_change_ids`` (fix round 3), never from
    the payload. ``emit_record_event`` binds the link for the emit only."""
    pkg = _uuid_or_none(str(payload.get("package_id")))
    rec = _uuid_or_none(str(payload.get("record_id")))
    return None if pkg is None or rec is None else (pkg, rec, change_id)


async def _emit_record_event(out: _Outcome, org: str) -> None:
    """Emit the record event of a write that committed (C3). It never raises:
    a workflow that cannot start must not fail the write. A preview emits
    nothing, because ``emit_record_event`` checks the preview mark."""
    if out.event is None or not _wrote(out):
        return
    event_type, payload = out.event
    try:
        await emit_record_event(event_type, {**payload, "organization_id": org},
                                link=_record_link(payload, out.event_change))
    except Exception as exc:
        _log.warning("studio.invoke.record_event_failed", error=type(exc).__name__)


async def _do_object_write(db: Any, member: str, package: _App,
                           ref: UsesRef, raw: bytes, out: _Outcome, *,
                           via: tuple[str, str] | None = None,
                           org: str | None = None) -> None:
    """Run one create, update or delete as *member*, through ONE
    ``apply_writes`` call. The record is the first write, and each of its
    lines (C13) follows it, so the record and its lines are saved all or none.
    It sets *out* and never raises an ``HTTPException``. The caller writes the
    audit row. *via* goes to the change history of the store (C4a-1). Three
    callers set it: :func:`run_workflow_write`, from its own arguments, and
    :func:`_run_spend` and :func:`_render_store` (BRAIN-3), for the request that
    each one spent.

    SHARE-1a: *package* is an ``InstalledApp`` for a write of a viewer whose role
    writes the object. :func:`_run_object_write` and :func:`_run_spend` pass one,
    with the *org* of the session. Then the installed version binds the body and
    the answer (:func:`_not_installed`, ``project_record``).

    SHARE-1c-1: with *via* too, it is the spend of a viewer. The roles are tested
    first (``objects_store.check_write_access``), and :func:`_chat_write_error`
    gives each refusal of them one text."""
    op = str(ref.op)
    body = _write_input(op, raw)
    if body is None:
        out.fail = _refused(BAD_INPUT, BAD_WRITE_INPUT)
        return
    if "id" in body:
        out.record_id = _uuid_or_none(body["id"])
    try:
        obj = await objects_store.get_object_by_name(
            db, str(ref.object), package_id=package.id)
    except objects_store.ObjectStoreError:
        obj = None
    if obj is None or not _installed_object(package, obj.name):
        out.object_missing = True
        return
    split = _installed_save(package, op, obj, body)
    if isinstance(split, _Fail):
        out.fail = split
        return
    data, lines = split
    line_writes = await _line_writes(db, package, lines)
    if line_writes is None:
        out.object_missing = True
        return
    write = _record_write(op, obj, body, data)
    # C8a: the viewer comes from the session, in this session, so a spend
    # resolves it again at its own time.
    viewer = _row_viewer(member, package, org, out.surface)
    # C4a-1: a direct write names no via, so its call stays as it was. A
    # delegated write names its request (``agent``), and a workflow node its run.
    how: dict[str, Any] = {} if via is None else {"via": via}
    of_chat = via is not None and isinstance(package, _viewer.InstalledApp)
    try:
        if of_chat:
            await objects_store.check_write_access(
                db, package_id=package.id, writes=[write, *line_writes], viewer=viewer)
        # D22c-1 fix round 3: the history row of the record's write, for its run.
        # STU-FILE Q9: the counts of the files that the write claimed and released.
        with (objects_store.collect_change_ids() as change_ids,
              objects_store.collect_file_counts() as file_counts):
            answers = await objects_store.apply_writes(
                db, member, package_id=package.id, writes=[write, *line_writes], viewer=viewer,
                **how)
        out.event_change = change_ids[0] if change_ids else None
        if file_counts.claimed or file_counts.released:
            out.files_claimed, out.files_released = file_counts.claimed, file_counts.released
    except Exception as exc:
        # A BatchError: its SAVEPOINT rolled back, so the session is usable. Else a
        # refusal before the batch, such as an id that is not a UUID.
        batch = exc if isinstance(exc, objects_store.BatchError) else None
        cause = exc if batch is None else batch.cause
        line = lines[batch.index - 1] if batch and 0 < batch.index <= len(lines) else None
        if not (_chat_write_error if of_chat else _set_write_error)(out, cause, line):
            raise
        await _hide_newer(db, package, out, cause)
        return
    done = answers[0]
    if op == "delete":
        out.deleted = str(body["id"])
        out.event = (RECORD_EVENT_TYPES[op], _record_payload(
            package, obj, op, str(body["id"]), member, []))
    elif isinstance(done, objects_store.Record):
        out.record = done
        out.record_id = done.id
        out.event = (RECORD_EVENT_TYPES[op], _record_payload(
            package, obj, op, done.id, member, sorted(data)))
        if lines:
            out.lines = _saved_lines(lines, answers[1:])
            # A roll-up over the lines (C7b) changed the record after its own
            # write, in the same batch. The answer reads it once, so it shows
            # the sum that the batch committed.
            out.record = await objects_store.get_record(
                db, obj.id, done.id, package_id=package.id, viewer=viewer) or done
        if isinstance(package, _viewer.InstalledApp):
            # SHARE-1a: the values of the installed fields only, and no writer.
            out.record = package.project_record(obj.name, out.record)


def _logic_refused(out: _Outcome, exc: logic_apply.LogicRefused) -> None:
    """Map a refusal of a logic run to *out* (B4a). A refusal of the store maps as
    a direct write maps it, and a fault that the map does not know stays a fault.
    OPM-1e-3: ``fieldErrors`` holds the inputs that a ``bad_input`` names, as
    ``key`` or ``<lines key>.<index>.<key>``. With none, it is empty."""
    if exc.code == logic_apply.OBJECT_MISSING:
        out.object_missing = True
    elif exc.code == logic_apply.STORE_BUSY:
        # OPM-1c: the module passed its deadline under the org lock.
        out.fail = _busy()
    elif exc.code == logic_apply.RECORD_REFUSED:
        if exc.cause is None or not _set_write_error(out, exc.cause):
            raise exc.cause or exc
    else:
        # OPM-1e-3: a bad_input names each input that does not fit, with one sentence.
        kind = "failed" if exc.code == logic_apply.LOGIC_FAILED else "refused"
        errors = [{"field": f, "message": m} for f, m in exc.fields]
        out.fail = _Fail(kind, exc.code, HTTPException(status_code=422, detail={
            "code": exc.code, "message": exc.message, "rule": None, "fieldErrors": errors}))


#: The clock of the deadline of a module under the org lock (OPM-1c). A test
#: replaces it.
_clock = time.monotonic


async def _lock_for(db: Any, module: _logic.LogicModule) -> Any:
    """Take the org lock for a module with ``lock="org"`` (OPM-1c), and answer
    the budget of its run: a function that gives the seconds left before the
    deadline. A module with no lock gets None, and no lock. A busy lock raises
    ``record_refused`` with the cause ``StoreBusy``, which the door maps to 503."""
    if module.lock != _logic.LOCK_ORG:
        return None
    try:
        await objects_store.lock_org(db)
    except objects_store.StoreBusy as exc:
        raise logic_apply.LogicRefused(logic_apply.RECORD_REFUSED, exc) from None
    deadline = _clock() + _logic.LOCK_DEADLINE_S

    def budget() -> float:
        return deadline - _clock()

    return budget


async def _run_logic(db: Any, member: str, package: packages_store.Package, ref: UsesRef,
                     raw: bytes, out: _Outcome, *, preview: bool) -> None:
    """Run the logic module of *ref* and apply its proposal, in the ONE session
    *db* (B4a). The audit rows come from ``apply_proposed_writes`` (one for each
    write, in this transaction). A call that writes no row there, a refusal or an
    empty proposal, gets its one row here. A failed audit raises, so the session
    rolls the batch back.

    OPM-1c: the module flag first, then for ``lock="org"`` the org lock and the
    deadline of :data:`gateway.studio.logic.LOCK_DEADLINE_S` from it. The lock
    is re-entrant, so ``apply_writes`` takes it again with no wait. A run past
    the deadline refuses with ``store_busy`` before ``apply_writes``. The clock
    is :data:`_clock`, so a test moves it.

    OPM-1e-1: a module may return a ``ModuleResult``. ``logic_apply.unwrap``
    checks its reply, and the reply goes to ``out.logic_reply`` only after the
    batch applied. An empty batch, such as a replay, gets the ONE call-level
    audit row below, and no event."""
    module = _logic.MODULES.get(str(ref.logic))
    body = {} if not raw else _json_object(raw)
    out.preview = preview
    applied: list[logic_apply.AppliedWrite] | None = None
    if module is None:
        out.refusal = NOT_IN_CATALOG
    elif not flags.module_flag_allowed(module.flag, current_tenant()):
        out.refusal = SOURCE_NOT_OPEN
    elif body is None:
        out.fail = _refused(BAD_INPUT, BAD_LOGIC_INPUT)
    else:
        # SHARE-2c: a module could write a value that it reads into any field.
        viewer = _row_viewer(member, surface=SURFACE_LOGIC)

        async def audit(row: dict[str, Any]) -> None:
            await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                                      detail=row)

        try:
            budget = await _lock_for(db, module)
            result = await logic_apply.run_module(
                db, module=module, body=body, package_id=package.id, viewer=viewer,
                budget=budget)
            proposed, reply = logic_apply.unwrap(module, result)
            if budget is not None and budget() <= 0:
                raise logic_apply.LogicRefused(logic_apply.STORE_BUSY)
            applied = await logic_apply.apply_proposed_writes(
                db, member=member, package_id=package.id, module=module, proposed=proposed,
                viewer=viewer, audit=audit, preview=preview,
                detail={"action": _cap(out.action), "uses": _cap(out.uses),
                        "class": _cap(out.cls)})
            out.logic_reply = reply
        except logic_apply.LogicRefused as exc:
            _logic_refused(out, exc)
    out.logic_writes = applied
    if applied:
        out.audited = True
        if not preview:
            for w in applied:
                if w.record_id is not None:
                    out.logic_events.append((RECORD_EVENT_TYPES[w.op], _record_payload(
                        package, SimpleNamespace(name=w.object_name, id=w.object_id), w.op,
                        w.record_id, member, list(w.changed)), w.change_id))
        return
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


async def _other_source(db: Any, member: str, package: _App, ref: UsesRef, raw: bytes,
                        out: _Outcome, mode: str, admitted: bool, export_of: str | None) -> None:
    """The second check found a source that is no object and no door op. A logic
    module (B4a) runs for a direct call or a preview, and never for a viewer.
    Each other source, and a logic module that the manifest named during the
    body read, gets ``source_not_open``.

    BRAIN-9a: an export of another app runs for a read. *export_of* is the org of
    the session when the first check named the same export, else None."""
    if ref.source == APP_EXPORT and mode == "read" and export_of is not None:
        await _run_export(db, member, ref, raw, out, export_of)
        return
    if ref.source != "logic" or mode not in ("direct", "preview") or not admitted:
        out.refusal = SOURCE_NOT_OPEN
        return
    if not isinstance(package, packages_store.Package):
        out.refusal = READ_ONLY
        return
    await _run_logic(db, member, package, ref, raw, out, preview=mode == "preview")


async def _emit_logic_events(out: _Outcome, org: str) -> None:
    """Emit the record events of a logic batch that committed (B4a): once for
    each applied write, through the one path of C3. It never raises."""
    for event_type, payload, change_id in out.logic_events:
        try:
            await emit_record_event(event_type, {**payload, "organization_id": org},
                                    link=_record_link(payload, change_id))
        except Exception as exc:
            _log.warning("studio.invoke.record_event_failed", error=type(exc).__name__)


def _submitted(out: _Outcome) -> bool:
    """E3-2a. True when the form submit of *out* ran and committed: a logic run
    that applied and was no replay, or an object write that ran. A refusal, a
    fault and a preview are False. SHARE-1a: a write of a viewer counts, because
    a role gave it. A read of a viewer is False."""
    if out.form_view is None or out.preview or (
            out.viewer and out.cls not in ("B", "C")):
        return False
    if out.refusal is not None or out.fail is not None or out.too_large:
        return False
    if out.logic_writes is not None:
        return out.logic_reply.get("replayed") is not True
    # A render (D13c) runs in its own flow, with no body check, so it is no submit.
    return out.rendered is None and _wrote(out)


async def _emit_form_event(out: _Outcome, package_id: str, member: str) -> None:
    """Emit ``studio.form.submitted`` once for a form submit that committed
    (E3-2a), through the one path of ``studio.preview``. The payload holds ids
    and names only: never a field value and never the client key. It never
    raises, so a workflow that cannot start never fails the submit."""
    if not _submitted(out):
        return
    payload: dict[str, Any] = {"package_id": package_id, "view": out.form_view,
                               "action": out.action, "actor": member}
    if out.logic_writes is None:
        payload["record_id"] = out.record_id
    try:
        await emit_form_event(payload)
    except Exception as exc:
        _log.warning("studio.invoke.form_event_failed", error=type(exc).__name__)


async def _run_object_write(db: Any, member: str, package: _App,
                            ref: UsesRef, raw: bytes, out: _Outcome,
                            org: str | None = None) -> None:
    """The write and its audit row, in the ONE session *db*. The audit row is
    written for each outcome that leaves the session usable. A failed audit
    raises, so ``tenant_session`` rolls the write back (B2c-1).

    F10b-2a: the declared ``set`` joins the data first. A key conflict writes
    nothing, and the audit row names ``set_conflict``."""
    merged = _with_set(str(ref.op), raw, out)
    if merged is not None:
        await _do_object_write(db, member, package, ref, merged, out, org=org)
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


class _Undo(Exception):
    """Roll a SAVEPOINT back. A spend raises it when the stored write did not
    run, so the request stays approved (B2c-2a). A preview raises it after
    each write, so the write never commits (G4)."""


async def _run_preview_write(db: Any, member: str, package: packages_store.Package,
                             ref: UsesRef, raw: bytes, out: _Outcome) -> None:
    """The preview of one write (G4), in the ONE session *db*.

    It runs the same write path as a direct write, :func:`_do_object_write`,
    so each check of a field, a rule and a line runs for real. The write sits
    in a SAVEPOINT that ALWAYS rolls back, also when the write ran. So the
    answer shows what the write would give, and no row of the object store
    changes. The audit row comes after the rollback, with the outcome
    ``simulated``. A raw fault rolls the SAVEPOINT back as it leaves, and
    ``tenant_session`` rolls back the rest.

    F10b-2a: the declared ``set`` joins the data first, as for a direct
    write. A key conflict runs no write."""
    merged = _with_set(str(ref.op), raw, out)
    try:
        async with db.begin_nested():
            if merged is not None:
                await _do_object_write(db, member, package, ref, merged, out)
            raise _Undo
    except _Undo:
        pass
    out.preview = True
    if ref.op == "create":
        # The id of a preview create was never stored, so no row names it.
        out.record_id = None
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


# ── The delegated writes (B2c-2a) ─────────────────────────────────────────


def _door_call(pid: str, action: str, uses: str | None, body: Any,
               if_match: str | None = None) -> dict[str, Any]:
    """The call of a delegated write, as the request stores it and as the
    digest reads it. The query holds the ``uses`` of the action, so a request
    spends only while the action names the same object and verb.

    STU-FILE (verifier P2-A): *if_match* is the ``updated_at`` of the record
    that the ask read, for an update that names a file field. The spend
    refuses the write when the record moved (:func:`_record_unmoved`)."""
    return {
        "method": "POST",
        "template": DOOR_TEMPLATE,
        "path": DOOR_TEMPLATE.format(app_id=pid, action=action),
        "query": [["uses", str(uses or "")]],
        "body": body,
        "if_match": if_match,
    }


async def _record_unmoved(db: Any, org: str, member: str, package: _App,
                          ref: UsesRef, call: Mapping[str, Any], out: _Outcome) -> bool:
    """STU-FILE (verifier P2-A). The card of a write that names a file field
    showed which files stay and which go, as the record was at the ask. A
    write between the ask and Approve can add a file. The stored body would
    then take that file out, and the sweep would delete its bytes. So the spend
    locks the record and compares its ``updated_at`` with the stamp of the
    ask, in the SAVEPOINT of the spend. A moved record gives 409
    ``record_changed``, and nothing is written. A call with no stamp passes.

    Review P2-2: a changed line that names a file field has a stamp of its own
    (:func:`_stamp_text`), and its record is locked and compared too.

    ⚠️ Review P2-1. ``StoreBusy`` is a subclass of ``ObjectStoreError``, so it
    comes first. A busy store did not compare the stamp, so the spend refuses
    with 503 and writes nothing. The request stays approved.

    SHARE-1c-1: the locks read as the viewer of the install, with the *org* of the
    session. A changed access gives 409 ``app_changed``."""
    stamps = _stamps(call.get("if_match"))
    body = call.get("body")
    if not stamps or not isinstance(body, dict) or not isinstance(body.get("id"), str):
        return True
    try:
        obj = await objects_store.get_object_by_name(db, str(ref.object), package_id=package.id)
        if obj is None:
            return True
        split = _split_lines(str(ref.op), obj, body)
        lines = [] if isinstance(split, _Fail) else split[1]
        if RECORD_STAMP in stamps:
            await objects_store.lock_record(db, obj.id, body["id"], package_id=package.id,
                                            viewer=_row_viewer(member, package, org),
                                            updated_at=datetime.fromisoformat(stamps[RECORD_STAMP]))
        for line in lines:
            lid = _uuid_or_none(str(line.id))
            if lid is None or lid not in stamps:
                continue
            child = await objects_store.get_object_by_name(db, line.to, package_id=package.id)
            if child is not None:
                await objects_store.lock_record(db, child.id, lid, package_id=package.id,
                                                viewer=_row_viewer(member, package, org),
                                                updated_at=datetime.fromisoformat(stamps[lid]))
    except objects_store.StoreBusy:
        out.fail = _busy()
        return False
    except AccessChanged:
        out.fail = _access_changed()
        return False
    except objects_store.RecordChanged:
        out.fail = _Fail("refused", RECORD_CHANGED, HTTPException(status_code=409, detail={
            "code": RECORD_CHANGED, "message": RECORD_MOVED_TEXT}))
        return False
    except (ValueError, objects_store.ObjectStoreError):
        return True
    return True


#: The key of the stamp of the record itself in :func:`_stamps`.
RECORD_STAMP = ""


def _stamp_text(record: str | None, lines: Mapping[str, str]) -> str | None:
    """Review P2-2. The stamps of one asked write, as the stored call holds them
    in ``if_match``: the ``updated_at`` of the record, then ``<line id>=<its
    updated_at>`` for each changed line that names a file field, with one space
    between. A write with no such line keeps the plain stamp."""
    parts = [record] if record else []
    parts += [f"{lid}={at}" for lid, at in lines.items()]
    return " ".join(parts) or None


def _stamps(text: Any) -> dict[str, str]:
    """The stamps of :func:`_stamp_text`, by the id of the line. The stamp of
    the record has the key :data:`RECORD_STAMP`."""
    out: dict[str, str] = {}
    for part in str(text or "").split():
        lid, eq, at = part.partition("=")
        if eq:
            out[lid] = at
        else:
            out[RECORD_STAMP] = part
    return out


def _ask_key(digest: str) -> str:
    """The idempotency key of a NEW request of one change (fix round 2): the
    digest and a fresh nonce. The lock and the one read of
    ``open_studio_request``, not the key, make a retry give the open request.
    The replay of ``open_request`` does not change for its MCP callers."""
    return f"{digest}:{uuid.uuid4().hex}"


def _ask_digest(call: Mapping[str, Any], binding: str) -> str:
    """The digest of a call that asks. A text that UTF-8 cannot write (half of a
    surrogate pair) gets the 422 of the store, and not a fault (BRAIN-8c)."""
    app_requests.check_shown(call)
    return store.call_digest(call, binding)


async def _open_or_find(db: Any, *, org: str, member: str, package: _App,
                        ref: UsesRef, call: dict[str, Any], binding: str,
                        out: _Outcome,
                        files: _AskFiles | None = None,
                        fields: Mapping[str, Any] | None = None,
                        title: str = "", class_line: str = "") -> app_requests.Opened:
    """The open request of this exact change, or a new one. ONE lock and ONE
    read, then at most one ``open_request``, so the cost does not grow with
    the closed requests of the change.

    STU-FILE Q3 (slice 9, task 5777): *files* are the files of the write
    (:func:`_ask_files`). The title gets the server words of
    :func:`_files_line`, and ``card.files`` gets one entry for each file, with
    no id. Neither part is in the digest. Task 6775: *fields* are the types, the
    names and the blanks of :func:`_ask_fields`. An open card with other types is
    not found again, so the member gets a card in the right units. BRAIN-3: a render sends its own *title*, and
    a render that replaces a file its own *class_line*."""
    digest = _ask_digest(call, binding)
    found = await app_requests.open_studio_request(
        db, org=org, member=member, app=REQUEST_APP, binding=binding, digest=digest,
        **({"types": app_requests.clean_fields(fields)["types"]} if fields is not None else {}))
    if found is not None:
        return found
    return await app_requests.open_request(
        db, org=org, member=member, source="studio", app=REQUEST_APP,
        subject=package.id, op=out.action, cls=str(out.cls), call=call,
        idempotency_key=_ask_key(digest), connection_id=None,
        via=REQUEST_VIA, title=title or " ".join(filter(None, (_card_title(ref), _files_line(
            files.staged if files else [],
            sum(1 for e in (files.entries if files else []) if e["change"] == FILE_REMOVE))))),
        app_name=_package_name(package),
        files=files.entries if files else None, fields=fields,
        **({"class_line": class_line} if class_line else {}))


def _card_title(ref: UsesRef) -> str:
    """The title of the card, from the verb and the object name."""
    return CARD_TITLES[str(ref.op)].format(object=ref.object)


#: STU-FILE Q3. The short name of each type that an upload stores.
FILE_TYPE_WORDS: dict[str, str] = {"application/pdf": "PDF", "image/png": "PNG", "image/jpeg": "JPEG"}
#: A file id of a value of a ``file`` field, as the store keeps it.
_FILE_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.ASCII)


def size_words(size: int) -> str:
    """The size as a member reads it: ``512 B``, ``48 KB``, ``2.1 MB``. A KB is
    1,000 bytes, as the kit ``sizeText`` counts it."""
    if size < 1000:
        return f"{size} B"
    if size < 1_000_000:
        return f"{max(1, int(size / 1000 + 0.5))} KB"
    return f"{size / 1_000_000:.1f} MB"


def _files_line(files: list[files_store.FileInfo], removed: int = 0) -> str:
    """STU-FILE Q3, the card. The server words of the files that a write
    attaches and takes out: ``Attach 1 file (PNG, 2.1 MB). Remove 1 file.``
    The type and the size come from the staged rows, never from the screen.
    The line holds no name: a name is a value, and the card shows it under the
    mark of the agent."""
    parts: list[str] = []
    if files:
        kinds = ", ".join(dict.fromkeys(FILE_TYPE_WORDS.get(f.mime, "file") for f in files))
        noun = "file" if len(files) == 1 else "files"
        parts.append(f"Attach {len(files)} {noun} ({kinds}, {size_words(sum(f.size_bytes for f in files))}).")
    if removed:
        parts.append(f"Remove {removed} file{'' if removed == 1 else 's'}.")
    return " ".join(parts)


def _canon_file_ids(value: Any) -> list[str]:
    """The file ids of one value of a ``file`` field, in the canonical form that
    ``studio_fields._file`` stores and that the claim binds: ``str(UUID(...))``.
    So an upper-case id, braces, ``urn:uuid:`` and bare hex each name the same
    row as the lower-case id. A value that ``_file`` refuses adds nothing."""
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        if not (isinstance(item, Mapping) and set(item) == {"id"} and isinstance(item["id"], str)):
            continue
        try:
            fid = str(uuid.UUID(item["id"]))
        except ValueError:
            continue
        if fid not in out:
            out.append(fid)
    return out


#: STU-FILE Q3 (D8 rule 1). The change of one file in a write, as the card shows it.
FILE_ADD, FILE_KEEP, FILE_REMOVE, FILE_UNKNOWN = "add", "keep", "remove", "unknown"


@dataclasses.dataclass
class _AskFiles:
    """The files of one asked write: the staged uploads that it claims, and one
    entry of the card for each file that the write names or takes out.

    ``stamp`` is the ``updated_at`` of the record that the ask read, for an
    update that names a file field (verifier P2-A), with the stamp of each
    changed line that names one (review P2-2, :func:`_stamp_text`). The stored
    call holds it as ``if_match``, and the spend refuses the write when the
    record or a line moved.
    ``refusal`` is a 422 of a write that names too many files (verifier P3-1)."""

    staged: list[files_store.FileInfo]
    entries: list[dict[str, Any]]
    stamp: str | None = None
    refusal: _Fail | None = None


#: STU-FILE (verifier P2-A). The sentence of a spend whose record moved after the ask.
RECORD_MOVED_TEXT = "This record changed after the card was made, so ask for the change again."
#: STU-FILE (verifier P3-1). The sentence of a write that names more files than one card shows.
TOO_MANY_CARD_FILES = "This change names too many files for one card. Change fewer files at a time."


async def _record_before(db: Any, org: str, member: str, package: _App, obj: Any,
                         rid: Any) -> tuple[Mapping[str, Any], str | None] | _Fail:
    """STU-FILE Q3. The value of the record that an update names, and the stamp
    of that read (verifier P2-A), or ``({}, None)`` for a create or a record
    that is not there. A busy store is a refusal (verifier P3-2): with no read,
    a held file would read as ``unknown``, and the words "will be refused"
    would be false. SHARE-1c-1: a changed access of a viewer is a refusal too."""
    if not isinstance(rid, str) or _uuid_or_none(rid) is None:
        return {}, None
    try:
        rec = await objects_store.get_record(db, obj.id, rid, package_id=package.id,
                                             viewer=_row_viewer(member, package, org,
                                                                surface=SURFACE_CHAT))
    except objects_store.StoreBusy:
        return _busy()
    except AccessChanged:
        return _access_changed()
    except objects_store.ObjectStoreError:
        return {}, None
    if rec is None:
        return {}, None
    return rec.data, rec.updated_at.isoformat()


def _field_entries(key: str, new: list[str], old: list[str], names: Mapping[tuple[str, str], str],
                   gone_names: Mapping[tuple[str, str], str]) -> list[dict[str, Any]]:
    """The card entries of one file field: one for each file that the write
    names, then one for each file that it takes out. No entry holds an id."""
    out: list[dict[str, Any]] = []
    for fid in new:
        if fid in old:
            out.append({"field": key, "change": FILE_KEEP})
        elif (key, fid) in names:
            out.append({"field": key, "change": FILE_ADD, "name": names[(key, fid)]})
        else:
            out.append({"field": key, "change": FILE_UNKNOWN})
    for fid in old:
        if fid not in new:
            name = gone_names.get((key, fid))
            out.append({"field": key, "change": FILE_REMOVE, **({"name": name} if name else {})})
    return out


@dataclasses.dataclass(frozen=True)
class _FilePlace:
    """One record of an asked write: the record itself, or one of its lines
    (C13), with the data that the write gives it."""

    obj: Any
    data: Mapping[str, Any]
    rid: str | None
    line: _Line | None = None

    @property
    def fields(self) -> list[FieldSpec]:
        """The ``file`` fields that the data names."""
        return [f for f in self.obj.fields if f.type == "file" and f.key in self.data]


async def _file_places(db: Any, package: _App, obj: Any,
                       body: Mapping[str, Any], lines: list[_Line]) -> list[_FilePlace]:
    """Review P2-2. Each record of the write that names a ``file`` field: the
    record of *body*, then each of its *lines*, in the order of the save. One
    read for each line object. A line of an object that the package does not
    hold adds nothing, because the write is then refused."""
    data = body.get("data")
    found: list[_FilePlace] = []
    if isinstance(data, Mapping):
        rid = body.get("id")
        rid = rid if isinstance(rid, str) else None
        # Task 6685, review of PR 4929: the store reads a blank that an update resends for a file as no change, so
        # the card must not name a removal for it.
        if rid is not None:
            data = drop_unsaveable_blanks(obj.fields, data)
        found.append(_FilePlace(obj, data, rid))
    children: dict[str, Any] = {}
    for line in lines:
        if line.to not in children:
            try:
                children[line.to] = await objects_store.get_object_by_name(
                    db, line.to, package_id=package.id)
            except objects_store.ObjectStoreError:
                children[line.to] = None
        if children[line.to] is not None:
            line_data = line.data
            if line.id is not None and isinstance(line_data, Mapping):
                line_data = drop_unsaveable_blanks(children[line.to].fields, line_data)
            found.append(_FilePlace(children[line.to], line_data, line.id, line))
    return [place for place in found if place.fields]


async def _names_of_removed(db: Any, package: _App, obj: Any, rid: str | None,
                            gone: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """The name of each file of *gone*, as ``(field key, file id)``, that the record *rid*
    holds. SHARE-1c-1: for a viewer, only an upload has a name here, and only while the
    installed version declares a ``get`` (:func:`_file_names`). The name of a PDF that
    the app made can hold a title that the roles hide."""
    if not gone:
        return {}
    if not isinstance(package, _viewer.InstalledApp):
        return await files_store.held_names(db, package_id=package.id, object_id=obj.id,
                                            record_id=str(rid), wanted=gone)
    if _get_action(package.manifest, obj.name) is None:
        return {}
    shown = {f.id: f.name for f in await files_store.shown_files(
        db, package_id=package.id, object_id=obj.id,
        wanted=[(str(rid), key, fid) for key, fid in gone]) if f.upload}
    return {(key, fid): shown[fid] for key, fid in gone if fid in shown}


async def _place_files(db: Any, org: str, member: str, package: _App,
                       place: _FilePlace) -> _AskFiles:
    """The files of one record of an asked write (:func:`_ask_files`)."""
    new = {f.key: _canon_file_ids(place.data[f.key]) for f in place.fields}
    # Verifier P3-1: the store refuses a field past its cap, so the card refuses it first, with the same words.
    for key, ids in new.items():
        if len(ids) > objects_store.MAX_FILES_PER_FIELD:
            return _AskFiles([], [], refusal=_refused(FIELD_INVALID, _at(
                place.line, objects_store.TOO_MANY_FILES_TEXT.format(
                    key=key, n=objects_store.MAX_FILES_PER_FIELD)),
                field=key if place.line is None else place.line.key))
    read = await _record_before(db, org, member, package, place.obj, place.rid)
    if isinstance(read, _Fail):
        return _AskFiles([], [], refusal=read)
    before, stamp = read
    old = {key: _canon_file_ids(before.get(key)) for key in new}
    wanted = [(k, fid) for k, ids in new.items() for fid in ids if fid not in old[k]]
    staged = (await files_store.describe(db, member, package_id=package.id, object_id=place.obj.id,
                                         wanted=wanted)) if wanted else []
    names = {(f.field_key, f.id): f.name for f in staged}
    gone = [(k, fid) for k, ids in old.items() for fid in ids if fid not in new[k]]
    gone_names = await _names_of_removed(db, package, place.obj, place.rid, gone)
    where = {} if place.line is None else {"list": place.line.key, "line": place.line.place}
    entries = [{**entry, **where} for key in new
               for entry in _field_entries(key, new[key], old[key], names, gone_names)]
    return _AskFiles(staged, entries, stamp)


async def _ask_files(db: Any, org: str, member: str, package: _App, obj: Any,
                     body: Mapping[str, Any], lines: list[_Line]) -> _AskFiles:
    """STU-FILE Q3, the card. For each ``file`` field that the write of *body*
    names, one entry for each file: ``add`` with the name of a staged upload of
    *member* that the write claims, ``keep`` for a file that the record already
    holds, ``remove`` for a file that the write takes out, and ``unknown`` for an
    id that names neither, which the claim refuses. Each id is canonical first,
    as the claim reads it (verifier P1), so the card names each file that Approve
    takes. It reads metadata only (:func:`files_store.describe`) and the value of
    the record, and no byte. A file of another member, field, object or package
    is ``unknown``. No entry holds an id.

    Review P2-2: the claim also takes the files of the *lines* of the save
    (C13). So each line that names a ``file`` field adds its entries, with the
    key of its lines field (``list``) and its place (``line``). The stamp then
    covers the record and each changed line that names a file."""
    places = await _file_places(db, package, obj, body, lines)
    if not places:
        return _AskFiles([], [])
    staged: list[files_store.FileInfo] = []
    entries: list[dict[str, Any]] = []
    stamp: str | None = None
    line_stamps: dict[str, str] = {}
    for place in places:
        got = await _place_files(db, org, member, package, place)
        if got.refusal is not None:
            return got
        staged += got.staged
        entries += got.entries
        if place.line is None:
            stamp = got.stamp
        elif got.stamp and (lid := _uuid_or_none(str(place.rid))):
            line_stamps[lid] = got.stamp
    if len(entries) > app_requests.MAX_CARD_FILES:
        return _AskFiles([], [], refusal=_refused(FIELD_INVALID, TOO_MANY_CARD_FILES))
    if places[0].line is not None:
        # Only the lines name a file. The record of the save still gets its stamp.
        read = await _record_before(db, org, member, package, obj, body.get("id"))
        if isinstance(read, _Fail):
            return _AskFiles([], [], refusal=read)
        stamp = read[1]
    return _AskFiles(staged, entries, _stamp_text(stamp, line_stamps))


#: Task 6775. The sentence of a spend whose object has other field types than the card showed.
FIELDS_MOVED_TEXT = (
    "The fields of this app changed after the card was made, so ask for the change again.")
#: Task 6775. The most links of one value that get names (``MAX_BULLETS`` of the card draws no
#: more), and the most names of one card. A call can repeat one id some 700 times.
MAX_CARD_LINKS = 50
MAX_CARD_LINK_NAMES = 200


async def _field_places(db: Any, package: _App, obj: Any,
                        split: tuple[Any, list[_Line]]) -> list[_FilePlace]:
    """Task 6775. The record of an asked write, then each of its lines, with
    the stored object of each one. One read for each line object. A line of an
    object that the package does not hold adds nothing: the write is refused."""
    data, lines = split
    found = [_FilePlace(obj, data, None)] if isinstance(data, Mapping) else []
    children: dict[str, Any] = {}
    for line in lines:
        if line.to not in children:
            try:
                children[line.to] = await objects_store.get_object_by_name(
                    db, line.to, package_id=package.id)
            except objects_store.ObjectStoreError:
                children[line.to] = None
        if children[line.to] is not None:
            found.append(_FilePlace(children[line.to], line.data, line.id, line))
    return found


def _place_types(places: list[_FilePlace]) -> list[dict[str, Any]]:
    """Task 6775. The type of each field that the write names, in the order of
    the stored object, and once for each lines field. The words come from the
    stored object. A key that the object does not hold gives no entry."""
    out: list[dict[str, Any]] = []
    named: dict[str | None, tuple[Any, set[str]]] = {}
    for place in places:
        key = None if place.line is None else place.line.key
        named.setdefault(key, (place.obj, set()))[1].update(place.data)
    for key, (obj, keys) in named.items():
        for f in obj.fields:
            if f.key not in keys:
                continue
            entry: dict[str, Any] = {"field": f.key, "type": f.type}
            if key is not None:
                entry["list"] = key
            if f.type == "rating":
                entry |= {"min": DEFAULT_RATING_MIN if f.min is None else f.min,
                          "max": DEFAULT_RATING_MAX if f.max is None else f.max}
            out.append(entry)
    return out


async def _ask_fields(db: Any, org: str, member: str, package: _App, obj: Any,
                      body: Mapping[str, Any],
                      split: tuple[Any, list[_Line]]) -> dict[str, Any] | None:
    """Task 6775. What the card says of the fields of the write, or None for a
    delete. The store keeps a percent in basis points and a duration in seconds,
    and the call holds the stored number. So the card needs the type to show
    the unit.

    ``types`` come from the stored object (:func:`_place_types`). ``names`` hold
    the name of each linked record of the same app, read as *member* through the
    one reader of names (:func:`_relation_names`), and no id. A core record (a
    deal, a task, a person or a project) gets no name: its reader opens a session
    of its own, and this one is open. ``blanks`` name each blank text that the
    store reads as no change in an update (``drop_unsaveable_blanks``)."""
    places = await _field_places(db, package, obj, split)
    if not places:
        return None
    viewer = _row_viewer(member, package, org, SURFACE_CHAT)
    names: list[dict[str, Any]] = []
    left = MAX_CARD_LINK_NAMES
    blanks: list[dict[str, Any]] = []
    for place in places:
        where = _place_of(place)
        # The record of an update has its id in the body. A changed line has its own.
        if (body.get("id") if place.line is None else place.line.id) is not None:
            kept = drop_unsaveable_blanks(place.obj.fields, place.data)
            blanks += [{"field": k, **where} for k in place.data
                       if k not in kept and app_requests.is_field_key(k)]
    for place_obj, group in _by_object(places):
        titles = await _titles_by_target(db, package, place_obj, group, viewer)
        for place in group if titles else ():
            for f in place_obj.fields:
                ids = _link_ids(place.data.get(f.key)) if f.type == "relation" else []
                if len(ids) > min(left, MAX_CARD_LINKS):
                    continue  # the card then says how many records it links
                shown = [_link_name(rid, titles.get(str(f.to), {})) for rid in ids]
                if any(shown):
                    left -= len(ids)
                    names.append({"field": f.key, **_place_of(place), "names": shown})
    return {"types": _place_types(places), "names": names, "blanks": blanks}


async def _titles_by_target(db: Any, package: _App, obj: Any,
                            group: list[_FilePlace],
                            viewer: Viewer) -> dict[str, dict[str, str | None]]:
    """Task 6775. The names of the linked records of *group*, for each target object.
    :func:`_relation_names` keys a name by the id only. So a vendor field that holds
    the id of a customer would show the name of the customer, and the card would say
    what is not true. One call for each target, with the cells of its fields only."""
    keys: dict[str, set[str]] = {}
    for f in obj.fields:
        if f.type == "relation" and f.lines is None:
            keys.setdefault(str(f.to), set()).add(f.key)
    out: dict[str, dict[str, str | None]] = {}
    for target, held in keys.items():
        cells = [SimpleNamespace(data={k: v for k, v in p.data.items() if k in held})
                 for p in group]
        if any(c.data for c in cells):
            out[target] = await _relation_names(db, package, obj, cells, viewer) or {}
    return out


def _place_of(place: _FilePlace) -> dict[str, Any]:
    """The lines field and the place of a line, as a card names them."""
    return {} if place.line is None else {"list": place.line.key, "line": place.line.place}


def _by_object(places: list[_FilePlace]) -> list[tuple[Any, list[_FilePlace]]]:
    """The *places* by their object, so one read names the links of all the
    lines of one object."""
    found: dict[str, tuple[Any, list[_FilePlace]]] = {}
    for place in places:
        found.setdefault(str(place.obj.id), (place.obj, []))[1].append(place)
    return list(found.values())


def _link_ids(value: Any) -> list[str]:
    """The ids of a relation value, in its order, or none for another shape."""
    items = value if isinstance(value, list) else [value]
    ids = [v.get("id") if isinstance(v, dict) and set(v) == {"id"} else None for v in items]
    return [i for i in ids if isinstance(i, str)] if all(isinstance(i, str) for i in ids) else []


def _link_name(rid: str, titles: Mapping[str, str | None]) -> str | None:
    """The name of the record *rid*, or None. A record with no title, or with a
    sensitive one, is named by its id, and the card shows no id."""
    title = titles.get(rid)
    return None if title is None or _uuid_or_none(title) == _uuid_or_none(rid) else title


async def _types_unmoved(db: Any, package: _App, ref: UsesRef,
                         card: Any, call: Mapping[str, Any], out: _Outcome) -> bool:
    """Task 6775. True when the fields of the write have the types that the card
    showed. An object can go and come back with the same name, and a publish that
    moves the data (``data_publish``) changes a type in place. "10" is then another
    amount than the one that the member approved, so the spend gives 409
    ``record_changed`` and writes nothing. A card with no types (older than this
    task) passes, as before.

    ⚠️ It takes the locks of the write BEFORE it reads the types, in the one lock
    order (``lock_package``). Without them, a publish could commit another type
    while the write waits for the org lock. A busy store gives 503, and the
    request stays approved."""
    shown = app_requests.card_types(card)
    body = call.get("body")
    if shown is None or not isinstance(body, dict):
        return True
    try:
        await objects_store.lock_package(db, package.id)
    except objects_store.StoreBusy:
        out.fail = _busy()
        return False
    obj = await objects_store.get_object_by_name(db, str(ref.object), package_id=package.id)
    if obj is None:
        return True  # the write itself gives the answer of a missing object
    split = _split_lines(str(ref.op), obj, body)
    now = [] if isinstance(split, _Fail) else _place_types(
        await _field_places(db, package, obj, split))
    if app_requests.clean_fields({"types": now})["types"] == shown:
        return True
    out.fail = _Fail("refused", RECORD_CHANGED, HTTPException(status_code=409, detail={
        "code": RECORD_CHANGED, "message": FIELDS_MOVED_TEXT}))
    return False


async def _ask_mark(db: Any, package: _App, obj: Any,
                    split: tuple[Any, list[_Line]] | None) -> _Fail | None:
    """SHARE-2c. The refusal of an asked write that holds the mark of a restricted
    value, from the check of the store (``objects_store.refuse_mark``). The write
    would fail after the approval, so no card opens. It reads the object of a line
    only when that line holds the mark. *split* is the answer of :func:`_split_lines`."""
    data, lines = split or (None, [])
    for line in (None, *lines):
        target, sent = (obj, data) if line is None else (None, line.data)
        if not holds_mark(sent):
            continue
        if line is not None:
            target = await objects_store.get_object_by_name(db, line.to, package_id=package.id)
        try:
            objects_store.refuse_mark(() if target is None else target.fields, sent)
        except FieldError as exc:
            return _refused(FIELD_INVALID, _at(line, exc.message),
                            field=exc.field if line is None else line.key)
    return None


async def _ask_access(db: Any, org: str, member: str, package: _App, op: str, obj: Any,
                      body: dict[str, Any], split: tuple[Any, list[_Line]],
                      out: _Outcome) -> bool:
    """SHARE-1c-1. True when *member* may ask for this write. The owner always may, and
    the door runs no statement for it. For a viewer the store tests the roles
    (``objects_store.check_write_access``), and it runs no part of the write. So no card
    opens for a write that the roles refuse, and the answer tells the chat no value, no
    key and no parent. A test that no right answers waits for the spend."""
    if not isinstance(package, _viewer.InstalledApp):
        return True
    data, lines = split
    line_writes = await _line_writes(db, package, lines)
    if line_writes is None:
        out.object_missing = True
        return False
    try:
        await objects_store.check_write_access(
            db, package_id=package.id, writes=[_record_write(op, obj, body, data), *line_writes],
            viewer=_row_viewer(member, package, org))
    except Exception as exc:
        # A bad id comes as a BatchError, as in :func:`_do_object_write`.
        if not _chat_write_error(
                out, exc.cause if isinstance(exc, objects_store.BatchError) else exc):
            raise
        return False
    return True


def _ask_refused(exc: HTTPException) -> _Fail:
    """A refusal of ``open_request`` in the shape of the door: ``code`` and
    ``message``. A call over 32 KiB of JSON is 413 ``payload_too_large``."""
    detail: dict[str, Any] = exc.detail if isinstance(exc.detail, dict) else {}
    code = str(detail.get("error") or ASK_REFUSED)
    message = str(detail.get("message") or ASK_AGAIN)
    return _Fail("refused", code, HTTPException(
        status_code=exc.status_code, detail={"code": code, "message": message}))


def _spend_refused(why: str) -> _Fail:
    """The answer of a refused spend, by the reason of ``classify_refusal``."""
    status, code, message = SPEND_REFUSALS.get(why, SPEND_REFUSALS["not_found"])
    return _Fail("refused", code, HTTPException(
        status_code=status, detail={"code": code, "message": message}))


def _wrote(out: _Outcome) -> bool:
    """True when the write of *out* ran: a record or a delete, and no refusal."""
    if out.fail is not None or out.missing or out.object_missing:
        return False
    return out.record is not None or out.deleted is not None


async def _run_ask(db: Any, org: str, member: str, package: _App,
                   ref: UsesRef, raw: bytes, out: _Outcome) -> None:
    """Open the card of a delegated write, in the session of the second check,
    and run nothing. A body of the wrong keys, or an object that the package
    does not hold, opens no card. The audit row commits with the request.
    F10b-2a: the declared ``set`` joins the data first, so the lines check,
    the stored call and its digest all see the ``set`` values. A key conflict
    opens no card.

    SHARE-1c-1: *package* is an ``InstalledApp`` for a viewer whose role writes the
    object. Then the installed version binds the body (:func:`_installed_save`), and
    :func:`_ask_access` tests the roles. ⚠️ It comes before :func:`_ask_mark`, because
    that refusal names a key."""
    merged = _with_set(str(ref.op), raw, out)
    body = None if merged is None else _write_input(str(ref.op), merged)
    obj = None
    if body is not None:
        try:
            obj = await objects_store.get_object_by_name(
                db, str(ref.object), package_id=package.id)
        except objects_store.ObjectStoreError:
            obj = None
    if obj is not None and not _installed_object(package, obj.name):
        obj = None
    split = None if body is None or obj is None else _installed_save(
        package, str(ref.op), obj, body)
    if merged is None:
        pass  # _with_set set the refusal of the key conflict.
    elif body is None:
        out.fail = _refused(BAD_INPUT, BAD_WRITE_INPUT)
    elif obj is None:
        out.object_missing = True
    elif split is None or isinstance(split, _Fail):
        # C13: a list of lines that the resend would refuse opens no card.
        out.fail = split
    elif not await _ask_access(db, org, member, package, str(ref.op), obj, body, split, out):
        pass  # _ask_access set the refusal.
    elif (marked := await _ask_mark(db, package, obj, split)) is not None:
        out.fail = marked
    else:
        binding = store.studio_binding(member, REQUEST_APP, package.id)
        try:
            # STU-FILE Q3: the card names the staged files that the write claims.
            files = await _ask_files(db, org, member, package, obj, body, split[1])
            if files.refusal is not None:
                out.fail = files.refusal
            else:
                # Verifier P2-A: the stored call holds the stamp of the record that the card read.
                call = _door_call(package.id, out.action, out.uses, body, if_match=files.stamp)
                out.asked = await _open_or_find(db, org=org, member=member, package=package,
                                                ref=ref, call=call, binding=binding, out=out,
                                                files=files, fields=await _ask_fields(
                                                    db, org, member, package, obj, body, split))
        except HTTPException as exc:
            # Each refusal of the store comes before its first write.
            out.fail = _ask_refused(exc)
        else:
            if out.asked is not None and out.fail is None:
                out.request_id = out.asked.request_id
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


def _closes_request(out: _Outcome) -> bool:
    """Task 5937. True when the write of a spend did not run for a reason that
    no second try changes: a rule or field refusal (422), a record that moved
    (409) or a record or object that is gone (404). A busy or failed store
    (5xx) and a limit (429) are not: the request stays approved, and "Try
    again" runs it."""
    if out.fail is not None:
        status = out.fail.error.status_code
        return 400 <= status < 500 and status != 429
    return out.missing or out.object_missing


async def _run_spend(db: Any, org: str, member: str, package: _App,
                     ref: UsesRef, request_id: str, out: _Outcome) -> None:
    """Run the STORED call of an approved request, in ONE session *db*.

    The order binds: read the stored call, compute its digest, spend, run the
    write, then write the audit row. The spend and the write sit in one
    SAVEPOINT. A write that does not run (a refusal, a missing record, a busy
    store) rolls the spend back, so the request stays approved. A failed audit
    raises, so ``tenant_session`` rolls back the spend and the write.

    F10b-2a: the stored body holds the declared ``set`` from the ask, so the
    spend merges nothing again. A later change of the manifest ``set`` does
    not change the stored call.

    ⚠️ SHARE-1c-1: each step takes the *org* of the session. Without it, the viewer of
    an install carries no installed access, and an open object then takes a write of a
    member with no ``+editor``."""
    out.request_id = _uuid_or_none(request_id)
    binding = store.studio_binding(member, REQUEST_APP, package.id)
    stored = await app_requests.read_request(db, org=org, member=member, request_id=request_id)
    stored_call = (stored or {}).get("call") or {}
    body = stored_call.get("body")
    digest = store.call_digest(_door_call(package.id, out.action, out.uses, body,
                                          if_match=stored_call.get("if_match")), binding)
    spent: store.Spent | None = None
    try:
        async with db.begin_nested():
            spent = await store.spend(db, org=org, request_id=request_id, app=REQUEST_APP,
                                      member=member, binding=binding, digest=digest)
            if spent is None:
                raise _Undo
            # Verifier P2-A: a record that moved after the ask writes nothing.
            if not await _record_unmoved(db, org, member, package, ref, spent.call, out):
                raise _Undo
            # Task 6775: a field with another type than the card showed writes nothing.
            if not await _types_unmoved(db, package, ref, (stored or {}).get("card"),
                                        spent.call, out):
                raise _Undo
            # C4a-1: the history names an agent. A delegated call is the contract
            # of an agent: the chat tools are the senders of ``ask=1``, and a Save
            # of the member is a direct call. The id is the request that this
            # spend matched to its stored row.
            await _do_object_write(db, member, package, ref,
                                   store.body_bytes(spent.call.get("body")), out,
                                   via=(AGENT_VIA, str(out.request_id)), org=org)
            if not _wrote(out):
                raise _Undo
    except _Undo:
        pass
    if spent is not None and _closes_request(out):
        # Task 5937. The write was refused for a reason that a second try keeps.
        # The request closes, so the next ask of the change opens a new card.
        await app_requests.close_unrun(
            db, org=org, member=member, request_id=request_id,
            code=out.fail.error.detail.get("code", "") if out.fail is not None
            and isinstance(out.fail.error.detail, dict) else "write_refused")
    if spent is None:
        why = await store.classify_refusal(db, org=org, request_id=request_id, app=REQUEST_APP,
                                           member=member, binding=binding, digest=digest)
        out.fail = _spend_refused(why)
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


async def _close_lost(db: Any, user: UserContext, package: _App, ref: UsesRef | None,
                      request_id: str | None, out: _Outcome) -> None:
    """SHARE-1c-1. Close the approved request of a viewer whose role went, in the session
    of the check that answered ``read_only``. So a role that comes back runs no old
    approval, and the next ask opens a new card.

    The member still sees the app here, because a 404 leaves :func:`_check` as an error.
    ⚠️ The request must match first: this app, this action and the stored call, by the
    test of :func:`_test_spend`. So the id of another app, of another action or of a core
    write closes nothing. A run with no person present, an outside agent and an org off
    ``STUDIO_APP_ROLES_ORGS`` close nothing, and they run no statement."""
    org = str(user.organization_id or "")
    if (request_id is None or out.refusal != READ_ONLY or ref is None
            or (ref.source, ref.op) not in DELEGATED_EXECUTORS
            or not isinstance(package, _viewer.InstalledApp) or not app_roles_on(org)
            or user.agent is not None or no_person_present()):
        return
    member = str(user.email)
    asked, approved = await _test_spend(db, org, member, package, request_id, out)
    if approved and await app_requests.close_unrun(
            db, org=org, member=member, request_id=asked.request_id, code=READ_ONLY):
        out.request_id = _uuid_or_none(request_id)
        await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                                  detail=_audit_detail(out))
        out.audited = True


# ── The core writes: a CRM deal and a project task (BRAIN-8c) ──────────────


async def _check_core_write(db: Any, user: UserContext, pid: str, action: str, uses: str,
                            out: _Outcome) -> _App:
    """The second run of the checks for the core write *uses*, on the session
    *db*. Another ``uses`` (a version published in between) is refused with
    :data:`SOURCE_NOT_OPEN`. The class is B, as the first check read it."""
    package, ref = await _check(db, str(user.email), pid, action, out, False, True, False,
                                org=user.organization_id, may_use=user.has_permission)
    if out.refusal is None and (ref is None or ref.source != "manifest" or out.uses != uses):
        out.refusal = SOURCE_NOT_OPEN
    if out.refusal is None:
        out.cls = "B"
    return package


def _package_name(package: _App) -> str:
    """The name of the app for the card, from the package or from the manifest
    of the installed version. The owner of the app writes it, so the store of
    the requests cleans and cuts it."""
    found = getattr(package, "name", None) or package.manifest.get("name")
    return app_requests.card_app_name(found)


def _bad_args(field: str | None) -> _Fail:
    return _Fail("refused", BAD_ARGS, HTTPException(status_code=422, detail={
        "code": BAD_ARGS, "message": BAD_ARGS_TEXT, "field": field}))


async def _ask_core_write(request: Request, user: UserContext, pid: str, action: str,
                          door: DoorOp, out: _Outcome) -> None:
    """Open the card of a core write (BRAIN-8c). It writes nothing in the app.

    The order binds: the keys, then the reads of the card as the member with no
    session open, then the second check and the request in ONE session. So a
    member whom the app refuses gets that refusal, and no card."""
    uses, org, member = str(out.uses), str(user.organization_id or ""), str(user.email)
    raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    with _reader_slot(org, out.viewer) as admitted:
        if out.viewer and not admitted:
            out.fail, out.audited = _busy(READ_BUSY_MESSAGE), True
            return
        try:
            args = core_write.args_of(door, raw)
            card = await core_write.prepare(request, door, args)
        except door_op.BadArgs as exc:
            out.fail = _bad_args(exc.field)
        except HTTPException as exc:
            # The refusal of the CRM or of Projects. No card opens.
            out.door_status = exc.status_code
            out.fail = _Fail("refused", APP_REFUSED, exc)
        except core_write.Unavailable:
            out.fail = _app_down()
        if out.fail is not None:
            return
    async with _tenant_session() as db:
        package = await _check_core_write(db, user, pid, action, uses, out)
        if out.refusal is None:
            await _open_core_card(db, org, member, package, card, args, out)
        await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                                  detail=_audit_detail(out))
        out.audited = True


async def _open_core_card(db: Any, org: str, member: str, package: _App, card: core_write.Card,
                          args: dict[str, Any], out: _Outcome) -> None:
    """The open request of this exact change, or a new one, on *db*. The stored
    call names the ``uses`` and the stamp of the record that the card read."""
    binding = store.studio_binding(member, REQUEST_APP, package.id)
    call = _door_call(package.id, out.action, out.uses, args, if_match=card.stamp)
    try:
        digest = _ask_digest(call, binding)
        out.asked = await app_requests.open_studio_request(
            db, org=org, member=member, app=REQUEST_APP, binding=binding, digest=digest)
        if out.asked is None:
            out.asked = await app_requests.open_request(
                db, org=org, member=member, source="studio", app=REQUEST_APP,
                subject=package.id, op=out.action, cls=str(out.cls), call=call,
                idempotency_key=_ask_key(digest), connection_id=None, via=REQUEST_VIA,
                title=card.title, app_name=_package_name(package), change=card.change,
                undo_in=card.undo_in, class_line=card.class_line)
    except HTTPException as exc:
        # Each refusal of the store comes before its first write.
        out.fail = _ask_refused(exc)
    else:
        out.request_id = out.asked.request_id


async def _spend_core_call(db: Any, org: str, member: str, package: _App, door: DoorOp,
                           request_id: str, out: _Outcome) -> Any:
    """Spend the approval and give the ONE call that it allows, or None with the
    refusal on *out*. The mark of :func:`app_requests.mark_sending` commits with
    the spend, so a crash after it reads as ``unknown`` and never as ``done``."""
    out.request_id = _uuid_or_none(request_id)
    binding = store.studio_binding(member, REQUEST_APP, package.id)
    found = await app_requests.read_request(db, org=org, member=member, request_id=request_id)
    stored_call = (found or {}).get("call") or {}
    args, stamp = stored_call.get("body"), stored_call.get("if_match")
    digest = store.call_digest(
        _door_call(package.id, out.action, out.uses, args, if_match=stamp), binding)
    try:
        call = core_write.call_of(door, args, stamp)
    except door_op.BadArgs:
        call = None
    spent = None if call is None else await store.spend(
        db, org=org, request_id=request_id, app=REQUEST_APP, member=member,
        binding=binding, digest=digest)
    if spent is None:
        why = await store.classify_refusal(db, org=org, request_id=request_id, app=REQUEST_APP,
                                           member=member, binding=binding, digest=digest)
        out.fail = _spend_refused("mismatch" if call is None and why == "spent" else why)
        return None
    await app_requests.mark_sending(db, org=org, member=member, request_id=request_id)
    return call


def _app_down() -> _Fail:
    """The 503 of an app that did not answer a read. Nothing was sent."""
    return _Fail("failed", APP_UNAVAILABLE, HTTPException(status_code=503, detail={
        "code": APP_UNAVAILABLE, "message": APP_DOWN}))


async def _approved_call(db: Any, org: str, member: str, request_id: str) -> dict[str, Any] | None:
    """The stored call of a request that is approved and not spent, or None."""
    found = await app_requests.read_request(db, org=org, member=member, request_id=request_id)
    return (found.get("call") or {}) if found and found.get("state") == "approved" else None


async def _place_refusal(request: Request, org: str, member: str, door: DoorOp,
                         request_id: str) -> _Fail | None:
    """The refusal of a new task whose project is not where its card said, or
    None. The read is a call to Projects, so no session is open, and the
    approval is not spent. No answer of Projects gives the 503 of the ask."""
    async with _tenant_session() as db:
        call = await _approved_call(db, org, member, request_id)
    if call is None:
        return None
    try:
        moved = await core_write.place_moved(request, door, call.get("body"), call.get("if_match"))
    except core_write.Unavailable:
        return _app_down()
    return _spend_refused("mismatch") if moved else None


async def _spend_core_write(request: Request, user: UserContext, pid: str, action: str,
                            door: DoorOp, request_id: str, out: _Outcome) -> None:
    """Run the STORED call of an approved core write (BRAIN-8c).

    The app commits in a session of its own, so the spend and the write cannot
    share one. So the spend commits FIRST, and then the call leaves ONE time with
    no session open. A refusal after the spend is ``refused``, and no answer is
    ``unknown``. Neither is ever ``done``, and nothing sends the call again."""
    uses, org, member = str(out.uses), str(user.organization_id or ""), str(user.email)
    # A slow read of Projects takes no slot of the writers.
    with _reader_slot(org, out.viewer) as admitted:
        if out.viewer and not admitted:
            out.fail, out.audited = _busy(READ_BUSY_MESSAGE), True
            return
        moved = await _place_refusal(request, org, member, door, request_id)
    with _writer_slot(org, True) as admitted:
        if not admitted:
            out.fail, out.audited = _busy(), True
            return
        async with _tenant_session() as db:
            package = await _check_core_write(db, user, pid, action, uses, out)
            call = None
            # A spent request keeps its own refusal: the task can be there already.
            if out.refusal is None and moved is not None \
                    and await _approved_call(db, org, member, request_id) is not None:
                out.fail, out.request_id = moved, _uuid_or_none(request_id)
            elif out.refusal is None:
                call = await _spend_core_call(db, org, member, package, door, request_id, out)
            out.core_sent = call is not None
            await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                                      detail=_audit_detail(out))
            out.audited, out.core_sent = True, False
    if call is None:
        return
    sent = await core_write.send(request, call)
    out.door_status = sent.status
    if sent.state == core_write.DONE:
        out.door_result = {"result": sent.result}
        out.record_id = _uuid_or_none(str((sent.result or {}).get("id")))
    elif sent.state == core_write.REFUSED and sent.error is not None:
        out.fail = _Fail("refused", str(sent.error.detail["code"]), sent.error)
    else:
        out.fail = dataclasses.replace(_spend_refused("unknown"), outcome="unknown")
    try:
        async with _tenant_session() as db:
            if sent.state != core_write.UNKNOWN:
                await app_requests.settle_sent(
                    db, org=org, member=member, request_id=request_id,
                    ran=sent.state == core_write.DONE,
                    code=None if out.fail is None else out.fail.reason)
            await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                                      detail=_audit_detail(out))
    except Exception as exc:
        # The app answered, so the member hears that answer. The request reads as
        # `unknown`, which is the safe side, and the row of the spend stands.
        _log.error("studio.core_write.settle_failed", error=type(exc).__name__,
                   request_id=out.request_id)


def _no_executor(out: _Outcome, preview: bool) -> None:
    """An action of a source with no executor. A real call fails closed. A
    preview of a class B or C action answers a simulated result, and nothing is
    sent (G4)."""
    if preview:
        out.preview = out.simulated = True
    else:
        out.refusal = SOURCE_NOT_OPEN


async def _run_core_write(request: Request, user: UserContext, pid: str, action: str,
                          door: DoorOp, request_id: str | None, out: _Outcome) -> None:
    """The one executor of a core write (BRAIN-8c): an ask, or the spend of an
    approved request. An outside agent, a run with no person present and a call
    with two callers stop here, before the body read."""
    if user.agent is not None:
        out.refusal = OUTSIDE_AGENT
    elif no_person_present():
        out.refusal = NO_PERSON
    elif door_op.repeated(request.headers):
        out.fail = _Fail("refused", BAD_INPUT, HTTPException(
            status_code=400, detail={"code": BAD_INPUT, "message": REPEATED_HEADERS}))
    elif request_id is None:
        await _ask_core_write(request, user, pid, action, door, out)
    else:
        await _spend_core_write(request, user, pid, action, door, request_id, out)


# ── The write of a workflow node (B2c-2d) ─────────────────────────────────


#: The ``via`` of the audit row of a write that a workflow node ran (B2c-2d).
WORKFLOW_VIA = "workflow"
#: The kind of ``via`` of a history row of that write (C4a-1). The id is the
#: run id that the caller binds from the run row, never node input.
WORKFLOW_RUN_VIA = "workflow_run"
#: The codes of a refused write of a workflow node.
WORKFLOW_NO_ORG = "no_org"
WORKFLOW_STUDIO_OFF = "studio_off"
WORKFLOW_NO_PACKAGE = "not_found"
#: Fix round 1. The member lost ``feature:studio`` in the run's org.
WORKFLOW_NO_FEATURE = "no_feature"
#: Fix round 1. The write is not the write that the owner approved: the node
#: config or the ``uses`` of the action changed after the park.
WORKFLOW_MISMATCH = "write_mismatch"
#: BRAIN-5d. The same compare, for a write that takes values of the record: one
#: of them is not the value of the card now.
WORKFLOW_VALUES_CHANGED = "record_values_changed"
#: BRAIN-5d. A fault in a write that takes values of the record. No text of it.
WORKFLOW_WRITE_FAILED = "write_failed"
#: BRAIN-5d. An update whose values are all empty in the record changes nothing.
NOTHING_TO_WRITE = "nothing_to_write"
#: BRAIN-5b. The app has another published version than the card named.
WORKFLOW_NEW_VERSION = "new_app_version"
#: The verb of each object write, as the parked question names it.
WORKFLOW_VERBS = {"create": "add", "update": "change", "delete": "delete"}
#: WFC-4a-2b-2. A workflow node never deletes a record. The park refuses it
#: (:func:`plan_workflow_write`), and the write refuses it too, for a park
#: that an older build approved. A workflow delete needs a row of its own.
WORKFLOW_NO_DELETE = "workflow_delete_refused"
#: WFC-4a-2b-2 fix round. The verb and the record id of a node disagree: a
#: create with a record id, or an update with no UUID record id.
WORKFLOW_VERB_MISMATCH = "write_verb_mismatch"


class WorkflowPlanRefused(Exception):
    """WFC-4a-2b-2 fix round. :func:`plan_workflow_write` refuses a node for
    a reason that the run names: :data:`WORKFLOW_NO_DELETE` or
    :data:`WORKFLOW_VERB_MISMATCH`. The park fails the run with no card."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def workflow_write_digest(*, package_id: str, action: str, uses: str, record_id: Any,
                          data: Any) -> str:
    """The digest of ONE write of a workflow node (fix round 1).

    The park computes it from the node and the ``uses`` of the action at the
    park, and the decision payload keeps it. The write computes it again from
    the node of the run's pinned graph and the ``uses`` of the action now. A
    write runs only when the two match, like ``request_mismatch`` of B2c-2a."""
    canon = json.dumps({"package_id": str(package_id), "action": str(action),
                        "uses": str(uses), "record_id": record_id, "data": data},
                       sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


@dataclasses.dataclass(frozen=True)
class WorkflowWritePlan:
    """What a parked question names about its write (fix round 1)."""

    package_name: str
    object: str
    op: str
    uses: str
    digest: str
    #: F10b-2a. The data that the digest binds: the node data with the
    #: declared ``set`` merged in. The parked question shows this data.
    data: Any = None
    #: WFC-4a-2b-2. The title of the record of an update, as the member reads
    #: it at the park. None for a create. It never enters :attr:`digest`.
    title: str | None = None
    #: WFC-4a-2b-2. True when the title key holds a secret word, so the card
    #: shows ``(hidden)`` and the id.
    title_hidden: bool = False
    #: WFC-4a-2b-2. True when the member cannot read the record of the
    #: update now: it is gone, it is of another org, or a rule hides it.
    record_gone: bool = False
    #: BRAIN-5b. The published version of the app that the plan read. The card
    #: of a record change binds it. It never enters :attr:`digest`.
    version: int | None = None
    #: STU-MCP S3h. The installed version of a member who does not own the app, for the
    #: labels of the card. None for the owner. It never enters :attr:`digest`.
    installed: _viewer.InstalledApp | None = None


def _verb_refusal(op: str, record_id: Any) -> str | None:
    """WFC-4a-2b-2. None when the verb and the record id agree: a create
    holds no record id, and an update holds a UUID one. A delete gives
    :data:`WORKFLOW_NO_DELETE`, because the engine refuses a workflow delete.
    Any other disagreement gives :data:`WORKFLOW_VERB_MISMATCH`."""
    if op == "delete":
        return WORKFLOW_NO_DELETE
    if op == "create" and (record_id is None or record_id == ""):
        return None
    if op == "update" and isinstance(record_id, str) and _uuid_or_none(record_id) is not None:
        return None
    return WORKFLOW_VERB_MISMATCH


async def _plan_title(db: Any, member: str, package: _App, object_name: str,
                      record_id: str) -> tuple[str | None, bool, bool]:
    """WFC-4a-2b-2. ``(title, hidden, gone)`` of the record *record_id* as
    *member* reads it, on the caller's session.

    ``objects_store.record_titles`` applies the view, the row rule and the
    hide of the member, in a SAVEPOINT. Its None is a gone record or a title
    field that the hide of the member covers (fix round). So a None asks
    ``objects_store.get_record`` with the same viewer and row rule. A record
    that it reads keeps the card, with the title hidden. A record that it
    does not read (gone, of another org, or outside the row rule) is gone.
    *hidden* is True too when the title key holds a secret word. A store
    error raises, so the park fails and no card names a guess."""
    from gateway.routes.workflows.park import secret_key

    target = await objects_store.get_object_by_name(db, object_name, package_id=package.id)
    if target is None:
        return None, False, True
    only = (package.field_keys(target.name)
            if isinstance(package, _viewer.InstalledApp) else None)
    fields = [f for f in target.fields if only is None or f.key in only]
    key = title_key_of(fields)
    viewer = _row_viewer(member)
    titles = await objects_store.record_titles(
        db, target.id, [record_id], package_id=package.id, viewer=viewer, only_keys=only)
    title = titles.get(record_id)
    if title is None:
        rec = await objects_store.get_record(db, target.id, record_id, package_id=package.id,
                                             viewer=viewer)
        return None, rec is not None, rec is None
    return title, key is not None and secret_key(key), False


async def workflow_titles(db: Any, *, member: str, package_id: str, target: str,
                          ids: list[str]) -> dict[str, str | None]:
    """BRAIN-5b. The title of each record that a relation value of a write card
    names, as *member* reads it. None for a record that is gone or that *member*
    may not read. The id itself for a record with no title that a card may show:
    it is blank, it is sensitive, or its key holds a secret word. No answer for
    an object that is not in the app."""
    from gateway.routes.workflows.park import secret_key

    obj = await objects_store.get_object_by_name(db, target, package_id=package_id)
    key = None if obj is None else title_key_of(obj.fields)
    if obj is None:
        return {}
    titles = await objects_store.record_titles(
        db, obj.id, ids, package_id=package_id, viewer=_row_viewer(member))
    if key is not None and secret_key(key):
        return {i: None if title is None else i for i, title in titles.items()}
    return titles


async def workflow_files(db: Any, *, member: str, package_id: str, obj: Any, data: Any,
                         record_id: Any) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """BRAIN-5b. ``(entries, code, field)`` of the files and the lines that a
    workflow write names, for its card. The entries are those of
    :func:`_ask_files`: a name and what the write does, and never an id. *code*
    is set when the write would be refused: the lines have another shape
    (:func:`_split_lines`), or a file is not one that this write can take."""
    # An installed app is no package of *member*. The readers below take its id only.
    package: Any = SimpleNamespace(id=package_id)
    body = {"data": data, **({"id": record_id} if record_id is not None else {})}
    split = _split_lines("create" if record_id is None else "update", obj, body)
    asked = split if isinstance(split, _Fail) else await _ask_files(
        db, str(current_tenant() or ""), member, package, obj, body, split[1])
    fail = asked if isinstance(asked, _Fail) else asked.refusal
    if fail is not None:
        return [], str(fail.reason), _refused_field(_Outcome(action="", fail=fail))
    lost = next((e for e in asked.entries if e["change"] == FILE_UNKNOWN), None)
    if lost is not None:
        return [], FIELD_INVALID, str(lost["field"])
    return asked.entries, None, None


#: BRAIN-5d. ``(db, object name)`` gives the data of a write with the values of the
#: record in it, or raises ``park.ParkRefused`` (``workflows/record_values.py``).
_ResolveValues = Callable[[Any, str], Awaitable[Any]]


async def plan_workflow_write(db: Any, *, member: str, package_id: Any, action: Any,
                              data: Any, record_id: Any, resolve: _ResolveValues | None = None,
                              ) -> WorkflowWritePlan | None:
    """The plan of a write of a workflow node, read at the park, or None.
    Raises :class:`WorkflowPlanRefused` when the verb and the record id
    disagree.

    It runs :func:`_check` as *member* on the caller's session, which binds
    the run's org. None when the package is not the member's, the action is
    not declared, or the action is no object write of
    :data:`DELEGATED_EXECUTORS`. It writes nothing.

    WFC-4a-2b-2: a create with a record id, an update with no UUID record
    id, and each delete raise :class:`WorkflowPlanRefused` with the reason of
    :func:`_verb_refusal`. An update reads the title of its record as
    *member* (:func:`_plan_title`). A record that the member cannot read sets
    ``record_gone``, and the park then refuses.

    BRAIN-5d: *resolve* gives the data with the values of the record, one time.
    The declared set merges after it, so no text of a manifest is a reference."""
    pid = _uuid_or_none(str(package_id or ""))
    if pid is None or not _ACTION_ID.fullmatch(str(action or "")):
        return None
    out = _Outcome(action=str(action))
    try:
        package, ref = await _check(db, member, pid, str(action), out, delegated=True)
    except HTTPException:
        return None
    if out.refusal is not None or ref is None or (ref.source, ref.op) not in DELEGATED_EXECUTORS:
        return None
    verb_refusal = _verb_refusal(str(ref.op), record_id)
    if verb_refusal is not None:
        raise WorkflowPlanRefused(verb_refusal)
    # F10b-2a: the park merges the declared set as the write merges it, so the
    # two digests agree. A key in both refuses the park.
    data, clash = await _resolve_and_set(db, data, ref, out, resolve)
    if clash:
        return None
    title, hidden, gone = None, False, False
    if ref.op == "update":
        title, hidden, gone = await _plan_title(db, member, package, str(ref.object),
                                                str(record_id))
    uses = str(out.uses)
    return WorkflowWritePlan(
        package_name=str(package.name), object=str(ref.object), op=str(ref.op), uses=uses,
        digest=workflow_write_digest(package_id=pid, action=str(action), uses=uses,
                                     record_id=record_id, data=data),
        data=data, title=title, title_hidden=hidden,
        record_gone=gone, version=_running_version(package),
        installed=package if isinstance(package, _viewer.InstalledApp) else None)


def _running_version(package: _App) -> int | None:
    """The version that :func:`_check` read: the published one of the owner, or
    the installed one of a viewer (BRAIN-5b)."""
    if isinstance(package, _viewer.InstalledApp):
        return package.version
    return package.live_version


async def _holds_studio(member: str, org: str) -> bool:
    """True when *member* holds ``feature:studio`` in *org* now (fix round 1).

    The HTTP door holds the same rule through ``require_feature_router``. A
    run has no request, so this reads the member's access in the run's org
    through ``acb_auth.access.resolve_access_in_org``, the one resolver for a
    member who is not the caller. It fails closed."""
    from acb_auth.access import resolve_access_in_org

    try:
        access = await resolve_access_in_org(member, org)
    except Exception as exc:
        _log.warning("studio.invoke.workflow_access_failed", error=type(exc).__name__)
        return False
    return bool(access.is_active and access.can_use_feature("studio"))


def _workflow_body(data: Any, record_id: Any) -> bytes:
    """The body of the door, from the literal config of the node. A key with
    no value stays out, so ``_write_input`` checks the keys of the verb."""
    body = {k: v for k, v in (("id", record_id), ("data", data)) if v is not None}
    return json.dumps(body).encode("utf-8")


def _workflow_result(out: _Outcome) -> dict[str, Any]:
    """What the node reads back. It holds ids and codes, and no record data,
    because the run row stores the output of each node."""
    outcome, reason = _outcome(out)
    return {"ok": _wrote(out), "outcome": outcome, "code": reason,
            "record_id": out.record_id, "deleted": out.deleted is not None}


async def _resolve_and_set(db: Any, data: Any, ref: UsesRef, out: _Outcome,
                           resolve: _ResolveValues | None) -> tuple[Any, list[str]]:
    """:func:`_merge_set`, with the values of the record read first (BRAIN-5d). A
    key that the action sets too is a clash before any read, also when its value
    in the record is empty."""
    merged, clash = _merge_set(data, out.set_values)
    if resolve is None or clash:
        return merged, clash
    merged, clash = _merge_set(await resolve(db, str(ref.object)), out.set_values)
    if ref.op == "update" and not merged:
        from gateway.routes.workflows.park import ParkRefused

        raise ParkRefused(NOTHING_TO_WRITE)
    return merged, clash


async def _bind_workflow_write(db: Any, package: _App, ref: UsesRef | None, out: _Outcome, *,
                               pid: str, action: str, data: Any, record_id: Any, expected_digest: str,
                               expected_version: int | None, resolve: _ResolveValues | None,
                               still_allowed: Callable[[Any], Awaitable[str | None]] | None,
                               ) -> Any:
    """The checks of :func:`run_workflow_write` between :func:`_check` and the
    write, on its session. Sets the refusal on *out*, and answers the data with
    the declared set merged in."""
    if out.refusal is None and (
            ref is None or (ref.source, ref.op) not in DELEGATED_EXECUTORS):
        out.refusal = SOURCE_NOT_OPEN
    if (out.refusal is None and still_allowed is not None
            and _running_version(package) != expected_version):
        out.refusal = WORKFLOW_NEW_VERSION
    # F10b-2a: merge the declared set of THIS manifest, as the park merged it,
    # before the digest and the write.
    if out.refusal is None and ref is not None:
        from gateway.routes.workflows.park import ParkRefused

        try:
            data, clash = await _resolve_and_set(db, data, ref, out, resolve)
        except ParkRefused as exc:
            out.fail = _refused(exc.reason, STORE_REFUSED, field=exc.field)
        else:
            if clash:
                out.fail = _set_conflict(clash)
    if out.refusal is None and out.fail is None and workflow_write_digest(
            package_id=pid, action=action, uses=str(out.uses),
            record_id=record_id, data=data) != str(expected_digest or ""):
        out.refusal = WORKFLOW_MISMATCH if resolve is None else WORKFLOW_VALUES_CHANGED
    # WFC-4a-2b-2: the engine never deletes, even for a park that an older
    # build approved. After the digest, so a changed manifest still reads as
    # write_mismatch.
    if out.refusal is None and out.fail is None and ref is not None \
            and ref.op == "delete":
        out.refusal = WORKFLOW_NO_DELETE
    if out.refusal is None and out.fail is None and still_allowed is not None:
        out.refusal = await still_allowed(db)
    return data


def _refused_field(out: _Outcome) -> str | None:
    """The key of the field that a refused write names, or None. Never a value."""
    detail = out.fail.error.detail if out.fail is not None else None
    errors = detail.get("fieldErrors") if isinstance(detail, dict) else None
    return str(errors[0]["field"]) if errors else None


async def run_workflow_write(*, organization_id: str, member: str, package_id: str,
                             action: str, data: Any, record_id: Any, run_id: str,
                             node_id: str, expected_digest: str,
                             decision_id: str, expected_version: int | None = None,
                             still_allowed: Callable[[Any], Awaitable[str | None]] | None = None,
                             resolve: _ResolveValues | None = None,
                             ) -> dict[str, Any]:
    """Run ONE object write of a workflow node, with no second card (B2c-2d).

    ⚠️ **The one internal path to the executor of a delegated write.** The
    caller is ``workflows.service._studio_writer`` only. It runs after the
    AUTO-7b parked decision of the workflow owner said yes, and that decision
    is the ONE approval of this write. So this path opens no card and spends
    no request. The HTTP route keeps its 403 ``no_person_present``.

    The caller binds the facts: *organization_id* is the org of the run row,
    *member* is the owner, the decider of *decision_id*, and
    *expected_digest* is the digest that the decision payload holds. None of
    them comes from node input. First the member must hold ``feature:studio``
    in the org now (fix round 1). Then, in ONE ``_tenant_session(org)``, it
    runs :func:`_check` as the member, the class check of
    :data:`DELEGATED_EXECUTORS`, the digest compare, :func:`_do_object_write`
    and ``record_app_audit_in``. A digest that differs is
    ``write_mismatch``, and nothing is written. The audit row names the run,
    the node, the decision and the approver. A failed audit rolls the write
    back. The record event of C3 goes out after the commit. It never raises an
    ``HTTPException``: the node fails on each answer that is not ``ok``.

    BRAIN-5b: the write of a record change passes *still_allowed*
    (``workflows.record_write.refusal_at_write``) and *expected_version*. Then
    the session first locks the package (``objects_store.lock_package``), so no
    publish comes between the checks and the write. A package with another
    version is ``new_app_version``. *still_allowed* runs last, in this same
    transaction, and its code refuses the write. The answer then names the
    field of a refusal in ``field``, never a value. A schedule run passes
    neither, so nothing changes for it.

    BRAIN-5d: *resolve* reads the values of the record again, in this same
    transaction. A digest that differs is then ``record_values_changed``.
    """
    org = str(organization_id or "").strip()
    out = _Outcome(action=action)
    if not org:
        return {"ok": False, "outcome": "refused", "code": WORKFLOW_NO_ORG}
    if not flags.studio_allowed(org):
        return {"ok": False, "outcome": "refused", "code": WORKFLOW_STUDIO_OFF}
    pid = _uuid_or_none(package_id)
    if pid is None or not _ACTION_ID.fullmatch(str(action or "")):
        return {"ok": False, "outcome": "not_found", "code": WORKFLOW_NO_PACKAGE}
    if not await _holds_studio(member, org):
        return {"ok": False, "outcome": "refused", "code": WORKFLOW_NO_FEATURE}
    ref: UsesRef | None = None
    with _writer_slot(org, True) as admitted:
        if not admitted:
            return {"ok": False, "outcome": "failed", "code": STORE_BUSY}
        try:
            async with _tenant_session(org) as db:
                if still_allowed is not None:
                    # BRAIN-5b: the one lock order, before any other read.
                    await objects_store.lock_package(db, pid)
                package, ref = await _check(db, member, pid, action, out, delegated=True)
                data = await _bind_workflow_write(
                    db, package, ref, out, pid=pid, action=action, data=data, record_id=record_id,
                    expected_digest=expected_digest, expected_version=expected_version,
                    resolve=resolve, still_allowed=still_allowed)
                if out.refusal is None and out.fail is None and ref is not None:
                    await _do_object_write(db, member, package, ref,
                                           _workflow_body(data, record_id), out,
                                           via=(WORKFLOW_RUN_VIA, str(run_id)))
                detail = {**_audit_detail(out), "via": WORKFLOW_VIA,
                          "run_id": _cap(str(run_id)), "node_id": _cap(str(node_id)),
                          "decision_id": _cap(str(decision_id)), "approver": _cap(member)}
                await record_app_audit_in(db, app_id=package.id, user_email=member,
                                          kind="action", detail=detail)
        except HTTPException:
            # The package is not the member's in this org. A 404 writes no row.
            return {"ok": False, "outcome": "not_found", "code": WORKFLOW_NO_PACKAGE}
        except objects_store.StoreBusy:
            # BRAIN-5b: the lock of the package waited too long. Nothing was written.
            return {"ok": False, "outcome": "failed", "code": STORE_BUSY}
        except Exception as exc:
            if resolve is None:
                raise
            # BRAIN-5d: the text of a database error can hold the values of the
            # record, and the runner stores it. So only the type goes on.
            _log.warning("studio.invoke.workflow_write_failed", error=type(exc).__name__)
            return {"ok": False, "outcome": "failed", "code": WORKFLOW_WRITE_FAILED}
    # C3: after the commit of the write, so no event names a rolled back change.
    await _emit_record_event(out, org)
    result = _workflow_result(out)
    if still_allowed is not None and (field := _refused_field(out)):
        result["field"] = field
    if out.missing and ref is not None and ref.op == "update":
        # WFC-4a-2b-2: the record went after the park. Nothing was written,
        # and the run names the same code as a park that found it gone.
        from gateway.routes.workflows.park import RECORD_GONE

        result["code"] = RECORD_GONE
    return result


# ── A run with no viewer (B6a) ────────────────────────────────────────────


#: The ``via`` of the audit row of a run with no viewer (B6a).
RUN_AS_VIA = "run_as"
#: The executors of a run with no viewer: the object ``get`` and ``list``. A
#: run with no viewer only reads, so no write and no door op is here.
RUN_AS_EXECUTORS: frozenset[tuple[str, str | None]] = frozenset(
    {("object", "get"), ("object", "list")})
#: The codes of a run with no viewer that names nothing or runs nothing.
RUN_AS_NO_ORG = "no_org"
RUN_AS_OFF = "studio_off"
RUN_AS_NOT_FOUND = "not_found"
#: The install names no member, so no run with no viewer runs. It fails closed.
RUN_AS_NONE = "no_run_as"
#: The member left the org, lost ``feature:studio``, or does not see the
#: install now.
RUN_AS_LOST = "run_as_lost"
#: The member of the install changed during the run.
RUN_AS_CHANGED = "run_as_changed"
#: WS-STU B6c-2 (D248.3). Another person named the member, and the member
#: has not consented, or withdrew the consent. It fails closed.
RUN_AS_UNCONSENTED = "run_as_unconsented"
#: A class B or C action. A run with no viewer reads only.
RUN_AS_READS_ONLY = "reads_only"


def run_as_actor(package_id: str) -> str:
    """The ``user_email`` of the audit row of a run with no viewer: the
    package, never a person (``ai_studio.md`` §19.2). The member is in the
    ``detail`` of the row."""
    return f"system:package:{package_id}"


async def may_run_as(member: str, org: str) -> bool:
    """True when *member* may be the member of a run with no viewer in *org*
    now (B6a).

    The member holds ``feature:studio`` in the org (:func:`_holds_studio`),
    and is an ACTIVE member of the org (``acb_auth.access.is_active_member``).
    The route that names the member and the run both call this, so one rule
    decides. Each read opens its own session, so the caller holds none. It
    fails closed: a read that fails answers False."""
    if not member or not org:
        return False
    if not await _holds_studio(member, org):
        return False
    from acb_auth.access import is_active_member

    try:
        return await is_active_member(member, org)
    except Exception as exc:
        _log.warning("studio.invoke.run_as_member_failed", error=type(exc).__name__)
        return False


def _run_as_body(body: Any) -> bytes | None:
    """The body of the read as the executors read it. None is an empty body.
    A value that is not plain JSON gives None, and the run refuses it."""
    if body is None:
        return b""
    try:
        return json.dumps(body, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        return None


async def _run_as_session(db: Any, *, member: str, install_id: str, action: str,
                          raw: bytes | None, out: _Outcome, org: str) -> None:
    """The checks and the read of one run with no viewer, in the session *db*
    (B6a). It sets the fields of *out* that it decides, and writes nothing.
    *org* is the org of the run, for the gate of I1a."""
    again = await host_store.read_run_as(db, install_id=install_id)
    if again is None or again.run_as != member:
        out.refusal = RUN_AS_CHANGED
        return
    if not again.consented:
        # B6c-2: the member withdrew the consent during the run.
        out.refusal = RUN_AS_UNCONSENTED
        return
    row = await _resolve.install_seen_by(db, viewer=member, install_id=install_id)
    # The pinned version of THIS install, never the draft of the owner.
    app = None if row is None else _viewer.installed([row], row.app_id)
    if app is None:
        out.refusal = RUN_AS_LOST
        return
    out.version = app.version
    unmet = await _needs_connection(db, member, app.manifest, action, org=org, install=app)
    if unmet is not None:
        # I1a: the connections of the run_as member, never of a caller.
        out.unmet = unmet
        out.refusal = NEEDS_CONNECTION
        return
    entry = _declared(app.manifest, action)
    ref = None if entry is None else parse_uses(entry.get("uses"))
    if entry is None or ref is None:
        out.refusal = NOT_DECLARED
        return
    out.uses = str(entry["uses"])
    if ref.source != "object":
        # A door op, a workflow or an integration: no run with no viewer
        # reaches another source.
        out.refusal = SOURCE_NOT_OPEN
        return
    out.cls = OBJECT_OP_CLASSES.get(str(ref.op))
    if out.cls in ("B", "C"):
        out.refusal = RUN_AS_READS_ONLY
    elif out.cls != "A" or (ref.source, ref.op) not in RUN_AS_EXECUTORS:
        out.refusal = SOURCE_NOT_OPEN
    elif raw is None:
        out.invalid = True
    else:
        run = _run_object_list if ref.op == "list" else _run_object_get
        # C8a: the row rules and the hidden keys of the run_as member bind the
        # read. The viewer is that member, from the install row, never a caller.
        # REL-R1: the result of a run carries no names, so no names read runs.
        # SHARE-1a: the roles come from the map of THIS install, behind the flag.
        try:
            await run(db, app, ref, raw, out, _row_viewer(member, app, org), names=False)
        except AccessChanged:
            out.fail = _access_changed()


def _run_as_detail(out: _Outcome, *, member: str | None, install_id: str,
                   run_id: Any) -> dict[str, Any]:
    """The audit row of a run with no viewer. It holds no record data."""
    return {**_audit_detail(out), "via": RUN_AS_VIA, "run_as": _cap(member),
            "install_id": install_id, "run_id": _cap(str(run_id)), "version": out.version}


def _run_as_result(out: _Outcome) -> dict[str, Any]:
    """What the caller of a run with no viewer reads back: the outcome, the
    code and the page or the record of a read that ran."""
    outcome, reason = _outcome(out)
    result: dict[str, Any] | None = None
    if outcome == "ran" and out.page is not None:
        result = dataclasses.asdict(out.page)
    elif outcome == "ran" and out.record is not None:
        result = {"record": dataclasses.asdict(out.record)}
    return {"ok": result is not None, "outcome": outcome, "code": reason, "result": result}


def _run_as_named_nothing(code: str, outcome: str = "refused") -> dict[str, Any]:
    return {"ok": False, "outcome": outcome, "code": code, "result": None}


async def run_as_read(*, organization_id: str, install_id: str, action: str, body: Any,
                      run_id: str) -> dict[str, Any]:
    """Run ONE read of the install *install_id* as the member that it names
    (B6a). See "A run with no viewer" in the module docstring for the order.

    The caller binds the facts: *organization_id* is the org of the run, and
    *install_id*, *action* and *run_id* come from the run. None of them is
    request input, and no member comes from the caller: the install names it.
    *body* is the input of the read: ``{"id": ...}`` for a get, and the list
    input for a list. The run writes nothing but its audit row. It never
    raises an ``HTTPException``: each answer that is not ``ok`` stops the
    run."""
    org = str(organization_id or "").strip()
    if not org:
        return _run_as_named_nothing(RUN_AS_NO_ORG)
    if not (flags.studio_allowed(org) and package_host_allowed(org)):
        return _run_as_named_nothing(RUN_AS_OFF)
    iid = _uuid_or_none(str(install_id or ""))
    if iid is None or not _ACTION_ID.fullmatch(str(action or "")):
        return _run_as_named_nothing(RUN_AS_NOT_FOUND, "not_found")
    out = _Outcome(action=str(action))
    raw = _run_as_body(body)
    with no_person_scope():
        async with _tenant_session(org) as db:
            first = await host_store.read_run_as(db, install_id=iid)
        if first is None:
            # No install of this org has the id. The answer names nothing,
            # and no row is written.
            return _run_as_named_nothing(RUN_AS_NOT_FOUND, "not_found")
        member = first.run_as
        if member is None:
            out.refusal = RUN_AS_NONE
        elif not first.consented:
            # B6c-2 (D248.3): another person named the member, who has not
            # consented. A member who named self has the stamp.
            out.refusal = RUN_AS_UNCONSENTED
        elif not await may_run_as(member, org):
            out.refusal = RUN_AS_LOST
        if out.refusal is not None:
            async with _tenant_session(org) as db:
                await record_app_audit_in(
                    db, app_id=first.app_id, user_email=run_as_actor(first.app_id),
                    kind="action", detail=_run_as_detail(
                        out, member=member, install_id=iid, run_id=run_id))
            return _run_as_result(out)
        with _reader_slot(org, True) as admitted:
            if not admitted:
                # No session was opened, so no audit row is written.
                return _run_as_named_nothing(STORE_BUSY, "failed")
            async with _tenant_session(org) as db:
                await _run_as_session(db, member=member, install_id=iid, action=str(action),
                                      raw=raw, out=out, org=org)
                await record_app_audit_in(
                    db, app_id=first.app_id, user_email=run_as_actor(first.app_id),
                    kind="action", app_version=out.version, detail=_run_as_detail(
                        out, member=member, install_id=iid, run_id=run_id))
    return _run_as_result(out)


def _mode(first: UsesRef | None, direct: bool, delegated: bool,
          request_id: str | None, preview: bool = False) -> str:
    """How the door runs the action of the first check: ``read``,
    ``preview``, ``direct``, ``ask``, ``spend`` or ``none``. A *preview*
    write runs and rolls back (G4), and wins over each other mode. A write
    runs at once for a direct call (B2c-1). Each other write is delegated
    (B2c-2a): with no *request_id* it asks, and with one it spends. A render
    (D13c) is ``render`` for a direct call, and ``preview`` in a preview,
    which runs nothing and answers a simulated result. BRAIN-3: a delegated
    render asks or spends too, after ``_check`` opened it."""
    if first is not None and first.source == "logic":
        # B4a: a direct call or a preview runs. No other call gets here.
        return "preview" if preview else "direct" if direct else "none"
    if first is not None and first.source == "object" and first.op == RENDER_OP:
        # D13c: a direct call or a preview. BRAIN-3: or a delegated call.
        asks = "none" if not delegated else "ask" if request_id is None else "spend"
        return "preview" if preview else RENDER_MODE if direct else asks
    if first is None or (first.source, first.op) not in DIRECT_EXECUTORS:
        return "read"
    if preview:
        return "preview"
    if direct:
        return "direct"
    if delegated:
        return "ask" if request_id is None else "spend"
    return "none"


def _request_id(request: Request) -> str | None:
    """The ``request_id`` of the query, or None. It names a request, never an
    org or a member: the spend finds only a request of the session's member,
    in the session's org, under the binding of this package."""
    found = request.query_params.get("request_id")
    return None if found is None else str(found)


def _asks(request: Request) -> bool:
    """True when the query holds the ask marker ``ask=1`` exactly (fix round
    1). Any other value is no ask."""
    key, value = ASK_MARKER
    return request.query_params.get(key) == value


def _previews(request: Request) -> bool:
    """True when the query holds the preview marker ``preview=1`` (G4). No
    key is False. Any other value is 422 ``bad_preview``, because a client
    that means a preview must never get a live write."""
    key, value = PREVIEW_MARKER
    found = request.query_params.get(key)
    if found is None:
        return False
    if found != value:
        raise HTTPException(status_code=422, detail={
            "code": BAD_PREVIEW, "message": BAD_PREVIEW_TEXT})
    return True


def _not_admitted(out: _Outcome, writer_busy: bool, reader_busy: bool) -> bool:
    """True when the call wanted a slot and got none: 503 ``store_busy``. No
    session was opened, so no audit row can be written."""
    if writer_busy:
        out.fail, out.audited = _busy(), True
    elif reader_busy:
        out.fail, out.audited = _busy(READ_BUSY_MESSAGE), True
    return writer_busy or reader_busy


def _held_door_op(ref: UsesRef, out: _Outcome, uses: str | None, cls: str | None,
                  door: DoorOp | None) -> DoorOp | None:
    """*door* when the second check finds the door op *uses* of the first
    check, else None (B2b-2b). The same ``uses`` has the same class, so
    *cls*, which the catalog gave outside the session, holds again. A
    manifest that changed during the read to name another action gets
    ``source_not_open``, and nothing runs."""
    if ref.source != "manifest" or out.uses != uses:
        out.refusal = SOURCE_NOT_OPEN
        return None
    out.cls = cls
    return door


async def _run_door_op(request: Request, door: DoorOp, raw: bytes, out: _Outcome) -> None:
    """Build the call of *door* from the body *raw*, and run it as the caller
    (B2b-2b). The caller holds no session. A body that ``build_call`` cannot
    use is 422 ``bad_args`` with the key. A 4xx of the app passes unchanged,
    and a 5xx is 503 ``app_unavailable``."""
    try:
        call, lowered = door_op.call_of(door, raw)
    except door_op.BadArgs as exc:
        out.fail = _Fail("refused", BAD_ARGS, HTTPException(status_code=422, detail={
            "code": BAD_ARGS, "message": BAD_ARGS_TEXT, "field": exc.field}))
        return
    answer = await door_op.run(request, call, lowered, door_op.size_of(door, call))
    out.door_status = answer.status
    if answer.reply is not None:
        out.door_reply = answer.reply
    elif answer.unavailable:
        headers = {"Retry-After": answer.retry_after} if answer.retry_after else None
        out.fail = _Fail("failed", APP_UNAVAILABLE, HTTPException(status_code=503, detail={
            "code": APP_UNAVAILABLE, "message": APP_DOWN}, headers=headers))
    else:
        out.door_result = {"result": answer.result, "truncated": answer.truncated}
        if answer.page_size_fits is not None:
            out.door_result["page_size_fits"] = answer.page_size_fits


#: I11a. The codes of a live read that failed, with their status and one
#: sentence. None of them holds a url, a header or the text of an error.
LIVE_FAILED = "The server of this action did not answer, so try the preview again later."
LIVE_TOOL_ERROR = "The tool answered with an error, so check the input and preview it again."
LIVE_CACHE_DOWN = "The live preview is not available now, so try the preview again later."
LIVE_LIMITED = "mcp_rate_limited"
LIVE_LIMITED_TEXT = "This live preview ran too often in a short time, so wait and preview it again."
#: I11a. The code of the audit row of an MCP action whose manifest does not
#: name ``mcp:<server>`` in its ``connections``.
LIVE_NOT_DECLARED = "connection_not_declared"


async def _held_live_read(db: Any, member: str, package: _App, ref: UsesRef, out: _Outcome,
                          uses: str | None, cls: str | None, org: str,
                          may_use: Any = None) -> bool:
    """True when the second check still opens the live read of *uses* (I11a).

    The session is the session of the second check, so the read of the
    connections binds the org of the session. The same ``uses`` has the same
    catalog label *cls*, and the live read checks the class again on a fresh
    list. These refuse with :data:`SOURCE_NOT_OPEN`: another ``uses``, a
    viewer, the switch off, and a manifest whose ``connections`` does not
    name ``mcp:<server>``. Each need that :func:`_live_unmet` finds unmet
    refuses with :data:`NEEDS_CONNECTION` and names its provider and ``as``,
    also with the I1a gate off. *may_use* is the ``has_permission`` of the
    session member (WS-STU I9c)."""
    if (ref.source != "mcp" or out.uses != uses or out.viewer
            or not isinstance(package, packages_store.Package) or not live_preview_on(org)):
        out.refusal = SOURCE_NOT_OPEN
        return False
    out.cls = cls
    names = _resolve.connection_names(package.manifest)
    if not names or f"mcp:{ref.server}" not in names:
        out.refusal, out.live_note = SOURCE_NOT_OPEN, LIVE_NOT_DECLARED
        return False
    met = await _resolve.met_connections(db, viewer=member)
    unmet = _live_unmet(package.manifest, met, org=org, may_use=may_use)
    if unmet is not None:
        out.refusal, out.unmet = NEEDS_CONNECTION, _Unmet(*unmet)
        return False
    return True


#: The providers of a connection of the company. No member holds an account.
_COMPANY_ONLY = ("mcp:", "api:")


def _no_mcp_member(met: Any) -> _resolve.Met:
    """*met* with no member row of an MCP server, because I9 opens no member
    account for one. So an ``mcp:`` need with ``as: member`` is never met.
    CONN-3: an "Add API" connection (``api:``) has no member account either."""
    rows = met.member
    if isinstance(rows, Mapping):
        rows = {k: v for k, v in rows.items() if not str(k).startswith(_COMPANY_ONLY)}
    else:
        rows = frozenset(n for n in rows if not str(n).startswith(_COMPANY_ONLY))
    return _resolve.Met(org=met.org, member=rows)


def _live_unmet(manifest: Any, met: Any, *, org: str | None = None,
                may_use: Any = None) -> tuple[str | None, str | None, str] | None:
    """The first unmet connection need of the draft *manifest* in a live
    preview, as ``(provider, as, reason)``, or None (I11a after I9a and I9b-1).

    The one rule ``resolve.first_unmet_need``, called as
    :func:`_needs_connection` calls it for a preview of each other source: a
    draft is no install, so ``org_approved`` is False, and an ``org`` need is
    ``org_approval`` for each other member.

    WS-STU I9c, the owner decision of 2026-12-06 (option 1 of the I11a
    question): the owner of the draft (the only member who reaches here,
    :func:`_check`) counts a connected org row of ``mcp:<server>`` with an
    id. That holds only with the grant ``integrations:use:mcp-<server>``
    (*may_use*) and while ``STUDIO_LIVE_PREVIEW_ORGS`` holds *org*
    (``resolve.preview_owner_names``). No such row gives ``missing``. An
    ``mcp:`` need with ``as: member`` is ``missing``, whatever ``met.member``
    holds, because I9 opens no member account for an MCP server."""
    no_mcp_member = _no_mcp_member(met)
    # I9b-1: the reason travels too, so the 409 of a live read says
    # "org_approval" and its sentence for an org need of a draft, as the door
    # does (the merge with I11a, task 3169 delta verify).
    return _resolve.first_unmet_need(
        manifest, no_mcp_member, False,
        preview_owner=_resolve.preview_owner_names(org, manifest, may_use))


def _live_args(raw: bytes) -> dict[str, Any] | None:
    """The arguments of a live read: a JSON object, or ``{}`` for no body."""
    return {} if not raw else _json_object(raw)


async def _run_live_read(org: str, member: str, ref: UsesRef, raw: bytes, out: _Outcome,
                         may_use: Any = None, pin: mcp_tools.ReadPin | None = None) -> None:
    """The live read of the class A MCP tool *ref* in a preview (I11a), or of
    an installed app (CONN-1), which gives the *pin* of its approved account.

    The caller holds no session. ``mcp_tools.call_read_tool`` decides the
    rest, and it is the one path of the door that calls a tool. A refusal of
    it is :data:`SOURCE_NOT_OPEN` (the answer before I11a), and a failed
    server or an error of the tool is a 502 with a code, never data. A read
    over a limit is 429 ``mcp_rate_limited`` with ``Retry-After``.
    *may_use* is the ``has_permission`` of the session member. With none,
    the read fails closed (``grant_denied``)."""
    args = _live_args(raw)
    if args is None:
        out.fail = _Fail("refused", BAD_ARGS, HTTPException(status_code=422, detail={
            "code": BAD_ARGS, "message": BAD_ARGS_TEXT, "field": None}))
        return
    try:
        read = await mcp_tools.call_read_tool(
            org, member, str(ref.server), str(ref.tool), args,
            may_use=may_use if callable(may_use) else (lambda _p: False),
            **({} if pin is None else {"pin": pin}))
    except mcp_tools.LiveLimited as limited:
        out.live_note = LIVE_LIMITED
        busy = (LIVE_LIMITED_TEXT if pin is None
                else connection_read.busy_text(ref.server, limited.retry_after))
        out.fail = _Fail("refused", LIVE_LIMITED, HTTPException(
            status_code=429, detail={"code": LIVE_LIMITED, "message": busy},
            headers={"Retry-After": str(limited.retry_after)}))
        return
    except mcp_tools.LiveRefused as refused:
        out.live_note = refused.reason
        if refused.reason == mcp_tools.LIVE_BAD_INPUT:
            out.fail = _Fail("refused", BAD_ARGS, HTTPException(status_code=422, detail={
                "code": BAD_ARGS, "message": BAD_ARGS_TEXT, "field": None}))
        elif pin is None:
            out.refusal = SOURCE_NOT_OPEN
        elif refused.reason == mcp_tools.LIVE_CHANGED:
            # The approved account went away between the check and the call.
            _account_unmet(out, f"mcp:{ref.server}", changed=True)
        elif refused.reason == mcp_tools.LIVE_NO_SERVER:
            # The server does not answer: the PC of a link connector is off, or its
            # state could not be read. No approval changed, so the member reads
            # "try again later". A server that is gone gets the 409 of the check
            # at the next try.
            code = f"mcp_{refused.reason}"
            out.fail = _Fail("failed", code, HTTPException(status_code=503, detail={
                "code": code, "message": connection_read.fault_text(refused.reason, ref.server)}))
        else:
            out.refusal = connection_read.CONNECTION_NOT_OPEN
        return
    except mcp_tools.ListFailed as failed:
        code = f"mcp_{failed.reason}"
        out.live_note = failed.reason
        if failed.reason == mcp_tools.REASON_CACHE:
            text = (LIVE_CACHE_DOWN if pin is None
                    else connection_read.fault_text(failed.reason, ref.server))
            error = HTTPException(status_code=503, detail={"code": code, "message": text})
        elif pin is not None:
            error = HTTPException(status_code=502, detail={
                "code": code, "message": connection_read.fault_text(failed.reason, ref.server)})
        else:
            text = LIVE_TOOL_ERROR if failed.reason == mcp_tools.REASON_TOOL_ERROR else LIVE_FAILED
            error = HTTPException(status_code=502, detail={"code": code, "message": text})
        out.fail = _Fail("failed", code, error)
        return
    out.live_note = "cached" if read.cached else "called"
    # The fresh list of the read gave the class, so the audit row names it now.
    out.cls = "A"
    out.live_result = {
        **({"preview": True} if pin is None else {}),
        "result": read.result,
        "truncated": read.truncated,
        "live_from": {"server": read.server, "fetched_at": datetime.fromtimestamp(
            read.fetched_at, UTC).isoformat()},
    }


async def _run_live(request: Request, user: UserContext, pid: str, action: str,
                    out: _Outcome) -> None:
    """Read the body, check again, then run the live read (I11a). It runs
    only while ``STUDIO_LIVE_PREVIEW_ORGS`` holds the org. It has the shape
    of :func:`_run_executor`. No session is open during the body read, and
    the second check runs in a new session. That session closes before the
    server is called, so the door holds no pool connection while the server
    answers. A viewer never comes here (``refusal_for``), so the call takes
    no reader slot. A signed outside agent gets ``source_not_open`` before
    the body read, as a door op refuses it. The grant of the member is the
    ``has_permission`` of the session (``acb_auth``), the seam of the run."""
    member = str(user.email)
    org = str(user.organization_id or "")
    first_uses, first_cls = out.uses, out.cls
    if user.agent is not None or getattr(user, "is_agent", False):
        out.refusal = SOURCE_NOT_OPEN
        return
    raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    async with _tenant_session() as db:
        package, ref = await _check(db, member, pid, action, out, preview=True, org=org,
                                    may_use=user.has_permission)
        if out.refusal is not None or ref is None:
            return
        if not await _held_live_read(db, member, package, ref, out, first_uses, first_cls, org,
                                     user.has_permission):
            return
    await _run_live_read(org, member, ref, raw, out, user.has_permission)


def _api_open(ref: UsesRef, org: str | None) -> bool:
    """CONN-3. True when *ref* reads an "Add API" connection for *org*: both
    flags hold the org, and no tool of a workflow has the same id. The flags
    come first, so a dark org reads no registry. A name that a tool holds means
    the tool, so a clash closes the read of the API."""
    return (ref.api is not None and api_reads_on(org)
            and not actions.is_workflow_tool(f"integration:{ref.api}.{ref.op}"))


async def _run_api_read(user: UserContext, ref: UsesRef, raw: bytes, out: _Outcome,
                        pin: mcp_tools.ReadPin, app: str) -> None:
    """The read of one operation of an "Add API" connection for a published app
    (CONN-3). It is the sibling of :func:`_run_live_read`.

    The caller holds no session. ``api_connections.read_for`` is the ONE seam:
    it checks the grant, the class, the limits, the arguments, the *pin* and the
    host, and it sends the request. This function copies no step of it. *app* is
    the id of the app, and the seam counts its daily share (CONN-3b). Each
    refusal goes through the closed table of ``connection_read.api_refusal``,
    because the detail of one can hold the words of the API."""
    from gateway.routes import api_connections

    args = _live_args(raw)
    if args is None:
        out.fail = _bad_read_args()
        return
    provider = str(ref.connection)
    try:
        read = await api_connections.read_for(
            user, str(ref.api), api_connections.chat_body(ref.op, args, False), pin=pin,
            app=app)
    except HTTPException as refused:
        out.live_note = connection_read.api_note(refused.detail)
        if out.live_note == connection_read.ACCOUNT_CHANGED:
            # The approved account went away between the check and the request.
            _account_unmet(out, provider, changed=True)
            return
        said = connection_read.api_refusal(
            refused.detail, ref.api, ref.op, (refused.headers or {}).get("Retry-After"))
        if said.code == connection_read.CONNECTION_NOT_OPEN:
            out.refusal = said.code
        elif said.code == connection_read.API_BAD_ARGS:
            out.fail = _bad_read_args()
        else:
            out.fail = _Fail("refused" if said.status in (409, 429) else "failed", said.code,
                             HTTPException(
                status_code=said.status, detail={"code": said.code, "message": said.text},
                headers=(None if said.retry_after is None
                         else {"Retry-After": str(said.retry_after)})))
        return
    out.live_note, out.cls = "called", "A"
    out.live_result = {
        "result": read["data"], "truncated": False,
        "live_from": {"server": provider, "fetched_at": datetime.now(UTC).isoformat()}}


def _bad_read_args() -> _Fail:
    """The 422 of arguments that the seam of an API refused (CONN-3)."""
    return _Fail("refused", BAD_ARGS, HTTPException(status_code=422, detail={
        "code": BAD_ARGS, "message": BAD_ARGS_TEXT, "field": None}))


def _account_unmet(out: _Outcome, provider: str, *, changed: bool) -> None:
    """CONN-1. The 409 of an org account that no admin approved for this
    version, or that is not the approved one now (*changed*)."""
    out.refusal = NEEDS_CONNECTION
    out.unmet = _Unmet(provider, "org", _resolve.REASON_ORG_APPROVAL,
                       connection_read.account_text(provider, changed))


async def _held_connection_read(db: Any, member: str, package: _App, ref: UsesRef, out: _Outcome,
                                uses: str | None, org: str) -> mcp_tools.ReadPin | None:
    """The approved account of the connection read *ref*, or None with the
    refusal in *out* (CONN-1). *db* is the session of the second check.

    It asks the approval of the account at EACH call, whatever
    ``STUDIO_CONNECTION_GATE_ORGS`` says: ``resolve.install_org_approval`` of
    the approved ORG install, then ``resolve.first_unmet_need``, the one rule.
    A private, a group, an auto and a pending install hold no approval, and
    neither does another version. The owner reads through the org install of
    the live version (:func:`_owner_install`). Each other need of the manifest
    must be met too. The pin goes to the read, which finds the server by name
    and compares the account."""
    provider = ref.connection
    if (provider is None or out.uses != uses or not connection_reads_on(org)
            or (ref.source != "mcp" and not _api_open(ref, org))):
        out.refusal = SOURCE_NOT_OPEN
        return None
    names = _resolve.connection_names(package.manifest)
    if not names or provider not in names:
        out.refusal = connection_read.CONNECTION_NOT_OPEN
        out.live_note = connection_read.NOT_DECLARED_NOTE
        return None
    install = (package if isinstance(package, _viewer.InstalledApp)
               else await _owner_install(db, member, package, org))
    pins: Any = False
    if install is not None:
        pins = await _resolve.install_org_approval(
            db, scope_kind=install.scope_kind, review_status=install.review_status,
            app_id=str(install.id), version=install.version)
    met = _no_mcp_member(await _resolve.met_connections(db, viewer=member))
    unmet = _resolve.first_unmet_need(package.manifest, met, pins)
    held = pins if isinstance(pins, Mapping) else {}
    if unmet is not None:
        out.refusal, out.unmet = NEEDS_CONNECTION, _Unmet(*unmet)
        if unmet[0] is not None and unmet[2] == _resolve.REASON_ORG_APPROVAL:
            changed = unmet[0] in held
            _account_unmet(out, unmet[0], changed=changed)
            out.live_note = connection_read.ACCOUNT_CHANGED if changed else None
        return None
    pin = held.get(provider)
    if pin is None:
        _account_unmet(out, provider, changed=False)
        return None
    return mcp_tools.ReadPin(str(pin.connection_id), str(pin.consent_id))


async def _run_connection_read(request: Request, user: UserContext, pid: str, action: str,
                               out: _Outcome, direct: bool) -> None:
    """Read the body, check again, then read from the connection (CONN-1). It
    has the shape of :func:`_run_live`: no session is open during the body read
    and none during the network call. Only a person at a screen comes past the
    first line. A viewer takes a reader slot for the second check, as each read
    of a viewer does (J2a). ``call_read_tool`` holds the limits of the call.

    The class is not taken from the catalog. The catalog keeps a list for days,
    so its class can be old, and the read refuses a tool that is not class A in
    a fresh list. So the audit row of a refused read holds no class. CONN-3: a
    read of an "Add API" connection takes the same path to its own seam."""
    member, org = str(user.email), str(user.organization_id or "")
    first_uses = out.uses
    ref = parse_uses(str(out.uses or ""))
    if out.refusal is not None or out.fail is not None:
        return  # the first check, a click or a form view refused the call
    if ref is None or not connection_read.is_person(user, direct):
        out.refusal = SOURCE_NOT_OPEN
        return
    out.refusal = refusal_for(ref, "A", direct, viewer=out.viewer, connection=True)
    if out.refusal is not None:
        return
    raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    reads = out.viewer
    with _reader_slot(org, reads) as admitted:
        if _not_admitted(out, False, reads and not admitted):
            return
        async with _tenant_session() as db:
            package, ref = await _check(db, member, pid, action, out, direct, org=org,
                                        may_use=user.has_permission)
            if out.refusal is not None or ref is None:
                return
            pin = await _held_connection_read(db, member, package, ref, out, first_uses, org)
    if pin is None:
        return
    if ref.source == "mcp":
        await _run_live_read(org, member, ref, raw, out, user.has_permission, pin)
    else:
        await _run_api_read(user, ref, raw, out, pin, str(package.id))


async def _run_viewer_write(db: Any, member: str, package: _App, ref: UsesRef, raw: bytes,
                            out: _Outcome, org: str, *, mode: str, request_id: str | None,
                            open_: bool) -> None:
    """A write that the second check left to a viewer (SHARE-1a). *open_* is True
    for a direct write with a writer slot, and the check passed it only when a
    role of the viewer writes the object. SHARE-1c-1: an ask and a spend passed the
    same check, and they run as those of the owner, with the roles. A preview of a
    viewer stops here (J2a), whatever the class says."""
    if open_:
        await _run_object_write(db, member, package, ref, raw, out, org)
    elif mode == "ask":
        await _run_ask(db, org, member, package, ref, raw, out)
    elif mode == "spend" and request_id is not None:
        await _run_spend(db, org, member, package, ref, request_id, out)
    else:
        out.refusal = READ_ONLY


async def _run_read(db: Any, member: str, package: _App, ref: UsesRef, raw: bytes,
                    out: _Outcome, org: str) -> None:
    """One read of an object. SHARE-1a: the grants of the newest publish that
    differ from the installed ones give a viewer 409 ``app_changed``. The error
    comes from a check of the store and not from a statement, so the session
    stays usable. BRAIN-2b: a sum on a declared list runs the aggregate with
    the SAME viewer, so the roles of the install bind the sum too."""
    out.summed_list = _wants_sums(ref, raw, out)
    run = _run_object_aggregate if out.summed_list else _READS[str(ref.op)]
    try:
        await run(db, package, ref, raw, out, _row_viewer(member, package, org, out.surface))
    except AccessChanged:
        out.fail = _access_changed()


def _stop_outside(user: UserContext, ref: UsesRef | None, out: _Outcome) -> None:
    """SHARE-1c-1. An outside agent of a member who does not own the app writes no record
    of it, so the check that opened the write, or named the approval, says ``read_only``.
    It asks for no card and it spends none."""
    if (out.viewer and user.agent is not None and ref is not None
            and (ref.source, ref.op) in DELEGATED_EXECUTORS
            and out.refusal in (None, APPROVAL_REQUIRED)):
        out.refusal = READ_ONLY


def _wants_reader_slot(mode: str, viewer: bool, first_export: str | None) -> bool:
    """J2a: a read of a viewer takes a reader slot, and so does a door op of a viewer
    (B2b-2b). A read of the owner takes none. BRAIN-9a: a read of another app takes one
    for the owner too. SHARE-1c-1: the ask of a viewer takes one."""
    if mode == "ask":
        return viewer
    return mode in ("read", DOOR_OP_MODE) and (viewer or first_export is not None)


async def _hold_package(db: Any, pid: str, mode: str, out: _Outcome) -> bool:
    """SHARE-1c-1. Take the locks of the write before the second check of a spend of a
    viewer, in the one lock order (``lock_package``). A publish takes the same org lock, so
    none comes between the check and the write. ⚠️ ``set_role_map`` takes the lock of the
    installs, and a change of a group takes none. So a role that goes after the second check
    does not stop this one write, as for a direct write. A busy store gives 503, and the
    request stays approved. Each other call takes no lock here."""
    if mode != "spend" or not out.viewer:
        return True
    try:
        await objects_store.lock_package(db, pid)
    except objects_store.StoreBusy:
        out.fail = _busy()
        return False
    return True


def _export_refusal(user: UserContext, ref: UsesRef | None) -> str | None:
    """BRAIN-9a. The refusal of a caller that is not a person at a screen, before
    the body read. An outside agent and an agent run read no export of another
    app, and a run with no person present does not either. A run that an agent
    started for the member, and a sandbox call, are agents too (the pattern of
    ``packages._acting_agent``). Each other source: None."""
    if ref is None or ref.source != APP_EXPORT:
        return None
    if (user.agent is not None or getattr(user, "is_agent", False)
            or getattr(user, "run_agent", None) or getattr(user, "sandbox", None) is not None):
        return OUTSIDE_AGENT
    return SOURCE_NOT_OPEN if no_person_present() else None


async def _run_export(db: Any, member: str, ref: UsesRef, raw: bytes, out: _Outcome,
                      org: str) -> None:
    """BRAIN-9a. Read the export *ref* of another app as *member* (``app_exports.py``).

    The checks of the body come first, so they say nothing about the other app.
    Then each miss is the one 404 of the door. An app that waits for a
    connection of the member runs none of its own actions, so it gives no
    export too (:func:`_needs_connection`)."""
    listing = ref.op == "list"
    rid, body = None, {}
    if listing:
        try:
            body = _list_input(raw)
            app_exports.check_list(body)
        except studio_query.QueryError as exc:
            out.query_error = exc
            return
    else:
        rid = _record_id(raw)
        if rid is None or _uuid_or_none(rid) is None:
            out.invalid = True
            return
    out.missing = True
    export = await app_exports.reach(db, member=member, org=org, package_id=str(ref.package),
                                     object_name=str(ref.object))
    if export is None or await _needs_connection(
            db, member, dict(export.manifest), "", org=org, install=export.install) is not None:
        return
    out.from_version = export.version
    try:
        found = (await app_exports.list_page(db, export, body) if rid is None
                 else await app_exports.get(db, export, rid))
    except studio_query.QueryError as exc:
        out.missing, out.query_error = False, exc
        return
    if found is not None:
        out.missing = False
        out.export_result = found if listing else {"record": found}


async def _run_executor(request: Request, user: UserContext, pid: str, action: str,
                        out: _Outcome, direct: bool, delegated: bool, mode: str,
                        request_id: str | None, preview: bool = False,
                        door: DoorOp | None = None) -> None:
    """Read the body, check again, then run the executor. No session is
    open during the read, so a slow client holds no pool connection. The read
    can last as long as the client wants, so the first check proves nothing
    after it. The check and the executor share one session.

    A direct write takes its writer slot BEFORE the session (B2c-1), and the
    same session holds the write and its audit row. A spend does the same, and
    it reads no byte of the body (B2c-2a). An ask opens its card in the
    session of the check. SHARE-1c-1: a viewer asks and spends here too, and a spend
    of a viewer takes the locks of the write before the check. A preview write takes a slot too, because it runs
    the write and holds the org lock until its SAVEPOINT rolls back (G4).

    A door op (B2b-2b, *door*) closes the session of the second check first,
    and then runs the call. So the door holds no connection while the app
    runs. The second check must find the same door op, or nothing runs."""
    member = str(user.email)
    org = str(user.organization_id or "")
    # B2b-2b: the door op of the first check. The catalog gave its class
    # outside the session, and the second check clears it.
    first_uses, first_cls = out.uses, out.cls
    # BRAIN-9a: the app that the first check named. Only invoke_action refuses an
    # agent, so an export that appears at the second check never runs.
    first_export = out.from_app
    if mode == "spend":
        # The door runs the STORED call, so the body of a resend is not read.
        raw: bytes | None = b""
    else:
        raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    wants = mode in ("direct", "spend", "preview")
    # REL-R4a: the read of a get or a list collects the core ids (the CRM, a
    # task, a person and a project) while the flag holds the org. Their names
    # are read after the session below closes.
    out.core_names = _collects_core_names(mode, org)
    out.sums = mode == "read" and record_sums_on(org)
    out.file_names = mode == "read" and flags.file_upload_allowed(org)
    reads = _wants_reader_slot(mode, out.viewer, first_export)
    with _writer_slot(org, wants) as admitted, _reader_slot(org, reads) as read_admitted:
        if _not_admitted(out, wants and not admitted, reads and not read_admitted):
            return
        async with _tenant_session() as db:
            if not await _hold_package(db, pid, mode, out):
                return
            package, ref = await _check(db, member, pid, action, out, direct, delegated,
                                        preview, org=org, may_use=user.has_permission)
            _stop_outside(user, ref, out)
            await _close_lost(db, user, package, ref, request_id, out)
            # E3-2a: _view_refused is the view check on the manifest of THIS check and the body.
            if (out.refusal is not None or ref is None or _click_drifted(out, ref)
                    or _view_refused(package, action, raw, out)):
                return
            if mode == DOOR_OP_MODE:
                door = _held_door_op(ref, out, first_uses, first_cls, door)
            elif ref.source != "object":
                # The action named an object at the first check. The catalog gives
                # no class in this session. Only a logic module (B4a) and an export of
                # another app (BRAIN-9a) have an executor.
                export_of = org if first_export is not None and out.uses == first_uses else None
                await _other_source(db, member, package, ref, raw, out, mode, admitted, export_of)
                return
            elif (ref.source, ref.op) in DIRECT_EXECUTORS:
                if not isinstance(package, packages_store.Package):
                    await _run_viewer_write(db, member, package, ref, raw, out, org,
                                            mode=mode, request_id=request_id,
                                            open_=mode == "direct" and direct and admitted)
                    return
                if mode == "preview" and admitted:
                    # G4: the write runs and rolls back. It never commits.
                    await _run_preview_write(db, member, package, ref, raw, out)
                    return
                if mode == "ask":
                    await _run_ask(db, org, member, package, ref, raw, out)
                    return
                if mode == "spend" and admitted:
                    await _run_spend(db, org, member, package, ref, str(request_id), out)
                    return
                if not (direct and admitted):
                    # The manifest changed during the read to name a write.
                    out.refusal = SOURCE_NOT_OPEN
                    return
                await _run_object_write(db, member, package, ref, raw, out)
                return
            elif mode in (*_DELEGATED_MODES, "preview") or str(ref.op) not in _READS:
                # The manifest changed during the read to name a read, or to
                # name a verb with no executor here, such as a render (D13c).
                out.refusal = SOURCE_NOT_OPEN
                return
            else:
                await _run_read(db, member, package, ref, raw, out, org)
        # B2b-2b: a door op comes here. REL-R4a: a get or a list comes here
        # too. The session of the second check is closed, so the door holds no
        # connection while the app runs or while the core readers read the names.
        await _after_session(request, user, door, raw, out)


def _collects_core_names(mode: str, org: str) -> bool:
    """REL-R4a. True when a call of *mode* collects the core ids of its page:
    a read, while ``STUDIO_CORE_NAMES_ORGS`` holds the org."""
    return mode == "read" and flags.core_names_allowed(org)


async def _after_session(request: Request, user: UserContext, door: DoorOp | None,
                         raw: bytes, out: _Outcome) -> None:
    """What the door runs after the session of the second check closes, so it
    holds no pool connection meanwhile: the door op of B2b-2b, or the core
    names of a get or a list (REL-R4a, :func:`_core_names`)."""
    if door is not None:
        await _run_door_op(request, door, raw, out)
    elif out.core_pending is not None:
        await _core_names(user, out)


# ── The render of a record (D13c) ─────────────────────────────────────────


#: A field key as a refusal may name it. Each other text is named ``?``.
_FIELD_KEY = re.compile(NAME_PATTERN)


@dataclasses.dataclass(frozen=True)
class _LinesRead:
    """D13c-2. The lines table that session A built: the line object, its
    back relation *via*, the heads and the cells as text, and the stamp.
    It holds no ``Record`` and no value that is not text. *stamp* is
    ``(id, updated_at)`` of each line in the order of the read. Session B
    reads the lines again and refuses when the stamp differs."""

    object_id: str
    via: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    stamp: tuple[tuple[str, datetime], ...]


@dataclasses.dataclass(frozen=True)
class _RenderRead:
    """What session A of a render read (D13c): the stored object, the record,
    the file field, and what the PDF may show. The PDF shows the fields and
    the values of the LIVE version as a viewer of it reads them (*fields*,
    *data*), less each key that some reader may not see (*hidden*). *names*
    holds the relation titles that every member may read. *version* is the
    live version, and session B refuses when it moved. *lines* is the lines
    table (D13c-2), or None when the PDF prints no table."""

    obj: objects_store.StudioObject
    record: objects_store.Record
    names: dict[str, str | None] | None
    field: str
    fields: tuple[FieldSpec, ...] = ()
    data: dict[str, Any] = dataclasses.field(default_factory=dict)
    hidden: frozenset[str] = frozenset()
    version: int = 0
    lines: _LinesRead | None = None


@dataclasses.dataclass(frozen=True)
class _LineTarget:
    """D13c-2. The line object of the table, its back relation and its
    columns, from the live version."""

    child: objects_store.StudioObject
    via: str
    columns: tuple[FieldSpec, ...]


def _fail_of(exc: Exception, code: str, status: int, outcome: str = "refused") -> _Fail:
    """A render refusal with *code*, *status* and the sentence of *exc*."""
    return _Fail(outcome, code, HTTPException(status_code=status, detail={
        "code": code, "message": str(exc)}))


def _query_fail(exc: studio_query.QueryError) -> _Fail:
    """D13c-2. A refused read of the lines: 422, or 503 with ``Retry-After``
    for ``query_timeout`` (:func:`_query_refusal`). A timeout is ``failed``."""
    outcome = "failed" if exc.code == studio_query.TIMEOUT else "refused"
    return _Fail(outcome, exc.code, _query_refusal(exc))


def _record_changed() -> _Fail:
    """409 ``record_changed``: the record or one of its lines changed after
    session A read it."""
    return _Fail("refused", RECORD_CHANGED, HTTPException(status_code=409, detail={
        "code": RECORD_CHANGED, "message": RECORD_CHANGED_TEXT}))


def _live_access(app: _viewer.InstalledApp, name: str) -> bool:
    """D13c-2. True when the live version declares ``access`` on the object
    *name*. The render refuses then, as for a stored object with ``access``."""
    objects = app.manifest.get("objects") if isinstance(app.manifest, dict) else None
    return any(isinstance(o, dict) and o.get("name") == name and o.get("access") is not None
               for o in objects or ())


async def _line_target(db: Any, app: _viewer.InstalledApp, package_id: str,
                       fields: tuple[FieldSpec, ...], hidden: frozenset[str],
                       out: _Outcome) -> _LineTarget | None:
    """D13c-2, points 1, 2 and 6. The line object of the first lines field
    of the parent, or None. A None with no refusal in *out* means that the
    PDF prints no table. A refusal sets *out*: 404 for a line object that
    the live version declares and the store does not hold, and 422
    ``lines_restricted`` for a line object with ``access`` (owner choice Q1)."""
    field = record_document.lines_field(fields, hidden)
    if field is None:
        return None
    name, via = str(field.to), str(field.lines)
    if not (_installed_object(app, name) and _reads_declared(app.manifest, name)):
        return None  # the rules of the relation titles: no read, so no table
    try:
        child = await objects_store.get_object_by_name(db, name, package_id=package_id)
    except objects_store.ObjectStoreError:
        child = None
    if child is not None and (child.access is not None or _live_access(app, name)):
        out.fail = _fail_of(ValueError(record_document.LINES_RESTRICTED_TEXT.format(name=name)),
                            LINES_RESTRICTED, 422)
        return None
    child_hidden = None if child is None else await objects_store.reader_hidden_keys(
        db, package_id=package_id, object_id=child.id)
    if child is None or child_hidden is None:
        out.object_missing = True
        return None
    columns = record_document.line_columns(app.project(child).fields, via, child_hidden)
    # A line object with no column that every reader may see prints no table.
    return _LineTarget(child, via, columns) if columns else None


async def _render_lines(db: Any, app: _viewer.InstalledApp, package_id: str,
                        parent: _RenderRead, out: _Outcome) -> _LinesRead | None:
    """D13c-2, points 3 to 7. Session A reads the lines of the parent as
    :data:`~objects_store.ANY_READER`, with the limit of 500 plus 1, and
    builds the table as text. A refusal sets *out* and gives None. A None
    with no refusal means that the PDF prints no table."""
    target = await _line_target(db, app, package_id, parent.fields, parent.hidden, out)
    if target is None:
        return None
    try:
        lines = await objects_store.read_lines(
            db, package_id=package_id, object_id=target.child.id, via=target.via,
            parent_id=parent.record.id, viewer=objects_store.ANY_READER,
            limit=record_document.MAX_LINE_ROWS + 1)
        if lines is None:
            out.object_missing = True
            return None
        if len(lines) > record_document.MAX_LINE_ROWS:
            raise record_document.RenderTooLarge(record_document.TOO_MANY_LINES_TEXT)
        stamp = tuple((line.id, line.updated_at) for line in lines)
        # Only the printed columns of each line, so a hidden column or a column
        # past the twelfth uses no part of the cap or the budget of the titles.
        keys = {f.key for f in target.columns}
        printed = [dataclasses.replace(shown, data={k: v for k, v in shown.data.items()
                                                    if k in keys})
                   for shown in (app.project_record(target.child.name, line) for line in lines)]
        del lines
        names = await _relation_names(db, app, target.child, printed,
                                      objects_store.ANY_READER)
        rows = record_document.line_rows(target.columns, [p.data for p in printed], names)
    except studio_query.QueryError as exc:
        out.fail = _query_fail(exc)
        return None
    except record_document.RenderTooLarge as exc:
        out.fail = _fail_of(exc, exc.code, exc.status)
        return None
    out.line_rows, out.line_columns = len(rows), len(target.columns)
    return _LinesRead(target.child.id, target.via,
                      tuple(record_document.column_heads(target.columns)),
                      tuple(tuple(r) for r in rows), stamp)


async def _lines_unchanged(db: Any, package_id: str, read: _RenderRead, out: _Outcome) -> bool:
    """D13c-2, point 8. Session B, after ``lock_record`` and the version
    check, and before the SAVEPOINT of the file. It reads the lines again with
    the same arguments and a budget of :data:`LINES_RECHECK_BUDGET_S`, and
    compares the stamp. It takes no lock: each record write takes the org lock
    first, and session B holds it. A timeout is 503, and a different stamp is
    409 ``record_changed``. Each refusal sets *out* and gives False."""
    table = read.lines
    if table is None:
        return True
    try:
        again = await objects_store.read_lines(
            db, package_id=package_id, object_id=table.object_id, via=table.via,
            parent_id=read.record.id, viewer=objects_store.ANY_READER,
            limit=record_document.MAX_LINE_ROWS + 1, budget_s=LINES_RECHECK_BUDGET_S)
    except studio_query.QueryError as exc:
        out.fail = _query_fail(exc)
        return False
    if again is None or tuple((line.id, line.updated_at) for line in again) != table.stamp:
        out.fail = _record_changed()
        return False
    return True


def _render_input(raw: bytes) -> tuple[str, str] | None:
    """The record id (a canonical UUID) and the field key of a render body
    *raw*, or None. The body holds exactly the keys of
    :data:`RENDER_INPUT_KEYS`, and each is text."""
    body = _json_object(raw)
    if body is None or set(body) != RENDER_INPUT_KEYS:
        return None
    rid, key = body["id"], body["field"]
    if not isinstance(rid, str) or not isinstance(key, str):
        return None
    canon = _uuid_or_none(rid)
    return None if canon is None else (canon, key)


def _render_field(obj: objects_store.StudioObject, key: str) -> _Fail | None:
    """None when *key* names one ``file`` field of *obj* with no ``many``.
    Else 422 ``field_invalid`` with ``fieldErrors`` on the key. A text that
    is not a field key is named ``?``, so the answer echoes no input."""
    spec = next((f for f in obj.fields if f.key == key), None)
    if spec is not None and spec.type == "file" and not spec.many and spec.lines is None:
        return None
    safe = key if _FIELD_KEY.fullmatch(key) else "?"
    return _refused(FIELD_INVALID, RENDER_FIELD_TEXT.format(key=safe), field=safe)


def _not_published(message: str) -> _Fail:
    """D13c-3. 409 ``not_published`` with *message*: a render with no live
    version, or with a live version that does not hold the object."""
    return _Fail("refused", NOT_PUBLISHED, HTTPException(status_code=409, detail={
        "code": NOT_PUBLISHED, "message": message}))


def _held_render(package: _App, ref: UsesRef | None, out: _Outcome,
                 uses: str | None) -> packages_store.Package | None:
    """The package of the owner when a later check still finds the render
    *uses* of the first check, else None. A refusal of the check stays. Else
    another ``uses`` gets ``source_not_open``.

    The type guard fails closed and no path reaches it today. ``refusal_for``
    gives a viewer ``read_only`` in the check, so *out* holds a refusal
    first. A package that went is a 404 of ``_check`` before this runs. The
    guard stays, so an app that is not the owner's package never writes."""
    if out.refusal is not None or ref is None:
        return None
    if ref.source != "object" or ref.op != RENDER_OP or out.uses != uses:
        out.refusal = SOURCE_NOT_OPEN
        return None
    if not isinstance(package, packages_store.Package):
        out.refusal = READ_ONLY
        return None
    return package


async def _render_read(db: Any, member: str, package: packages_store.Package, ref: UsesRef,
                       raw: bytes, out: _Outcome) -> _RenderRead | None:
    """Session A of a render (D13c, point 5b): the body, the object, the file
    field, the object options of OPM-1a, the record and its relation titles.
    It writes nothing. A refusal sets *out* and gives None."""
    found = _render_input(raw)
    if found is None:
        out.fail = _refused(BAD_INPUT, BAD_RENDER_INPUT)
        return None
    rid, key = found
    out.record_id = rid
    try:
        obj = await objects_store.get_object_by_name(db, str(ref.object), package_id=package.id)
    except objects_store.ObjectStoreError:
        obj = None
    if obj is None:
        out.object_missing = True
        return None
    out.fail = _render_field(obj, key)
    if out.fail is not None:
        return None
    # OPM-1a: the render passes no logic module, so the store refuses an
    # update of an append-only object or of an object with a writer. Refuse
    # here, before any child process starts. Session B checks again.
    refused = objects_store.option_refusal(obj)
    if refused is not None:
        _set_write_error(out, refused)
        return None
    viewer = _row_viewer(member, surface=SURFACE_EXPORT)
    rec = await objects_store.get_record(db, obj.id, rid, package_id=package.id, viewer=viewer)
    if rec is None:
        out.missing = True
        return None
    # Round 2 (P0): the PDF is at most as wide as the narrowest reader. Each
    # reader of the file reads the live version, so the PDF reads it too.
    live = await _resolve.live_version(db, app_id=package.id)
    if live is None:
        # D13c-3: no reader reads an app with no live version.
        out.fail = _not_published(NO_LIVE_VERSION_TEXT)
        return None
    app = _viewer.version_app(package.id, live.version, live.manifest)
    hidden = await objects_store.reader_hidden_keys(db, package_id=package.id, object_id=obj.id)
    if app is None or hidden is None:
        out.object_missing = True
        return None
    if obj.name not in app.object_names:
        # D13c-3: the draft holds the object, and the live version does not.
        out.fail = _not_published(NO_LIVE_OBJECT_TEXT)
        return None
    shown = app.project_record(obj.name, rec)
    # Relation titles as the narrowest reader: a title of a record that some
    # member may not read stays an id.
    names = await _relation_names(db, app, obj, [shown], objects_store.ANY_READER)
    read = _RenderRead(obj, rec, names, key, fields=app.project(obj).fields,
                       data=dict(shown.data), hidden=hidden, version=live.version)
    # D13c-2: the lines, after the parent, its hidden set and its titles, in
    # this session and with no lock.
    lines = await _render_lines(db, app, package.id, read, out)
    if out.fail is not None or out.object_missing:
        return None
    return dataclasses.replace(read, lines=lines)


async def _render_pdf(read: _RenderRead, member: str, org: str,
                      out: _Outcome) -> tuple[str, bytes] | None:
    """Point 5c, with NO session open and NO writer slot held: the layout, the
    logo, the caps, then ``render_pdf``. Answers the title and the bytes, or
    sets the refusal of *out* and gives None."""
    table = None if read.lines is None else (read.lines.columns, read.lines.rows)
    try:
        layout = record_document.record_layout(
            object_label=read.obj.label, object_name=read.obj.name, fields=read.fields,
            record_id=read.record.id, data=read.data, names=read.names, hidden=read.hidden,
            table=table)
        logo = await record_document.org_logo()
        source = record_document.render_source(layout, logo)
    except (record_document.RenderTooLarge, record_document.LogoType) as exc:
        out.fail = _fail_of(exc, exc.code, exc.status)
        return None
    try:
        pdf = await pdf_render.render_pdf("document", source, member=member, org=org)
    except pdf_render.PdfRenderError as exc:
        # Point 10: the status of the renderer, and its sentence, which holds no value.
        out.fail = _Fail("failed", RENDER_FAILED, HTTPException(
            status_code=exc.status, detail={"code": RENDER_FAILED, "message": str(exc)}))
        return None
    return str(layout["title"]), pdf


async def _render_write(db: Any, member: str, package: packages_store.Package, ref: UsesRef,
                        read: _RenderRead, title: str, pdf: bytes, out: _Outcome) -> None:
    """Session B of a render (D13c, points 6 and 7), after the second
    ``_check``. It locks the record in the one order, checks that it did not
    change, then puts the file and sets the field in ONE SAVEPOINT. The write
    goes through :func:`_do_object_write`, as an update. Each refusal after
    the file rolls the SAVEPOINT back, so no file row stays. The audit row is
    written in this session, so a failed audit rolls the whole write back."""
    await _render_into(db, member, package, ref, read, title, pdf, out)
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


async def _render_into(db: Any, member: str, package: packages_store.Package, ref: UsesRef,
                       read: _RenderRead, title: str, pdf: bytes, out: _Outcome, *,
                       via: tuple[str, str] | None = None) -> None:
    """The write of session B with no audit row: the object again, its file
    field, then :func:`_render_store`. The render of the chat (BRAIN-3) runs it
    in the SAVEPOINT of its spend, and *via* names its request in the history."""
    try:
        obj = await objects_store.get_object_by_name(db, str(ref.object), package_id=package.id)
    except objects_store.ObjectStoreError:
        obj = None
    if obj is None or obj.id != read.obj.id:
        out.object_missing = True
    elif (bad := _render_field(obj, read.field)) is not None:
        # The field spec of now, from this session's own object read.
        out.fail = bad
    else:
        await _render_store(db, member, package, obj, read, title, pdf, out, via=via)


async def _render_store(db: Any, member: str, package: packages_store.Package,
                        obj: objects_store.StudioObject, read: _RenderRead, title: str,
                        pdf: bytes, out: _Outcome, *,
                        via: tuple[str, str] | None = None) -> None:
    """The lock, the compare and the one SAVEPOINT of the file, the field and
    the sweep. D13c-3: after the write of the field, the sweep deletes each
    older file row of the same record and field. So the new row, the field
    and the sweep commit together, or nothing does. The new row holds the
    live version of the compare (``app_version``), and the serve route gives
    a viewer the file only at that version."""
    try:
        rec = await objects_store.lock_record(
            db, obj.id, read.record.id, package_id=package.id,
            viewer=_row_viewer(member, surface=SURFACE_EXPORT), updated_at=read.record.updated_at)
    except objects_store.RecordChanged:
        out.fail = _record_changed()
        return
    except objects_store.StoreBusy:
        out.fail = _busy()
        return
    if rec is None:
        out.missing = True
        return
    # Round 2 (P0): the apps row is held now, so no publish moves the version
    # under the write. A version that moved since session A changes what a
    # reader may see, so nothing is written.
    live = await _resolve.live_version(db, app_id=package.id)
    if live is None or live.version != read.version:
        out.fail = _Fail("refused", APP_CHANGED, HTTPException(status_code=409, detail={
            "code": APP_CHANGED, "message": APP_CHANGED_TEXT}))
        return
    # D13c-2: the lines again, under the locks and BEFORE the one SAVEPOINT.
    if not await _lines_unchanged(db, package.id, read, out):
        return
    name = record_document.file_name(title)
    update = UsesRef(source="object", object=obj.name, op="update")
    fid: str | None = None
    replaced = 0
    try:
        async with db.begin_nested():
            # The file first: D13b-2 refuses a file id with no file row.
            # D13c-3: the row holds the version that the check above found
            # live under the apps row lock, so the serve route compares it.
            fid = await files_store.put_file(
                db, member, package_id=package.id, object_id=obj.id, record_id=rec.id,
                field_key=read.field, name=name, mime="application/pdf", content=pdf,
                app_version=read.version)
            body = json.dumps({"id": rec.id, "data": {read.field: {"id": fid}}}).encode("utf-8")
            await _do_object_write(db, member, package, update, body, out, via=via)
            if not _wrote(out):
                # _do_object_write sets out and never raises, so the door
                # raises here and the file row goes with the SAVEPOINT.
                raise _Undo
            # D13c-3: the field names the new file now, so each older row of
            # the same field goes, in this SAVEPOINT.
            replaced = await files_store.drop_replaced(
                db, package_id=package.id, object_id=obj.id, record_id=rec.id,
                field_key=read.field, keep_id=fid)
    except _Undo:
        fid = None
    except files_store.FileStoreError as exc:
        fid = None
        out.fail = _refused(FILE_REFUSED, str(exc))
    if fid is None:
        return
    out.file_id, out.file_size, out.replaced = fid, len(pdf), replaced
    out.rendered = {"file": {"id": fid, "name": name, "size_bytes": len(pdf)},
                    "record": {"id": rec.id}}


def _render_status(out: _Outcome) -> int:
    """The HTTP status of a render, for its one log line."""
    if out.rendered is not None:
        return 200
    if out.fail is not None:
        return out.fail.error.status_code
    if out.refusal is not None:
        return _NOT_A_403.get(out.refusal, (403, ""))[0]
    if out.too_large:
        return 413
    return 404 if out.missing or out.object_missing else 422


async def _run_render(request: Request, user: UserContext, pid: str, action: str,
                      out: _Outcome, request_id: str | None = None) -> None:
    """One direct render of one record into one PDF in its file field (D13c).
    BRAIN-3: with a *request_id*, the spend of an approved render of the chat
    (:func:`_render_spend_steps`), with the same one log line.

    The order binds (point 5). The first check ran in ``invoke_action``, and
    it read no body. Here: (b) the body, with no session open, then session A
    (``_check`` again, and :func:`_render_read`). (c) The layout, the logo,
    the caps and ``render_pdf``, with NO session open and NO writer slot held.
    (d) A writer slot, then session B (``_check`` again, and
    :func:`_render_write`). Each later check must find the same ``uses``. The
    one log line holds ids, the size, the status and the duration, and no
    value of the record (point 11)."""
    started = time.monotonic()
    member = str(user.email)
    org = str(user.organization_id or "")
    first_uses = out.uses
    raised: int | None = None
    try:
        if request_id is None:
            await _render_steps(request, member, org, pid, action, out, first_uses)
        else:
            await _render_spend_steps(member, org, pid, action, out, first_uses, request_id)
    except HTTPException as exc:
        # A later ``_check`` raises 404 for a package that went. The log
        # line names that status, not the status of *out*.
        raised = exc.status_code
        raise
    finally:
        _log.info("studio.invoke.render", app_id=pid, record_id=out.record_id,
                  file_id=out.file_id, size_bytes=out.file_size,
                  status=_render_status(out) if raised is None else raised,
                  duration_ms=int((time.monotonic() - started) * 1000))


async def _render_steps(request: Request, member: str, org: str, pid: str, action: str,
                        out: _Outcome, first_uses: str | None) -> None:
    raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    async with _tenant_session() as db:
        found, ref = await _check(db, member, pid, action, out, True, org=org)
        owned = _held_render(found, ref, out, first_uses)
        if owned is None or ref is None:
            return
        read = await _render_read(db, member, owned, ref, raw, out)
    if read is None:
        return
    # No session is open and no writer slot is held from here to the write.
    made = await _render_pdf(read, member, org, out)
    if made is None:
        return
    title, pdf = made
    with _writer_slot(org, True) as admitted:
        if not admitted:
            # No session was opened, so no audit row can be written.
            out.fail, out.audited = _busy(), True
            return
        async with _tenant_session() as db:
            found, ref = await _check(db, member, pid, action, out, True, org=org)
            owned = _held_render(found, ref, out, first_uses)
            if owned is None or ref is None:
                return
            await _render_write(db, member, owned, ref, read, title, pdf, out)


# ── The render from the chat (BRAIN-3) ────────────────────────────────────


@dataclasses.dataclass(frozen=True)
class _AskedRender:
    """The approved request of one render, or of one object write (SHARE-1c-1):
    its id, its binding, the digest of its stored call, and the call."""

    request_id: str
    binding: str
    digest: str
    call: Mapping[str, Any]


async def _run_render_ask(request: Request, user: UserContext, pid: str, action: str,
                          out: _Outcome) -> None:
    """The ask of a render: each check of :func:`_render_read`, then one card.
    It starts no child process and writes no file. The audit row commits with
    the request. A refused read opens no card, and ``invoke_action`` audits it."""
    member, org, first_uses = str(user.email), str(user.organization_id or ""), out.uses
    raw = await _read_body(request)
    if raw is None:
        out.too_large = True
        return
    async with _tenant_session() as db:
        found, ref = await _check(db, member, pid, action, out, False, True, org=org)
        owned = _held_render(found, ref, out, first_uses)
        if owned is None or ref is None:
            return
        read = await _render_read(db, member, owned, ref, raw, out)
        if read is None:
            return
        await _open_render_card(db, org, member, owned, ref, read, out)
        await record_app_audit_in(db, app_id=owned.id, user_email=member, kind="action",
                                  detail=_audit_detail(out))
        out.audited = True


async def _open_render_card(db: Any, org: str, member: str, package: packages_store.Package,
                            ref: UsesRef, read: _RenderRead, out: _Outcome) -> None:
    """The card of one render. It names the object and the field in server words,
    and the file that the PDF replaces as a value (``card.files``). The stored
    call holds the id, the field, the ``updated_at`` of the record and the live
    version (:func:`_render_stamp`).

    BRAIN-F1: a file name can hold the title of the record. When some reader may
    not see the title, the entry holds no name, and the card says "Removes a
    file". The field can hold an upload, so no made-up name is true."""
    old = _canon_file_ids(read.record.data.get(read.field))
    wanted = [(read.field, fid) for fid in old]
    # The stored and the live declaration can name different title fields.
    title_hidden = any(title_key_of(one) in read.hidden for one in (read.obj.fields, read.fields))
    names = {} if title_hidden else await files_store.held_names(
        db, package_id=package.id, object_id=read.obj.id, record_id=read.record.id, wanted=wanted)
    title = f"{RENDER_CARD_TITLE.format(object=read.obj.name, field=read.field)} {RENDER_CARD_LINES}"
    call = _door_call(package.id, out.action, out.uses,
                      {"id": read.record.id, "field": read.field},
                      if_match=_render_stamp(read))
    try:
        out.asked = await _open_or_find(
            db, org=org, member=member, package=package, ref=ref, call=call,
            binding=store.studio_binding(member, REQUEST_APP, package.id), out=out,
            files=_AskFiles([], _field_entries(read.field, [], old, {}, names)),
            title=f"{title} {RENDER_CARD_REPLACES}" if old else title,
            class_line=RENDER_CARD_CLASS_LINE if old else "")
    except HTTPException as exc:
        # Each refusal of the store comes before its first write.
        out.fail = _ask_refused(exc)
    else:
        out.request_id = out.asked.request_id


async def _spend_asked(db: Any, org: str, member: str, asked: _AskedRender) -> store.Spent | None:
    return await store.spend(db, org=org, request_id=asked.request_id, app=REQUEST_APP,
                             member=member, binding=asked.binding, digest=asked.digest)


async def _why_unspent(db: Any, org: str, member: str, asked: _AskedRender) -> _Fail:
    return _spend_refused(await store.classify_refusal(
        db, org=org, request_id=asked.request_id, app=REQUEST_APP, member=member,
        binding=asked.binding, digest=asked.digest))


async def _test_spend(db: Any, org: str, member: str, package: _App, request_id: str,
                      out: _Outcome) -> tuple[_AskedRender, bool]:
    """The request *request_id* as this action of this app would spend it, and True when
    the member can spend it now. The test is the one spend statement in a SAVEPOINT that
    always rolls back, so the request stays approved. The binding holds the app, and the
    digest holds the action, its ``uses`` and the stored call."""
    binding = store.studio_binding(member, REQUEST_APP, package.id)
    stored = await app_requests.read_request(db, org=org, member=member, request_id=request_id)
    call = (stored or {}).get("call") or {}
    asked = _AskedRender(request_id, binding, store.call_digest(
        _door_call(package.id, out.action, out.uses, call.get("body"),
                   if_match=call.get("if_match")), binding), call)
    spent: store.Spent | None = None
    try:
        async with db.begin_nested():
            spent = await _spend_asked(db, org, member, asked)
            raise _Undo
    except _Undo:
        pass
    return asked, spent is not None


async def _approved_render(db: Any, org: str, member: str, package: packages_store.Package,
                           request_id: str, out: _Outcome) -> _AskedRender | None:
    """Session A of a spend. The stored call of *request_id*, when the member
    can spend it now (:func:`_test_spend`), else None with the refusal in *out*. So no
    child process starts for a request that waits, was declined, expired or ran, and
    the request stays approved until session B spends it."""
    asked, approved = await _test_spend(db, org, member, package, request_id, out)
    if not approved:
        out.fail = await _why_unspent(db, org, member, asked)
        return None
    return asked


def _render_stamp(read: _RenderRead) -> str:
    """The stamps of the ask of a render, in the grammar of :func:`_stamps`: the
    ``updated_at`` of the record, then the live version of the app."""
    return f"{read.record.updated_at.isoformat()} {VERSION_STAMP}={read.version}"


def _moved_since_ask(call: Mapping[str, Any], read: _RenderRead) -> _Fail | None:
    """BRAIN-F1. The refusal of a render whose ask no longer holds, or None. A
    publish after the ask changes what the PDF shows, so it gives 409
    ``app_changed``, as :func:`_render_store` does. It fails closed: a stored call
    with no version is a call of another version."""
    if _stamps(call.get("if_match")).get(VERSION_STAMP) != str(read.version):
        return _Fail("refused", APP_CHANGED, HTTPException(status_code=409, detail={
            "code": APP_CHANGED, "message": APP_CHANGED_ASK_TEXT}))
    if not _same_stamp(call, read.record):
        return _Fail("refused", RECORD_CHANGED, HTTPException(
            status_code=409, detail={"code": RECORD_CHANGED, "message": RECORD_MOVED_TEXT}))
    return None


def _same_stamp(call: Mapping[str, Any], record: objects_store.Record) -> bool:
    """True when *record* did not change after the ask. It fails closed: a stored
    call with no stamp, or with a bad one, is a record that moved. It does not
    cover the lines of the record: the card says so (``RENDER_CARD_LINES``)."""
    try:
        return datetime.fromisoformat(_stamps(call.get("if_match"))[RECORD_STAMP]) \
            == record.updated_at
    except (KeyError, ValueError):
        return False


async def _close_render(db: Any, org: str, member: str, package_id: str, asked: _AskedRender,
                        out: _Outcome) -> None:
    """Close the request of a render that a second try refuses again (task
    5937), with its audit row, in the session *db*. A 429 or a 5xx closes
    nothing. When the close finds no approved request, another resend spent or
    closed it first, so the answer names that and not the moved record."""
    if not _closes_request(out):
        return
    detail = out.fail.error.detail if out.fail is not None else None
    code = str(detail.get("code", "")) if isinstance(detail, dict) else ""
    if not await app_requests.close_unrun(db, org=org, member=member,
                                          request_id=asked.request_id,
                                          code=code or "write_refused"):
        out.missing = out.object_missing = False
        out.fail = await _why_unspent(db, org, member, asked)
    await record_app_audit_in(db, app_id=package_id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


async def _render_spend_steps(member: str, org: str, pid: str, action: str, out: _Outcome,
                              first_uses: str | None, request_id: str) -> None:
    """The spend of an approved render. It reads no byte of the body. Session A
    checks the member, the app, the approval and the stamp. Then the PDF is made
    with NO session open and NO writer slot held. Session B checks the member and
    the app again, and :func:`_spend_render` spends and writes. The lock of the
    record compares its ``updated_at`` with session A, which matched the ask."""
    out.request_id = _uuid_or_none(request_id)
    async with _tenant_session() as db:
        found, ref = await _check(db, member, pid, action, out, False, True, org=org)
        owned = _held_render(found, ref, out, first_uses)
        if owned is None or ref is None:
            return
        asked = await _approved_render(db, org, member, owned, request_id, out)
        if asked is None:
            return
        read = await _render_read(db, member, owned, ref,
                                  store.body_bytes(asked.call.get("body")), out)
        if read is not None:
            out.fail = _moved_since_ask(asked.call, read)
        if read is None or out.fail is not None:
            await _close_render(db, org, member, owned.id, asked, out)
            return
    # No session is open and no writer slot is held from here to the spend.
    made = await _render_pdf(read, member, org, out)
    if made is None:
        if _closes_request(out):
            async with _tenant_session() as db:
                await _close_render(db, org, member, owned.id, asked, out)
        return
    title, pdf = made
    with _writer_slot(org, True) as admitted:
        if not admitted:
            # No session was opened, so no audit row can be written.
            out.fail, out.audited = _busy(), True
            return
        async with _tenant_session() as db:
            found, ref = await _check(db, member, pid, action, out, False, True, org=org)
            owned = _held_render(found, ref, out, first_uses)
            if owned is None or ref is None:
                return
            await _spend_render(db, org, member, owned, ref, asked, read, title, pdf, out)


async def _spend_render(db: Any, org: str, member: str, package: packages_store.Package,
                        ref: UsesRef, asked: _AskedRender, read: _RenderRead, title: str,
                        pdf: bytes, out: _Outcome) -> None:
    """Session B of a spend: the spend, the file and the field in ONE SAVEPOINT,
    then the audit row, in one transaction. The spend comes first, so of two
    resends one waits on the row and then finds it spent. A write that did not
    run rolls the spend back. The history names the agent and the request."""
    spent: store.Spent | None = None
    try:
        async with db.begin_nested():
            spent = await _spend_asked(db, org, member, asked)
            if spent is None:
                raise _Undo
            await _render_into(db, member, package, ref, read, title, pdf, out,
                               via=(AGENT_VIA, str(out.request_id)))
            if out.rendered is None:
                raise _Undo
    except _Undo:
        pass
    if spent is None:
        out.fail = await _why_unspent(db, org, member, asked)
    elif out.rendered is None and _closes_request(out):
        await _close_render(db, org, member, package.id, asked, out)
        return
    await record_app_audit_in(db, app_id=package.id, user_email=member, kind="action",
                              detail=_audit_detail(out))
    out.audited = True


async def _run_mode(request: Request, user: UserContext, pid: str, action: str,
                    out: _Outcome, ref: UsesRef, direct: bool, delegated: bool, mode: str,
                    request_id: str | None, preview: bool) -> None:
    """Run the object action *ref* by its *mode*. Each action but a render
    runs in :func:`_run_executor`. A render (D13c) does not: its preview only
    simulates, so it reads no body and starts no child process (G4), and a
    direct call runs :func:`_run_render`. BRAIN-3: a delegated call that
    ``_check`` opened asks or spends. ``refusal_for`` refused each other call
    of a render, so each other mode fails closed. A click write (STU-L1e)
    runs :func:`_run_click`."""
    if out.click:
        await _run_click(request, user, pid, action, out, mode)
    elif ref.source != "object" or ref.op != RENDER_OP:
        await _run_executor(request, user, pid, action, out, direct, delegated, mode,
                            request_id, preview)
    elif mode == "preview":
        out.preview = out.simulated = True
    elif mode == RENDER_MODE:
        await _run_render(request, user, pid, action, out)
    elif mode == "ask":
        await _run_render_ask(request, user, pid, action, out)
    elif mode == "spend":
        await _run_render(request, user, pid, action, out, str(request_id))
    else:
        out.refusal = APPROVAL_REQUIRED


def _click_drifted(out: _Outcome, ref: UsesRef) -> bool:
    """STU-L1e. True, with ``approval_required`` set, when a click call finds at the
    second check an action that is no create or update of an object. The owner can
    publish a version between the checks, and a click never runs a delete."""
    if out.click and (ref.source, ref.op) not in click_write.EXECUTORS:
        out.refusal = APPROVAL_REQUIRED
        return True
    return False


def _mark_click(out: _Outcome, ref: UsesRef | None, click: str | None, direct: bool,
                preview: bool, organization_id: str | None) -> None:
    """STU-L1e. Mark a call that holds a click key, after the first check. The
    key opens only a direct create or update of an object, for an org on
    ``STUDIO_SCREEN_CLICK_WRITES_ORGS``. Each other such call gets
    ``approval_required``, so a click never deletes, renders, runs a logic
    module or reaches a door op. A call with no key, or one that the first
    check refused, stays as it is."""
    if click is None or ref is None or out.refusal is not None:
        return
    out.click, out.can_ask, out.click_key = True, False, click
    if click_write.refusal(ref.source, ref.op, direct=direct, preview=preview,
                           organization_id=organization_id):
        out.refusal = APPROVAL_REQUIRED


async def _run_click(request: Request, user: UserContext, pid: str, action: str,
                     out: _Outcome, mode: str) -> None:
    """STU-L1e. One click write of a custom screen: the cap of the member and
    the key (``click_write.admit``), with no session open, then the direct
    write of B2c-1 in :func:`_run_executor`. A write that did not run gives
    its key back. A raw fault keeps the key, because the door cannot tell if a
    row exists."""
    org, member, key = str(user.organization_id or ""), str(user.email), str(out.click_key)
    admitted = await click_write.admit(org, member, key)
    if admitted.code == click_write.CAPPED:
        out.fail = _Fail("refused", click_write.CAPPED, HTTPException(
            status_code=429, detail={"code": click_write.CAPPED, "message": click_write.CAPPED_TEXT},
            headers={"Retry-After": str(max(1, admitted.retry_after))}))
        return
    if admitted.code == click_write.REPEATED:
        out.fail = _Fail("refused", click_write.REPEATED, HTTPException(
            status_code=409, detail={"code": click_write.REPEATED, "message": click_write.REPEATED_TEXT}))
        return
    if admitted.code is not None:
        out.fail = _busy()
        return
    await _run_executor(request, user, pid, action, out, True, False, mode, None, False)
    wrote = (out.refusal is None and out.fail is None and not out.too_large
             and not out.missing and not out.invalid and not out.object_missing
             and out.record is not None)
    if not wrote:
        await click_write.release(org, member, key)


def _is_direct(request: Request, user: UserContext) -> bool:
    """True when the call is a DIRECT call of a member (B2c-1).

    All of these hold: the proof of the BFF verifies for this member, this
    method and this path, the call is no outside agent, and the user is a
    member with an address. Anything else is False, and the call gets today's
    ``approval_required``. The proof is read once, before the body."""
    email = str(user.email or "")
    if user.agent is not None or user.is_agent or "@" not in email \
            or email.strip().lower().startswith("system:"):
        return False
    return bool(_direct_proof.is_direct_proof(
        _direct_proof.header_value(request.headers), email, request.method, request.url.path,
        view=_direct_proof.view_value(request.headers)))


def _bound_view(request: Request, user: UserContext) -> str | None:
    """The form view of a DIRECT call, or None (E3-2a). It is the view id of
    ``direct_proof.VIEW_HEADER`` only when the ``v2`` proof signs it for this
    member, method and path, and ``STUDIO_PRESS_ORGS`` holds the org. A ``v1`` proof
    binds no view. The door calls it only after :func:`_is_direct` said True."""
    if not flags.press_allowed(user.organization_id):
        return None
    view = _direct_proof.view_value(request.headers)
    if view is None or not _direct_proof.binds_view(
            _direct_proof.header_value(request.headers), str(user.email or ""),
            request.method, request.url.path, view):
        return None
    return view


def _view_fail() -> _Fail:
    """E3-2a. The 422 of a form submit that does not fit its view."""
    return _Fail("refused", VIEW_MISMATCH, HTTPException(status_code=422, detail={
        "code": VIEW_MISMATCH, "message": VIEW_MISMATCH_TEXT}))


def _view_refused(package: _App, action: str, raw: bytes | None, out: _Outcome) -> bool:
    """E3-2a. True when *out* holds a bound form view and the call does not
    fit it, on the manifest of *package*. Then ``out.fail`` holds 422
    ``view_mismatch``. With *raw* None, only the view and the action are
    checked, before the body read. A call with no bound view is never refused."""
    if out.form_view is None:
        return False
    if raw is None:
        refused = press_refused(package.manifest, out.form_view, action, check_body=False)
    else:
        body = {} if not raw else _json_object(raw)
        refused = press_refused(package.manifest, out.form_view, action, body)
    if refused:
        out.fail = _view_fail()
    return refused


def _query_refusal(exc: studio_query.QueryError) -> HTTPException:
    """The answer to a refused query. A timeout is 503, because the same call
    can work later. Each other code is 422."""
    if exc.code == studio_query.TIMEOUT:
        return HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message},
                             headers={"Retry-After": RETRY_AFTER})
    return HTTPException(status_code=422, detail={
        "code": exc.code, "message": exc.message, "field": exc.field})


def _outcome(out: _Outcome) -> tuple[str, str | None]:
    """The outcome and the reason of the audit row of *out*. A preview write
    or send that ran changed nothing, so its outcome is ``simulated`` (G4)."""
    outcome, reason = _plain_outcome(out)
    if out.preview and outcome == "ran":
        return "simulated", reason
    return outcome, reason


def _plain_outcome(out: _Outcome) -> tuple[str, str | None]:
    """The outcome and the reason of *out*, as if it were no preview."""
    reason: str | None
    if out.catalog_down:
        outcome, reason = "failed", CATALOG_UNAVAILABLE
    elif out.refusal is not None:
        outcome, reason = "refused", out.refusal
    elif out.too_large:
        outcome, reason = "refused", BODY_TOO_LARGE
    elif out.fail is not None:
        outcome, reason = out.fail.outcome, out.fail.reason
    elif out.door_reply is not None:
        outcome, reason = "refused", APP_REFUSED
    elif out.query_error is not None:
        timed_out = out.query_error.code == studio_query.TIMEOUT
        outcome, reason = "failed" if timed_out else "refused", out.query_error.code
    elif out.invalid:
        outcome, reason = "refused", "bad_input"
    elif out.object_missing:
        outcome, reason = "not_found", OBJECT_MISSING
    elif out.missing:
        outcome, reason = "not_found", None
    elif out.asked is not None:
        outcome, reason = "asked", None
    elif out.core_sent:
        outcome, reason = "sent", None
    else:
        outcome, reason = "ran", None
    return outcome, reason


def _audit_detail(out: _Outcome) -> dict[str, Any]:
    """The audit row of *out*: the action, its class and the outcome. It holds
    no record data and no value of the body, and each text is capped."""
    outcome, reason = _outcome(out)
    detail: dict[str, Any] = {"action": _cap(out.action), "uses": _cap(out.uses),
                              "class": _cap(out.cls), "outcome": outcome}
    if out.preview:
        detail["preview"] = True
    if out.summed_list:
        detail["mode"] = "aggregate"  # BRAIN-2b: ``uses`` stays the declared list
    if reason is not None:
        detail["reason"] = reason
    if out.record_id is not None:
        detail["record_id"] = out.record_id
    if out.request_id is not None:
        detail["request_id"] = out.request_id
    if out.lines:
        detail["lines"] = sum(len(ids) for ids in out.lines.values())
    if out.logic_writes is not None:
        # B4a: the count of the writes. Each write has its own row.
        detail["writes"] = len(out.logic_writes)
    if out.logic_reply.get("replayed") is True:
        # OPM-1e-1: a replay of a posting key wrote nothing.
        detail["replayed"] = True
    if out.door_status is not None:
        # B2b-2b: the status of the app's answer, and never its data.
        detail["status"] = out.door_status
    if out.live_note is not None:
        # I11a: what the live read did, and never its data.
        detail["live"] = _cap(out.live_note)
    if out.file_id is not None:
        # D13c: the PDF that a render wrote, by its id and its size only.
        detail["file_id"] = out.file_id
        detail["size_bytes"] = out.file_size
    if out.replaced is not None:
        # D13c-3: the count of the older file rows that the render deleted.
        detail["replaced"] = out.replaced
    if out.files_claimed is not None and not out.preview:
        # STU-FILE Q9: counts only, never a name or a key. A preview rolled
        # its claim back, so its row holds none.
        detail["files_claimed"] = out.files_claimed
        detail["files_released"] = out.files_released
    if out.line_rows is not None:
        # D13c-2: the size of the lines table, and no value, label or line id.
        detail["line_rows"], detail["line_columns"] = out.line_rows, out.line_columns
    detail.update(_who_marks(out))
    return detail


def _who_marks(out: _Outcome) -> dict[str, Any]:
    """The marks of the audit row that say who sent the call. J2a: the row of a
    viewer names the installed version that it read. STU-L1e: the row of a
    click write of a custom screen holds ``click: true``, and never the key.
    BRAIN-9a: the row of a read of another app names that app and its version."""
    marks: dict[str, Any] = {}
    if out.viewer:
        marks["viewer"] = True
        marks["version"] = out.version
    if out.click:
        marks["click"] = True
    if out.from_app is not None:
        # BRAIN-9a: the app that the action reads, beside the app of the row. A
        # miss holds no reason, because the owner of this app can read the row.
        marks["from_app"] = out.from_app
        if out.from_version is not None:
            marks["from_version"] = out.from_version
    return marks


def _wire(value: Any) -> Any:
    """A value of an aggregate on the wire. A ``Decimal`` is exact text with
    no exponent, because a float loses digits. Each other value stays."""
    return format(value, "f") if isinstance(value, Decimal) else value


def _wire_group(group: objects_store.AggregateGroup) -> dict[str, Any]:
    return {"key": _wire(group.key), "count": group.count,
            "values": [_wire(v) for v in group.values]}


def _wire_cell(cell: objects_store.AggregateCell) -> dict[str, Any]:
    return {"key": _wire(cell.key), "key2": _wire(cell.key2), "count": cell.count,
            "values": [_wire(v) for v in cell.values]}


def _aggregate_answer(result: objects_store.AggregateResult) -> dict[str, Any]:
    """The one row of an aggregate, in the shape of ``parseAggregate`` (D4b).
    A measure names its field by the key only, so no field spec leaves."""
    answer: dict[str, Any] = {
        "measures": [{"op": m.op, "field": None if m.field is None else m.field.key}
                     for m in result.measures],
        "currencies": list(result.currencies),
        "groups": [_wire_group(g) for g in result.groups],
        "other": None if result.other is None else _wire_group(result.other),
        "folded": result.folded,
        "total": _wire_group(result.total),
    }
    if result.cells:
        answer["cells"] = [_wire_cell(c) for c in result.cells]  # C2d-b: two group keys
    return answer


def _tree_answer(page: objects_store.TreePage) -> dict[str, Any]:
    """The answer of a tree read (D18-2a): each node that the viewer reads,
    level by level, and ``truncated``. A node holds its record, its level and
    the id of its parent in the read. No count of children and no path leave,
    so the answer names no record that the viewer cannot read."""
    return {"nodes": [{"record": dataclasses.asdict(n.record), "level": n.level,
                       "parent_id": n.parent_id} for n in page.nodes],
            "truncated": page.truncated}


def _answer(out: _Outcome) -> dict[str, Any] | Response:
    """The answer of the call *out*, or the refusal that it raises. A card
    that a delegated call opened is 202 (B2c-2a). A door op answers
    ``{result, truncated}``, or the app's own 4xx unchanged (B2b-2b)."""
    if out.catalog_down:
        raise HTTPException(status_code=503, detail={
            "code": CATALOG_UNAVAILABLE, "message": CATALOG_DOWN})
    if out.refusal in _NOT_A_403:
        status, message = _NOT_A_403[out.refusal]
        raise HTTPException(status_code=status, detail=_refusal_detail(out, message))
    if out.refusal is not None:
        ask = out.refusal == APPROVAL_REQUIRED and out.can_ask
        raise HTTPException(status_code=403, detail={
            "code": out.refusal, "message": APPROVAL_ASK if ask else _refusal_words(out)})
    if out.too_large:
        raise HTTPException(status_code=413, detail={
            "code": BODY_TOO_LARGE, "message": BODY_OVER_CAP})
    if out.fail is not None:
        raise out.fail.error
    if out.rendered is not None:
        # D13c: the file and the record of a render that wrote.
        return dict(out.rendered)
    if out.door_reply is not None:
        return out.door_reply
    if (out.door_result is not None or out.live_result is not None
            or out.export_result is not None):
        # B2b-2b: the answer of a door op. I11a: the cut, cleaned answer of a
        # live read, with live_from.
        return _ran(out)
    if out.query_error is not None:
        raise _query_refusal(out.query_error)
    if out.invalid:
        raise HTTPException(status_code=422, detail=BAD_RECORD_ID)
    if out.object_missing:
        raise HTTPException(status_code=404, detail={
            "code": OBJECT_MISSING, "message": NO_OBJECT})
    if out.asked is not None:
        # The request in its state now: a retry of the ask gives the first one.
        return JSONResponse(status_code=202, content={
            "state": out.asked.state, "request_id": out.asked.request_id,
            "expires_at": out.asked.expires_at})
    if out.simulated:
        # G4: no executor ran. The answer names what a live call would run.
        return {"preview": True, "simulated": {
            "action": _cap(out.action), "uses": _cap(out.uses), "class": _cap(out.cls)}}
    return _read_answer(out)


def _read_answer(out: _Outcome) -> dict[str, Any]:
    """The answer of a read that ran: a page, an aggregate, a tree (D18-2a), a
    history (C4a-2) or the record of a get or a write. A history is
    ``{history, next}``, oldest first."""
    if out.page is not None:
        return {**dataclasses.asdict(out.page), **_names_of(out)}
    if out.aggregate is not None:
        return {**_aggregate_answer(out.aggregate), **_names_of(out)}
    if out.tree is not None:
        return _tree_answer(out.tree)
    if out.history is not None:
        return {"history": [dataclasses.asdict(c) for c in out.history.changes],
                "next": out.history.next}
    if out.runs is not None:
        return {"runs": [dataclasses.asdict(r) for r in out.runs.runs], "next": out.runs.next}
    return _record_answer(out)


def _ran(out: _Outcome) -> dict[str, Any]:
    """The answer of a door op, or of a read of an export (BRAIN-9a), else the
    answer of a live read."""
    if out.export_result is not None:
        return out.export_result
    return out.door_result if out.door_result is not None else dict(out.live_result or {})


def _logic_answer(out: _Outcome) -> dict[str, Any]:
    """The answer of a logic run (B4a): ids and names, never a value. A record
    of a preview create has no id, because it was never stored. OPM-1e-1: the
    checked reply of the module follows the writes. ``unwrap`` and
    ``LogicModule`` keep its keys off the keys of this answer."""
    rows = [{"object": w.object_name, "op": w.op,
             "id": None if out.preview and w.op == "create" else w.record_id}
            for w in out.logic_writes or []]
    if not out.preview:
        return {"writes": rows, **out.logic_reply}
    return {"preview": True, "simulated": {
        "action": _cap(out.action), "uses": _cap(out.uses), "class": _cap(out.cls)},
        "writes": rows, **out.logic_reply}


def _record_answer(out: _Outcome) -> dict[str, Any]:
    """The answer of a record read or an object write: the record and its
    lines, or the id of a delete. A record that names nothing raises 404."""
    if out.logic_writes is not None:
        return _logic_answer(out)
    mark: dict[str, Any] = {"preview": True} if out.preview else {}
    if out.deleted is not None:
        return {"deleted": True, "id": out.deleted, **mark}
    if out.missing or out.record is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if out.lines:
        return {"record": dataclasses.asdict(out.record), "lines": out.lines,
                **mark, **_names_of(out)}
    return {"record": dataclasses.asdict(out.record), **mark, **_names_of(out)}


def _names_of(out: _Outcome) -> dict[str, Any]:
    """REL-R1. The ``names`` key of a get, a list or (BRAIN-2b) an aggregate
    answer, or nothing. Task 6781: the ``files`` key too."""
    return {**({} if out.names is None else {"names": out.names}),
            **({} if out.files is None else {"files": out.files})}


async def _connection_call(request: Request, user: UserContext, pid: str, action: str,
                           out: _Outcome, ref: UsesRef | None, direct: bool,
                           preview: bool) -> bool:
    """CONN-1. True when this call is answered here, after the first check.

    A published app of an org on ``STUDIO_CONNECTION_READS_ORGS`` reads its
    connection (:func:`_run_connection_read`), and not by the class of the
    catalog. Off, or in a preview, the answer is False, and the catalog branch
    answers as before. A page that means a connection read
    (``connection_read.MARKER``) and whose action names another source now is
    refused, and it runs nothing. The flag comes first: off, the mark means
    nothing, as before CONN-1."""
    if not connection_reads_on(user.organization_id):
        return False
    if ref is None:
        # The gate of I1a stops the call before it reads the action, and it
        # speaks of the app. An account that waits gets the sentence of a read.
        unmet = out.unmet
        if (out.refusal == NEEDS_CONNECTION and unmet is not None and unmet.provider
                and unmet.reason == _resolve.REASON_ORG_APPROVAL
                and connection_read.asks_connection(request.query_params)):
            _account_unmet(out, unmet.provider, changed=False)
        return False
    if ref.source != "mcp" and not _api_open(ref, user.organization_id):
        other = connection_read.asks_connection(request.query_params)
        if other:
            out.refusal = out.refusal or SOURCE_NOT_OPEN
        return other
    if preview:
        return False
    await _run_connection_read(request, user, pid, action, out, direct)
    return True


@router.post("/apps/{app_id}/actions/{action}", response_model=None)
async def invoke_action(
    app_id: str,
    action: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any] | Response:
    """Run the action *action* of the caller's package *app_id*. See the
    module docstring for the order of the checks."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not _ACTION_ID.fullmatch(action):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _app_id(app_id)
    # G4: the preview mark, from the query only. A bad value is 422 here,
    # before any read, so it never falls through to a live write.
    preview = _previews(request)
    # STU-L1e: the click key, from the query only. A bad value is 422 here, before any read.
    click = click_write.key_of(request)
    out = _Outcome(action=action)
    # The proof is read once, here, before any body read (B2c-1).
    direct = _is_direct(request, user)
    # SHARE-2c: the ONE place of the door that gives a surface. With no proof the
    # answer may go to a model, so the call is a chat: Mira, an outside agent, an
    # internal bearer, and each call on a box with no key for the proof.
    out.surface = SURFACE_APP if direct else SURFACE_CHAT
    # E3-2a: the form view that the v2 proof binds, while STUDIO_PRESS_ORGS holds the org.
    out.form_view = _bound_view(request, user) if direct else None
    # B2c-2a: a call that is not direct is delegated only when it asks for a
    # card with ask=1, or names a request (fix round 1). While APP_REQUESTS_ORGS
    # leaves the org out, or with no marker, it gets today's 403. So an
    # unsigned Save of the member's own screen never gets a 202. A preview
    # (G4) asks for no card and spends none.
    allowed = not direct and not preview and app_requests.requests_allowed(
        user.organization_id)
    request_id = _request_id(request) if allowed else None
    delegated = allowed and (request_id is not None or _asks(request))
    out.chat_render = delegated
    with preview_scope(preview):
        async with _tenant_session() as db:
            package, ref = await _check(db, user.email, pid, action, out, direct, delegated,
                                        preview, org=user.organization_id,
                                        may_use=user.has_permission)
            _stop_outside(user, ref, out)
            await _close_lost(db, user, package, ref, request_id, out)
        # Fix round 2: where an ask works (the org flag, an object write, a person
        # present), the text of approval_required names the step: ask=1.
        out.can_ask = (allowed and ref is not None
                       and (ref.source, ref.op) in DELEGATED_EXECUTORS
                       and not no_person_present())
        # STU-L1e: after the first check, so another org got the one 404 and a
        # viewer got read_only first.
        _mark_click(out, ref, click, direct, preview, user.organization_id)
        # BRAIN-9a: an agent reads no export of another app.
        out.refusal = out.refusal or _export_refusal(user, ref)
        # E3-2a: a bound view that this action cannot submit stops the call here.
        fits = ref is None or out.refusal is not None or not _view_refused(
            package, action, None, out)
        # STU-L1e: a click call of another source keeps the refusal above, so it
        # never reaches the catalog class or a door op.
        # CONN-1: a read of a published app's connection is answered here.
        answered = await _connection_call(request, user, pid, action, out, ref, direct, preview)
        if ref is not None and not answered and fits and out.uses is not None and not out.click \
                and ref.source not in ("object", "logic", APP_EXPORT):
            try:
                out.cls = await _catalog_class(out.uses, user)
            except Exception as exc:
                _log.warning("studio.invoke.catalog_failed", error=type(exc).__name__)
                out.catalog_down = True
            else:
                # J2a: a viewer gets read_only for a class B or C action, also
                # in a preview (G4), so a viewer never gets a simulated send.
                core = _core_write_of(ref, user.organization_id)
                out.refusal = refusal_for(
                    ref, out.cls, viewer=out.viewer, preview=preview,
                    door_ops=flags.door_ops_allowed(user.organization_id),
                    live=live_preview_on(user.organization_id),
                    delegated=delegated, core_write=core is not None)
                # BRAIN-8c: a viewer too. The words of the refusal name ask=1.
                out.can_ask = (allowed and core is not None and user.agent is None
                               and not no_person_present())
                if out.refusal is None and core is not None and not preview:
                    await _run_core_write(request, user, pid, action, core, request_id, out)
                elif out.refusal is None and _key(ref) == DOOR_OP and out.cls == "A":
                    # B2b-2b: a class A door op runs as the caller, a viewer
                    # too. The app's own gates decide. A read in a preview is
                    # a real read (G4).
                    out.refusal, door = _door_op_of(ref, user)
                    if out.refusal is None and door_op.repeated(request.headers):
                        # Two values of one identity header name no single caller.
                        out.fail = _Fail("refused", BAD_INPUT, HTTPException(
                            status_code=400,
                            detail={"code": BAD_INPUT, "message": REPEATED_HEADERS}))
                    elif out.refusal is None:
                        await _run_executor(request, user, pid, action, out, direct,
                                            delegated, DOOR_OP_MODE, None, preview, door)
                elif out.refusal is None and ref.source == "mcp":
                    # I11a: refusal_for opens only a class A tool in a preview,
                    # with the switch on. The live read checks the rest.
                    await _run_live(request, user, pid, action, out)
                elif out.refusal is None:
                    _no_executor(out, preview)
        elif ref is not None and not answered and fits and out.refusal is None:
            mode = _mode(ref, direct, delegated, request_id, preview)
            if mode in _DELEGATED_MODES and no_person_present():
                # AUTO-7a: nobody sees the card of a run with no person present,
                # so it opens none and spends none. The mark is a ContextVar: it
                # binds an in-process caller, and an HTTP call does not carry it.
                out.refusal = NO_PERSON
            else:
                # D13c: a render has its own flow (_run_mode), and each other
                # object action runs in _run_executor.
                await _run_mode(request, user, pid, action, out, ref, direct, delegated,
                                mode, request_id, preview)
        if not out.audited:
            await record_app_audit_bound(app_id=package.id, user_email=user.email,
                                         kind="action", detail=_audit_detail(out))
        # C3: after the commit of the write, so no event names a rolled back change.
        await _emit_record_event(out, str(user.organization_id or ""))
        await _emit_logic_events(out, str(user.organization_id or ""))
        await _emit_form_event(out, str(package.id), str(user.email))
    return _answer(out)
