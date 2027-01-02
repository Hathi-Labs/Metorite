"""The package routes of AI Studio (STU-A5, ``ai_studio.md`` §14 A5 and A5c-1).

Nine routes over the package store (A3 and A4, ``studio/packages_store.py``)
and the object store (C1, ``studio/objects_store.py``). They register on the
router of ``actions.py``, as ``skills.py`` and ``invoke.py`` do, so
``main.py`` mounts no second router. The gate ``require_feature_router
("studio")`` and the prefix ``/studio`` hold here too (J1).

=======================================  ======================================
``POST /packages``                       create a package from a manifest (201)
``GET /packages``                        the packages of the caller, no manifest
``GET /packages/{id}``                   one package, its manifest and objects;
                                         a viewer reads the installed version
                                         and ``?live=1`` gives the owner the
                                         published version (STU-RUN-2)
``PUT /packages/{id}/draft``             replace the draft manifest
``GET /packages/{id}/tree``              the draft as a folder (ONE-3)
``PUT /packages/{id}/tree``              save changed files of the folder
``POST /packages/{id}/tree/check``       check changed files, write nothing
``POST /packages/tree``                  a new private draft from a folder
``POST /folder/check``                   check a whole folder, write nothing
``POST /packages/{id}/versions``         publish the draft, project its objects
``GET /packages/{id}/versions``          a page of 100 versions, no manifest
``GET /packages/{id}/versions/{n}``      one version, its manifest and hashes
``GET /packages/{id}/revisions``         a page of 100 draft revisions (G17)
``GET /packages/{id}/revisions/{seq}``   one revision, its manifest and diff
``POST .../revisions/{seq}/revert``      revert the draft to a revision (G17)
``GET /packages/{id}/delete-preview``    what a delete removes, and its token
``DELETE /packages/{id}``                delete the package (200 or 202)
``GET /packages/{id}/install/consent``   what an install at a scope asks the
                                         installer to agree to
``POST /packages/{id}/install``          an org or group install (201 or 200)
``DELETE /packages/{id}/install``        remove an org or group install (200)
``PUT /packages/{id}/install/run-as``    name the member of a run with no
                                         viewer, or clear it (200)
``POST /packages/{id}/install/run-as/``  the named member consents (200)
``consent``
``DELETE .../install/run-as/consent``    the named member withdraws it, or
                                         declines (200)
``GET /run-as/consent``                  the installs that name the session
                                         member in ``run_as`` (STU-B6c-3b)
``POST /packages/{id}/keep``             keep the private install (200)
``POST /packages/{id}/restore``          restore the private install (200)
``GET /packages/{id}/lifetime``          the lifetime of the private install
``GET /packages/{id}/install/roles``     the roles of one install, what each role
                                         opens and who gets it (SHARE-1g-1)
``PUT /packages/{id}/install/roles``     set the role map of one install
``POST .../install/roles/check``         what one change of the roles does, before
                                         it happens (WS-STU SHARE-1c-3a)
``GET /packages/{id}/audience``          who can use the app, for its owner only
                                         (WS-STU SHARE-3a-1)
``POST /packages/{id}/share/check``      what a share or an unshare does, before
                                         it happens (WS-STU SHARE-3a-3a)
``POST /packages/{id}/versions/{n}/``    the owner asks for the approval for
``approval``                             the org (202)
``GET /approvals?state=pending``         what waits for an approval (holders)
``GET /approvals/{id}/versions/{n}``     the files, scopes and runs of one
                                         pending version (holders, SBX-6c)
``POST .../approval/approve``            a holder approves one version (200)
``POST .../approval/reject``             a holder rejects one version (200)
``POST .../approval/account``            a holder approves the org account of
                                         one version (200, WS-STU I9b-2)
=======================================  ======================================

**The switch.** The first line of each handler reads ``STUDIO_ORGS``. An org
outside it gets 404 ``Not found`` for each body, because the handler takes
the raw request and reads no byte before that line. Fence:
``test_each_handler_checks_the_switch_first``.

**Tenancy and the member (R5).** The org is the bound session
(``_tenant_session()``), and the member is ``user.email``. No route reads an
org, a member or a package from the body. A key such as ``owner_email`` or
``organization_id`` in a body changes nothing. A bad id, a package of another
member, a package of another org and an App Workshop app all answer 404
``Not found``. An answer names no owner. The exceptions are the read of
J2a and the list of an approver of J2b-1, below.

**The approval for the org (WS-STU J2b-1, path A, owner 2026-11-13).** Four
routes call the one writer of ``app_versions.review_status``
(``store.request_org_approval``, ``approve_version`` and ``reject_version``)
and its one read (``store.list_pending_versions``). Each reads
``STUDIO_ORGS``, then ``PACKAGE_HOST_ORGS`` (404, no session). The owner asks
with ``POST /packages/{id}/versions/{n}/approval``: 202 ``pending``, and a
second ask writes nothing. A holder of ``studio:publish`` reads ``GET
/approvals?state=pending``: each pending version of the bound org, with its
FULL manifest. Each other caller gets 403. A holder approves or rejects one
version with ``POST .../approval/approve`` or ``.../reject``. The handler
passes ``user.has_permission(SHARE_RIGHT)`` to the store, and the store
refuses the rest (403). The publisher and the owner cannot approve (403,
PKG-Q10). The one exception is the org install of STU-CF-1a (``_org_gate``,
``STUDIO_SELF_INSTALL_ORGS``). A version that nobody asked for (``auto``), another org and an id
that names nothing get 404, so a holder learns nothing of a private package.
Another state is 409 ``review_conflict``. The store writes the audit row in
the same transaction. The chat twins of these four routes are J2b-3a
(``studio_tools.studio_request_approval``, ``studio_list_approvals``,
``studio_approve`` and ``studio_reject``). The twin of a share is
SHARE-3a-3b.

**The read of a member who is not the owner (WS-STU J2a).** ``GET
/packages/{id}`` reads the owner first, and that answer does not change.
When the owner read misses and ``PACKAGE_HOST_ORGS`` holds the org, the
route reads the app through ``package_host/viewer.py``: the install that
the sidebar shows to the member. The answer holds the INSTALLED version
(``access: viewer``, ``version``, its manifest and its hash), never the
draft. The objects are the rows that the installed version names, with only
the fields and the rules of that version (``viewer.InstalledApp.project``,
because a later publish adds fields to the rows). A draft,
a paused, an archived and an expired install give 404, and so does each
read while the switch is off. Each other route stays the owner's.

**The order of the checks.** The switch, then the id. A body route on a
package then reads the raw body, then reads the package as the member, then
parses the body. The body read stops past :data:`MAX_BODY_BYTES` (413), and no
session is open during it, so a big body costs no read of the database. A 413
says nothing about the package, so a stranger can get it too. The parse comes
after the owner read, so a bad body cannot tell a stranger that the package
exists. The store checks the owner again under its own row lock.

**The rule: the manifest is the only source, and publish projects it into
rows.**

1. No route defines an object by hand. Only the draft manifest does.
2. A draft save writes no object row. Rows follow the last published version.
3. A publish runs ``publish_version`` and then ``objects_store.sync_objects``
   on the manifest of the NEW version (the immutable copy), in ONE
   ``tenant_session``. A refusal raises, the session rolls back, and no
   version row stays. After each publish, the rows equal the objects of the
   live version.
4. ``pages`` and the other parts of a manifest are not rows. A sync ignores
   them.

**One lock order.** The ``apps`` row ``FOR UPDATE`` (inside
``publish_version``), then the org advisory lock (inside ``sync_objects``).
``define_object`` takes them the other way, so ``sync_objects`` is its only
caller. Fences: ``test_define_object_has_one_caller`` and
``test_each_publish_or_rollback_is_followed_by_a_sync``. A5b adds ``rollback``
here and must call ``sync_objects`` after it.

**The install (WS-PKG PKG-8a).** While ``PACKAGE_HOST_ORGS`` holds the org, a
publish keeps one private install of the owner at the new version, after the
sync and in the same session (``package_host/studio_app.py``). The org lock of
the install store comes after the two locks above. A refusal of the install
store is 409 or 422 with its ``detail_for`` of the member, and it rolls the
publish back. With the switch off, a publish writes no install.

**The origin of a publish (WS-PKG PKG-12, ``package_host.md`` §6.2 step 1).**
The body may hold ``origin``: ``chat`` or ``ide`` (:data:`ORIGINS`). With no
``origin``, the publish is ``ide``. Each other value is 422. The chat tool
``studio_publish`` sends ``chat``, and the Studio IDE sends nothing. A first
publish from chat writes the private install with ``ends_at`` 30 days after
now (``host_store.CHAT_ENDS``). A publish from the IDE writes no end date. A
later publish keeps the end date that the install holds (``set_version``).
The route takes no date, org or member from the body (R5).

**The org and group install (WS-PKG PKG-8b, ``package_host.md`` §6.1).**
``POST /packages/{id}/install`` with the body ``{"scope": "org"}`` or
``{"scope": "group:<slug>"}``. The scope comes from the body, and the member
and the org come from the session. The order: the two switches
(``STUDIO_ORGS``, then ``PACKAGE_HOST_ORGS``, each 404 with no session), the
id, the raw body (at most :data:`MAX_INSTALL_BODY_BYTES`), the owner read
(404), the scope and the optional ``version`` (422), then the right (403).
Each scope needs ``studio:publish`` (D180.3: the verb gates the share to
others), and the check fails closed. A group install also needs a group of
that name in the bound org (``host_store.group_exists``, else 403
``unknown_group``). The caller need not be a member of the group. Then one
session locks the ``apps`` row ``FOR KEY SHARE`` (``store.lock_for_install``,
404 when it is gone) and reads the live version: 409 ``not_published`` when
there is none, and 409 ``version_changed`` when the body names another
version. It keeps the install at that version and writes one ``app_audit``
row (kind ``action``, op ``package.install``) in the same transaction. The
answer is 201 for a new install and 200 for a move. A store refusal is its
``detail_for`` of the member. A later publish does not move an org or group
install, so the holder approves a new version with a new call. Only the
owner reaches the route.

**The org branch since J2b-1 (path A).** An org install needs the live
version ``approved`` by another holder of ``studio:publish``. A paused
package is 423 ``package_paused``, the code of the door of J3a, even with
an approval. A live version in another state makes the route ask for the
approval (``store.request_org_approval``) and install nothing: 202
``{install: null, review_status: pending}``. A rejected live version is 409
``review_conflict``.

**The approval at each scope (SBX-6c, ``agent_sandbox.md`` §12.7 decision
7).** A package whose live version holds ``files`` is a code package. Its
group install and its share with people need the live version ``approved``.
Else the answer is 409 ``approval_required`` with the live ``version`` and
its ``review_status``, and the route writes no install, no grant and no
audit row. It asks for no approval: the owner asks with ``POST
.../versions/{n}/approval``. The check is ``_approval_gate`` over
``store.InstallTarget.approval_required``, after the row lock and before
each write. A declarative package keeps the behaviour of before. The run
read of SBX-6b (``store.runnable_tool_files``) is the real fence. This
refusal is for the screen of the member.

**The approver's read (SBX-6c, §12.7 decision 11).** ``GET
/approvals/{id}/versions/{n}`` gives the files, the ``tool.json`` scopes,
the ``runtime.packages`` and the last 5 ``user_tool_runs`` rows of one
``pending`` version, through ``store.tool_version_for_review``. Only a
holder of ``studio:publish`` reads it (403, with no session). A version in
another state, another org and an id that names nothing get 404.

**The install consent (WS-STU J6b-1, ``ai_studio.md`` §14 J6).**
``GET /packages/{id}/install/consent?scope=org`` or ``?scope=group:<slug>``
answers what the install at that scope asks the installer to agree to: the
live ``version``, the ``installed_version``, the ``consent`` of the live
manifest (``studio_consent.consent``, with the ``run_as`` member of the
install), its ``consent_hash`` (``studio_consent.consent_hash``), and the
lines of ``studio_consent.widens`` from the installed version to the live
one. ``widens`` is null when the scope holds no install. The checks are
those of the install up to the right: the two switches, the id, the owner
read, the scope (422), ``studio:publish`` (403), the group (403). The read
finds the install under the org lock (``host_store.install_at_scope``) and
writes nothing.

The install takes ``consent_hash`` in its body. A first install needs it, and
so does a move to a version that widens. A hash that is missing there, or a
hash that is not the hash of the live consent, is 409 ``consent_changed``
with the ``widens`` lines. That answer writes nothing, asks for no approval
and writes no audit row. A move that adds nothing needs no hash. The audit
row of an install holds the hash. The private install of a publish
(``_keep_install``) is the owner's own version, so it asks nothing.

**The org and group uninstall (WS-PKG PKG-8e, ``package_host.md`` §5.3).**
``DELETE /packages/{id}/install`` with the same body. The order is that of
the install, up to the right: the two switches, the id, the raw body, the
owner read (404), the scope (422), then ``studio:publish`` (403
``forbidden``). The route does not ask ``group_exists``, so an install of a
deleted group can go. One session then finds the install at the scope under
the org lock (``studio_app.remove_scope_install``), and ``remove_install``
deletes it. The FK cascades delete its claims and its extension values in
the same transaction, with one ``app_audit`` row (op ``package.uninstall``).
No install at the scope is 404 ``install_not_found``. The answer is 200
``{install, removed: true}``. The route takes no ``apps`` row lock, because
no statement of it checks a foreign key to ``apps``.

**The member of a run with no viewer (WS-STU B6a, ``ai_studio.md`` B6a).**
``PUT /packages/{id}/install/run-as`` with the body ``{"scope": "org" or
"group:<slug>", "run_as": <address> or null}``. The install at the scope
then names that member, and ``invoke.run_as_read`` reads as that member.
``null`` clears the value, and a body with no ``run_as`` is 422. The order
is that of the uninstall: the two switches (each 404 with no session), the
id, the raw body, the owner read (404), the scope (422), the shape of the
address (422 ``bad_run_as``), then ``studio:publish`` (403 ``forbidden``).
The right that installs the app names its member (D180.3).

* The member must hold ``feature:studio`` and be an active member of the
  bound org (``invoke.may_run_as``), and must see the install now
  (``resolve.install_seen_by``). Each miss is the same 422
  ``run_as_refused`` with one text, so the answer says nothing about another
  org. A clear asks none of them.
* One session finds the install at the scope under the org lock
  (``host_store.install_at_scope``, 404 ``install_not_found`` when none).
  Under that lock it checks again that the member is an active member of
  the org (``_member_in_org``, STU-B6c-1), with the same 422. So a purge
  that commits after ``may_run_as`` stops the change, and a purge that waits
  for the lock clears it. Then it checks the sight of the member, writes the
  value with
  ``host_store.set_run_as``, and writes one ``app_audit`` row (op
  ``package.run_as``, with the old value) in the same transaction. The
  route takes no ``apps`` row lock, because the UPDATE changes no key that a
  foreign key reads.
* The org and the caller come from the session. A key such as
  ``organization_id`` in the body changes nothing. No chat tool and no MCP
  pair reaches the route.

**The consent of the member (WS-STU B6c-2, D248.3).** A person who names
another member needs the consent of that member. ``host_store.set_run_as``
stamps the consent when the setter names self, and clears it on each other
change. ``POST /packages/{id}/install/run-as/consent`` with the body
``{"scope": "org" or "group:<slug>"}`` records the consent, and ``DELETE`` on
the same path withdraws it. The member is not the owner of the package, so
the routes take no owner read. The order: the two switches (each 404 with no
session), the id, the raw body, the scope (422), the session member as an
address, ``invoke.may_run_as``, then one session. In it,
``install_at_scope`` takes the org lock, then ``_member_in_org`` and
``install_seen_by`` check the member again, then
``host_store.set_run_as_consent`` writes the stamp only when ``run_as`` is
that member. A withdraw skips ``may_run_as``, ``_member_in_org`` and
``install_seen_by``, because it only removes a right. Each miss is the same 422 ``run_as_refused`` with one text
(``NO_RUN_AS_CONSENT``): another person, a member not named, no member named
and no install at the scope. A consent also misses for a member who does not
see the install. A withdraw does not. One
``app_audit`` row (op ``package.run_as_consent``) commits with the stamp. The
routes never write ``run_as`` or ``run_as_set_by``.

**The list of the named member (STU-B6c-3b).** ``GET /run-as/consent``
answers the active org and group installs of the bound org that name the
session member in ``run_as`` (``host_store.runs_named``), with the setter
and the consent. It takes the two switches and no right past the router
gate. The J6 screen and the Studio needs row read it.

**Keep and Restore (WS-PKG PKG-10d, ``package_host.md`` §6.2).**
``POST /packages/{id}/keep`` clears the end date of the private install of
the owner (``host_store.keep_install``). ``POST /packages/{id}/restore``
makes the archived private install of the owner active again, until 30 days
after ``archived_at``, with ``ends_at`` 30 days after now (PKG-Q7,
``host_store.restore_install``). The order: the two switches (each 404 with
no session), the id, then one session. In it, ``lock_for_install`` holds the
``apps`` row of a package of the member (404 for each other caller), then
``host_store.private_install_id`` finds the install of the member, then the
store call takes the org lock and the row lock.

* Only the owner acts, and only on the private install. The handler takes
  no body and no scope. So an org or a group install is never the target:
  such an install has no end date, and the uninstall of PKG-8e removes it.
  An owner with no private install gets 409 ``private_only``.
* The org and the member come from the session, and the time of a restore
  is the server clock (R5). No date, org or member comes from the request.
* A keep of an install with no end date changes nothing and answers 200
  with ``changed`` False. A store refusal is its ``detail_for`` of the
  member: 409 ``state_refused`` (a keep of an archived install, a restore of
  an install that is not archived), 409 ``restore_closed`` (the 30 days
  ended), 404 ``app_not_installable`` and 404 ``install_not_found``.

**The lifetime read (WS-PKG PKG-10e-1, ``package_host.md`` §6.2).**
``GET /packages/{id}/lifetime`` gives the state, ``ends_at``,
``archived_at`` and ``restore_until`` of the private install of the owner,
and ``now`` from the server clock. The order and the owner rule are the ones
of Keep and Restore (``_owned_private_install``). An owner with no private
install gets 200 ``{"install": null}``, not 409. The store read
(``host_store.read_lifetime``) takes no lock and writes no audit row.

**The share with people (WS-STU J2b-2, ``ai_studio.md`` §14 J2b-2).**
``POST /packages/{id}/share`` with ``{"people": [address, ...]}`` shares the
private install of the owner with named members of the org, through
``promotion.share_with_people``. The order: the two switches (each 404 with
no session), the id, then ``studio:publish`` (D180.3: 403 ``forbidden``
with no session), then the raw body (at most
:data:`MAX_SHARE_BODY_BYTES`). Then one session. In it,
``_owned_private_install`` holds the ``apps`` row ``FOR KEY SHARE`` first
(404 for each caller but the owner), and then finds the private install of
the owner (409 ``private_only`` when there is none). The store then takes
the org lock and the row lock of the install, and writes ``app_grants``.
One ``app_audit`` row (kind ``action``, op ``package.share``) commits with
the share. The answer is 200 ``{people: [...]}``. The sharer is the session
member, and no body key names the sharer, the org or the install (R5). A
store refusal is its ``detail_for`` of the member: 422 for a bad list, 409
for an install that is not private, active and kept, 403 ``not_owner`` and
404 ``install_not_found``. ``shared_by_another_owner`` is 409, because the
list is good and the state of the org refuses it.

**The check of a share (WS-STU SHARE-3a-3a,
``ai_studio_rows/SHARE-3a-3.md``).** ``POST /packages/{id}/share/check`` finds
people by name or address and gives a ``share_hash`` over all that it shows. It
takes no lock and writes nothing. The share takes ``version`` and
``share_hash`` back, and builds the same card under its locks. A difference is
409 ``version_changed`` or ``consent_changed``, and nothing is written. An
outside agent and a sandbox get 401 at the door. A dispatched run gets 404 on
the check, the share and the unshare.

**The per-person unshare (WS-STU J2b-5, ``ai_studio.md`` §14 J2b-5).**
``DELETE /packages/{id}/share/{email}`` takes the share back from one
person, through ``promotion.unshare_person``. The order is the order of the
share: the two switches, the id, ``studio:publish`` (403 with no session),
then the address (422 with no session). Then one session, in which
``_owned_private_install`` comes first. The store takes the org lock and
the row lock, and deletes only the share row that the owner made for that
person. A pause or an end date never blocks it. One ``app_audit`` row (op
``package.unshare``, the install, the person and ``removed``) commits with
it. The answer is 200 ``{removed: bool}``, and ``false`` is no error.

**The answers.** 422 holds ``{message, errors: [{path, message}]}`` with at
most :data:`MAX_PROBLEMS` errors. 409 holds ``{code, message, ...}``:
``package_exists`` and ``package_limit`` at create, ``objects_out_of_sync``
with ``problems`` at publish, and ``sandbox_tool_publish_refused`` at a
publish of a stored tool (SBX-5b1). 503 ``catalog_unavailable`` and ``store_busy``
(with ``Retry-After``) are the two waits that a retry can fix.

**The audit.** A publish writes its ``app_audit`` row inside the store
transaction (kind ``publish``). A create, and a sync that changed rows, write
a row through ``record_app_audit_bound`` (kind ``action``) after the session
closes. ⚠️ Never ``record_app_audit``: its unbound session writes no row under
FORCE RLS (task 1317). A draft save and a 404 write no row. The rows hold the
op, a hash, a size and names, and no manifest text. A keep that changes the
row and each restore write a row through ``record_app_audit_in`` (ops
``package.keep`` and ``package.restore``, PKG-10d). It commits with the write.

**The expected hash (STU-G1c review round 1).** A draft save takes the query
``?based_on=<hash>``, and a publish takes ``based_on`` in its body. The value
is ``studio_manifest.manifest_hash`` of the draft that the caller read. The
store compares it under the row lock: a different hash is 409
``draft_changed``, and nothing is written. So a save that lands between the
read of a publish and its POST cannot go live in place of the draft that was
checked, and of two saves of one read only one writes. With no ``based_on``
a route behaves as before. A value that is not 64 hex digits is 422.

**Record actions on a draft save (STU-G3c).** A draft save adds the record
actions that an object lacks, by ``acb_skills.studio_tools.complete_record_actions``,
the one rule of ``studio_save`` (STU-BETA-2). So an object that a member adds in
the Studio IDE opens with its five actions. The answer adds ``record_actions``
with the ``added`` ids and the ``skipped`` object names (the app is too big).
The ``based_on`` check reads the stored draft, so the addition never moves it.

**The draft files (G8a, task 4857).** ``GET /packages/{id}/files`` and
``PUT /packages/{id}/files?based_on=`` read and write the TS and TSX files of
the draft (``store.get_draft_files`` and ``store.save_draft_files``). Only the
owner reaches them, and each other caller gets the one 404 body. Each route
asks ``members_holding_studio`` BEFORE it opens its session, and passes the
answer to the store as ``studio_held`` (J7a). The store calls the code-right
gate under the row lock, and the route answers 403 ``code_off`` or
``code_paused``. A GET answers ``writable: false`` and the code then. A stale
``based_on`` is 409 ``draft_changed``, and a draft over the limits is 422
``limit_exceeded``. A save of an empty map clears the files with no gate
(G8b decision 4). No handler of this file calls the code right itself.

**A publish of the draft files (G8b, task 4858).** ``_publish_draft`` asks
``members_holding_studio`` BEFORE it opens its session and passes
``studio_held`` to ``store.publish_version``. The store asks the gate only
when the draft holds files, so a manifest publish never reads it (J7a,
acceptance 9). The body takes an optional ``files_based_on``: the
``draft_files_sha256`` of the read. A stale value is 409 ``draft_changed``.
A TS draft onto a stored tool is 409 ``sandbox_tool_publish_refused``.
``routes/studio/files.py`` serves the files of a record (D13b), not these.

**The compile results of the draft screens (G16c-1).** ``PUT
/packages/{id}/files/check`` keeps the result of one screen that the browser
of the author compiled, and ``GET`` of the same path gives the results of the
current draft hash. Both read the draft through ``_checked_draft``: the owner
only, and the gate must answer None. The store is
``studio/screen_checks.py``, a hash in the tenant Redis. The server never
compiles (D202.4).

**The layout report of the first page (LOOK-4c-1).** ``PUT
/packages/{id}/layout-report`` keeps one report that the browser of the owner
measured, and ``GET`` of the same path gives the report of the current
``manifest_hash``. Only the owner stores or reads, and the code right is not
necessary. The store is ``studio/layout_reports.py``, a key in the tenant
Redis. ``studio_layouts.md`` §11.7 owns it.

**The save history of a draft (G17 routes, task 5293,
``ai_studio_rows/G17.md``).** Three routes read the revisions of
``store.list_revisions`` and ``store.get_revision``, and call
``store.revert_to_revision``. Each handler reads ``STUDIO_ORGS`` first, then
``STUDIO_REVISIONS_ORGS`` (``flags.revisions_allowed``), and answers 404 with
no session when either is off. Only the owner reaches them, and each other
caller gets the one 404 body. The cursor ``before`` and ``seq`` are whole
numbers from 1, else 422. A revert needs ``?based_on`` (422
``based_on_required`` without it, 409 ``draft_changed`` when stale). The
optional ``?files_based_on`` is the ``draft_files_sha256`` of the read, and a
stale value is 409 ``draft_changed`` (task 5361). A read of no files gives
null, so the client sends ``store.EMPTY_FILES_SHA`` (the SHA-256 of ``{}``).
It takes the author from ``_draft_author``, and asks
``members_holding_studio`` before its session (``studio_held``). A revert
that would remove a published record type or field is 409
``revert_drops_live``. A revert that passes writes
one ``app_audit`` row (op ``package.revert``) through
``record_app_audit_bound``.

**Create.** There is no idempotency key. A second create with the same
manifest id by the same member answers 409 ``package_exists`` with the id of
the first. Two creates at the same moment can both pass, and that is
accepted. The template route takes an advisory lock of the member and the
manifest id first, so two of its calls cannot both pass. A member holds at most :data:`MAX_PACKAGES_PER_MEMBER` packages.

**The delete (A5c-1).** Two steps, with no state in the database. The owner
reads ``GET /packages/{id}/delete-preview``: each object with its field
count and its record count (up to 100,000), the versions, the installs, the
installs that reach another member, and the token ``confirm``. Then the
owner sends ``DELETE /packages/{id}`` with the body ``{"confirm": token}``
(at most :data:`MAX_DELETE_BODY_BYTES`). A missing or malformed token is
422. A token that is not the token of now is 409 ``counts_changed`` with the
new preview, and nothing is deleted. The owner reaches either route, and so
does the admin path below. Another member, another org and an App Workshop
app get 404, and no body key changes the member.

**The admin path (A5c-2).** A package whose owner left the org blocks the
org cap of objects, and only a delete frees the room. So a holder of
``admin:members:manage`` (:data:`ADMIN_RIGHT`, the seam of
``routes/admin/members.py``) may preview and delete the package of an owner
with no active ``app_user`` row in the bound org. ``_delete_mode`` decides
the path in one session, before the body parse: the owner read first, then
the right, then ``store.admin_may_delete``. The route sets ``as_admin``
itself. No body key and no query sets it. A plain member gets 404, and an
admin gets 403 ``owner_active`` for the package of an active owner. Each
step checks the owner again under the row lock, and a later step that finds
an active owner ends the call with 403 and the records that it removed. The
store writes each audit row with the admin as ``user_email`` and ``by:
"admin"``.

Each step runs in its own ``tenant_session``: the ``apps`` row ``FOR
UPDATE``, the org lock, then a chunk of records (``store.delete_package``).
No lock stays between two steps, so the other writes of the org run. The
last step of a delete deletes the ``apps`` row and writes the audit row in
the store, in one transaction. The answer is 200 ``{deleted: true}``, and
then each route answers 404 for the id.

A call ends at :data:`DELETE_BUDGET_SECONDS`. Each purge stops at that end,
and a step goes on only while one more step fits. Else the step is the last
of the call. In its own transaction it writes a partial audit row (op
``package.delete.partial``, the records of this call) and builds the
preview of now. The answer is 202 ``{deleted: false, remaining, confirm}``,
and the caller sends the DELETE again with the new ``confirm``. Each call
that ends with records left logs ``studio.packages.delete_partial``.

A later step checks the object names of the preview that the member
confirmed. A name that a publish added between two steps ends the call with
409 ``counts_changed``, the new preview, ``records_removed`` and a text that
names that count. A ``store_busy`` on a later step ends the call with 202,
because the earlier steps hold, or with 503 when the preview is busy too. A
step waits at most 1 s for the ``apps`` row. When another call deleted the
package between two steps, the answer is 404. Each of these ends writes the
partial audit row of the earlier steps.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import re
import time
import uuid
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, NamedTuple

from acb_auth import UserContext, get_current_user
from acb_auth.access import members_with_feature
from acb_auth.agent_tokens import read_live_connection
from acb_common import get_logger
from acb_common import studio_templates as templates
from acb_common.db import BackgroundSlotTimeout, mark_background, release_background
from acb_common.maps_flag import maps_on
from acb_common.studio_consent import consent, consent_hash, widens
from acb_common.studio_fields import NORMAL
from acb_common.studio_flags import app_index_on, app_roles_on, code_first_on, connection_reads_on
from acb_common.studio_folder import (
    FolderRefused,
    file_sha,
    folder_path,
    other_paths,
    place_errors,
    tree_sha,
    unbound_views,
)
from acb_common.studio_limits import ERROR_CODES, LIMIT_EXCEEDED
from acb_common.studio_manifest import manifest_hash
from acb_common.studio_query import QueryError
from acb_common.studio_sensitivity import field_reads
from acb_skills import studio_child
from acb_skills.studio_checks import MAX_FOLDER_FILES
from acb_skills.studio_record_actions import complete_record_actions
from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import (
    audience,
    promotion,
    role_check,
    role_facts,
    share_check,
    studio_app,
    viewer,
)
from gateway.package_host import resolve as host_resolve
from gateway.package_host import store as host_store
from gateway.package_host.flags import package_host_allowed
from gateway.routes.admin._run_as import holds_studio
from gateway.routes.apps._common import record_app_audit_bound, record_app_audit_in
from gateway.routes.projects.core import ACTOR_VIA, capture_actor_via, resolve_organization_id
from gateway.routes.studio import actions, flags, invoke
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.invoke import PACKAGE_PAUSED, PAUSED_STATUS, PAUSED_TEXT
from gateway.studio import (
    account_approvals,
    account_queue,
    app_exports,
    app_index,
    data_backups,
    data_publish,
    layout_reports,
    objects_store,
    record_vectors,
    screen_checks,
    views_store,
)
from gateway.studio import catalog as studio_catalog
from gateway.studio import packages_admin_list as admin_list
from gateway.studio import packages_store as store
from gateway.studio import screen_imports as screen_import_check
from gateway.studio.access import members_holding_studio

__all__ = ["ADMIN_RIGHT", "COUNTS_CHANGED", "DELETE_BUDGET_SECONDS", "DRAFT_CHANGED",
           "FILES_UNNAMED", "MAX_BODY_BYTES", "MAX_DELETE_BODY_BYTES", "MAX_PACKAGES_PER_MEMBER", "MAX_PROBLEMS",
           "OWNER_ACTIVE", "SANDBOX_TOOL_PUBLISH_REFUSED", "VERSIONS_PAGE", "router"]

_log = get_logger("gateway.studio.packages")

#: The most bytes of one body (1.25 MiB). A manifest holds 1 MiB at most.
MAX_BODY_BYTES = 1280 * 1024
#: The most packages that one member holds in one org.
MAX_PACKAGES_PER_MEMBER = 100
#: The most errors or problems in one answer.
MAX_PROBLEMS = 25
#: The most names in the audit row of a sync.
MAX_AUDIT_NAMES = 50
#: The header value of a 503 ``store_busy``, in seconds.
RETRY_AFTER = "2"
#: The most versions in one page of the versions list.
VERSIONS_PAGE = store.MAX_VERSIONS_PAGE
#: The most bytes of the body of a delete (4 KiB). It holds the token only.
MAX_DELETE_BODY_BYTES = 4 * 1024
#: The longest run of the steps of one delete call, in seconds. Each purge
#: stops at the end of the budget, and a step goes on only while one more step
#: (``store.STEP_SECONDS``) fits. Past it, the last step builds the token of a
#: 202, so one count of ``objects_store.COUNT_TIMEOUT_MS`` can run after the
#: budget. The sum stays below the client timeout of the chat tool
#: (``acb_skills.studio_tools._send``). Fence:
#: ``test_the_worst_call_ends_before_the_chat_tool_gives_up``.
DELETE_BUDGET_SECONDS = 8.0
#: The most bytes of the body of an install (4 KiB). It holds the scope only.
MAX_INSTALL_BODY_BYTES = 4 * 1024
#: The most bytes of the body of an approve (1 KiB, CE-4a). It holds
#: ``files_sha256`` only.
MAX_APPROVE_BODY_BYTES = 1024
#: The right of an org or a group install: the share verb (D180.3,
#: ``package_host.md`` §6.1). The install, the uninstall, and the list,
#: the approve and the reject of J2b-1 read it. SHARE-1a: the two roles routes
#: read it in ``_roles_gate``. The fence lists each reader:
#: ``test_studio_route_gate_scan.py::test_the_share_verb_is_read_by_the_install_only``.
SHARE_RIGHT = "studio:publish"
#: The right of the admin path of a delete (A5c-2): the right that manages the
#: members of the org (``routes/admin/members.py``). Only ``_delete_mode``
#: reads it, and no other code of ``routes/studio`` names the right. Fence:
#: ``test_studio_route_gate.py::test_the_admin_right_is_read_by_the_delete_mode_only``.
ADMIN_RIGHT = "admin:members:manage"
_DIGITS = re.compile(r"[0-9]{1,10}", re.ASCII)
_HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)

PACKAGE_EXISTS = "package_exists"
PACKAGE_LIMIT = "package_limit"
OBJECTS_OUT_OF_SYNC = "objects_out_of_sync"
CATALOG_UNAVAILABLE = "catalog_unavailable"
STORE_BUSY = "store_busy"
BODY_TOO_LARGE = "body_too_large"
DRAFT_CHANGED = "draft_changed"
#: G17 routes (task 5293): the 422 of a revert with no ``?based_on``.
BASED_ON_REQUIRED = "based_on_required"
#: G17 routes: the 409 of a revert that would remove a published record type
#: or field (``store.RevertDropsLive``, the rule of the G5 undo).
REVERT_DROPS_LIVE = "revert_drops_live"
#: The ``reason`` of a 409 ``draft_changed`` when a publish of a draft with
#: files names no ``files_based_on`` (G16a, task 4887). The code stays
#: ``draft_changed``. A race has no ``reason``.
FILES_UNNAMED = "files_unnamed"
#: The 409 of a plain publish of a stored tool (SBX-5b1, ``agent_sandbox.md``
#: §12.6 decision 12). The store raises ``ToolPublishRefused``.
SANDBOX_TOOL_PUBLISH_REFUSED = "sandbox_tool_publish_refused"
#: The origin of a publish from chat (PKG-12). The chat tool sends it.
ORIGIN_CHAT = "chat"
#: The origin of a publish with no ``origin`` in its body: the Studio IDE.
ORIGIN_IDE = "ide"
#: The closed set of origins of a publish (PKG-12).
ORIGINS = frozenset({ORIGIN_CHAT, ORIGIN_IDE})
COUNTS_CHANGED = "counts_changed"
NOT_PUBLISHED = "not_published"
VERSION_CHANGED = "version_changed"
FORBIDDEN = "forbidden"
UNKNOWN_GROUP = "unknown_group"
#: The 403 of the admin path for the package of an active owner (A5c-2).
OWNER_ACTIVE = "owner_active"
UNKNOWN_TEMPLATE = ("The template is not in the registry. Send an id that GET /studio/templates "
                    "lists.")
#: Task 5554: the code of a reference app whose screen files this build does not hold.
TEMPLATE_FILES_MISSING = "template_files_missing"
TEMPLATE_FILES_MISSING_TEXT = ("This ready app is missing its screens on this server, so it cannot "
                               "start. Nothing was created. Try again after the next update.")

TEMPLATE_OFF = ("This app is not open for your organization yet, so it was not published. "
                "Ask an admin to turn it on.")
CATALOG_DOWN = "The action catalog is not available now, so try the publish again later."
BODY_OVER_CAP = "This body is too large, so send a smaller manifest."
#: G8a. The 413 of ``PUT .../files``. The code stays ``body_too_large``.
FILES_BODY_OVER_CAP = ("The files are too large to save in one request, so remove a file or "
                       "make the files smaller.")
NOT_JSON = "The body must be a JSON object."
TOO_DEEP = "The body nests too deep to read. Flatten it."
BAD_CURSOR = "The cursor before is a version number, so send a whole number from 1."
BAD_VERSION = "The version is a whole number from 1, so send a version that the list names."
BAD_HASH = ("based_on is the hash of the draft that you read: 64 hexadecimal digits. Send it, "
            "or leave it out.")
BAD_ORIGIN = "origin is chat or ide. Send one of the two, or leave it out."
BAD_CONFIRM = ("confirm is the token of the delete preview: 64 hexadecimal digits. Read the "
               "preview, then send its token.")
NO_SHARE_RIGHT = ("Only a holder of studio:publish installs an app for the organization or "
                  "for a group. Ask the owner of your organization for that right.")
NO_REMOVE_RIGHT = ("Only a holder of studio:publish removes an app from the organization or "
                   "from a group. Ask the owner of your organization for that right.")
NO_SUCH_GROUP = ("Your organization has no group with this name, so nothing was installed. "
                 "Check the name of the group, then install again.")
BAD_VERSION = ("version is the live version that you approve: a whole number from 1. Send it, "
               "or leave it out.")
LIVE_MOVED = ("The live version of this app changed after your read, so nothing was "
              "installed. Read the live version, then install it again.")
NOT_LIVE = ("This app has no published version, so nothing can be installed. Publish it "
            "first, then install it again.")
#: J6b-1: the 409 of an install that the installer did not agree to as it is.
CONSENT_CHANGED = "consent_changed"
CONSENT_MOVED = ("This install asks for more than you agreed to, so nothing was installed. "
                 "Read the consent of the install, then send its consent_hash.")
#: CE-4a: the 422 of a ``files_sha256`` that is not 64 hexadecimal digits.
BAD_FILES_SHA = ("files_sha256 is the hash of the files that you read: 64 hexadecimal "
                 "digits. Send it, or leave it out.")
BAD_CONSENT_HASH = ("consent_hash is the hash of the consent that you read: 64 hexadecimal "
                    "digits. Send it, or leave it out.")
#: B6a: the one refusal of each member that cannot be the member of a run
#: with no viewer. One code and one text, so the answer says nothing about
#: another org.
RUN_AS_REFUSED = "run_as_refused"
NO_RUN_AS_MEMBER = ("The member must be an active member of your organization who holds "
                    "feature:studio and sees this install now. Name another member, or send "
                    "null to clear it.")
NO_RUN_AS_KEY = "Send run_as: the address of a member, or null to clear it."
NO_RUN_AS_RIGHT = ("Only a holder of studio:publish names the member that an app runs as. "
                   "Ask the owner of your organization for that right.")
NO_INSTALL_FOR_RUN_AS = ("This app has no install at this scope, so nothing changed. Check "
                         "the scope, then try again.")
#: WS-STU B6c-2: the one text of each refusal of the consent routes. The code
#: is RUN_AS_REFUSED. It is the same for each miss, so the answer says
#: nothing about the install, its member or another org.
NO_RUN_AS_CONSENT = ("Only the member that this install runs as can give or withdraw this "
                     "consent, and that member must hold feature:studio and see the install.")
#: WS-STU B6c-2: the op of the audit row of a consent and of its withdraw.
RUN_AS_CONSENT_OP = "package.run_as_consent"
#: The refusal of a Keep or a Restore when the owner has no private install
#: of the app (PKG-10d). It names the rule.
PRIVATE_ONLY = "private_only"
NO_PRIVATE_INSTALL = ("Keep and Restore act only on your own private install, and this app has "
                      "none. An org or a group install has no end date, so it needs no Keep.")
#: The 409 of a review move that the state of the version does not allow
#: (J2b-1). The answer names the state that the store read.
REVIEW_CONFLICT = "review_conflict"
#: WS-STU I9b-2: the 409 of an account approval whose org row has a new
#: consent id since the read of the admin. Nothing was written.
ACCOUNT_CHANGED = "account_changed"
#: The one state that ``GET /approvals`` reads (J2b-1).
PENDING = "pending"
BAD_STATE = "state is pending, the one state that this list reads. Send it, or leave it out."
BAD_PATH_VERSION = ("The version is a whole number from 1. Send a version that the versions "
                    "list names.")
NO_REVIEW_RIGHT = ("Only a holder of studio:publish reads the apps that wait for an approval. "
                   "Ask the owner of your organization for that right.")
#: SBX-6c (``agent_sandbox.md`` §12.7 decision 7): the 409 of a group install
#: or a share with people of a code package whose live version is not
#: approved. The answer names the live version and its state.
APPROVAL_REQUIRED = "approval_required"
#: STU-CF-1a (review P3): true with the flag on too. There, the owner approves
#: the live version in the org install, so the text names no approver.
NEEDS_APPROVAL = ("This app runs code, so its live version needs an approval for your "
                  "organization first. Nothing was installed or shared. Ask for the approval, "
                  "or install the app for your organization, then try again.")
#: STU-CF-1a: the 403 of a self approval that an agent, a dispatched run or a
#: sandbox call asks for. Only the person who owns the app approves it.
SELF_INSTALL_AGENT = ("An agent or a run cannot approve this app for your organization, so "
                      "nothing was installed. Open the app in Studio and install it yourself.")


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND)


def _unprocessable(message: str, errors: list[dict[str, str]] | None = None) -> HTTPException:
    return HTTPException(status_code=422, detail={"message": message, "errors": errors or []})


def _package_id(raw: str) -> str:
    """The id as the store reads it. A bad id names nothing, so it is 404."""
    try:
        return str(uuid.UUID(raw))
    except (ValueError, TypeError, AttributeError):
        raise _not_found() from None


def _based_on(raw: object, path: str = "$.based_on", message: str = BAD_HASH) -> str | None:
    """The expected hash of the stored draft, or None when the caller sends
    none. Any other value than 64 hex digits is 422, and the error names
    *path*: ``$.based_on`` in a body, ``?based_on`` in a query. It says
    nothing about the package."""
    if raw is None:
        return None
    if isinstance(raw, str) and _HASH.fullmatch(raw.strip().lower()):
        return raw.strip().lower()
    raise _unprocessable(message, [{"path": path, "message": message}])


def _origin(raw: object) -> str:
    """The origin of a publish (PKG-12): ``chat``, or ``ide`` when the body
    holds none. Each other value is 422 at ``$.origin``.

    ⚠️ A browser can send ``chat`` too. That is harmless: the origin only
    sets the end date of the private install of the session member, on the
    first publish of their own package. It reaches no other member, org or
    install, and the member can keep the install (§6.2 step 2)."""
    if raw is None:
        return ORIGIN_IDE
    if isinstance(raw, str) and raw in ORIGINS:
        return raw
    raise _unprocessable(BAD_ORIGIN, [{"path": "$.origin", "message": BAD_ORIGIN}])


def _cursor(raw: str | None, message: str = BAD_CURSOR) -> int | None:
    """The ``before`` cursor of the versions list, or of the revisions list
    (G17): a number from 1 to the most that the store holds, or None. Any
    other value is 422 with *message*, before a read of the database. It says
    nothing about the package."""
    if raw is None:
        return None
    if _DIGITS.fullmatch(raw) and 1 <= int(raw) <= store.MAX_VERSION:
        return int(raw)
    raise _unprocessable(message, [{"path": "before", "message": message}])


@contextlib.contextmanager
def _store_errors() -> Iterator[None]:
    """The refusals of the two stores as HTTP answers. A refusal that raises
    inside a session block rolls the whole session back."""
    try:
        yield
    except store.PackageStoreError as exc:
        raise _unprocessable(
            str(exc),
            [{"path": e.path, "message": e.message} for e in exc.errors[:MAX_PROBLEMS]],
        ) from None
    except objects_store.ObjectsOutOfSync as exc:
        raise HTTPException(status_code=409, detail={
            "code": OBJECTS_OUT_OF_SYNC,
            "message": "The objects of the manifest do not fit the stored objects. "
            "Nothing was published.",
            "problems": [
                {"kind": p.kind, "object": p.object, "field": p.field, "rule": p.rule,
                 "message": p.message, "budget": bool(p.budget)}
                for p in exc.problems[:MAX_PROBLEMS]],
        }) from None
    except store.DraftChanged as exc:
        detail = {"code": DRAFT_CHANGED, "message": str(exc)}
        if isinstance(exc, store.DraftFilesUnnamed):
            detail["reason"] = FILES_UNNAMED
        raise HTTPException(status_code=409, detail=detail) from None
    except store.ToolPublishRefused as exc:
        raise HTTPException(status_code=409, detail={
            "code": SANDBOX_TOOL_PUBLISH_REFUSED, "message": str(exc)}) from None
    except FolderRefused as exc:  # ONE-3 rule 4: a path that no round trip keeps
        raise HTTPException(status_code=409, detail=_encodable({
            "code": exc.code, "message": str(exc), "path": exc.path})) from None
    except store.ModuleReadOnly as exc:  # CE-3a: a member save keeps each module
        raise HTTPException(status_code=409, detail={
            "code": exc.code, "message": str(exc)}) from None
    except store.RevertDropsLive as exc:  # G17 routes: the rule of the G5 undo
        raise HTTPException(status_code=409, detail={
            "code": REVERT_DROPS_LIVE, "message": str(exc),
            "problems": [
                {"kind": p.kind, "object": p.object, "field": p.field, "message": p.message}
                for p in exc.problems[:MAX_PROBLEMS]],
        }) from None
    except store.CodeRefused as exc:  # G8a: the code-right gate, nothing written
        raise HTTPException(status_code=403, detail={
            "code": exc.code, "message": ERROR_CODES[exc.code]}) from None
    except store.FilesLimitExceeded as exc:  # G8a: the limits of the browser kind
        raise HTTPException(status_code=422, detail={
            "code": exc.code, "message": ERROR_CODES[exc.code], "errors": []}) from None
    except objects_store.StoreBusy as exc:
        raise HTTPException(
            status_code=503, detail={"code": STORE_BUSY, "message": str(exc)},
            headers={"Retry-After": RETRY_AFTER}) from None
    except RecursionError:
        raise _unprocessable(TOO_DEEP) from None


def _check_stopped(exc: studio_child.CheckStopped) -> HTTPException:
    """STU-ISO-1. The answer when a large check gave no verdict. Nothing was saved."""
    return HTTPException(
        status_code=exc.status, detail={"code": exc.code, "message": str(exc)},
        headers=None if exc.retry_after is None else {"Retry-After": exc.retry_after})


def checks_apart[**P, T](fn: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    """STU-ISO-1. *fn* owns a whole session, and a check of the store in it can be large.
    Such a check leaves the session, runs in a child, and then *fn* runs again from its
    start (``studio_child.replay``). So *fn* writes nothing outside its session before
    its last check. A check with no verdict is an HTTP refusal, and nothing is saved.
    Fence: ``test_studio_checks_off_the_loop.py``."""
    run = studio_child.apart(fn)

    @functools.wraps(fn)
    async def answered(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await run(*args, **kwargs)
        except studio_child.CheckStopped as exc:
            raise _check_stopped(exc) from None

    return answered


@contextlib.asynccontextmanager
async def write_session() -> AsyncIterator[Any]:
    """STU-ISO-1. The tenant session of a write of a draft or a version, with the bounds
    of ``store.bound_writes``. Past a bound the answer is 503 ``store_busy``."""
    try:
        async with _tenant_session() as db:
            await store.bound_writes(db)
            yield db
    except Exception as exc:
        if not store.past_bound(exc):
            raise
        raise HTTPException(
            status_code=503, detail={"code": STORE_BUSY, "message": WRITE_BUSY},
            headers={"Retry-After": RETRY_AFTER}) from None


#: STU-ISO-1. The words of a write that waited too long.
WRITE_BUSY = ("Another change of this app runs now, or the save took too long, so nothing was saved. "
              "Try again in a minute. If it stops again, tell the support team.")


async def _read_body(request: Request, cap: int = MAX_BODY_BYTES) -> bytes | None:
    """The bytes of the body, or None past *cap*. The read stops at the
    first chunk past the cap."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > cap:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


async def _raw_body(request: Request, cap: int = MAX_BODY_BYTES,
                    message: str = BODY_OVER_CAP) -> bytes:
    """The bytes of the body. No session is open during the read. A body past
    *cap* is 413 with *message*, before any read of the database."""
    raw = await _read_body(request, cap)
    if raw is None:
        raise HTTPException(status_code=413, detail={
            "code": BODY_TOO_LARGE, "message": message})
    return raw


async def _json_body(request: Request, *, empty_ok: bool = False) -> dict[str, Any]:
    """The JSON object of the body, read by :func:`_raw_body`."""
    return _parse_json(await _raw_body(request), empty_ok=empty_ok)


def _parse_json(raw: bytes, *, empty_ok: bool = False) -> dict[str, Any]:
    """The JSON object of *raw*. Text that is not a JSON object is 422. An
    empty body is ``{}`` when *empty_ok*."""
    if not raw.strip() and empty_ok:
        return {}
    try:
        payload = json.loads(raw)
    except RecursionError:
        raise _unprocessable(TOO_DEEP) from None
    except ValueError:
        raise _unprocessable(NOT_JSON) from None
    if not isinstance(payload, dict):
        raise _unprocessable(NOT_JSON)
    return payload


async def _require_owned(member: str, pid: str) -> None:
    """404 unless *member* owns the package *pid* in the bound org. It opens
    and closes its own session, so the catalog read after it holds none."""
    async with _tenant_session() as db:
        if await store.get_package(db, member, pid) is None:
            raise _not_found()


async def _catalog(user: UserContext) -> Mapping[str, str]:
    """The catalog of the member *user* as ``{id: class}``, for the publish
    check. It opens its own session, so the caller runs it BEFORE the store
    session. A failure is 503. The loader is ``gateway/studio/catalog.py``
    (SBX-5b3, §12.6 decision 18). STU-I11a-f1: the MCP rows hold only the
    servers that the member may use (``actions.MemberClasses``)."""
    try:
        return await studio_catalog.load_catalog(may_use=actions.member_check(user),
                                                 exports_for=str(user.email))
    except studio_catalog.CatalogUnavailable:
        raise HTTPException(status_code=503, detail={
            "code": CATALOG_UNAVAILABLE, "message": CATALOG_DOWN}) from None


def _package_out(package: store.Package, *, manifest: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": package.id, "slug": package.slug, "name": package.name,
        "description": package.description, "visibility": package.visibility,
        "status": package.status, "live_version": package.live_version,
        "created_at": package.created_at, "updated_at": package.updated_at,
    }
    if manifest:
        out["manifest"] = package.manifest
        # The one hash of the stored draft: the ``based_on`` of a save (STU-G3a). Added only.
        out["manifest_hash"] = manifest_hash(package.manifest)
    return out


def _summary_out(found: store.PackageSummary) -> dict[str, Any]:
    return {
        "id": found.id, "slug": found.slug, "name": found.name,
        "description": found.description, "status": found.status,
        "live_version": found.live_version, "manifest_id": found.manifest_id,
        "created_at": found.created_at, "updated_at": found.updated_at,
        # STU-LOGO. The stamp of the logo, or "" for none. The card draws the logo from it.
        "logo": found.logo,
    }


def _object_out(obj: objects_store.StudioObject) -> dict[str, Any]:
    return {
        "id": obj.id, "name": obj.name, "label": obj.label,
        "fields": [{
            "key": f.key, "type": f.type, "label": f.label, "required": f.required,
            "many": f.many, "options": None if f.options is None else list(f.options),
            "to": f.to, "hot": f.hot, "lines": f.lines,
            "min": f.min, "max": f.max,
            "units": None if f.units is None else list(f.units),
            "normal": f.stored_spec().get("normal"), "critical": f.stored_spec().get("critical"),
            "conversions": f.stored_spec().get("conversions"),
            "format": f.format,
            # SHARE-2b. The stored level, for the title rule of the client. Absent when normal.
            **({} if f.level == NORMAL else {"sensitivity": f.level}),
            # BRAIN-5d-2. The store fills the field, so no step sets it. Absent for each other field.
            **({} if f.fill is None else {"fill": f.fill})} for f in obj.fields],
        "rules": [r.stored() for r in obj.constraints],
        "created_at": obj.created_at, "updated_at": obj.updated_at,
    }


def _stored_levels(rows: Iterable[Any]) -> dict[str, dict[str, str]]:
    """SHARE-2c-2. The stored level of each sensitive field of *rows*, by object and field."""
    levels = {o.name: {f.key: f.level for f in o.fields if f.level != NORMAL} for o in rows}
    return {name: own for name, own in levels.items() if own}


def _version_out(version: store.PackageVersion) -> dict[str, Any]:
    return {
        "version": version.version, "sha256": version.bundle_sha256,
        "notes": version.release_notes, "published_by": version.published_by,
        "published_at": version.published_at, "review_status": version.review_status,
    }


def _sync_out(result: objects_store.SyncResult) -> dict[str, Any]:
    return {
        "objects_created": list(result.objects_created),
        "fields_added": [list(pair) for pair in result.fields_added],
        "hot_changed": [list(row) for row in result.hot_changed],
        "rules_set": list(result.rules_set),
        # C8a: the objects whose grants changed.
        "access_set": list(result.access_set),
        # OPM-1a: the objects whose options (append_only, writer) changed.
        "options_set": list(result.options_set),
        # SHARE-2a: the levels that changed. With none, the answer of before.
        **({"levels_set": [list(row) for row in result.levels_set]} if result.levels_set else {}),
        # SHARE-2c-2: what the publish opens, by name. With nothing, the answer of before.
        **({"revealed": [list(row) for row in result.revealed]} if result.revealed else {}),
        **({"lowered": [list(row) for row in result.lowered]} if result.lowered else {}),
        # Task 6886: who reads a sensitive field in the AI chat now, and read it in the app before.
        **({"chat_readers": [list(row) for row in result.chat_readers]} if result.chat_readers else {}),
        # STU-MCP S3h: each part of a published field that changed in place.
        **({"fields_edited": [list(row) for row in result.fields_edited]} if result.fields_edited else {}),
    }


async def _keep_install(db: Any, user: UserContext, pid: str,
                        version: store.PackageVersion, origin: str) -> None:
    """PKG-8a: the private install of the owner follows the publish, in its
    session. With ``PACKAGE_HOST_ORGS`` off for the org, it writes nothing.
    A refusal of the install store is its ``detail_for`` of the member and
    nothing else, and the raise rolls the publish back.

    PKG-12: *origin* is the value of :func:`_origin`. A publish from chat
    gives an end date of now plus ``host_store.CHAT_ENDS``. The store writes
    it on the first publish only, and a later publish keeps the date of the
    install. The time is the server clock, never request input (R5)."""
    if not package_host_allowed(user.organization_id) or version.manifest is None:
        return
    ends_at = (datetime.now(UTC) + host_store.CHAT_ENDS) if origin == ORIGIN_CHAT else None
    try:
        await studio_app.keep_private_install(
            db, app_id=pid, version=version.version, owner=user.email,
            manifest=version.manifest, ends_at=ends_at)
    except host_store.InstallError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail_for(user.email)) from None


#: BRAIN-9d and BRAIN-9c. The lists of ``sync`` that name what other apps can read and copy now.
#: BRAIN-10g: ``sent`` names the text that goes to the vendor of the embeddings now.
GIVEN_KEYS = ("exported", "copied", "sent")


def _sync_audit(version: int, result: objects_store.SyncResult,
                sync: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The audit detail of a sync that changed rows: names and counts, no value. *sync* is the one of
    the answer, for what other apps can read and copy now (task 6900), and what goes to the vendor now."""
    return {
        "op": "package.objects_sync", "version": version,
        "objects": list(result.objects_created)[:MAX_AUDIT_NAMES],
        "fields": [f"{o}.{k}" for o, k in result.fields_added][:MAX_AUDIT_NAMES],
        "hot_changed": len(result.hot_changed),
        "rules": list(result.rules_set)[:MAX_AUDIT_NAMES],
        # C8a: a change of who reads what is a change that the audit names.
        "access": list(result.access_set)[:MAX_AUDIT_NAMES],
        # OPM-1a: a change of who writes what, and of append_only, too.
        "options": list(result.options_set)[:MAX_AUDIT_NAMES],
        # SHARE-2a: a level that changed, as the object, the field and the level.
        **({"levels": [".".join(row) for row in result.levels_set][:MAX_AUDIT_NAMES]}
           if result.levels_set else {}),
        # SHARE-2c-2: who reads a sensitive field now, as the object, the role and the field.
        **({"revealed": [".".join(row) for row in result.revealed][:MAX_AUDIT_NAMES]}
           if result.revealed else {}),
        **({"chat_readers": [".".join(row) for row in result.chat_readers][:MAX_AUDIT_NAMES]}
           if result.chat_readers else {}),
        **({"fields_edited": [".".join(row) for row in result.fields_edited][:MAX_AUDIT_NAMES]}
           if result.fields_edited else {}),
        **{key: [".".join(row) for row in rows][:MAX_AUDIT_NAMES]
           for key in GIVEN_KEYS if (rows := (sync or {}).get(key))},
    }


def _package_exists(pid: str) -> HTTPException:
    """409 ``package_exists`` with the id of the package of the caller."""
    return HTTPException(status_code=409, detail={
        "code": PACKAGE_EXISTS, "package_id": pid,
        "message": "You have a package with this manifest id. "
        "Save to it with PUT, or choose a new id."})


def _draft_author(user: UserContext) -> store.Author:
    """The author of a draft revision (G17), from the session and the bound stamp.

    The auth dependency (``acb_auth.deps.get_current_user``) binds the stamp for
    each route. ``acb_auth.actor_via.actor_stamp`` is the one copy of the rule:
    ``X-Actor-Via``, bounded by ``ACTOR_VIA_PATTERN``, or the ticket stamp of a
    request of the sandbox door. So a route needs no ``capture_actor_via``, and
    the restore of a backup has the same author rule as a save. A
    ``chat:`` stamp (Mira's ``studio_save`` sends ``chat:studio``) gives the
    Mira author. No stamp, or a malformed one, gives the session member. The
    store writes the session member as ``on_behalf_of`` in both cases, so the
    header never picks a member (R5)."""
    if ACTOR_VIA.get("").startswith("chat:"):
        return store.MIRA_AUTHOR
    return store.member_author(user.email)


def _dark_keys_open(user: UserContext) -> dict[str, dict[str, bool]]:
    """The flags of the session org for the keys that an org off them may not add (STU-LAND, task 5554).
    The org is the session's, never input (R5). ``store.dark_key_errors`` holds the rule.
    ``samples`` follows ``STUDIO_CODE_FIRST_ORGS``.
    ``logo`` follows ``STUDIO_LOGO_ORGS``.
    ``assets`` follows ``STUDIO_ART_ORGS`` (STU-ART).
    """
    org = user.organization_id
    keys: dict[str, bool] = {}
    keys["samples"] = code_first_on(org)
    keys["logo"] = flags.logo_allowed(org)
    keys["assets"] = flags.art_allowed(org)
    return {"open_keys": keys}


async def _create_checked(db: Any, user: UserContext, manifest: dict[str, Any], *,
                          resume: bool = False) -> tuple[store.Package, bool]:
    """Create a private draft package of the caller from *manifest*, in the
    open session *db*. Answers the package, and True when this call made it.
    The create route, the template route and the folder create route
    (STU-ONE-5) call it, so the checks (a repeat manifest id is 409
    ``package_exists``, the per-member limit) stay in one place. The caller
    runs ``store.check_manifest`` first, and it writes the audit row of a
    made package (:func:`_audit_create`).

    With *resume* (the template route only, STU-K1a), the session first takes
    the create lock of the member and the manifest id, so a parallel call
    waits. A draft of the caller with that manifest id and no live version is
    the trace of a call whose publish failed. The answer is that draft, and
    no new package. The other routes send no *resume*, so their answers do
    not change."""
    if resume:
        await store.lock_create(db, user.email, manifest["id"])
    held = await store.list_summaries(db, user.email)
    for found in held:
        if found.manifest_id == manifest["id"]:
            if resume and found.live_version is None:
                draft = await store.get_package(db, user.email, found.id)
                if draft is None:
                    raise _not_found()
                if manifest_hash(draft.manifest) != manifest_hash(manifest):
                    # A hand-made or changed draft is not the template.
                    raise _package_exists(found.id)
                return draft, False
            raise _package_exists(found.id)
    if len(held) >= MAX_PACKAGES_PER_MEMBER:
        raise HTTPException(status_code=409, detail={
            "code": PACKAGE_LIMIT,
            "message": f"You hold {MAX_PACKAGES_PER_MEMBER} packages, the most "
            "that one member holds."})
    # The author comes from the session and the bound stamp (G17, R5).
    package = await store.create_package(db, user.email, manifest, author=_draft_author(user),
                                         **_dark_keys_open(user))
    return package, True


async def _audit_create(user: UserContext, package: store.Package, encoded: str) -> None:
    """The audit row of a package that :func:`_create_checked` made. ``via`` names
    the outside agent that made it, as the publish row does (USG-2). It names the
    agent of a dispatched run of Projects as ``dispatch:<agent>`` (USG-3). Today the
    run gate gives such a run a 404 here, so the stamp is for a route that opens."""
    via = _agent_via(user) or (f"dispatch:{user.run_agent}" if user.run_agent else "")
    await record_app_audit_bound(
        app_id=package.id, user_email=user.email, kind="action",
        detail={"op": "package.create",
                "sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                "bytes": len(encoded.encode("utf-8")), **({"via": via} if via else {})})


@checks_apart
async def _create_draft(user: UserContext, manifest: dict[str, Any], *,
                        resume: bool = False) -> dict[str, Any]:
    """The create of the create route and the template route: the checks of
    the manifest, :func:`_create_checked` in one session, and the audit row."""
    with _store_errors():
        encoded = await studio_child.manifest(manifest)
    async with write_session() as db:
        with _store_errors():
            package, created = await _create_checked(db, user, manifest, resume=resume)
    if created:
        await _audit_create(user, package, encoded)
    return {"package": _package_out(package)}


@router.post("/packages", status_code=201, dependencies=[Depends(capture_actor_via)])
async def create_package(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A new private draft package of the caller, from the manifest in the body."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    manifest = await _json_body(request)
    return await _create_draft(user, manifest)


def _template_served(template_id: object, organization_id: str | None) -> bool:
    """True when the org may see and install *template_id* (WS-OPS OPM-1). A
    listing of ``templates.OPS_TEMPLATE_IDS`` needs ``OPS_APPS_ORGS`` and, since
    OPM-1c repair round 1, ``STUDIO_LOGIC_ORGS``: its posting action is a logic
    module, so the app does nothing without that flag. A reference app of
    ``templates.CODE_TEMPLATE_IDS`` (task 5554) needs ``STUDIO_CODE_FIRST_ORGS``,
    because its screens use the contract of a code-first org. Each other id is
    served as before. The org comes from the session (R5)."""
    if isinstance(template_id, str) and template_id in templates.CODE_TEMPLATE_IDS:
        return code_first_on(organization_id)
    if not isinstance(template_id, str) or template_id not in templates.OPS_TEMPLATE_IDS:
        return True
    return flags.ops_apps_allowed(organization_id) and flags.logic_allowed(organization_id)


def _publish_served(app_id: object, organization_id: str | None) -> bool:
    """True when a draft with the manifest id *app_id* may publish (task 6770).

    Only a listing of ``templates.OPS_TEMPLATE_IDS`` keeps its gate here. The id
    of a reference app is no gate: a member chooses the id of their own app, and
    ``expenses`` or ``visits`` is a plain word. An org off ``STUDIO_CODE_FIRST_ORGS``
    still cannot see or install the reference app (:func:`_template_listed`), and a
    draft with files still asks the code-right gate. The org comes from the
    session (R5)."""
    if isinstance(app_id, str) and app_id in templates.CODE_TEMPLATE_IDS:
        return True
    return _template_served(app_id, organization_id)


def _template_listed(template_id: object, organization_id: str | None) -> bool:
    """True when the gallery shows *template_id* to the org, and the install
    takes it (task 6415). That is :func:`_template_served`, less a block
    template of ``templates.REPLACED_BY`` for an org on
    ``STUDIO_CODE_FIRST_ORGS``: that org sees the reference app in its place.
    The publish asks :func:`_publish_served` only, so a package that a member
    made from the block template before still publishes. The org comes from the
    session (R5)."""
    if not _template_served(template_id, organization_id):
        return False
    return not (isinstance(template_id, str) and template_id in templates.REPLACED_BY
                and code_first_on(organization_id))


@checks_apart
async def _create_template_draft(user: UserContext, manifest: dict[str, Any],
                                 files: dict[str, str]) -> tuple[dict[str, Any], str | None]:
    """The create of a reference app (task 5554): the draft package and its
    draft files in ONE session, as the folder create route makes them. Answers
    the package and ``draft_files_sha256``, which the publish names.

    :func:`_create_checked` with *resume* takes the create lock first. A new
    package gets the files through ``store.save_draft_files``, so the code-right
    gate, the path rules and the size limits of a member save apply, and a
    refusal writes nothing, the package neither. A resumed draft (a publish
    that failed) must hold exactly the files of the template, or the answer is
    409 ``package_exists`` and nothing is written, as for a changed manifest."""
    with _store_errors():
        encoded = await studio_child.manifest(manifest)
    held = await _studio_held(user)
    async with write_session() as db:
        with _store_errors():
            package, created = await _create_checked(db, user, manifest, resume=True)
            if created:
                saved = await store.save_draft_files(
                    db, user.email, package.id, files, author=_draft_author(user),
                    expected_hash=None, studio_held=held)
            else:
                saved = await store.get_draft_files(db, user.email, package.id, studio_held=held)
                if saved is not None and saved.files != files:
                    # A draft with other files is not the template.
                    raise _package_exists(package.id)
            if saved is None:
                raise _not_found()
    if created:
        await _audit_create(user, package, encoded)
    return {"package": _package_out(package)}, saved.sha256


@router.get("/templates")
async def list_app_templates(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The Studio app templates of the code registry: id, name and purpose. An
    org off ``OPS_APPS_ORGS`` does not see the Operations listings (OPM-1). An
    org on ``STUDIO_CODE_FIRST_ORGS`` does not see a block template that a
    reference app replaces (task 6415)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return {"templates": [dict(t) for t in templates.list_templates()
                          if _template_listed(t["id"], user.organization_id)]}


@router.post("/packages/from-template", status_code=201,
             dependencies=[Depends(capture_actor_via)])
async def create_from_template(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One step (STU-K1a): create a package from a template, publish it, and
    keep the private install of the caller. The body holds ``template`` and
    nothing else is read. The member is the session member and the org is the
    bound tenant. A member who holds a live package of the template manifest id
    gets 409 ``package_exists`` (the create route's answer), and nothing changes.

    The catalog read comes first, so a 503 ``catalog_unavailable`` writes
    nothing. The create and the publish are two transactions. When the publish
    fails after the create, a draft stays, and a retry publishes that draft:
    the same id, no second package. Both sessions take the create lock of the
    member and the manifest id first, so of two parallel calls one publishes
    and the other gets 409 ``package_exists``.

    An Operations listing for an org off ``OPS_APPS_ORGS`` is an unknown
    template: 422 before any read, so the answer does not show that it exists
    (OPM-1). So is a reference app for an org off ``STUDIO_CODE_FIRST_ORGS``,
    and a block template that a reference app replaces for an org on it
    (task 6415).

    A reference app (task 5554) carries draft files.
    :func:`_create_template_draft` saves them with the package, and the publish
    names their hash, so it copies exactly those files into version 1. A member
    whom the code-right gate refuses gets 403 ``code_off`` or ``code_paused``,
    and nothing is written."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    body = await _json_body(request)
    wanted = body.get("template")
    served = _template_listed(wanted, user.organization_id)
    manifest = templates.get_template(wanted) if served else None
    if manifest is None:
        raise _unprocessable(UNKNOWN_TEMPLATE, [{"path": "$.template", "message": UNKNOWN_TEMPLATE}])
    files = templates.get_template_files(wanted)
    if wanted in templates.CODE_TEMPLATE_IDS and not files:
        # A reference app with no files would publish a code view with no screen. A build that
        # lost the folder refuses here, before any read, and installs nothing.
        raise HTTPException(status_code=503, detail={
            "code": TEMPLATE_FILES_MISSING, "message": TEMPLATE_FILES_MISSING_TEXT})
    # The catalog first: a catalog that is down answers 503 and writes nothing.
    known = await _catalog(user)
    files_sha: str | None = None
    if files:
        created, files_sha = await _create_template_draft(user, manifest, files)
    else:
        created = await _create_draft(user, manifest, resume=True)
    pid = created["package"]["id"]
    published = await _publish_draft(user, pid, "", None, ORIGIN_IDE, known=known,
                                     first_of=manifest["id"], template_manifest=manifest,
                                     files_expected=files_sha)
    return {"package": created["package"], **published}


async def _installed_out(db: Any, user: UserContext) -> dict[str, Any]:
    """BRAIN-1. ``{"installed": [...]}``: the apps that *user* sees through an install
    (``app_index.index_rows``), or ``{}`` for an org off ``STUDIO_APP_INDEX_ORGS``. A fault
    gives ``{}`` too, so the list of the member's own apps still answers."""
    if not app_index_on(user.organization_id):
        return {}
    try:
        async with db.begin_nested():
            _owned, rows = await app_index.index_rows(
                db, user.email, host=package_host_allowed(user.organization_id))
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("studio.installed_unread", error_type=type(exc).__name__)
        return {}
    return {"installed": [{"id": r.id, "name": r.name, "version": r.version,
                           "purpose": r.purpose, "objects": list(r.objects),
                           "access": viewer.VIEWER} for r in rows]}


@router.get("/packages")
async def list_packages(
    scope: str | None = Query(default=None, pattern="^(org|seen)$"),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The packages of the caller in the bound org, newest change first. The
    answer holds no manifest. With ``scope=org`` a holder of the admin right
    gets every package of the org with its owner, runs and last error, and
    ``admin`` is true (J4). Any other caller gets the same list as without the
    scope, and ``admin`` is false. BRAIN-1: with ``scope=seen`` and the org on
    ``STUDIO_APP_INDEX_ORGS``, ``installed`` also holds the apps that the caller
    sees through an install. With the flag off it is the plain list. STU-MCP S2b:
    ``can_replace`` is true for a person while the overwrite is open for the org."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    async with _tenant_session() as db:
        if scope == "org" and admin_list.holds_admin_right(user):
            rows, more = await admin_list.list_org_packages(db)
            return {"packages": [admin_list.row_out(r, user.email) for r in rows],
                    "admin": True, "truncated": more}
        found = await store.list_summaries(db, user.email)
        installed = await _installed_out(db, user) if scope == "seen" else {}
    out: dict[str, Any] = {"packages": [_summary_out(f) for f in found]}
    out |= installed
    if user.agent is None and flags.mcp_publish_allowed(user.organization_id):
        # STU-MCP S2b: the zip upload may replace an app of this list.
        out["can_replace"] = True
    if scope == "org":
        out["admin"] = False
    return out


def _without_samples(manifest: dict[str, Any]) -> dict[str, Any]:
    """*manifest* with no ``samples`` of an object. The sample rows fill the preview of the owner's draft
    (STU-CF-R3), so a viewer never reads them (STU-LAND review P2.6, ``studio_consent.NO_REACH``)."""
    objects = manifest.get("objects")
    if not isinstance(objects, list) or not any(isinstance(o, dict) and "samples" in o for o in objects):
        return manifest
    return {**manifest, "objects": [{k: v for k, v in o.items() if k != "samples"} if isinstance(o, dict)
                                    else o for o in objects]}


def _viewer_out(app: viewer.InstalledApp, can: dict[str, Any] | None = None,
                core: bool = False) -> dict[str, Any]:
    """The app as a member who does not own it reads it (J2a): the installed
    version and its manifest, with no sample rows. It names no owner, no slug
    and no draft. The hash is the hash of the installed version. SHARE-1f: *can*
    is ``viewer.can_do`` of the session member. With None the answer has no
    ``can``, as before SHARE-1f. SHARE-3a-2b: *core* stands beside
    ``can``. When it is true no role changes a record, so a screen does not ask for one."""
    return {"id": app.id, "name": app.name, "description": app.description,
            "access": viewer.VIEWER, "version": app.version, "manifest": _without_samples(app.manifest),
            "manifest_hash": manifest_hash(app.manifest), **({} if can is None else {"can": can, "core": core})}


def _live_out(package: store.Package, app: viewer.InstalledApp,
              files_sha256: str | None) -> dict[str, Any]:
    """The app as its owner RUNS it (STU-RUN-2, task 6019): the manifest of the
    published version, with no sample rows. ``live`` is True, so a client never
    takes the answer of an older gateway, the draft, for the live app. The two
    hashes are those of the version."""
    return {"id": app.id, "name": app.name or package.name, "description": app.description,
            "access": "owner", "live": True, "status": package.status,
            "version": app.version, "live_version": app.version,
            "manifest": _without_samples(app.manifest),
            "manifest_hash": manifest_hash(app.manifest), "files_sha256": files_sha256}


async def _live_package(db: Any, user: UserContext,
                        package: store.Package) -> dict[str, Any] | None:
    """The answer of ``?live=1`` for the owner of *package*, or None when no
    version is published. The number comes from the ``apps`` row
    (``host_resolve.live_version``), never from the request (R5). The objects are
    those that the version declares, with its fields and its rules, as a viewer
    of that version reads them."""
    live = await host_resolve.live_version(db, app_id=package.id)
    app = (None if live is None
           else viewer.version_app(package.id, live.version, live.manifest))
    if app is None:
        return None
    sha = await store.version_files_sha256(db, user.email, package.id, app.version)
    names = app.object_names
    shown = [app.project(o) for o in await objects_store.list_objects(db, package.id)
             if o.name in names]
    return {"package": _live_out(package, app, sha), "objects": [_object_out(o) for o in shown]}


@router.get("/packages/{package_id}")
async def get_package(
    package_id: str,
    user: UserContext = Depends(get_current_user),
    live: str | None = None,
) -> dict[str, Any]:
    """One package of the caller, with its draft manifest and its object rows.

    STU-RUN-2 (task 6019): with ``?live=1``, the owner reads the PUBLISHED
    version instead (:func:`_live_package`), which is the version that each real
    door runs. An app with no published version answers the draft, with
    ``live_version`` null. ``live`` names no version, so any other value of it
    changes nothing. A viewer gets the same answer with it or without it.

    J2a: a member who does not own the package reads the installed version
    that the member sees (``package_host/viewer.py``), while
    ``PACKAGE_HOST_ORGS`` holds the org. Else the answer is 404. SHARE-1f: while
    ``STUDIO_APP_ROLES_ORGS`` holds the org too, ``package.can`` names what that
    member may do on each object.

    CONN-1: ``connection_reads`` is True while ``STUDIO_CONNECTION_READS_ORGS``
    holds the org, and the key is absent for each other org. The page sends the
    read of a connection only with it, so with the flag off it sends nothing."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    opens = {"connection_reads": True} if connection_reads_on(user.organization_id) else {}
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
        if package is None:
            app: viewer.InstalledApp | None = None
            if package_host_allowed(user.organization_id):
                app = await viewer.installed_app(db, viewer=user.email, app_id=pid)
            if app is None:
                raise _not_found()
            names = app.object_names
            # The installed version only: its objects, and their fields and rules (fix round 1).
            rows = await objects_store.list_objects(db, pid)
            shown = [app.project(o) for o in rows if o.name in names]
            # With the roles flag off, ``can`` is None. The pack of the chat asks the same function.
            can, core = await viewer.rights_of(db, app, user.email, user.organization_id, rows)
            return {"package": _viewer_out(app, can, core), "objects": [_object_out(o) for o in shown],
                    **opens}
        if live == "1":
            found = await _live_package(db, user, package)
            if found is not None:
                return {**found, **opens}
        objects = await objects_store.list_objects(db, pid)
    return {"package": _package_out(package), "objects": [_object_out(o) for o in objects],
            # STU-MCP S3h: the words of the page for a live field.
            **({"can_edit_live_fields": True}
               if flags.data_migrate_allowed(user.organization_id) else {}), **opens}


@checks_apart
async def _put_draft(user: UserContext, pid: str, manifest: dict[str, Any],
                     expected: str | None) -> store.Package:
    """The session of :func:`save_draft`."""
    async with write_session() as db:
        with _store_errors():
            # The author comes from the session and the bound stamp (G17, R5).
            package = await store.update_manifest(db, user.email, pid, manifest,
                                                  author=_draft_author(user),
                                                  expected_hash=expected, **_dark_keys_open(user))
        if package is None:
            raise _not_found()
    return package


@router.put("/packages/{package_id}/draft", dependencies=[Depends(capture_actor_via)])
async def save_draft(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
    based_on: str | None = None,
) -> dict[str, Any]:
    """Replace the draft manifest of a package of the caller. No object row
    changes: only a publish writes rows. With ``?based_on=``, the stored draft
    must still have that hash, or the answer is 409 ``draft_changed``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    raw = await _raw_body(request)
    await _require_owned(user.email, pid)
    manifest = _parse_json(raw)
    expected = _based_on(based_on, "?based_on")
    # The record actions of each object (STU-BETA-2), by the one rule of ``studio_save``. A member
    # who adds an object in the IDE gets the same five actions as Mira's save gives, so the page
    # opens. The hash check reads the STORED draft, so this change never moves it.
    manifest, added, skipped = await asyncio.to_thread(complete_record_actions, manifest)
    package = await _put_draft(user, pid, manifest, expected)
    return {"package": _package_out(package),
            "record_actions": {"added": [a["id"] for a in added], "skipped": skipped}}


async def _studio_held(user: UserContext) -> bool | None:
    """The answer of ``members_holding_studio`` for the caller (J7a). The
    caller asks it BEFORE it opens its session, because the resolver opens its
    own. Fails closed: the resolver never raises, and a missing key is None."""
    who = str(user.email or "").strip().lower()
    held = await members_holding_studio([who], str(user.organization_id or ""))
    return held.get(who)


def _draft_files_out(found: store.DraftFiles) -> dict[str, Any]:
    return {"files": found.files, "draft_files_sha256": found.sha256,
            "writable": found.writable, "refusal": found.refusal}


@router.get("/packages/{package_id}/files")
async def get_draft_files(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The draft files of a package of the caller (G8a): ``files``,
    ``draft_files_sha256`` (the ``based_on`` of a save), ``writable`` and
    ``refusal`` (``code_off`` or ``code_paused`` when the gate refuses).
    Only the owner reads them. Each other caller gets the one 404 body."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    held = await _studio_held(user)
    async with _tenant_session() as db:
        with _store_errors():
            found = await store.get_draft_files(db, user.email, pid, studio_held=held)
    if found is None:
        raise _not_found()
    return _draft_files_out(found)


# --- L1b, the viewer read of a screen (ai_studio_rows/L1.md, D4) --------------

#: L1b D4. The 403 of a screen read in a paused org, and of a version that is
#: not approved. The body is ``{code, message}`` from ``ERROR_CODES``.
SCREEN_PAUSED = "code_paused"
SCREEN_NOT_APPROVED = "not_approved"


def _screen_refused(code: str) -> HTTPException:
    return HTTPException(status_code=403, detail={"code": code, "message": ERROR_CODES[code]})


async def _owner_screen(db: Any, user: UserContext, owned: store.Package) -> dict[str, Any]:
    """The screen files of the published version of *owned*, for its owner
    (STU-RUN-2). See :func:`get_screen_files`."""
    if owned.paused_at is not None:
        raise HTTPException(status_code=PAUSED_STATUS, detail={
            "code": PACKAGE_PAUSED, "message": PAUSED_TEXT})
    if await store.screen_paused(db):
        raise _screen_refused(SCREEN_PAUSED)
    try:
        found = await store.owner_screen_files(db, user.email, owned.id)
    except store.ScreenRejected:
        raise _screen_refused(SCREEN_NOT_APPROVED) from None
    if found is None:
        raise _not_found()
    return {"files": found.files, "files_sha256": found.files_sha256}


@router.get("/packages/{package_id}/screen")
async def get_screen_files(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The screen files of the version that the caller runs (L1b D4): the
    installed version of a viewer, or the PUBLISHED version of the owner
    (STU-RUN-2, task 6019). The draft files never leave here. The owner reads
    them from ``GET /packages/{id}/files``, for the Draft of the Studio IDE.

    **The owner.** No install and no approval is necessary, because the code
    runs for its author only. A paused app is 423 ``package_paused``, as at the
    door. A paused org is 403 ``code_paused``, and a version that an admin
    rejected is 403 ``not_approved``, as for a viewer.

    **A viewer.**

    The answer is ``{"files": {...}, "files_sha256": "<hex>"}``: the paths of
    ``store.is_screen_source`` only (L1b-2 D9: each ``.ts`` and ``.tsx`` file
    outside ``modules/`` with no segment that starts with ``.``), and the stored hash of the version. The hash covers
    each file of the version, so the approver read each file of the answer. The checks, in order: the two flags, then the install of the
    caller, then the org pause (a fault of its read is a pause too), then the
    approval, then a screen file. Each miss is the one 404 body. The org is the
    bound session, and the version comes from the install, never from request
    input (R5). The route runs no SQL of its own. It never calls
    ``code_refusal``, because a viewer is not a writer."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    # The two switches open the read of a viewer. The owner read the screen of
    # their own app before them, so they do not bind the owner (STU-RUN-2).
    org = user.organization_id
    viewers = flags.code_screens_allowed(org) and package_host_allowed(org)
    async with _tenant_session() as db:
        owned = await store.get_package(db, user.email, pid)
        if owned is not None:
            return await _owner_screen(db, user, owned)
        if not viewers:
            raise _not_found()
        app = await viewer.installed_app(db, viewer=user.email, app_id=pid)
        if app is None:
            raise _not_found()
        if await store.screen_paused(db):
            raise _screen_refused(SCREEN_PAUSED)
        if app.review_status != "approved":
            raise _screen_refused(SCREEN_NOT_APPROVED)
        found = await store.approved_screen_files(db, app.id, app.version)
    if found is None:
        raise _not_found()
    return {"files": found.files, "files_sha256": found.files_sha256}


#: G8a. The cap of the body of a file save. The binding limit is the jsonb
#: text of the files (``store.MAX_FILES_BYTES``). A client may escape each
#: character that is not ASCII, so the body may be longer than that text.
MAX_FILES_BODY_BYTES = 2 * store.MAX_FILES_BYTES


@checks_apart
async def _put_files(user: UserContext, pid: str, files: dict[str, Any], expected: str | None,
                     held: bool | None) -> store.DraftFiles:
    """The session of :func:`save_draft_files`."""
    async with write_session() as db:
        with _store_errors():
            found = await store.save_draft_files(db, user.email, pid, files,
                                                 author=_draft_author(user),
                                                 expected_hash=expected, studio_held=held)
        if found is None:
            raise _not_found()
    return found


@router.put("/packages/{package_id}/files")
async def save_draft_files(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
    based_on: str | None = None,
) -> dict[str, Any]:
    """Replace the draft files of a package of the caller (G8a). The body is
    one JSON object of path to text. ``?based_on=`` is the
    ``draft_files_sha256`` of the read. Leave it out only when the draft has
    no files. A different hash is 409 ``draft_changed``. The code-right gate
    runs under the row lock: 403 ``code_off`` or ``code_paused``. A bad path,
    a file with a key shape or a bad body is 422, and a draft over the limits
    is 422 ``limit_exceeded``. A save that changes, adds or drops a file
    under ``modules/<name>/`` is 409 ``module_read_only`` (CE-3a). Each
    refusal writes nothing. A manifest save
    (``PUT .../draft``) never touches the files. A save writes a draft
    revision that holds the manifest and the files, with the author of
    ``_draft_author`` (G17b)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    expected = _based_on(based_on, "?based_on")
    files = _parse_json(await _raw_body(request, MAX_FILES_BODY_BYTES, FILES_BODY_OVER_CAP))
    held = await _studio_held(user)
    return _draft_files_out(await _put_files(user, pid, files, expected, held))


# --- ONE-3, the draft as a folder (ai_studio.md §6.5) --------------------------

#: ONE-3. The cap of the body of a folder save: the files of the draft and the
#: parts of the manifest, with room for a client that escapes each character.
MAX_TREE_BODY_BYTES = 2 * store.MAX_FILES_BYTES
#: ONE-3. The refusal of a folder save body that is not ``{base, files}``.
BAD_TREE_BODY = ("The body is {\"base\": the tree_sha that you read, \"files\": {path: text or "
                 "null}}. null deletes a file. Send only the files that changed.")
BAD_TREE_BASE = ("base is the tree_sha of the folder that you read: 64 hexadecimal digits. "
                 "Read the folder again, then send it.")
FOLDER_NOT_VALID = "The folder is not valid. Nothing was saved."
NOT_UTF8 = "A file or a path holds text that is not valid UTF-8."


def _tree_out(found: store.DraftTree) -> dict[str, Any]:
    files = [{"path": p, "text": t, "sha": file_sha(t)} for p, t in sorted(found.folder.items())]
    return {"files": files, "tree_sha": found.tree_sha}


#: STU-MCP S2. The refusal of ``replace`` that is no boolean, or of a null file with it.
BAD_REPLACE = ("replace is true or false. With true, files is the whole folder, and no file "
               "is null.")


def _take_replace(user: UserContext, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The body with no ``replace`` key, and its value (STU-MCP S2, §6.9).

    ``STUDIO_MCP_PUBLISH_ORGS`` opens the key. Off, a signed agent gets 404, and
    a person gets the 422 of an unknown key, as before S2."""
    if "replace" not in payload:
        return payload, False
    if not flags.mcp_publish_allowed(user.organization_id):
        if user.agent is not None:
            raise _not_found()
        return payload, False
    replace, files = payload["replace"], payload.get("files")
    if not isinstance(replace, bool) or (
            replace and isinstance(files, dict) and None in files.values()):
        raise _unprocessable(BAD_REPLACE, [{"path": "$.replace", "message": BAD_REPLACE}])
    return {k: v for k, v in payload.items() if k != "replace"}, replace


def _tree_body(payload: dict[str, Any]) -> tuple[str, dict[str, str | None]]:
    """The base and the changed files of a folder save. Each other shape is 422."""
    base, files = payload.get("base"), payload.get("files")
    if not isinstance(base, str) or not _HASH.fullmatch(base.strip().lower()):
        raise _unprocessable(BAD_TREE_BASE, [{"path": "$.base", "message": BAD_TREE_BASE}])
    if (not isinstance(files, dict) or set(payload) - {"base", "files"}
            or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                       for k, v in files.items())):
        raise _unprocessable(BAD_TREE_BODY, [{"path": "$.files", "message": BAD_TREE_BODY}])
    if not _all_utf8(files):
        # A lone surrogate. The answer names no path and no text, so it never echoes one.
        raise _folder_refused([{"file": None, "line": None, "path": "$.files",
                                "message": NOT_UTF8}])
    return base.strip().lower(), files


def _is_utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _all_utf8(files: Mapping[str, str | None]) -> bool:
    """True when UTF-8 holds each path and each text of *files*. One encode for all of
    them, because a call for each file is slow for many small files (STU-ISO-1)."""
    return _is_utf8("".join(files)) and _is_utf8("".join(v for v in files.values() if v))


@checks_apart
async def _in_thread[T](work: Callable[[], T]) -> T:
    """*work* in a thread of the small checks of the company (STU-ISO-1)."""
    return await studio_child.small(work)


async def _per_file[T](files: object, work: Callable[[], T]) -> T:
    """The answer of *work*, which visits each file of *files* and is no check. Up to
    ``MAX_FOLDER_FILES`` it runs here. Over that, the folder is refused later, and the
    visit alone would hold the event loop, so it takes a thread (STU-ISO-1)."""
    if not isinstance(files, dict) or len(files) <= MAX_FOLDER_FILES:
        return work()
    return await _in_thread(work)


def _encodable(value: Any) -> Any:
    """*value* with each text that UTF-8 cannot hold written with backslash
    escapes, so the JSON answer always encodes. A text of a problem or of a
    409 may echo a name of the member's folder, such as a lone surrogate
    that a JSON escape made (ONE-3 review round 2)."""
    if isinstance(value, str):
        return value if _is_utf8(value) else value.encode("utf-8", "backslashreplace").decode(
            "utf-8")
    if isinstance(value, dict):
        return {_encodable(k): _encodable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_encodable(v) for v in value]
    return value


def _shown(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first problems of a folder, and one more line when the list goes on. The join
    places a bounded number of them (``studio_folder.MAX_PLACED``), so the count is a
    least number."""
    more = len(problems) - MAX_PROBLEMS
    if more <= 0:
        return problems
    return [*problems[:MAX_PROBLEMS], {
        "file": None, "line": None, "path": "$", "message":
        f"At least {more} more problems are not in this list. Repair these first, then check again."}]


def _folder_refused(problems: list[dict[str, Any]]) -> HTTPException:
    """The 422 of a folder save. STU-CAP-4: over a size limit, the detail also
    holds ``code`` and the numbers of the first problem in ``limit``."""
    over = next((p for p in problems if p.get("code") == LIMIT_EXCEEDED), None)
    return HTTPException(status_code=422, detail=_encodable({
        "message": FOLDER_NOT_VALID, "errors": _shown(problems),
        **({"code": LIMIT_EXCEEDED, "limit": over["limit"]} if over else {})}))


@router.get("/packages/{package_id}/tree")
async def get_draft_tree(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The draft of a package of the caller as a folder (ONE-3, §6.5):
    ``files``, a list of ``{path, text, sha}``, and ``tree_sha``, the base of
    a save. Only the owner reads it, and each other caller gets the one 404
    body. ``STUDIO_FOLDER_ORGS`` opens it. A stored path that the folder
    cannot show is 409 ``path_collision``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not flags.folder_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        with _store_errors():
            found = await store.get_draft_tree(db, user.email, pid)
        if found is None:
            raise await _no_draft(db, user, pid)
    return _tree_out(found)


#: STU-ONE-5. The refusal of a whole-folder body that is not ``{files}`` or
#: ``{name, files}``.
BAD_FOLDER_BODY = ("The body is {\"files\": {path: text}}, the whole folder, with app.json. "
                   "A new draft also sends \"name\". No file is null.")
BAD_FOLDER_NAME = "name is the name of the new app: 1 to 120 characters of text."
#: STU-ONE-5. The longest ``name`` of a new draft from a folder.
MAX_FOLDER_NAME_CHARS = 120


class _Unplaced(Exception):
    """The refusals of the store in a folder save, with no place in the folder yet. The
    place needs a second read of the folder, so it waits until the session is closed."""

    def __init__(self, folder: Mapping[str, str], manifest: Mapping[str, Any],
                 errors: Sequence[Any]) -> None:
        super().__init__("the store refused a folder save")
        self.args_of_place = (folder, errors, manifest)

    async def placed(self) -> HTTPException:
        """The 422 of :func:`_folder_refused`."""
        try:
            problems = await studio_child.apart(studio_child.small)(
                lambda: place_errors(*self.args_of_place))
        except studio_child.CheckStopped as exc:
            return _check_stopped(exc)
        return _folder_refused(problems)


@contextlib.contextmanager
def _placed_save(folder: Mapping[str, str], manifest: Mapping[str, Any]) -> Iterator[None]:
    """A refusal of the store in a folder save, as :class:`_Unplaced`."""
    try:
        yield
    except store.PackageStoreError as exc:
        raise _Unplaced(folder, manifest, exc.errors) from None


def _folder_gate(user: UserContext) -> None:
    """The 404 of the four folder routes while ``STUDIO_FOLDER_ORGS`` leaves
    the org out (§6.5 rule 6). Each handler checks ``STUDIO_ORGS`` first,
    as ``test_studio_package_routes.py`` holds. It opens no session."""
    if not flags.folder_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)


def _changed_folder(current: store.DraftTree, changes: Mapping[str, str | None]
                    ) -> dict[str, str]:
    """The folder of the stored draft with the changed files of a save. A null deletes."""
    folder = dict(current.folder)
    for path, body in changes.items():
        if body is None:
            folder.pop(path, None)
        else:
            folder[path] = body
    return folder


def _replaced_folder(current: store.DraftTree, files: Mapping[str, str | None]
                     ) -> tuple[dict[str, str], list[str]]:
    """The folder of an overwrite, and the stored files that it keeps (STU-MCP
    S2, §6.9). *files* is the whole folder, so a stored file that it does not
    name goes. A ``logic/`` file stays, because a module is read-only here."""
    kept = sorted(p for p in current.folder if p.startswith("logic/") and p not in files)
    folder = {p: body for p, body in files.items() if body is not None}
    return {**folder, **{p: current.folder[p] for p in kept}}, kept


def _saved_folder(current: store.DraftTree, changes: Mapping[str, str | None], replace: bool
                  ) -> tuple[dict[str, str], list[str], str | None]:
    """The folder that a save or a check of the draft joins, the files that an
    overwrite kept, and the id that the join puts in (``studio_child.join``)."""
    if not replace:
        return _changed_folder(current, changes), [], None
    folder, kept = _replaced_folder(current, changes)
    return folder, kept, current.manifest_id


async def _no_draft(db: Any, user: UserContext, pid: str) -> HTTPException:
    """The refusal of a draft that the member does not own (STU-MCP S2, §6.9).

    A signed agent of an org on ``STUDIO_MCP_PUBLISH_ORGS`` gets 403
    ``not_app_owner`` with the owner, when its member sees an install of the
    app (``host_resolve.visible_installs``, the one rule of who sees one).
    Each other caller gets the one 404 body, so the refusal shows no hidden app."""
    if (user.agent is None or not flags.mcp_publish_allowed(user.organization_id)
            or not package_host_allowed(user.organization_id)):
        return _not_found()
    for row in await host_resolve.visible_installs(db, viewer=user.email):
        if row.app_id == pid and row.owner_email:
            return HTTPException(status_code=403, detail={
                "code": "not_app_owner", "owner": row.owner_email,
                "message": NOT_APP_OWNER.format(owner=row.owner_email)})
    return _not_found()


#: STU-MCP S2. Only the owner of an app reads its draft, saves it and publishes it.
NOT_APP_OWNER = "Only the owner of this app can read or change its draft. The owner is {owner}."


def _whole_folder(payload: dict[str, Any], *, named: bool) -> tuple[str | None, dict[str, str]]:
    """The name and the whole folder of a body of ``POST /studio/folder/check``
    (no name) or of ``POST /studio/packages/tree`` (a name). A null file, a
    missing key or another key is 422 (§6.5 rule 2)."""
    allowed = {"name", "files"} if named else {"files"}
    files = payload.get("files")
    if (set(payload) - allowed or not isinstance(files, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items())):
        raise _unprocessable(BAD_FOLDER_BODY, [{"path": "$.files", "message": BAD_FOLDER_BODY}])
    if not _all_utf8(files):
        raise _folder_refused([{"file": None, "line": None, "path": "$.files",
                                "message": NOT_UTF8}])
    if not named:
        return None, files
    name = payload.get("name")
    if (not isinstance(name, str) or not name.strip() or len(name) > MAX_FOLDER_NAME_CHARS
            or not _is_utf8(name)):
        raise _unprocessable(BAD_FOLDER_NAME, [{"path": "$.name", "message": BAD_FOLDER_NAME}])
    return name.strip(), files


def _code_problems(refused: str | None, files: Mapping[str, str],
                   stored: Mapping[str, str]) -> list[dict[str, Any]]:
    """The code-right gate of a save, as a problem of a check route (STU-ONE-5
    review P2b). A push answers 403 for it. A check asks the same gate
    (``store.tree_code_refusal``), so a check and a push agree. The problem
    names the first code file that the save changes, and carries the code.
    PUB-2a: ``listing.json`` needs no right (``store.code_paths``), so the
    problem names it only when no code file changed."""
    if refused is None:
        return []
    changed = sorted(p for p in {*files, *stored} if files.get(p) != stored.get(p))
    named = store.code_paths(changed) or changed
    return [{"file": folder_path(str(named[0])), "line": None, "path": "$",
             "message": ERROR_CODES[refused], "code": refused}]


#: STU-MCP S2. The words of a check for 409 ``module_read_only`` of the save.
MODULE_KEPT = ("A folder save cannot add, change or remove a logic file. Send it as studio_pull "
               "gave it, or leave it out.")


def _module_problems(files: Mapping[str, str], stored: Mapping[str, str]) -> list[dict[str, Any]]:
    """Each logic file that differs from the draft, as a problem of the check
    (STU-MCP S2). The save compares the same entries (``store.module_entries``),
    so a check and a push agree."""
    now, was = store.module_entries(files), store.module_entries(stored)
    return [{"file": folder_path(p), "line": None, "path": "$", "message": MODULE_KEPT,
             "code": store.MODULE_READ_ONLY}
            for p in sorted({*now, *was}) if now.get(p) != was.get(p)]


@checks_apart
async def _import_problems(files: Mapping[str, str], *, code_first: bool,
                           maps: bool) -> list[dict[str, Any]]:
    """The import check of the screens. A large app runs in a child (STU-ISO-1). A small
    one takes a thread of ``studio_child``, so a flood of checks leaves the threads of the
    other routes alone (PR 4172 re-review)."""
    return await studio_child.imports(files, screen_import_check.screen_import_problems,
                                      code_first=code_first, maps=maps)


@checks_apart
async def _view_problems(folder: Mapping[str, str],
                         manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The record views that name no object, each with its place (STU-MCP S3e)."""
    bare = (await studio_child.small(lambda: unbound_views(manifest)))[:MAX_PROBLEMS]
    return await studio_child.small(lambda: place_errors(folder, bare, manifest)) if bare else []


async def _check_out(folder: Mapping[str, str], problems: list[dict[str, Any]],
                     record: Mapping[str, Any], files: Mapping[str, str], *,
                     manifest: Mapping[str, Any] | None, code_first: bool, maps: bool = False) -> dict[str, Any]:
    """The answer of a check route: ``ok``, ``problems``, ``other_paths`` and
    the record actions that a save would add.

    STU-STORE-3 (task 5574): only the two check routes add the import check of
    the screens (``gateway.studio.screen_imports``) to *problems*, after the
    checks of the join. The compile of the browser refuses the same imports.
    A save does not run it, as a save of the IDE does not.

    PR 4172 review P1-1: the check runs only when the join took the folder
    (*manifest* is not None), so the store held the files to their cap first. It reads text
    of the member, so it runs off the loop (:func:`_import_problems`), and the loop
    serves the other requests meanwhile. The caller calls it after its session closes.

    P1-2: *code_first* is ``code_first_on`` of the org of the session (R5).
    Off, a curated library is refused, as the compile of the browser refuses it.
    STU-MAPS MAPS-4: *maps* is ``maps_on`` of the same org. Off, each map
    import is refused.
    STU-MCP S3e: a record view that names no object is a problem here, and a save takes it."""
    if manifest is not None:
        problems = [*problems, *await _view_problems(folder, manifest),
                    *await _import_problems(files, code_first=code_first, maps=maps)]
    # STU-ISO-1: a folder over the count is refused, so no walk names its other paths. Each
    # folder under it gets its whole list.
    others = other_paths(folder) if len(folder) <= MAX_FOLDER_FILES else []
    return _encodable({"ok": not problems, "problems": _shown(problems),
                       "other_paths": others, "record_actions": dict(record)})


@router.put("/packages/{package_id}/tree", dependencies=[Depends(capture_actor_via)])
async def save_draft_tree(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save the changed files of the folder of a draft of the caller (ONE-3,
    §6.5). The body is ``{"base": tree_sha, "files": {path: text or null}}``,
    and null deletes a file. The server joins the folder with
    ``studio_child.join``, the one join of the four folder routes, and runs
    the record actions of ``PUT /draft``. The store saves the manifest and
    the files under one row lock, with one revision (``store.save_draft_tree``).

    A stale base is 409 ``draft_changed``. A folder that does not join or
    does not pass the validator is 422, with problems of the shape ``{file,
    line, path, message}``. A changed file under ``logic/`` is 409
    ``module_read_only``. A path that no round trip keeps is 409
    ``path_collision``. The code-right gate runs only when the file set
    changed (403). A key that the org may not add off its flag is 422, as in
    ``PUT /draft`` (``_dark_keys_open``, STU-LAND). Each refusal writes nothing.
    Only the owner saves, and each other caller gets the one 404 body. Answers
    the new ``tree_sha``.

    STU-MCP S2 (§6.9): with ``"replace": true``, ``files`` is the whole folder
    (:func:`_replaced_folder`). The app keeps its id, its logo, its graphics and its logic
    files, and the answer adds ``kept``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _folder_gate(user)
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_TREE_BODY_BYTES, FILES_BODY_OVER_CAP)
    held = await _studio_held(user)
    try:
        saved, record, kept, replace = await _put_tree(user, pid, raw, held)
    except _Unplaced as exc:
        raise await exc.placed() from None
    return {"tree_sha": saved.tree_sha, "record_actions": record,
            **({"kept": kept} if replace else {})}


@checks_apart
async def _put_tree(user: UserContext, pid: str, raw: bytes, held: bool | None,
                    ) -> tuple[store.DraftTree, dict[str, Any], list[str], bool]:
    """The session of :func:`save_draft_tree`."""
    async with write_session() as db:
        with _store_errors():
            current = await store.get_draft_tree(db, user.email, pid)
            if current is None:
                raise await _no_draft(db, user, pid)
            body, replace = _take_replace(user, _parse_json(raw))
            base, changes = await _per_file(body.get("files"), lambda: _tree_body(body))
            if base != current.tree_sha:
                raise store.DraftChanged(store.DRAFT_CHANGED_TEXT)
            folder, kept, keep_id = await _per_file(
                changes, lambda: _saved_folder(current, changes, replace))
            manifest, files, problems, record = await studio_child.join(
                folder, stored=current.files, keep_id=keep_id)
            if problems or manifest is None:
                raise _folder_refused(problems)
            with _placed_save(folder, manifest):
                saved = await store.save_draft_tree(
                    db, user.email, pid, manifest, files, base=base, whole=replace,
                    author=_draft_author(user), **_dark_keys_open(user), studio_held=held)
        if saved is None:
            raise _not_found()
    return saved, record, kept, replace


def _check_body(payload: dict[str, Any]) -> tuple[str | None, dict[str, str | None]]:
    """The body of ``POST /tree/check``: the body of ``PUT /tree``. ``base``
    may be left out, and then the check reads the stored draft as it is now
    (STU-ONE-5: ``studio_check`` takes no base)."""
    if "base" in payload:
        return _tree_body(payload)
    _, files = _tree_body({**payload, "base": "0" * 64})
    return None, files


@router.post("/packages/{package_id}/tree/check")
async def check_draft_tree(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Check the changed files of the folder of a draft of the caller, and
    write nothing (STU-ONE-5, ``ai_studio.md`` §6.5 rule 1). The body is the
    body of ``PUT /tree``, and ``base`` may be left out. A base that is not
    the stored ``tree_sha`` is 409 ``draft_changed``. The join and the checks
    are those of ``PUT /tree`` (``studio_child.join``). Answers ``ok``,
    ``problems`` (each ``{file, line, path, message}``), ``other_paths`` and
    ``record_actions``. ``replace`` is the key of ``PUT /tree`` (STU-MCP S2). With it, a person
    also gets ``base`` and ``changes`` (S2b, :func:`_replace_changes`). Only the owner checks, and each other caller gets the
    one 404 body. The session reads and never writes."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _folder_gate(user)
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_TREE_BODY_BYTES, FILES_BODY_OVER_CAP)
    held = await _studio_held(user)
    return await _checked_tree(user, pid, raw, held)


@checks_apart
async def _checked_tree(user: UserContext, pid: str, raw: bytes,
                        held: bool | None) -> dict[str, Any]:
    """The session and the answer of :func:`check_draft_tree`."""
    async with _tenant_session() as db:
        with _store_errors():
            current = await store.get_draft_tree(db, user.email, pid)
            if current is None:
                raise await _no_draft(db, user, pid)
            body, replace = _take_replace(user, _parse_json(raw))
            base, changes = await _per_file(body.get("files"), lambda: _check_body(body))
            if base is not None and base != current.tree_sha:
                raise store.DraftChanged(store.DRAFT_CHANGED_TEXT)
            folder, kept, keep_id = await _per_file(
                changes, lambda: _saved_folder(current, changes, replace))
            _manifest, files, problems, record = await studio_child.join(
                folder, stored=current.files, keep_id=keep_id)
            problems = problems or _module_problems(files, current.files)
            if not problems:
                refused = await store.tree_code_refusal(
                    db, user.email, files, current.files, whole=replace, studio_held=held)
                problems = _code_problems(refused, files, current.files)
            more = ({} if not replace or user.agent is not None or _manifest is None
                    else {"base": current.tree_sha,
                          "changes": await _replace_changes(
                              db, pid, current, _manifest, files, kept,
                              edits=flags.data_migrate_allowed(user.organization_id))})
    out = await _check_out(folder, problems, record, files, manifest=_manifest,
                           code_first=code_first_on(user.organization_id),
                           maps=maps_on(user.organization_id))
    return {**out, **more}


async def _replace_changes(db: Any, pid: str, current: store.DraftTree, manifest: dict[str, Any],
                           files: Mapping[str, str], kept: Sequence[str], *,
                           edits: bool) -> dict[str, Any]:
    """What an overwrite does, for the member who reads it before the press (STU-MCP S2b,
    §6.9). ``files`` compares the draft with what the save would store. ``data`` compares the
    live tables with the new manifest: ``shape`` needs a migration, and each publish refuses
    ``refused``. It writes nothing. Each list is whole, because the member decides on it."""
    found = store.folder_changes(current, manifest, files)
    data = await objects_store.data_changes(
        db, pid, manifest.get("objects") or [], exports=manifest.get("exports"),
        reads=field_reads(manifest.get("views"), manifest.get("actions")), edits=edits)

    def said(problems: Sequence[objects_store.SyncProblem]) -> list[dict[str, Any]]:
        return [{"kind": p.kind, "object": p.object, "field": p.field, "message": p.message}
                for p in problems]

    return {"files": {"added": found.added, "changed": found.changed, "removed": found.removed,
                      "kept": list(kept)},
            "data": {"added": [{"object": o, "field": f} for o, f in data.added],
                     "shape": said(data.shape), "refused": said(data.refused),
                     **({"edited": [{"object": o, "field": f, "part": part}
                                    for o, f, part in data.edited]} if data.edited else {}),
                     "labels": data.labels}}


@router.post("/folder/check")
async def check_folder(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Check a whole folder that is no draft yet, and write nothing
    (STU-ONE-5, §6.5 rule 1). The body is ``{"files": {path: text}}``, with
    ``app.json``. The join and the checks are those of ``PUT /tree``
    (``studio_child.join``), and the code-right gate of the create runs as a
    problem (:func:`_code_problems`). Answers as ``POST /tree/check``. It
    opens a session only for a folder with files."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _folder_gate(user)
    raw = await _raw_body(request, MAX_TREE_BODY_BYTES, FILES_BODY_OVER_CAP)
    body = _parse_json(raw)
    _, folder = await _per_file(body.get("files"), lambda: _whole_folder(body, named=False))
    return await _checked_folder(user, folder)


@checks_apart
async def _checked_folder(user: UserContext, folder: dict[str, str]) -> dict[str, Any]:
    """The answer of :func:`check_folder`."""
    with _store_errors():
        _manifest, files, problems, record = await studio_child.join(folder)
    if not problems and files:
        # The code-right gate of the create from a folder. It opens a session
        # only for a folder with files.
        held = await _studio_held(user)
        async with _tenant_session() as db:
            refused = await store.tree_code_refusal(
                db, user.email, files, {}, studio_held=held)
        problems = _code_problems(refused, files, {})
    return await _check_out(folder, problems, record, files, manifest=_manifest,
                            code_first=code_first_on(user.organization_id),
                            maps=maps_on(user.organization_id))


@router.post("/packages/tree", status_code=201, dependencies=[Depends(capture_actor_via)])
async def create_package_from_folder(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A new private draft of the caller from a whole folder (STU-ONE-5,
    ``ai_studio.md`` §6.5 rule 3). The body is ``{"name": text, "files":
    {path: text}}``. The server joins the folder with ``studio_child.join``
    and sets the name of ``app.json`` to ``name``. Then, in ONE session,
    :func:`_create_checked` (a repeat manifest id is 409 ``package_exists``
    with the id of the draft that holds it, and the member limit) and
    ``store.save_draft_tree`` with the files. The code-right gate runs when
    the folder holds files. Each refusal writes nothing.

    The route shares nothing, installs nothing and publishes nothing.
    Answers ``package_id``, ``tree_sha`` and ``record_actions``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _folder_gate(user)
    raw = await _raw_body(request, MAX_TREE_BODY_BYTES, FILES_BODY_OVER_CAP)
    body = _parse_json(raw)
    name, folder = await _per_file(body.get("files"), lambda: _whole_folder(body, named=True))
    held = await _studio_held(user)
    try:
        package, encoded, saved, record = await _made_tree(user, name, folder, held)
    except _Unplaced as exc:
        raise await exc.placed() from None
    await _audit_create(user, package, encoded)
    return {"package_id": package.id, "tree_sha": saved.tree_sha, "record_actions": record}


@checks_apart
async def _made_tree(user: UserContext, name: str | None, folder: dict[str, str],
                     held: bool | None,
                     ) -> tuple[store.Package, str, store.DraftTree, dict[str, Any]]:
    """The join and the session of :func:`create_package_from_folder`."""
    with _store_errors():
        manifest, files, problems, record = await studio_child.join(folder, name=name)
    if problems or manifest is None:
        raise _folder_refused(problems)
    with _store_errors():
        encoded = await studio_child.manifest(manifest)
    async with write_session() as db:
        with _store_errors():
            package, _made = await _create_checked(db, user, manifest)
            base = tree_sha(manifest_hash(package.manifest), None)
            with _placed_save(folder, manifest):
                saved = await store.save_draft_tree(
                    db, user.email, package.id, manifest, files, base=base,
                    author=_draft_author(user), studio_held=held)
        if saved is None:
            raise _not_found()
    return package, encoded, saved, record


async def _checked_draft(user: UserContext, pid: str) -> store.DraftFiles:
    """The draft files of the package *pid* of the caller, for the two check
    routes (G16c-1). Only the owner reads them: each other caller gets the one
    404 body of :func:`get_draft_files`. The code-right gate must answer None
    (decision D). ``code_off`` and ``code_paused`` are 403 with the code, and a
    fault of the pause read is ``code_off`` (``code_right.code_refusal``). It
    asks ``members_holding_studio`` before it opens its session (J7a)."""
    held = await _studio_held(user)
    async with _tenant_session() as db:
        with _store_errors():
            found = await store.get_draft_files(db, user.email, pid, studio_held=held)
    if found is None:
        raise _not_found()
    if found.refusal is not None:
        raise HTTPException(status_code=403, detail={
            "code": found.refusal, "message": ERROR_CODES[found.refusal]})
    return found


def _check_unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail={
        "code": "check_unavailable", "message": screen_checks.CHECK_UNAVAILABLE})


@router.put("/packages/{package_id}/files/check")
async def save_screen_check(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Keep the compile result of one draft screen, from the browser of the
    author (G16c-1). The body is ``{based_on, entry, compiler, runtime, ok,
    errors}``, at most 16 KiB. ``based_on`` must be the current
    ``draft_files_sha256``, or the answer is 409 ``draft_changed``. ``entry``
    must be a screen (``screens/<Name>.tsx``) of the current draft, or 422. A
    hidden character is 422. Only the owner with the code right stores, and
    each refusal stores nothing. The server never compiles (D202.4)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    raw = await _raw_body(request, screen_checks.MAX_CHECK_BODY_BYTES,
                          screen_checks.CHECK_BODY_OVER_CAP)
    # STU-LAND (task 5554): the folder screen of STU-CF-R2 is for an org on STUDIO_CODE_FIRST_ORGS. Each
    # other org keeps main's one shape and main's words.
    folder = code_first_on(user.organization_id)
    try:
        check = screen_checks.parse_check(_parse_json(raw), folder=folder)
    except screen_checks.CheckRefused as exc:
        raise _unprocessable(exc.message, [{"path": exc.path, "message": exc.message}]) from None
    found = await _checked_draft(user, pid)
    if found.sha256 is None or check.based_on != found.sha256:
        raise HTTPException(status_code=409, detail={
            "code": DRAFT_CHANGED,
            "message": "The draft files changed after the compile. Nothing was stored."})
    if check.entry not in found.files:
        raise _unprocessable(screen_checks.not_a_screen(folder), [
            {"path": "$.entry", "message": screen_checks.not_a_screen(folder)}])
    try:
        await screen_checks.store_check(str(user.organization_id), user.email, pid, check)
    except screen_checks.CheckUnavailable:
        raise _check_unavailable() from None
    return {"based_on": check.based_on, "entry": check.entry, "ok": check.ok}


@router.get("/packages/{package_id}/files/check")
async def get_screen_checks(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The compile results of the screens of the current draft (G16c-1):
    ``based_on`` (the current ``draft_files_sha256``), ``screens`` (each
    ``screens/<Name>.tsx`` of the draft) and ``results`` (path to ``{ok,
    errors, compiler, runtime}``, only for a screen with a result). It reads
    only the results of the current hash. The owner, flag and code-right rules
    are the rules of the PUT. A Redis fault is 503."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    found = await _checked_draft(user, pid)
    folder = code_first_on(user.organization_id)
    screens = screen_checks.screen_paths(found.files, folder=folder)
    results: dict[str, dict[str, Any]] = {}
    if found.sha256 is not None and screens:
        try:
            results = await screen_checks.read_checks(
                str(user.organization_id), user.email, pid, found.sha256, screens, folder=folder)
        except screen_checks.CheckUnavailable:
            raise _check_unavailable() from None
    return {"based_on": found.sha256, "screens": screens, "results": results}


async def _owned_draft_hash(user: UserContext, pid: str) -> str:
    """The ``manifest_hash`` of the draft of the package *pid* of the caller,
    for the two layout-report routes (LOOK-4c-1). Only the owner reads it:
    each other caller gets the one 404 body. The code right is not necessary,
    because a block page holds no code."""
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
    if package is None:
        raise _not_found()
    return manifest_hash(package.manifest)


def _report_unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail={
        "code": "report_unavailable", "message": layout_reports.REPORT_UNAVAILABLE})


@router.put("/packages/{package_id}/layout-report")
async def save_layout_report(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Keep the layout report of the first page of the draft, from the
    browser of the owner (LOOK-4c-1). The body is ``{based_on, report}``, at
    most 16 KiB. ``based_on`` must be the current ``manifest_hash`` of the
    draft, or the answer is 409 ``draft_changed``. An extra key or a hidden
    character is 422. Only the owner stores, and each refusal stores nothing."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    raw = await _raw_body(request, layout_reports.MAX_REPORT_BODY_BYTES,
                          layout_reports.REPORT_BODY_OVER_CAP)
    try:
        found = layout_reports.parse_report(_parse_json(raw))
    except layout_reports.ReportRefused as exc:
        raise _unprocessable(exc.message, [{"path": exc.path, "message": exc.message}]) from None
    if found.based_on != await _owned_draft_hash(user, pid):
        raise HTTPException(status_code=409, detail={
            "code": DRAFT_CHANGED,
            "message": "The draft changed after the page was measured. Nothing was stored."})
    try:
        await layout_reports.store_report(str(user.organization_id), user.email, pid, found)
    except layout_reports.ReportUnavailable:
        raise _report_unavailable() from None
    return {"based_on": found.based_on, "stored": True}


@router.get("/packages/{package_id}/layout-report")
async def get_layout_report(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The layout report of the current draft (LOOK-4c-1): ``based_on`` (the
    current ``manifest_hash``) and ``report`` (the stored report of that hash,
    or null). It never reads the report of an older draft. The owner and flag
    rules are the rules of the PUT. A Redis fault is 503."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    sha = await _owned_draft_hash(user, pid)
    try:
        report = await layout_reports.read_report(str(user.organization_id), user.email, pid, sha)
    except layout_reports.ReportUnavailable:
        raise _report_unavailable() from None
    return {"based_on": sha, "report": report}


async def _manifests_of(db: Any, user: UserContext, pid: str,
                        installs: Iterable[tuple[str, int | None]]) -> list[Any]:
    """BRAIN-9f. The manifest of each version of *installs* (``host_store.reach_of_publish``)."""
    found = [await store.get_version(db, user.email, pid, n)
             for n in sorted({n for _, n in installs if n is not None})]
    return [v.manifest for v in found if v is not None]


async def _newly_given(db: Any, user: UserContext, pid: str, before: int | None,
                       version: store.PackageVersion,
                       moved: Iterable[tuple[str, int | None]] = (),
                       levels: store.CopyTerms | None = None) -> dict[str, Any]:
    """BRAIN-9d. ``exported``: each field that the publish lets other apps read, and the
    live version *before* did not. ``copied``: the same for the fields that other apps can keep
    a copy of (BRAIN-9c). ``copy_blocked``: why a mark gives no copy (BRAIN-9e). With none, the
    answer of before, and an app with no export costs no read. *moved* is the installs that a
    migration moves, and their versions count too. *levels* is the ``copy_history`` of before the
    sync, because a publish can protect a field that other apps copied until now.
    BRAIN-10g: ``sent`` names each field whose text goes to the vendor of the embeddings now."""
    manifest = version.manifest or {}
    given = bool(manifest.get("exports"))
    if not given and not record_vectors.opted_in(manifest):
        return {}
    old = None if before is None else await store.get_version(db, user.email, pid, before)
    was = None if old is None else old.manifest
    sent = record_vectors.newly_sent(was, manifest)
    if not given:
        return sent
    history = await store.copy_history(db, pid, skip=version.version)
    return {**await asyncio.to_thread(app_exports.newly_open, was, await _manifests_of(db, user, pid, moved), manifest, history, levels), **sent}


@checks_apart
async def _publish_draft(user: UserContext, pid: str, notes: str, expected: str | None,
                         origin: str, *, known: Mapping[str, str] | None = None,
                         first_of: str | None = None,
                         template_manifest: dict[str, Any] | None = None,
                         files_expected: str | None = None,
                         tree: str | None = None,
                         migration: Migration | None = None) -> dict[str, Any]:
    """Publish the draft of the package *pid* of the caller, project its objects
    and keep the private install, in one transaction. The publish route and the
    template route both call it: there is ONE publish path.

    *known* is a catalog that the caller read already. With *first_of* (the
    template route only, a manifest id), the session first takes the create
    lock, and a package that is live already is 409 ``package_exists``. So of
    two parallel template calls only one publishes. With *template_manifest*,
    the stored draft must still hash the same, or the answer is 409
    ``package_exists`` and nothing is written.

    OPM-1: a draft whose manifest id is an Operations listing
    (``templates.OPS_TEMPLATE_IDS``) publishes only for an org on
    ``OPS_APPS_ORGS``. Else the answer is 422 :data:`TEMPLATE_OFF`, before
    any write. So the publish route is no second door to the listing. The id
    of a reference app is no gate here (:func:`_publish_served`, task 6770).

    G8b: the call asks ``members_holding_studio`` (``_studio_held``) BEFORE
    it opens its session, and the store asks the code-right gate only when
    the draft holds files. *files_expected* is the ``draft_files_sha256`` of
    the read. A stale value is 409 ``draft_changed``, and a gate refusal is
    403 ``code_off`` or ``code_paused``. Each refusal writes nothing.

    STU-MCP S1 (§6.9): *tree* is a ``tree_sha`` in place of the two hashes. The
    store locks the draft and compares it first. When the live version holds
    this same draft, the call answers that version with ``created`` false and
    writes nothing, so a repeat of a call never makes a second version. With
    *tree*, the answer also says who sees the new version.

    STU-MCP S3b-2: *migration* moves the records of the app to the new shape in
    this same transaction (``data_publish.py``), around the one sync. It needs
    *tree*. The caller turns its refusals into answers."""
    if known is None:
        known = await _catalog(user)
    held = await _studio_held(user)
    # A migration sets the longer limits of its job (``data_publish.limit_time``).
    async with (write_session() if migration is None else _tenant_session()) as db:
        with _store_errors():
            if first_of is not None:
                await store.lock_create(db, user.email, first_of)
            current = await store.get_package(db, user.email, pid)
            if current is None:
                raise _not_found()
            draft_id = current.manifest.get("id") if isinstance(current.manifest, dict) else None
            if not _publish_served(draft_id, user.organization_id):
                raise _unprocessable(TEMPLATE_OFF, [{"path": "$.id", "message": TEMPLATE_OFF}])
            if first_of is not None:
                if current.live_version is not None:
                    raise _package_exists(pid)
                if template_manifest is not None and (
                        manifest_hash(current.manifest) != manifest_hash(template_manifest)):
                    # A PUT between the two sessions changed the draft.
                    raise _package_exists(pid)
            if tree is not None:
                named = await store.name_draft_tree(db, user.email, pid, tree)
                if named is None:
                    raise _not_found()
                if named.live is not None and migration is not None:
                    raise data_publish.Refused("draft_is_live", DRAFT_IS_LIVE)
                if named.live is not None:
                    return {"version": _version_out(named.live), "created": False,
                            **await _reach_out(db, user, pid, named.live.version)}
                expected, files_expected = named.manifest_hash, named.files_sha256
            # The row lock is held from here, so no other publish moves this number.
            live_version = (current.live_version if migration is None
                            else await store.live_version(db, pid))
            version = await store.publish_version(db, user.email, pid, notes, catalog=known,
                                                  expected_hash=expected,
                                                  files_expected_hash=files_expected,
                                                  via=_agent_via(user),
                                                  studio_held=held)
            if version is None or version.manifest is None:
                raise _not_found()
            answer, result = await _land(db, user, pid, version, origin, reach=tree is not None,
                                         migration=migration, live_version=live_version)
    await _sync_audited(user, pid, version.version, result, answer["sync"])
    return answer


async def _sync_audited(user: UserContext, pid: str, version: int,
                        result: objects_store.SyncResult, sync: Mapping[str, Any]) -> None:
    # A publish can change its exports only, and that changes no row of a table.
    if result.changed or any(sync.get(key) for key in GIVEN_KEYS):
        await record_app_audit_bound(
            app_id=pid, user_email=user.email, kind="action",
            app_version=version, detail=_sync_audit(version, result, sync))


async def _land(db: Any, user: UserContext, pid: str, version: store.PackageVersion, origin: str,
                *, reach: bool, migration: Migration | None = None,
                live_version: int | None = None) -> tuple[dict[str, Any], objects_store.SyncResult]:
    """Bring the tables, the records and the installs to *version*, which is live in
    this transaction. The one path of a publish and of the press on a prepared
    version (S3d).

    A migration of an app that the org or a group installed needs a person. With no
    press, the whole migration runs, and then :class:`_Prepared` takes it back. So
    the counts that the person reads are the counts of the real run."""
    objects = (version.manifest or {}).get("objects") or []
    behind = [] if migration is None else (
        await host_store.reach_of_publish(db, app_id=pid, version=version.version))[0]
    press = None if migration is None else migration.press
    moves: list[_InstallMove] = []
    if press is not None and dict(behind) != press.installs:
        raise data_publish.Refused("prepared_changed", PREPARED_CHANGED)
    if press is not None and behind:
        # The org lock comes before the lock of the installs, as in each publish.
        await objects_store.lock_org(db)
        moves = await _open_installs(
            db, user, pid, version, [s for s, _ in behind], press, live_version)
    # S3h. A migration writes each changed field before the sync, so its list comes first.
    edits = flags.data_migrate_allowed(user.organization_id)
    moved = None if migration is None else (
        await objects_store.data_changes(db, pid, objects, edits=edits)).edited
    plan = await _start_move(db, pid, migration, objects, live_version)
    levels = (await store.copy_history(db, pid, skip=version.version)
              if (version.manifest or {}).get("exports") else None)
    result = await objects_store.sync_objects(
        db, user.email, package_id=pid, objects=objects,
        exports=(version.manifest or {}).get("exports"),
        reads=field_reads((version.manifest or {}).get("views"), (version.manifest or {}).get("actions")),
        held=data_publish.held(plan), edits=edits)
    if result is None:
        raise _not_found()
    if moved is not None:
        result = replace(result, fields_edited=moved)
    await _keep_install(db, user, pid, version, origin)
    await _move_installs(db, user, pid, version, moves)
    rows = await objects_store.list_objects(db, pid)
    # 3,000 fields take 0.1 s, so a thread writes them (STU-ISO-1).
    listed = await asyncio.to_thread(lambda: [_object_out(o) for o in rows])
    answer = {"version": _version_out(version), "objects": listed,
              "sync": {**_sync_out(result), **await _newly_given(
                  db, user, pid, live_version, version, behind, levels)},
              **({"created": True, **await _reach_out(db, user, pid, version.version)}
                 if reach else {})}
    if plan is not None:
        answer = await _end_move(db, user, migration, plan, objects, answer,
                                 dry=press is None and bool(behind))
    return answer, result


@dataclass(frozen=True)
class Migration:
    """STU-MCP S3b-2. The backup that a publish migrates from, the tables that may
    go with their records, and the end of the time of the job."""

    backup_id: str
    #: The claim of this job (``data_publish.claim``).
    job: str
    remove_objects: tuple[str, ...]
    deadline: float
    #: The screens that no browser compiled (:func:`_tree_checks`), for the answer.
    unchecked: tuple[str, ...] = ()
    #: S3d. What the person agreed to, or None for a publish.
    press: Press | None = None
    #: S2b. What the Publish box named to the person who pressed.
    seen: data_publish.Seen | None = None


@dataclass(frozen=True)
class Press:
    """STU-MCP S3d. The press of a person on a prepared version: what they read."""

    version: int
    files_sha256: str | None
    #: The hash of the consent that the box showed, for each install. A restore has none.
    consent: str | None
    #: Each install that the box showed, with its version.
    installs: Mapping[str, int | None]


class _Prepared(Exception):
    """The migration ran to its end, and a person must approve it (S3d). The raise
    rolls the transaction back, so the app did not change."""

    def __init__(self, answer: dict[str, Any], live_version: int | None) -> None:
        super().__init__("prepared")
        self.answer, self.live_version = answer, live_version


class _InstallMove(NamedTuple):
    kind: str
    subject: str
    consent: str
    was: int | None


DRAFT_IS_LIVE = ("This draft is live already, so nothing was published. Push the new version "
                 "first, then publish it with the backup.")
NEEDS_PERSON = ("The organization or a group installed this app ({scopes}), so a person restores it. "
                "Open the app in Studio, and press Backups.")
APPROVAL_NEEDED = ("Version {version} needs the approval of another holder of studio:publish first. "
                   "Nothing changed.")


async def _open_installs(db: Any, user: UserContext, pid: str, version: store.PackageVersion,
                         scopes: Sequence[str], press: Press,
                         levels_of: int | None) -> list[_InstallMove]:
    """The gates of ``POST .../install`` for each install of the org and of a group,
    before any table changes (S3d): the right, the consent and the approval.
    *version* is live in this transaction, so the gates read it. *levels_of* is the version
    that was live before: no sync ran yet, so the stored levels are of that one."""
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_SHARE_RIGHT)
    moves: list[_InstallMove] = []
    # The approval of the org comes first, because a group install of code needs it too.
    for scope in sorted(scopes, key=lambda s: s != "org"):
        kind, subject = studio_app.install_scope(scope)
        was = await host_store.install_at_scope(
            db, app_id=pid, scope_kind=kind, scope_subject=subject)
        # An uninstall takes no ``apps`` row, so it can land after the read of the scopes.
        if was is None or was.version != press.installs.get(scope):
            raise data_publish.Refused("prepared_changed", PREPARED_CHANGED)
        agreed = await _check_consent(db, user, pid, kind, subject, version.manifest or {},
                                      levels_of, press.consent)
        target = await store.lock_for_install(db, user.email, pid)
        if target is None:
            raise _not_found()
        if kind == "org":
            now = await store.get_version(db, user.email, pid, version.version)
            gate = await _org_gate(db, user, pid, target, now or version,
                                   seen_version=press.version, files_sha256=press.files_sha256,
                                   can_publish=True)
            if gate.asked is not None:
                raise data_publish.Refused(
                    "approval_needed", APPROVAL_NEEDED.format(version=version.version))
        else:
            _approval_gate(pid, target)
        moves.append(_InstallMove(kind, subject, agreed, was.version))
    return moves


async def _move_installs(db: Any, user: UserContext, pid: str, version: store.PackageVersion,
                         moves: Sequence[_InstallMove]) -> None:
    """Move each install to *version*, as ``POST .../install`` does, with its audit row."""
    for m in moves:
        try:
            kept, made = await studio_app.keep_scope_install(
                db, app_id=pid, version=version.version, scope_kind=m.kind,
                scope_subject=m.subject, member=user.email, manifest=version.manifest or {})
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=kept.version,
            detail={"op": "package.install", "scope_kind": m.kind, "scope": m.subject,
                    "version": kept.version, "created": made, "consent_hash": m.consent,
                    "from_version": m.was})


async def _start_move(db: Any, pid: str, migration: Migration | None, objects: Sequence[Any],
                      live_version: int | None) -> data_publish.Plan | None:
    """The first half of a migration: the records are out, and the tables are
    ready for the sync. None for a plain publish."""
    if migration is None:
        return None
    await data_publish.limit_time(db, migration.deadline)
    backup = await data_backups.read(db, pid, migration.backup_id)
    if backup is None or backup.state != data_backups.READY:
        raise data_publish.Refused("no_backup", "This app has no such backup that is ready.")
    return await data_publish.prepare(
        db, backup, live_version=live_version, objects=objects,
        remove_objects=migration.remove_objects, seen=migration.seen)


async def _end_move(db: Any, user: UserContext, migration: Migration | None, plan: data_publish.Plan,
                    objects: Sequence[Any], answer: dict[str, Any], *,
                    dry: bool = False) -> dict[str, Any]:
    """The second half: the records are back, and the backup is used. The answer
    goes on the row of the backup, so a later call reads the same one. With *dry*
    it raises :class:`_Prepared` in place of that."""
    assert migration is not None
    via = _agent_via(user)
    answer["migrated"] = await data_publish.finish(
        db, user.email, plan, objects=objects, deadline=migration.deadline,
        via=("agent", via[:200]) if via else None)
    keys = {str(o["name"]): {str(f["key"]) for f in o.get("fields") or []} for o in objects}
    answer["stale_views"] = await views_store.stale_views(
        db, user.email, package_id=plan.backup.package_id, tables=keys)
    answer["stale_workflows"] = await data_publish.stale_triggers(
        db, user.email, plan.backup.package_id, objects)
    done = jsonable_encoder({**answer, "unchecked_screens": list(migration.unchecked)})
    if dry:
        raise _Prepared(done, plan.live_version)
    await data_publish.use(db, migration.backup_id, migration.job, done)
    await data_publish.audit(db, user.email, plan, done, via=via or None)
    return done


def _agent_via(user: UserContext) -> str:
    """The stamp of the outside agent that acts for the member (branch 0), or
    empty for a person. It comes from the connection row, never from a header."""
    return "" if user.agent is None else user.agent.actor_via


async def _reach_out(db: Any, user: UserContext, pid: str, version: int) -> dict[str, Any]:
    """Who sees *version* after the publish (STU-MCP S1): ``installs_behind``,
    the org and the group installs that keep another version until the owner
    updates them, and ``shared_people``, the people who got it at once."""
    if not package_host_allowed(user.organization_id):
        return {"installs_behind": [], "shared_people": 0}
    behind, shared = await host_store.reach_of_publish(db, app_id=pid, version=version)
    return {"installs_behind": [{"scope": s, "version": v} for s, v in behind],
            "shared_people": shared}


async def _tree_checks(user: UserContext, pid: str, tree: str) -> list[str]:
    """The checks that the Studio page runs before its Publish button works,
    for a publish that names a *tree* (STU-MCP S1, §6.9). Answers the screens
    that no browser compiled at this draft. The server has no compiler
    (D202.4), so such a screen does not stop the publish.

    A stale *tree* is 409 ``draft_changed``. An import that the compile
    refuses, or a compile error that the browser of the author found on this
    draft, is 422 with the file and the message. A draft that is live already is
    never refused, because the publish then writes nothing (rule 5). It reads and never writes, and
    it closes its session before the CPU work. The publish compares *tree*
    again under the row lock. A Redis fault names each screen as not compiled."""
    async with _tenant_session() as db:
        with _store_errors():
            draft = await store.get_draft_tree(db, user.email, pid)
            if draft is None:
                raise _not_found()
            if draft.tree_sha != tree:
                raise store.DraftChanged(store.DRAFT_CHANGED_TEXT)
            named = await store.name_draft_tree(db, user.email, pid, tree)
    org = user.organization_id
    problems = await _import_problems(draft.files, code_first=code_first_on(org), maps=maps_on(org))
    folder = code_first_on(org)
    screens = screen_checks.screen_paths(draft.files, folder=folder)
    results: dict[str, dict[str, Any]] = {}
    if draft.files_sha256 is not None and screens:
        try:
            results = await screen_checks.read_checks(
                str(org), user.email, pid, draft.files_sha256, screens, folder=folder)
        except screen_checks.CheckUnavailable:
            results = {}
    problems += [{"file": folder_path(s), "line": None, "path": None, "message": message}
                 for s in screens if s in results and not results[s]["ok"]
                 for message in results[s]["errors"]]
    if problems and (named is None or named.live is None):
        raise _folder_refused(problems)
    return [folder_path(s) for s in screens if s not in results]


#: STU-MCP S1. The two ways to name the draft of a publish do not mix.
TREE_AND_HASHES = ("Send tree_sha, or based_on with files_based_on. Do not send both.")
#: STU-MCP S1. An outside agent always names the draft that it read.
AGENT_NAMES_TREE = "An agent publishes with tree_sha, the value that the read of the draft gave."


#: STU-MCP S3b-2. A migration names the draft that its records fit.
BACKUP_NAMES_TREE = "A publish with backup_id names the draft with tree_sha."
BAD_SEEN = ("seen names what the Publish box showed: live_version, staged and staged_removed, each a "
            "whole number. A press with the two hashes and a backup needs it.")
BAD_MIGRATION = ("backup_id is the id of a backup, and remove_objects is a list of at most 50 table "
                 "names. remove_objects needs backup_id.")
MOVE_MISFIT = "Some records do not fit the new version, so nothing was published."
MOVE_SLOW = ("The migration took longer than {seconds} seconds, so nothing was published. The app "
             "holds too many records for one migration, or it is busy.")
#: How long the route waits for a job. The edge stops a call after 10 s.
MOVE_WAIT_SECONDS = 5.0

_MOVES: set[asyncio.Task[None]] = set()


def _migration_sent(user: UserContext, body: Mapping[str, Any]
                    ) -> tuple[str, tuple[str, ...]] | None:
    """The backup and the removed tables of the body, or None for a plain publish.
    Off ``STUDIO_DATA_MIGRATE_ORGS`` the answer is 404."""
    raw, names = body.get("backup_id"), body.get("remove_objects")
    if raw is None and names is None:
        return None
    if not flags.data_migrate_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    try:
        backup = str(uuid.UUID(raw)) if isinstance(raw, str) else ""
    except ValueError:
        backup = ""
    names = [] if names is None else names
    if not backup or not isinstance(names, list) or len(names) > 50 or not all(
            isinstance(n, str) and len(n) <= 48 for n in names):
        raise _unprocessable(BAD_MIGRATION)
    return backup, tuple(names)


def _seen_sent(value: Any) -> data_publish.Seen:
    """``seen`` of a press in the Publish box (STU-MCP S2b)."""
    names = ("live_version", "staged", "staged_removed")
    found = [value.get(n) for n in names] if isinstance(value, dict) else []
    if len(found) != 3 or not all(type(n) is int and 0 <= n < 2**31 for n in found):
        raise _unprocessable(BAD_SEEN, [{"path": "$.seen", "message": BAD_SEEN}])
    return data_publish.Seen(*found)


async def _with_move(user: UserContext, pid: str, refused: HTTPException) -> HTTPException:
    """The refusal of a plain publish of a person, with ``move`` when the live data refused it and
    the org can migrate (STU-MCP S2b). ``move`` names EACH table and field that goes, because the
    member consents to that list, and ``problems`` is cut. ``possible`` is False when a problem is
    of a kind that no migration carries. The press names the draft, so a newer draft is 409."""
    if (not isinstance(refused.detail, dict) or refused.detail.get("code") != OBJECTS_OUT_OF_SYNC
            or not flags.data_migrate_allowed(user.organization_id)):
        return refused
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
        if package is None:
            return refused
        manifest = package.manifest
        found = await objects_store.data_changes(
            db, pid, manifest.get("objects") or [], exports=manifest.get("exports"),
            reads=field_reads(manifest.get("views"), manifest.get("actions")), edits=True)
    move = {"possible": bool(found.shape) and not found.refused,
            "live_version": package.live_version,
            "tables": [p.object for p in found.shape if p.kind == objects_store.OBJECT_REMOVED],
            "fields": [[p.object, p.field] for p in found.shape
                       if p.kind == objects_store.FIELD_REMOVED]}
    return HTTPException(status_code=refused.status_code, detail={**refused.detail, "move": move})


async def _migrate(user: UserContext, pid: str, tree: str, notes: str, origin: str,
                   backup_id: str, remove: tuple[str, ...],
                   press: Press | None = None,
                   seen: data_publish.Seen | None = None) -> dict[str, Any]:
    """Run the migration as a job, or read the one that runs (STU-MCP S3b-2). The
    backup and *tree* name the job, so a repeat never starts a second one. The
    answer is ``state`` ``running``, or the answer of the publish, or ``prepared``
    when a person must approve the version first (S3d). *press* is that person.
    *seen* is what the Publish box named to the person who pressed there (S2b)."""
    async with _tenant_session() as db:
        with _store_errors():
            backup = await data_backups.read(db, pid, backup_id)
            if backup is None:
                raise _move_refused(data_publish.Refused(
                    "no_backup", "This app has no such backup, or the backup has expired. "
                    "Make a new one."), 404)
            state, of_tree, result, used = await data_publish.state(db, backup_id)
    if used and of_tree == tree and isinstance(result, dict):
        return {**result, "state": data_publish.DONE}
    waits = backup.prepared
    if (press is None and not used and state != data_publish.RUNNING and waits is not None
            and waits["tree"] == tree and waits["remove_objects"] == list(remove)):
        # A press that failed keeps the version, and an approval of it. Its refusal is
        # for the owner, so this call does not take it.
        return {**waits["answer"], "state": data_publish.PREPARED}
    if used or backup.state != data_backups.READY:
        raise _move_refused(data_publish.Refused(
            "backup_used" if used else "backup_not_ready",
            "A migration used this backup. Make a new one." if used
            else "This backup is not ready. Read its state first."))
    if state != data_publish.RUNNING or of_tree == tree:
        failed = await _take_failure(backup_id, tree)
        if failed is not None:
            raise failed
    if state == data_publish.RUNNING:
        # The job holds the row of the app, and the checks below wait for it.
        return _move_runs(backup_id, of_tree == tree)
    unchecked = [] if press is not None else await _tree_checks(user, pid, tree)
    async with _tenant_session() as db:
        job = await data_publish.claim(db, backup_id, tree)
    if job is not None:
        task = asyncio.get_running_loop().create_task(
            _move_job(user, pid, tree, notes, origin, backup_id, job, remove, unchecked, press, seen),
            name="studio-data-migrate")
        _MOVES.add(task)
        task.add_done_callback(_MOVES.discard)
        await asyncio.wait({task}, timeout=MOVE_WAIT_SECONDS)
    async with _tenant_session() as db:
        state, of_tree, result, used = await data_publish.state(db, backup_id)
    if used and of_tree == tree and isinstance(result, dict):
        return {**result, "state": data_publish.DONE}
    if state == data_publish.PREPARED and of_tree == tree:
        return {**result, "state": data_publish.PREPARED}
    failed = await _take_failure(backup_id, tree)
    if failed is not None:
        raise failed
    return _move_runs(backup_id, of_tree == tree)


def _move_runs(backup_id: str, mine: bool) -> dict[str, Any]:
    if not mine:
        raise _move_refused(data_publish.Refused(
            "migration_runs", "Another migration of this backup runs now. Try again in a minute."))
    return {"state": data_publish.RUNNING, "backup_id": backup_id}


def _move_refused(exc: data_publish.Refused, status: int = 409) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": exc.code, "message": exc.message, **exc.extra})


async def _take_failure(backup_id: str, tree: str) -> HTTPException | None:
    async with _tenant_session() as db:
        found = await data_publish.take_failure(db, backup_id, tree)
    if not isinstance(found, dict):
        return None
    return HTTPException(status_code=int(found["status"]), detail=found["detail"])


async def _still_allowed(user: UserContext) -> None:
    """The job can wait in a queue, so it asks for the flag and the connection of
    the agent again. A revoke then stops a job that did not start."""
    live = user.agent is None or await read_live_connection(
        str(user.organization_id), user.agent.connection_id) is not None
    if not live or not flags.data_migrate_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)


async def _move_job(user: UserContext, pid: str, tree: str, notes: str, origin: str,
                    backup_id: str, job: str, remove: tuple[str, ...],
                    unchecked: list[str], press: Press | None = None,
                    seen: data_publish.Seen | None = None) -> None:
    """The job. It runs in the context of the request, so the bound org is the
    org of the caller. It never raises, but for a cancel: a refusal goes on the
    row of the backup, and the next call reads it."""
    seconds = data_publish.MIGRATE_TIMEOUT_MS / 1000
    token = mark_background()
    try:
        async with (data_publish.turn(str(user.organization_id), backup_id, job),
                    asyncio.timeout(seconds)):
            await _still_allowed(user)
            migration = Migration(backup_id, job, remove, time.monotonic() + seconds,
                                  tuple(unchecked), press, seen)
            if press is not None:
                await _publish_prepared(user, pid, migration, press)
                return
            try:
                await _publish_draft(
                    user, pid, notes, None, origin, tree=tree, migration=migration)
            except _Prepared as dry:
                await _store_prepared(user, pid, tree, notes, migration, dry)
        return
    except data_backups.Lost:
        return  # another call took the job, or the backup went
    except Exception as exc:
        if user.agent is None and isinstance(exc, objects_store.MoveRefused):
            for p in exc.problems:
                p["message"] = objects_store.for_person(p["message"])
        failed = _job_failed(exc, "migration", MOVE_SLOW, "nothing was published", backup_id)
    finally:
        release_background(token)
    async with _tenant_session() as db:
        await data_publish.fail(db, backup_id, job, {
            "status": failed.status_code, "detail": jsonable_encoder(failed.detail)})


@checks_apart
async def _store_prepared(user: UserContext, pid: str, tree: str, notes: str,
                          migration: Migration, dry: _Prepared) -> None:
    """Write the version that waits for a person (S3d). It is not live, and no table
    and no record changed. The draft and the live version must be those of the dry
    run."""
    known = await _catalog(user)
    held = await _studio_held(user)
    async with write_session() as db:
        with _store_errors():
            named = await store.name_draft_tree(db, user.email, pid, tree)
            if named is None:
                raise _not_found()
            if await store.live_version(db, pid) != dry.live_version:
                raise data_publish.Refused("data_changed", data_publish.DATA_CHANGED)
            version = await store.publish_version(
                db, user.email, pid, notes, catalog=known, expected_hash=named.manifest_hash,
                files_expected_hash=named.files_sha256, via=_agent_via(user), live=False,
                studio_held=held)
            if version is None:
                raise _not_found()
            answer = jsonable_encoder({**dry.answer, "version": _version_out(version),
                                       "created": False})
            await data_publish.put_prepared(db, pid, migration.backup_id, migration.job, {
                "version": version.version, "tree": tree,
                "remove_objects": list(migration.remove_objects), "answer": answer,
                **{k: answer[k] for k in ("migrated", "stale_views", "stale_workflows")}}, answer)


@checks_apart
async def _publish_prepared(user: UserContext, pid: str, migration: Migration,
                            press: Press) -> None:
    """The press of the owner on a prepared version (S3d): the version, the records
    and each install move in one transaction."""
    known = await _catalog(user)
    held = await _studio_held(user)
    async with _tenant_session() as db:
        with _store_errors():
            await data_publish.limit_time(db, migration.deadline)
            package = await store.get_package(db, user.email, pid, for_update=True)
            if package is None:
                raise _not_found()
            await objects_store.lock_org(db)
            waits = await data_publish.lock_prepared(db, migration.backup_id)
            if waits is None or waits["version"] != press.version:
                raise data_publish.Refused("prepared_changed", PREPARED_CHANGED)
            version = await store.make_live(
                db, user.email, pid, press.version, catalog=known, studio_held=held)
            if version is None:
                raise _not_found()
            answer, result = await _land(db, user, pid, version, ORIGIN_IDE, reach=True,
                                         migration=migration, live_version=package.live_version)
    await _sync_audited(user, pid, press.version, result, answer["sync"])


PREPARED_CHANGED = ("The prepared version changed after you read it, so nothing was published. Read it "
                    "again.")


def _job_failed(exc: Exception, what: str, slow_text: str, outcome: str,
                backup_id: str) -> HTTPException:
    """The answer for a fault of the migration job or of the restore job. An unknown
    fault goes to the log with its type, and its text goes nowhere."""
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, data_publish.Refused):
        return _move_refused(exc)
    if isinstance(exc, objects_store.MoveRefused):
        return HTTPException(status_code=409, detail={
            "code": "records_do_not_fit", "message": MOVE_MISFIT, "problems": exc.problems,
            "problem_count": exc.count})
    slow = isinstance(exc, TimeoutError | QueryError) or data_publish.timed_out(exc)
    if slow and not isinstance(exc, BackgroundSlotTimeout):
        return HTTPException(status_code=409, detail={
            "code": "too_slow",
            "message": slow_text.format(seconds=data_publish.MIGRATE_TIMEOUT_MS // 1000)})
    if isinstance(exc, objects_store.ObjectStoreError):
        return HTTPException(status_code=409, detail={
            "code": "not_published", "message": str(exc)})
    if not isinstance(exc, BackgroundSlotTimeout):
        _log.warning("studio.data_job.failed", job=what, backup=backup_id,
                     error=type(exc).__name__)
    return HTTPException(status_code=503, detail={
        "code": STORE_BUSY, "message": f"The {what} stopped, and {outcome}. Try again."})


@router.post("/packages/{package_id}/versions", status_code=201)
async def publish(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Publish the draft of a package of the caller as the next version, and
    bring the object rows to its manifest, in one transaction. With
    ``based_on`` in the body, the stored draft must still have that hash, or
    the answer is 409 ``draft_changed`` and nothing is written. G8b: with
    ``files_based_on``, the draft files must still have that hash, with the
    same 409. A draft that holds files asks the code-right gate again: 403
    ``code_off`` or ``code_paused``.

    STU-MCP S1 (``ai_studio.md`` §6.9): the body may name the draft by
    ``tree_sha`` in place of the two hashes, and then the checks of the page
    run first (:func:`_tree_checks`). An outside agent (``user.agent``) must
    send it, and its org must be on ``STUDIO_MCP_PUBLISH_ORGS``, or the answer
    is 404. For a person the flag changes nothing. S2b: a person may name the draft of a
    migration (``backup_id``) with the two hashes."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if user.agent is not None and not flags.mcp_publish_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    raw = await _raw_body(request)
    async with _tenant_session() as db:
        if await store.get_package(db, user.email, pid) is None:
            raise await _no_draft(db, user, pid)
    body = _parse_json(raw, empty_ok=True)
    notes = body.get("notes", "")
    if not isinstance(notes, str):
        raise _unprocessable("The release notes are text.", [
            {"path": "$.notes", "message": "The release notes are text."}])
    expected = _based_on(body.get("based_on"))
    files_expected = _based_on(body.get("files_based_on"), "$.files_based_on")
    origin = _origin(body.get("origin"))
    tree = _based_on(body.get("tree_sha"), "$.tree_sha")
    move = _migration_sent(user, body)
    seen = None
    if tree is None and move is not None and expected is not None and user.agent is None:
        # STU-MCP S2b: the Publish box holds the two hashes of the draft that the member read.
        # They make its ``tree_sha``, and the job compares it under the lock.
        seen = _seen_sent(body.get("seen"))
        tree, expected, files_expected = tree_sha(expected, files_expected), None, None
    if tree is None and move is not None:
        raise _unprocessable(BACKUP_NAMES_TREE, [
            {"path": "$.tree_sha", "message": BACKUP_NAMES_TREE}])
    if tree is None:
        if user.agent is not None:
            raise _unprocessable(AGENT_NAMES_TREE, [
                {"path": "$.tree_sha", "message": AGENT_NAMES_TREE}])
        try:
            return await _publish_draft(user, pid, notes, expected, origin,
                                        files_expected=files_expected)
        except HTTPException as exc:
            raise await _with_move(user, pid, exc) from None
    if expected is not None or files_expected is not None:
        raise _unprocessable(TREE_AND_HASHES, [
            {"path": "$.tree_sha", "message": TREE_AND_HASHES}])
    if move is not None:
        return await _migrate(user, pid, tree, notes, origin, *move, seen=seen)
    unchecked = await _tree_checks(user, pid, tree)
    done = await _publish_draft(user, pid, notes, None, origin, tree=tree)
    return {**done, "unchecked_screens": unchecked}


@router.get("/packages/{package_id}/versions")
async def list_versions(
    package_id: str,
    user: UserContext = Depends(get_current_user),
    before: str | None = None,
) -> dict[str, Any]:
    """One page of the versions of a package of the caller, newest first, with
    no manifest: at most :data:`VERSIONS_PAGE`. The cursor ``before`` is a
    version number, and the page holds the versions older than it.
    ``next_before`` is the cursor of the next page, or None on the last page."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    cursor = _cursor(before)
    async with _tenant_session() as db:
        if await store.get_package(db, user.email, pid) is None:
            raise _not_found()
        found = await store.list_versions(db, user.email, pid, limit=VERSIONS_PAGE,
                                          before=cursor)
    # Version 1 is the oldest, so a full page that ends at it has no next page.
    more = len(found) == VERSIONS_PAGE and found[-1].version > 1
    return {"versions": [_version_out(v) for v in found],
            "next_before": found[-1].version if more else None}


@router.get("/packages/{package_id}/versions/{version}")
async def get_version(
    package_id: str,
    version: str,
    user: UserContext = Depends(get_current_user),
    files: str | None = None,
) -> dict[str, Any]:
    """One version of a package of the caller, with its manifest and the
    ``manifest_hash`` of that manifest (STU-G5). The Studio IDE reads the live
    version with it, to show what a publish changes. With ``?files=1`` the
    answer also holds ``files``, the files of that version (an empty map for
    none): the publish card of Mira counts the lines that a publish changes
    (``studio_publish_card``). It writes nothing. A
    package of another member or org, and a version that does not exist, answer
    404. A version that is not a whole number from 1 is 422."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    if not (_DIGITS.fullmatch(version) and 1 <= int(version) <= store.MAX_VERSION):
        raise _unprocessable(BAD_VERSION, [{"path": "version", "message": BAD_VERSION}])
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
        if package is None:
            raise _not_found()
        found = await store.get_version(db, user.email, pid, int(version))
        levels = (_stored_levels(await objects_store.list_objects(db, pid))
                  if found is not None and found.version == package.live_version else {})
        held = (await store.version_files(db, user.email, pid, int(version))
                if files == "1" and found is not None else None)
        sha = (None if found is None
               else await store.version_files_sha256(db, user.email, pid, int(version)))
    if found is None or found.manifest is None:
        raise _not_found()
    out: dict[str, Any] = {"version": {**_version_out(found), "manifest": found.manifest},
                           "manifest_hash": manifest_hash(found.manifest),
                           # STU-RUN-2: with the hash above, what the Studio IDE compares with
                           # the draft to say that the draft differs from the live version.
                           "files_sha256": sha}
    if held is not None:
        out["files"] = held
    if levels:
        # SHARE-2c-2. The live version only. A manifest can leave out a level that the store keeps, so
        # the publish dialog and the publish card compare the draft with these. With none, no key.
        out["levels"] = levels
    return out


# ── The save history of a draft (G17 routes, task 5293) ────────────────────

#: The most revisions in one page of the revisions list.
REVISIONS_PAGE = store.MAX_REVISIONS_PAGE
BAD_REVISION_CURSOR = ("The cursor before is a revision number, so send a whole number "
                       "from 1.")
BAD_REVISION = ("The revision is a whole number from 1, so send a revision that the list "
                "names.")
NO_BASED_ON = ("A revert needs based_on: the manifest_hash of the draft that you read. Read "
               "the draft, then send its hash.")


def _revisions_off() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND)


def _revision_seq(raw: str) -> int:
    """The revision number of the path: a whole number from 1. Any other
    value is 422, before a read of the database."""
    if _DIGITS.fullmatch(raw) and 1 <= int(raw) <= store.MAX_VERSION:
        return int(raw)
    raise _unprocessable(BAD_REVISION, [{"path": "seq", "message": BAD_REVISION}])


def _revision_out(found: store.DraftRevision) -> dict[str, Any]:
    """The metadata of one revision. No manifest, no diff and no files."""
    return {
        "seq": found.seq, "manifest_hash": found.manifest_hash, "message": found.message,
        "author_kind": found.author_kind, "author": found.author,
        "on_behalf_of": found.on_behalf_of, "restores": found.restores,
        "created_at": found.created_at, "files_sha256": found.files_sha256,
    }


@router.get("/packages/{package_id}/revisions")
async def list_draft_revisions(
    package_id: str,
    user: UserContext = Depends(get_current_user),
    before: str | None = None,
) -> dict[str, Any]:
    """One page of the draft revisions of a package of the caller, newest
    first, with no manifest: at most :data:`REVISIONS_PAGE`. The cursor
    ``before`` is a revision number, and the page holds the revisions older
    than it. ``next_before`` is the cursor of the next page, or None."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not flags.revisions_allowed(user.organization_id):
        raise _revisions_off()
    pid = _package_id(package_id)
    cursor = _cursor(before, BAD_REVISION_CURSOR)
    async with _tenant_session() as db:
        if await store.get_package(db, user.email, pid) is None:
            raise _not_found()
        found = await store.list_revisions(db, user.email, pid, limit=REVISIONS_PAGE,
                                           before=cursor)
    # Revision 1 is the oldest, so a full page that ends at it has no next page.
    more = len(found) == REVISIONS_PAGE and found[-1].seq > 1
    return {"revisions": [_revision_out(r) for r in found],
            "next_before": found[-1].seq if more else None}


@router.get("/packages/{package_id}/revisions/{seq}")
async def get_draft_revision(
    package_id: str,
    seq: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One draft revision of a package of the caller, with its manifest, its
    diff and its files. It writes nothing. A revision of another package, of
    another member or of another org answers 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not flags.revisions_allowed(user.organization_id):
        raise _revisions_off()
    pid = _package_id(package_id)
    number = _revision_seq(seq)
    async with _tenant_session() as db:
        if await store.get_package(db, user.email, pid) is None:
            raise _not_found()
        found = await store.get_revision(db, user.email, pid, number)
    if found is None or found.manifest is None:
        raise _not_found()
    return {"revision": {**_revision_out(found), "manifest": found.manifest,
                         "diff": found.diff, "files": found.files}}


@checks_apart
async def _reverted(user: UserContext, pid: str, number: int, expected: str | None,
                    files_expected: str | None, held: bool | None,
                    ) -> tuple[store.Package, store.DraftRevision]:
    """The session of :func:`revert_draft_revision`."""
    async with write_session() as db:
        with _store_errors():
            # The author comes from the session and the bound stamp (G17, R5).
            done = await store.revert_to_revision(db, user.email, pid, number,
                                                  author=_draft_author(user),
                                                  files_expected_hash=files_expected,
                                                  expected_hash=expected, studio_held=held)
        if done is None:
            raise _not_found()
    return done


@router.post("/packages/{package_id}/revisions/{seq}/revert",
             dependencies=[Depends(capture_actor_via)])
async def revert_draft_revision(
    package_id: str,
    seq: str,
    user: UserContext = Depends(get_current_user),
    based_on: str | None = None,
    files_based_on: str | None = None,
) -> dict[str, Any]:
    """Set the draft of a package of the caller to revision *seq*, as a NEW
    revision that ``restores`` *seq*. ``?based_on=`` is the ``manifest_hash``
    of the draft that the caller read, and it is required (422
    ``based_on_required``). A stale hash is 409 ``draft_changed``. The
    optional ``?files_based_on=`` is the ``draft_files_sha256`` of the read
    (task 5361). A stale value is 409 ``draft_changed`` too. GET ``/files``
    gives null for a draft with no files. The client then sends
    ``store.EMPTY_FILES_SHA``, the SHA-256 of ``{}``, so a save of files
    after its read is seen. A revision
    with files asks the code-right gate (403). A revert that would remove a
    published record type or field is 409 ``revert_drops_live``. Each refusal
    writes nothing."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not flags.revisions_allowed(user.organization_id):
        raise _revisions_off()
    pid = _package_id(package_id)
    number = _revision_seq(seq)
    if based_on is None:
        raise HTTPException(status_code=422, detail={
            "code": BASED_ON_REQUIRED, "message": NO_BASED_ON,
            "errors": [{"path": "?based_on", "message": NO_BASED_ON}]})
    expected = _based_on(based_on, "?based_on")
    files_expected = _based_on(files_based_on, "?files_based_on")
    held = await _studio_held(user)
    package, revision = await _reverted(user, pid, number, expected, files_expected,
                                        held)
    await record_app_audit_bound(
        app_id=pid, user_email=user.email, kind="action",
        detail={"op": "package.revert", "restores": number, "revision": revision.seq,
                "manifest_hash": revision.manifest_hash,
                "files_sha256": revision.files_sha256})
    return {"package": _package_out(package), "revision": _revision_out(revision)}


# ── The delete (A5c-1) ─────────────────────────────────────────────────────


def _confirm(body: dict[str, Any]) -> str:
    """The token of the body. A missing token, or one that is not 64 hex
    digits, is 422. It says nothing about the package."""
    raw = body.get("confirm")
    if isinstance(raw, str) and _HASH.fullmatch(raw.strip().lower()):
        return raw.strip().lower()
    raise _unprocessable(BAD_CONFIRM, [{"path": "$.confirm", "message": BAD_CONFIRM}])


def _preview_out(found: store.DeletePreview) -> dict[str, Any]:
    """The preview as the answer holds it: names and counts, no manifest text."""
    return {
        "package": {"id": found.id, "name": found.name, "slug": found.slug},
        "objects": [{"name": o.name, "fields": o.fields, "records": o.records,
                     "capped": o.capped} for o in found.objects],
        "totals": {"objects": len(found.objects), "fields": found.fields,
                   "records": found.records, "records_capped": found.capped,
                   "versions": found.versions, "installs": found.installs,
                   "other_member_installs": found.other_member_installs,
                   "own_entries": found.own_entries,
                   "data_backups": found.data_backups},
        "confirm": found.confirm,
    }


def _busy(exc: Exception, records_removed: int = 0) -> HTTPException:
    """The 503 of a delete call. ``records_removed`` names the records that the
    earlier steps of the call removed, so a caller that sums the calls of one
    delete keeps a true total (A5c-2 fix round 1)."""
    return HTTPException(status_code=503, detail={
        "code": STORE_BUSY, "message": str(exc), "records_removed": records_removed},
        headers={"Retry-After": RETRY_AFTER})


def _owner_active(records_removed: int = 0) -> HTTPException:
    """The 403 of the admin path for the package of an active owner (A5c-2)."""
    return HTTPException(status_code=403, detail={
        "code": OWNER_ACTIVE, "message": store.OWNER_ACTIVE_TEXT,
        "records_removed": records_removed})


async def _delete_mode(db: Any, user: UserContext, pid: str) -> bool:
    """The path of a delete or its preview (A5c-2): False for the owner, True
    for the admin path. The route decides it, and no body key or query does.

    The owner read comes first, so an admin deletes their own package as its
    owner. Then a caller without :data:`ADMIN_RIGHT` gets 404, with no other
    read. Then ``store.admin_may_delete``: 404 when the bound org holds no
    package with the id, and 403 ``owner_active`` when its owner is an
    active member."""
    if await store.get_package(db, user.email, pid) is not None:
        return False
    if not user.has_permission(ADMIN_RIGHT):
        raise _not_found()
    try:
        if await store.admin_may_delete(db, pid):
            return True
    except store.OwnerActive:
        raise _owner_active() from None
    raise _not_found()


@router.get("/packages/{package_id}/delete-preview")
async def delete_preview(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """What a delete of a package of the caller removes, and the token
    ``confirm`` that the DELETE must send. A read: it changes nothing. An
    admin previews the package of an owner who left (A5c-2)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        as_admin = await _delete_mode(db, user, pid)
        try:
            with _store_errors():
                found = await store.delete_preview(db, user.email, pid, as_admin=as_admin)
        except store.OwnerActive:
            raise _owner_active() from None
        if found is None:
            raise _not_found()
    return _preview_out(found)


@router.delete("/packages/{package_id}")
async def delete_package(
    package_id: str,
    request: Request,
    response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete a package of the caller, with the token of its delete preview.

    Each step is its own transaction, and no lock stays between two steps.
    The first step checks the token under the locks. 200 when the package is
    gone, 202 with what is left and a new token past the budget. An admin
    deletes the package of an owner who left (A5c-2)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_DELETE_BODY_BYTES)
    async with _tenant_session() as db:
        as_admin = await _delete_mode(db, user, pid)
    token = _confirm(_parse_json(raw, empty_ok=True))
    end_at = objects_store._clock() + DELETE_BUDGET_SECONDS
    removed = 0
    names: tuple[str, ...] | None = None
    while True:
        try:
            async with _tenant_session() as db:
                step = await store.delete_package(
                    db, user.email, pid, confirm=token if names is None else None,
                    names=names, removed=removed, end_at=end_at, as_admin=as_admin)
        except store.CountsChanged as exc:
            # Only the first step raises it, so the call removed nothing.
            raise HTTPException(status_code=409, detail={
                "code": COUNTS_CHANGED, "message": str(exc), "records_removed": 0,
                "preview": _preview_out(exc.preview)}) from None
        except store.OwnerActive:
            # Only the first step raises it, so the call removed nothing.
            raise _owner_active() from None
        except objects_store.StoreBusy as exc:
            if names is None:
                # The first step: the call removed nothing yet.
                raise _busy(exc) from None
            # A later step waited too long for the apps row, and that wait
            # ended its transaction. The earlier steps of the call hold, so a
            # new session writes their partial audit row.
            async with _tenant_session() as db:
                await store.record_partial(db, user.email, pid, removed, "busy",
                                           as_admin=as_admin)
            _log.info("studio.packages.delete_partial", package_id=pid, records=removed,
                      changed=False, busy=True, as_admin=as_admin)
            raise _busy(exc, removed) from None
        if step is None:
            raise _not_found()
        removed += step.removed
        if step.deleted:
            _log.info("studio.packages.deleted", package_id=pid, records=removed,
                      as_admin=as_admin)
            return {"deleted": True, "package_id": pid, "records_removed": removed}
        names = step.names
        if step.left is None and not step.busy and not step.gone and not step.owner_active:
            continue
        # The call ends with records left, or another call deleted the
        # package. The last step wrote the partial audit row.
        _log.info("studio.packages.delete_partial", package_id=pid, records=removed,
                  changed=step.changed, busy=step.busy, as_admin=as_admin)
        if step.gone:
            raise _not_found()
        if step.owner_active:
            # A later step of the admin path: the owner is active again.
            raise _owner_active(removed)
        if step.left is None:
            raise _busy(objects_store.StoreBusy(objects_store._BUSY_MESSAGE), removed)
        if step.changed:
            raise HTTPException(status_code=409, detail={
                "code": COUNTS_CHANGED,
                "message": store.COUNTS_CHANGED_LATER_TEXT.format(removed=removed),
                "records_removed": removed, "preview": _preview_out(step.left)})
        response.status_code = 202
        # C4a-1: ``history_left`` says that change history is left, also when
        # ``remaining`` is 0. The client sends the token again to go on.
        return {"deleted": False, "package_id": pid, "remaining": step.left.records,
                "remaining_capped": step.left.capped, "records_removed": removed,
                "confirm": step.left.confirm, "history_left": step.history_left}


# ── The org and group install (WS-PKG PKG-8b) ──────────────────────────────


def _install_out(found: host_store.Install) -> dict[str, Any]:
    """The install as the answer holds it. It names no member: the scope of
    an org or a group install is ``org`` or ``group:<slug>``."""
    return {"id": found.id, "app_id": found.app_id, "version": found.version,
            "scope_kind": found.scope_kind, "scope_subject": found.scope_subject}


def _forbidden(message: str) -> HTTPException:
    return HTTPException(status_code=403, detail={"code": FORBIDDEN, "message": message})


def _refused(user: UserContext, exc: host_store.InstallError) -> HTTPException:
    """A refusal of the install store: its ``detail_for`` of the member, and
    nothing else. It never names the private install of another member."""
    return HTTPException(status_code=exc.status, detail=exc.detail_for(user.email or ""))


@contextlib.contextmanager
def _review_errors() -> Iterator[None]:
    """The refusals of the review moves of J2b-1 as HTTP answers.

    ``ApprovalRefused`` is 403 ``forbidden``. ``ApprovalConflict`` on a
    version that nobody asked for (``auto``) is 404 ``Not found``, because a
    409 there tells a holder that a private package exists (review P3). Each
    other ``ApprovalConflict`` is 409 :data:`REVIEW_CONFLICT`, with the state
    that the store read."""
    try:
        yield
    except store.ApprovalRefused as exc:
        raise _forbidden(str(exc)) from None
    except store.ApprovalConflict as exc:
        if exc.current == "auto":
            raise _not_found() from None
        raise HTTPException(status_code=409, detail={
            "code": REVIEW_CONFLICT, "message": str(exc),
            "review_status": exc.current}) from None


def _approved(raw: object) -> int | None:
    """The version that the caller approves, or None when the body names
    none. Any other value than a whole number from 1 is 422. It says nothing
    about the package."""
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= store.MAX_VERSION:
        return raw
    raise _unprocessable(BAD_VERSION, [{"path": "$.version", "message": BAD_VERSION}])


def _files_sha_sent(raw: object) -> str | None:
    """The ``files_sha256`` that the approver read, or None when the body
    names none (CE-4a). Any other value than 64 hex digits is 422. It says
    nothing about the package."""
    if raw is None:
        return None
    if isinstance(raw, str) and _HASH.fullmatch(raw.strip().lower()):
        return raw.strip().lower()
    raise _unprocessable(BAD_FILES_SHA, [{"path": "$.files_sha256",
                                          "message": BAD_FILES_SHA}])


def _consent_sent(raw: object) -> str | None:
    """The ``consent_hash`` that the caller agreed to, or None when the body
    names none (J6b-1). Any other value than 64 hex digits is 422. It says
    nothing about the package."""
    if raw is None:
        return None
    if isinstance(raw, str) and _HASH.fullmatch(raw.strip().lower()):
        return raw.strip().lower()
    raise _unprocessable(BAD_CONSENT_HASH, [{"path": "$.consent_hash",
                                             "message": BAD_CONSENT_HASH}])


async def _installed_consent(
    db: Any, user: UserContext, pid: str, kind: str, subject: str, live: dict[str, Any],
    live_version: int | None, *, lock: bool = True,
) -> tuple[host_store.Install | None, list[str] | None]:
    """The install of *pid* at the scope, and what the *live* manifest adds
    to the manifest of its version (J6b-1). The lines are None when the
    scope holds no install, or an install with no stored version: then
    the installer agrees to the whole consent, as on a first install.

    It runs in the session of the caller. ``host_store.install_at_scope``
    takes the org lock, so the install that it finds stays until the end
    of the transaction. A bad scope raises ``host_store.InstallError``.

    The levels of an older version are a read of each version up to it, so it
    comes BEFORE the lock. A published manifest never changes. So the answer
    stands when the install has the same version under the lock, and else the
    read runs once more.

    *live_version* is the version that the stored levels are of. A caller that only
    reads passes *lock* False, and then a record write of the org does not wait."""
    async def told(at: host_store.Install | None) -> tuple[int, dict[str, dict[str, str]]] | None:
        if at is None or at.version is None or at.version == live_version:
            return None
        return at.version, await store.declared_levels(db, user.email, pid, at.version)

    early = await told(await host_store.install_at_scope(
        db, app_id=pid, scope_kind=kind, scope_subject=subject, lock=False))
    installed = await host_store.install_at_scope(
        db, app_id=pid, scope_kind=kind, scope_subject=subject, lock=lock)
    if installed is None or installed.version is None:
        return installed, None
    old = await store.get_version(db, user.email, pid, installed.version)
    if old is None or old.manifest is None:
        return installed, None
    # SHARE-2c-2. A version can leave out a level. The installed one has the levels that the versions up to
    # it gave, and the live one has the stored levels, also of a version between the two. An install of the
    # live version has the stored levels too. An older one always asks: a level that went down between the two
    # is in no field now, so nothing else says it.
    stored = _stored_levels(await objects_store.list_objects(db, pid))
    late = early if early is not None and early[0] == installed.version else await told(installed)
    levels = stored if late is None else late[1]
    return installed, widens(old.manifest, live, levels, stored)


async def _check_consent(db: Any, user: UserContext, pid: str, kind: str, subject: str,
                         live: dict[str, Any], live_version: int | None, sent: str | None) -> str:
    """The consent check of an install (J6b-1), in its session. Answers the
    hash of the live consent, which the audit row holds.

    A sent hash must be that hash. With no hash, only a move that adds
    nothing goes on: a first install and a move that widens are 409
    ``consent_changed``. The 409 names what the live version adds, and no
    hash, so the caller reads the consent again with the GET."""
    try:
        installed, lines = await _installed_consent(db, user, pid, kind, subject, live, live_version)
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    agreed = consent_hash(live)
    if (sent is not None and sent != agreed) or (sent is None and lines != []):
        raise HTTPException(status_code=409, detail={
            "code": CONSENT_CHANGED, "message": CONSENT_MOVED, "widens": lines,
            "installed_version": None if installed is None else installed.version})
    return agreed


def _acting_agent(user: UserContext) -> bool:
    """True when an agent, a dispatched run or a sandbox call acts, and not
    the person (STU-CF-1a). The pattern of ``invoke._run_live``."""
    return (user.agent is not None or user.sandbox is not None
            or bool(user.run_agent) or getattr(user, "is_agent", False) is True)


class _OrgGate(NamedTuple):
    """The answer of :func:`_org_gate`. *asked* is the 202 body, or None when
    the install may go on. *self_moved* is True only when the store made the
    self move of STU-CF-1a in this call (``SelfApproval.moved``)."""

    asked: dict[str, Any] | None
    self_moved: bool = False


async def _org_gate(db: Any, user: UserContext, pid: str, target: store.InstallTarget,
                    version: store.PackageVersion, *, seen_version: int | None = None,
                    files_sha256: str | None = None,
                    can_publish: bool = False) -> _OrgGate:
    """The gate of an org install (J2b-1, path A), in the session of the
    install and after the row lock. ``asked`` is None when the install may
    go on.

    A paused package is 423 ``package_paused``, the code of the door of J3a,
    even with an approval. A live version that is not ``approved`` makes the
    call ask for the approval (``store.request_org_approval``), and the
    answer is the 202 body: no install. A rejected live version, and a live
    version that holds TS files (G8b decision 5), is 409 ``review_conflict``.

    STU-CF-1a: while ``STUDIO_SELF_INSTALL_ORGS`` holds the org, the owner
    approves the version here (``store.self_approve_for_org``), with
    *seen_version* and *files_sha256* of the body, and the install goes on.
    *can_publish* is the one read of ``studio:publish`` that the install made.
    An agent, a run or a sandbox call is 403, and nothing is written. A tool
    version, and a package under the reject guard of the store, take no self
    move, so the call asks for the approval as above."""
    if target.paused:
        raise HTTPException(status_code=PAUSED_STATUS, detail={
            "code": PACKAGE_PAUSED, "message": PAUSED_TEXT})
    if version.review_status == "approved":
        return _OrgGate(None)
    code_approval = flags.code_approval_allowed(user.organization_id)
    code_screens = flags.code_screens_allowed(user.organization_id)
    if flags.self_install_allowed(user.organization_id):
        if _acting_agent(user):
            raise _forbidden(SELF_INSTALL_AGENT)
        with _review_errors():
            try:
                moved = await store.self_approve_for_org(
                    db, user.email, pid, version.version,
                    can_publish=can_publish, seen_version=seen_version,
                    files_sha256=files_sha256, code_approval=code_approval,
                    code_screens=code_screens)
            except store.SelfApproveClosed:
                moved = False
        if moved is None:
            raise _not_found()
        if moved is not False:
            # The route logs ``studio.packages.self_approved`` after the commit,
            # and only when the store says that this call made the move.
            return _OrgGate(None, self_moved=moved.moved is True)
    with _review_errors():
        asked = await store.request_org_approval(
            db, user.email, pid, version.version,
            code_approval=code_approval, code_screens=code_screens)
    if asked is None:
        raise _not_found()
    _log.info("studio.packages.install_asked", package_id=pid, version=asked.version)
    return _OrgGate({"install": None, "created": False, "review_status": asked.review_status,
                     "version": asked.version})


def _approval_gate(pid: str, target: store.InstallTarget) -> None:
    """The one refusal of SBX-6c (``agent_sandbox.md`` §12.7 decision 7). A
    code package whose live version is not ``approved`` is 409
    :data:`APPROVAL_REQUIRED`. The group install and the share with people
    call it after their row lock and before any write, so the refusal writes
    no install, no grant and no audit row. A declarative package passes.

    A live version with code files gets the text ``store.SCREEN_REVIEW_WAITS``.
    It names the approval, the code flags and the folders of a code file.
    The code stays :data:`APPROVAL_REQUIRED` (G8.md decision 1, fail closed)."""
    if not target.approval_required:
        return
    message = store.SCREEN_REVIEW_WAITS if target.live_screen else NEEDS_APPROVAL
    _log.info("studio.packages.approval_required", package_id=pid,
              version=target.live_version, review_status=target.live_review,
              screen=target.live_screen)
    raise HTTPException(status_code=409, detail={
        "code": APPROVAL_REQUIRED, "message": message,
        "version": target.live_version, "review_status": target.live_review})


@router.post("/packages/{package_id}/install", status_code=201)
async def install_package(
    package_id: str,
    request: Request,
    response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Install the live version of a package of the caller for the whole org
    or for one group (``package_host.md`` §6.1, PKG-8b).

    The body is ``{"scope": "org"}`` or ``{"scope": "group:<slug>"}``, with an
    optional ``version``. Each scope needs ``studio:publish`` (D180.3), and a
    group must exist in the org. 201 for a new install, 200 when the call
    moved the install at that scope to the live version.

    J2b-1 (path A): an org install needs the live version ``approved``. With
    any other state the call asks for the approval and installs nothing: 202
    ``review_status: pending``. A paused package is 423 ``package_paused``.

    J6b-1: the body holds ``consent_hash`` from ``GET .../install/consent``.
    A first install and a move that widens need it. A missing or another
    hash there is 409 ``consent_changed``, before the approval ask. A hash
    that the body sends must be the hash of the live consent.

    STU-CF-1a: the body also holds ``version`` and ``files_sha256`` from the
    consent read. While ``STUDIO_SELF_INSTALL_ORGS`` holds the org, the owner
    approves the live version with them in ``_org_gate``. A missing or
    another value there is 409 ``review_conflict``, and nothing is written."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_INSTALL_BODY_BYTES)
    await _require_owned(user.email, pid)
    body = _parse_json(raw)
    try:
        kind, subject = studio_app.install_scope(body.get("scope"))
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    approved = _approved(body.get("version"))
    sent = _consent_sent(body.get("consent_hash"))
    # STU-CF-1a: the files hash of the consent read, for a self approval.
    files_sha = _files_sha_sent(body.get("files_sha256"))
    # D180.3: the share verb gates each install for other people. Fail closed.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_SHARE_RIGHT)
    async with _tenant_session() as db:
        if kind == "group" and not await host_store.group_exists(db, group=subject):
            raise HTTPException(status_code=403, detail={
                "code": UNKNOWN_GROUP, "message": NO_SUCH_GROUP})
        with _store_errors():
            # The apps row first, then the org lock of the install store: the
            # lock order of a publish (``package_host.md`` §5.5).
            target = await store.lock_for_install(db, user.email, pid)
            if target is None:
                raise _not_found()
            if target.live_version is None:
                raise HTTPException(status_code=409, detail={
                    "code": NOT_PUBLISHED, "message": NOT_LIVE})
            if approved is not None and approved != target.live_version:
                raise HTTPException(status_code=409, detail={
                    "code": VERSION_CHANGED, "message": LIVE_MOVED,
                    "live_version": target.live_version})
            version = await store.get_version(db, user.email, pid, target.live_version)
            if version is None or version.manifest is None:
                raise _not_found()
        # J6b-1: the consent comes before the approval ask, so its 409 asks
        # for nothing and writes nothing.
        agreed = await _check_consent(db, user, pid, kind, subject, version.manifest, version.version, sent)
        # STU-CF-1a: True only when the store made the self move in this call.
        self_approved = False
        if kind == "org":
            gate = await _org_gate(db, user, pid, target, version, seen_version=approved,
                                   files_sha256=files_sha,
                                   # STU-CF-1a: the one read of the right, above, held.
                                   can_publish=True)
            if gate.asked is not None:
                response.status_code = 202
                return gate.asked
            self_approved = gate.self_moved
        else:
            # SBX-6c: a code package goes to a group only at an approved version.
            _approval_gate(pid, target)
        try:
            kept, made = await studio_app.keep_scope_install(
                db, app_id=pid, version=version.version, scope_kind=kind,
                scope_subject=subject, member=user.email, manifest=version.manifest)
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the install, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=kept.version,
            detail={"op": "package.install", "scope_kind": kind, "scope": subject,
                    "version": kept.version, "created": made, "consent_hash": agreed})
    if not made:
        response.status_code = 200
    if self_approved:
        # After the commit, so the line never names a move that rolled back.
        _log.info("studio.packages.self_approved", package_id=pid, version=kept.version)
    _log.info("studio.packages.installed", package_id=pid, scope_kind=kind,
              version=kept.version, created=made)
    return {"install": _install_out(kept), "created": made}


# ── The install consent (WS-STU J6b-1) ─────────────────────────────────────


@router.get("/packages/{package_id}/install/consent")
async def install_consent(
    package_id: str,
    scope: str | None = Query(default=None, max_length=MAX_INSTALL_BODY_BYTES),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """What the install of the live version of a package of the caller at
    *scope* asks the installer to agree to (``ai_studio.md`` §14 J6, J6b-1).

    *scope* is ``org`` or ``group:<slug>``. The checks are those of the
    install up to the right: ``studio:publish`` (D180.3) and, for a group,
    a group of that name in the bound org. The answer holds the live
    ``version``, the ``installed_version``, the ``consent`` with the
    ``run_as`` member of the install, the ``consent_hash`` that the install
    takes, and ``widens``: what the live version adds to the installed one,
    or null when the scope holds no install. STU-CF-1a: ``files_sha256`` is
    the hash of the files of the live version, or null for a version with no
    files. The install sends it back. BRAIN-9a: ``apps`` gives the name and the
    owner of each other app that the version reads, by its UUID, when the caller
    can open that app. The hash does not bind it. BRAIN-9e: ``copy_blocked`` says why a copy mark
    gives no copy yet (``app_exports.newly_open``). A read: no audit row."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    await _require_owned(user.email, pid)
    try:
        kind, subject = studio_app.install_scope(scope)
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    # D180.3: the right of the install reads what the install asks. Fail closed.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_SHARE_RIGHT)
    async with _tenant_session() as db:
        if kind == "group" and not await host_store.group_exists(db, group=subject):
            raise HTTPException(status_code=403, detail={
                "code": UNKNOWN_GROUP, "message": NO_SUCH_GROUP})
        with _store_errors():
            found = await store.get_package(db, user.email, pid)
            if found is None:
                raise _not_found()
            if found.live_version is None:
                raise HTTPException(status_code=409, detail={
                    "code": NOT_PUBLISHED, "message": NOT_LIVE})
            version = await store.get_version(db, user.email, pid, found.live_version)
            if version is None or version.manifest is None:
                raise _not_found()
            files_sha = await store.version_files_sha256(db, user.email, pid, version.version)
        try:
            installed, lines = await _installed_consent(
                db, user, pid, kind, subject, version.manifest, version.version)
            run_as = (None if installed is None
                      else await host_store.read_run_as(db, install_id=installed.id))
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        asked = consent(version.manifest)
        # BRAIN-9e. Outside the hash: it is a fact of today, and the installer agrees to no copy with it.
        blocked = (await _newly_given(db, user, pid, None, version)).get("copy_blocked", [])
        apps = await app_exports.app_names(
            db, member=user.email, org=user.organization_id,
            ids=frozenset(str(r["app"]) for r in asked.get("app_reads", ())))
    member = None if run_as is None else run_as.run_as
    return {"scope_kind": kind, "scope": subject, "version": version.version,
            "installed_version": None if installed is None else installed.version,
            "consent": consent(version.manifest, run_as=member),
            "consent_hash": consent_hash(version.manifest), "widens": lines,
            "files_sha256": files_sha, "apps": apps, "copy_blocked": blocked}


# ── The org and group uninstall (WS-PKG PKG-8e) ────────────────────────────


@router.delete("/packages/{package_id}/install")
async def uninstall_package(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove the org install or one group install of a package of the
    caller (``package_host.md`` §5.3, §5.5 and §6.1, PKG-8e).

    The body is ``{"scope": "org"}`` or ``{"scope": "group:<slug>"}``. Each
    scope needs ``studio:publish`` (D180.3), the right of the install. The
    group need not exist any more, so an install of a deleted group can go.
    The install row, its claims and its extension values go in one
    transaction, with one audit row. 200 with the install that went."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_INSTALL_BODY_BYTES)
    await _require_owned(user.email, pid)
    body = _parse_json(raw)
    try:
        kind, subject = studio_app.install_scope(body.get("scope"))
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    # D180.3: the right of the install is the right of the uninstall. Fail closed.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_REMOVE_RIGHT)
    async with _tenant_session() as db:
        # No apps row lock: the DELETE, its cascades and the audit INSERT
        # check no foreign key to apps, so the call never waits for a publish.
        try:
            gone = await studio_app.remove_scope_install(
                db, app_id=pid, scope_kind=kind, scope_subject=subject)
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the removal, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=gone.version,
            detail={"op": "package.uninstall", "scope_kind": kind, "scope": subject,
                    "version": gone.version})
    _log.info("studio.packages.uninstalled", package_id=pid, scope_kind=kind,
              version=gone.version)
    return {"install": _install_out(gone), "removed": True}


@router.delete("/packages/{package_id}/pin")
async def remove_my_pin(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove the repair pin of the caller on a package (SBX-12d,
    ``agent_sandbox.md`` §12.12, owner answer q1a and q2b).

    The member comes from the session only (R5). The route reads no body and
    no query, so a key such as ``organization_id`` or ``email`` changes
    nothing. It does NOT read ``user_tool_repair_others``: a member must
    always be able to drop their own pin, so a pin that runs after the
    setting goes off can still go. 404 for a package that the caller cannot
    see, or when the caller holds no pin. 409 ``owner_path`` for the owner.
    200 with the version of the pin that went."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        try:
            version = await store.remove_member_pin(db, user.email, pid)
        except store.ToolPersistRefused as exc:
            if str(exc) == "owner_path":
                raise HTTPException(status_code=409, detail={
                    "code": "owner_path",
                    "message": "The owner of a package has no repair pin to remove."}) from None
            raise _not_found() from None
    _log.info("studio.packages.pin_removed", package_id=pid, version=version)
    return {"package_id": pid, "removed": True, "version": version}


# ── The member of a run with no viewer (WS-STU B6a) ─────────────────────────


def _run_as_refused() -> HTTPException:
    """The one refusal of a member that cannot run the install (B6a)."""
    return HTTPException(status_code=422, detail={
        "code": RUN_AS_REFUSED, "message": NO_RUN_AS_MEMBER})


async def _member_in_org(db: Any, member: str, org: str) -> bool:
    """True when *member* is an ACTIVE member of *org*, read on *db* (STU-B6c-1).

    ``core.resolve_organization_id`` is the one directory seam, and it answers
    None for a member who is not active. A member of another org resolves to
    that org, so the compare refuses them. The idiom of
    ``workflows/park._owner_in_org``. The route calls it in its own session,
    after the org lock, so a purge that committed before the lock is seen."""
    member_org = await resolve_organization_id(db, member)
    return bool(member_org) and str(member_org).strip().lower() == org.strip().lower()


@router.put("/packages/{package_id}/install/run-as")
async def set_install_run_as(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Name the member that a run with no viewer of the org or group install
    of a package of the caller runs as, or clear it (``ai_studio.md`` B6a).

    The body is ``{"scope": "org" or "group:<slug>", "run_as": <address> or
    null}``. The caller needs ``studio:publish`` (D180.3). The member must
    hold ``feature:studio``, be an active member of the org and see the
    install now. 200 with the install and the new value."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_INSTALL_BODY_BYTES)
    await _require_owned(user.email, pid)
    body = _parse_json(raw)
    try:
        kind, subject = studio_app.install_scope(body.get("scope"))
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    if "run_as" not in body:
        raise _unprocessable(NO_RUN_AS_KEY, [{"path": "$.run_as", "message": NO_RUN_AS_KEY}])
    try:
        member = None if body["run_as"] is None else host_store.run_as_member(body["run_as"])
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    # D180.3: the right that installs the app names its member. Fail closed.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_RUN_AS_RIGHT)
    org = str(user.organization_id or "")
    # Each read of the access opens its own session, so it runs before ours.
    if member is not None and not await invoke.may_run_as(member, org):
        raise _run_as_refused()
    async with _tenant_session() as db:
        try:
            # install_at_scope takes the org lock of package_install first.
            found = await host_store.install_at_scope(
                db, app_id=pid, scope_kind=kind, scope_subject=subject)
            if found is None:
                raise host_store.InstallNotFound("install_not_found", NO_INSTALL_FOR_RUN_AS)
            # STU-B6c-1: check the member again, under the org lock and in this
            # session. A purge that committed after may_run_as is seen here.
            # A purge that waits for the lock clears the value after our commit
            # (store.clear_run_as_of always takes the lock first).
            if member is not None and not (
                    await _member_in_org(db, member, org) and await holds_studio(db, member)):
                raise _run_as_refused()
            if member is not None and await host_resolve.install_seen_by(
                    db, viewer=member, install_id=found.id) is None:
                raise _run_as_refused()
            was = await host_store.set_run_as(
                db, install_id=found.id, run_as=member, set_by=user.email or "")
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the change, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=found.version,
            detail={"op": "package.run_as", "scope_kind": kind, "scope": subject,
                    "install_id": found.id, "run_as": member, "was": was})
    _log.info("studio.packages.run_as", package_id=pid, scope_kind=kind,
              cleared=member is None)
    # STU-B6c-3b review R3: a new name adds a needs row of the member.
    await _bump_my_day(user)
    return {"install": _install_out(found), "run_as": member}


# ── The consent of the member of a run with no viewer (WS-STU B6c-2) ────────


async def _bump_my_day(user: UserContext) -> None:
    """Move the My Day cache after a run-as write commits (STU-B6c-3b review
    R3), as ``routes/studio/connections._bump`` does. The org version covers
    the named member of a PUT, and the member version covers the session
    member. Both wait a short time at most and never raise, so the write
    stands. Imported here, so the Studio routes do not load the shell routes."""
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_org_safe(user.organization_id)
    await feed_cache.bump_member_safe(user.organization_id, user.email)


def _run_as_consent_refused() -> HTTPException:
    """The one refusal of each caller of the consent routes who is not the
    member of the install now (B6c-2)."""
    return HTTPException(status_code=422, detail={
        "code": RUN_AS_REFUSED, "message": NO_RUN_AS_CONSENT})


async def _run_as_consent(package_id: str, request: Request, user: UserContext, *,
                          consent: bool) -> dict[str, Any]:
    """The body of the two consent routes, after the switch of
    ``STUDIO_ORGS`` (B6c-2, D248.3). *consent* True records the consent, and
    False withdraws it.

    The caller is the session member, never a body value (R5). A consent
    must pass ``invoke.may_run_as``, then, under the org lock of
    ``install_at_scope``, ``_member_in_org`` and ``install_seen_by``. A
    withdraw skips these three gates, because it only removes a right: a
    member who left a group can still withdraw. Over HTTP the router gate
    ``require_feature_router("studio")`` still answers 403 to a member who
    lost ``feature:studio`` or who is suspended. The store then writes the stamp only when
    the install names that member in ``run_as``. Each miss is the same 422,
    and writes nothing. The stamp and its audit row commit together."""
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_INSTALL_BODY_BYTES)
    body = _parse_json(raw)
    try:
        kind, subject = studio_app.install_scope(body.get("scope"))
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    org = str(user.organization_id or "")
    try:
        member = host_store.run_as_member(user.email)
    except host_store.InstallError:
        raise _run_as_consent_refused() from None
    # Each read of the access opens its own session, so it runs before ours.
    # A withdraw skips the gates of access (B6c-2 review P2).
    if consent and not await invoke.may_run_as(member, org):
        raise _run_as_consent_refused()
    async with _tenant_session() as db:
        try:
            # install_at_scope takes the org lock of package_install first, so
            # a PUT that changes the member commits before or after this call.
            found = await host_store.install_at_scope(
                db, app_id=pid, scope_kind=kind, scope_subject=subject)
            if found is None:
                raise _run_as_consent_refused()
            # SHARE-4: the right again, under the lock. An admin who took it
            # away after may_run_as committed first, so this read sees it.
            if consent and not (
                    await _member_in_org(db, member, org) and await holds_studio(db, member)):
                raise _run_as_consent_refused()
            if consent and await host_resolve.install_seen_by(
                    db, viewer=member, install_id=found.id) is None:
                raise _run_as_consent_refused()
            # The store compares the member with run_as under the lock.
            if not await host_store.set_run_as_consent(
                    db, install_id=found.id, member=member, consent=consent):
                raise _run_as_consent_refused()
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the stamp, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=found.version,
            detail={"op": RUN_AS_CONSENT_OP, "scope_kind": kind, "scope": subject,
                    "install_id": found.id, "run_as": member, "consent": consent})
    _log.info("studio.packages.run_as_consent", package_id=pid, scope_kind=kind,
              consent=consent)
    # STU-B6c-3b review R3: a consent, a withdraw or a decline clears the row.
    await _bump_my_day(user)
    return {"install": _install_out(found), "run_as": member, "consented": consent}


@router.post("/packages/{package_id}/install/run-as/consent")
async def consent_run_as(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The member that the org or group install of a package runs as
    consents to it (``ai_studio_rows/B6c-2.md``, D248.3).

    The body is ``{"scope": "org" or "group:<slug>"}``. Only the session
    member that the install names in ``run_as`` may call it. 200 with the
    install, the member and ``consented: true``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return await _run_as_consent(package_id, request, user, consent=True)


@router.delete("/packages/{package_id}/install/run-as/consent")
async def withdraw_run_as_consent(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The member that the org or group install of a package runs as
    withdraws the consent, or declines before a consent (``ai_studio_rows/B6c-2.md``,
    D248.3). STU-B6c-3b: both stamp ``run_as_declined_at``, so the needs row
    of the member goes. A run with
    no viewer then fails closed with ``run_as_unconsented``.

    The body is that of :func:`consent_run_as`. A withdraw only removes a
    right, so it skips the access checks: a member who left a group can still
    withdraw. The router gate still answers 403 before this handler to a member
    with no ``feature:studio``. The install must still name the session member in ``run_as``.
    200 with the install, the member and ``consented: false``."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return await _run_as_consent(package_id, request, user, consent=False)


@router.get("/run-as/consent")
async def list_run_as_consent(
    package: str | None = Query(default=None, max_length=64),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The active org and group installs that name the session member in
    ``run_as`` (``ai_studio_rows/B6c-3.md``, STU-B6c-3b, D248.3).

    The member comes from the session only (R5). Three switches gate it:
    ``STUDIO_ORGS``, ``PACKAGE_HOST_ORGS`` and ``STUDIO_RUN_AS_CONSENT_ORGS``.
    Each one off answers 404. The route reads no right past the router gate: a member who does not hold ``studio:publish`` is
    still the one who consents. Each item holds ``package_id``, ``scope``
    (``org`` or ``group:<slug>``), ``run_as``, ``set_by``, ``set_at``,
    ``consented`` and ``declined``. ``truncated`` is True only when more than
    ``RUN_AS_NAMED_LIMIT`` installs name the member. The optional ``package``
    query keeps the installs of one app, before the cap (STU-B6c-3c). The
    Studio needs row (``routes/shell/needs.py``) calls this function. A
    read: no audit row."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    # A direct call (the needs source, a test) leaves the default, which is a Query object.
    return await read_run_as_named(user, package=package if isinstance(package, str) else None)


async def read_run_as_named(user: UserContext, *, pending_only: bool = False,
                            package: str | None = None) -> dict[str, Any]:
    """The body of :func:`list_run_as_consent`, with its three switches.

    The Studio needs source calls it with *pending_only* True, so a consented
    or declined install never takes a place under the cap (review item a).
    Only the installs that the member sees now show (review R2): the ids come
    from ``resolve.reaching_installs``, the rule of ``install_seen_by``. A
    member who left the group of an install gets no row. That member needs
    none, because the run refuses a member who does not see the install
    (``invoke.run_as_read``)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if not flags.run_as_consent_allowed(user.organization_id):
        raise _not_found()
    try:
        member = host_store.run_as_member(user.email)
    except host_store.InstallError:
        return {"items": [], "truncated": False}
    cap = host_store.RUN_AS_NAMED_LIMIT
    async with _tenant_session() as db:
        seen, _groups = await host_resolve.reaching_installs(db, viewer=member)
        # One row more than the cap, so `truncated` is True only when more exist.
        rows = await host_store.runs_named(db, member=member, seen=[i.id for i in seen],
                                           limit=cap + 1, pending_only=pending_only,
                                           app_id=package)
    return {"items": [{"package_id": r.app_id, "scope": r.scope, "run_as": r.run_as,
                       "set_by": r.set_by,
                       "set_at": None if r.set_at is None else r.set_at.isoformat(),
                       "consented": r.consented, "declined": r.declined}
                      for r in rows[:cap]],
            "truncated": len(rows) > cap}


# ── The share with people (WS-STU J2b-2) ───────────────────────────────────

#: The most bytes of the body of a share. It holds at most
#: ``promotion.MAX_PEOPLE`` addresses of ``host_store.MAX_SUBJECT_BYTES``.
MAX_SHARE_BODY_BYTES = 20 * 1024
#: The 409 of a share whose person another member shares the app with. The
#: store raises it as a ``ShareRefused`` (422), but the list is good: the
#: state of the org refuses it, so the route answers 409.
SHARE_TAKEN = "shared_by_another_owner"
NO_SHARE_PEOPLE_RIGHT = ("Only a holder of studio:publish shares an app with other people. "
                         "Ask the owner of your organization for that right.")
NO_PRIVATE_SHARE = ("A share with people starts from your own private install, and this app "
                    "has none. Publish the app first.")


#: SHARE-3a-3a: the 409 of a share whose card is not the card of now.
SHARE_MOVED = ("The app or a person changed after you checked this share, so nothing was shared. "
               "Check it again, then share it.")
#: SHARE-3a-3a: the 422 of a share that names one of the two keys only.
BAD_SHARE_KEYS = ("version and share_hash come together from the check of the share. Send both as "
                  "they are, or leave both out.")
BAD_ACT = "act is share or unshare. Send one of the two, or leave it out for a share."


def _share_card_sent(body: Mapping[str, Any]) -> tuple[int, str] | None:
    """The ``version`` and the ``share_hash`` that the member agreed to, or None
    when the body holds neither key (SHARE-3a-3a). A null, a bad value or one
    key alone is 422, so a broken caller never shares with no check."""
    if "version" not in body and "share_hash" not in body:
        return None
    version, sent = body.get("version"), body.get("share_hash")
    if (isinstance(version, int) and not isinstance(version, bool)
            and 1 <= version <= store.MAX_VERSION
            and isinstance(sent, str) and _HASH.fullmatch(sent)):
        return version, sent
    raise _unprocessable(BAD_SHARE_KEYS, [{"path": "$.share_hash", "message": BAD_SHARE_KEYS}])


async def _share_card(db: Any, user: UserContext, pid: str, target: store.InstallTarget,
                      install_id: str, act: str, people: object, *,
                      locked: bool = False) -> dict[str, Any]:
    """The ONE builder of a share card, for the check and for the share
    (SHARE-3a-3a). It runs each refusal of the share, then
    ``share_check.card``. *locked* is True in the share, which holds the
    ``apps`` row and takes only addresses. A store refusal is
    ``host_store.InstallError``."""
    owner = user.email or ""
    wanted = (share_check.addresses(people, owner) if locked
              else share_check.asks(people, owner))
    if act == share_check.SHARE:
        _approval_gate(pid, target)
    return await share_check.card(
        db, act=act, app_id=pid, live_version=target.live_version, paused=target.paused,
        install_id=install_id, owner=owner, wanted=wanted,
        org=user.organization_id, locked=locked)


def _share_refused(user: UserContext, exc: host_store.InstallError) -> HTTPException:
    """A refusal of the share store, as :func:`_refused` answers it, with one
    change: ``shared_by_another_owner`` is 409 and not 422."""
    status = 409 if exc.code == SHARE_TAKEN else exc.status
    return HTTPException(status_code=status, detail=exc.detail_for(user.email or ""))


@router.post("/packages/{package_id}/share")
async def share_package(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Share the private install of a package of the caller with named
    members of the org (``ai_studio.md`` §14 J2b-2, ``package_host.md`` §6.2).

    The body is ``{"people": [address, ...]}``. The share needs
    ``studio:publish`` (D180.3). The install stays private, and each person
    reads the installed version as a viewer (J2a). 200 with the addresses.

    SHARE-3a-3a: the body can hold the ``version`` and the ``share_hash`` of
    ``POST .../share/check``. The card is then built again under the locks, and
    a difference is 409 with nothing written. A dispatched run gets 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if _acting_agent(user):
        raise _not_found()
    pid = _package_id(package_id)
    # D180.3: the share verb gates each share to others. Fail closed, before a session.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_SHARE_PEOPLE_RIGHT)
    raw = await _raw_body(request, MAX_SHARE_BODY_BYTES)
    async with _tenant_session() as db:
        # The apps row FOR KEY SHARE first, then the org lock of the share:
        # the lock order of a publish (``package_host.md`` §5.5).
        target, install_id = await _owned_private_install(db, user, pid)
        body = _parse_json(raw)
        if install_id is None:
            raise HTTPException(status_code=409, detail={
                "code": PRIVATE_ONLY, "message": NO_PRIVATE_SHARE})
        agreed = _share_card_sent(body)
        if agreed is not None and agreed[0] != target.live_version:
            raise HTTPException(status_code=409, detail={
                "code": VERSION_CHANGED, "message": SHARE_MOVED,
                "live_version": target.live_version})
        # SBX-6c: a code package goes to people only at an approved version.
        _approval_gate(pid, target)
        try:
            if agreed is not None:
                now = await _share_card(db, user, pid, target, install_id, share_check.SHARE,
                                        body.get("people"), locked=True)
                if now["share_hash"] != agreed[1]:
                    raise HTTPException(status_code=409, detail={
                        "code": CONSENT_CHANGED, "message": SHARE_MOVED})
            people = await promotion.share_with_people(
                db, install_id=install_id, emails=body.get("people"), sharer=user.email or "")
        except host_store.InstallError as exc:
            raise _share_refused(user, exc) from None
        # The audit row commits with the share, or neither does. It holds
        # the addresses and their count, and no manifest or record value.
        # SBX-F14: it names the live version, the version of the private
        # install that a publish moves, under the row lock above.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action",
            app_version=target.live_version,
            detail={"op": "package.share", "install_id": install_id,
                    "count": len(people), "people": list(people)})
    _log.info("studio.packages.shared", package_id=pid, count=len(people))
    return {"people": list(people)}


@router.post("/packages/{package_id}/share/check")
async def check_share(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """What a share or an unshare of a package of the caller does, before it
    happens (``ai_studio_rows/SHARE-3a-3.md``, SHARE-3a-3a).

    The body is ``{"people": [name or address, ...]}``, at most 10, with an
    optional ``act``: ``share`` or ``unshare``. The gates and the refusals are
    those of the act. ``asked`` holds one row for each entry: the person, the
    people to choose from, or one text for nobody. It never repeats the entry.
    ``share_hash`` is a text only when each entry names one person. A share says
    who has the app now (``shared``, ``opens``) and how each person ``gets`` it after
    the act. An unshare says what each person ``keeps``. ``roles``, ``can_save`` and
    ``can_delete`` hold after the act. A 422 of one entry names its ``position``. The hash is no one-time approval (``share_check``).

    A read: no lock, no write, no audit row, no message and no log line about a
    person. The DELETE of the share takes no hash, because it only takes a
    right away. A dispatched run gets 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if _acting_agent(user):
        raise _not_found()
    pid = _package_id(package_id)
    # D180.3: the right of the share reads what a share does. Fail closed.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_SHARE_PEOPLE_RIGHT)
    raw = await _raw_body(request, MAX_SHARE_BODY_BYTES)
    async with _tenant_session() as db:
        target, install_id = await _owned_private_install(db, user, pid, lock=False)
        body = _parse_json(raw)
        act = body.get("act", share_check.SHARE)
        if act not in share_check.ACTS:
            raise _unprocessable(BAD_ACT, [{"path": "$.act", "message": BAD_ACT}])
        if install_id is None:
            raise HTTPException(status_code=409, detail={
                "code": PRIVATE_ONLY, "message": NO_PRIVATE_SHARE})
        try:
            return await _share_card(db, user, pid, target, install_id, act, body.get("people"))
        except host_store.InstallError as exc:
            raise _share_refused(user, exc) from None


# ── The roles of an install (WS-STU SHARE-1a, task 6550) ───────────────────

#: The most bytes of the body of a role map (96 KiB). It holds 200 subjects of
#: 320 bytes, the caps of ``package_host.store``.
MAX_ROLES_BODY_BYTES = 96 * 1024
NO_ROLES_RIGHT = ("Only a holder of studio:publish gives roles in an app. "
                  "Ask the owner of your organization for that right.")
NO_INSTALL_FOR_ROLES = "This app has no install at this scope, so install it first."
BAD_ROLE_ACT = "act is give or take. Send one of the two."
NO_ROLE_KEY = "role is the name of one role of the app, so send a text."
NO_ROLE_MAP_KEY = "Send role_map: an object of roles and lists, or null to clear it."
BAD_MAP_HASH = ("based_on is the map_hash of the roles that you read: 64 hexadecimal digits. "
                "Send it, or leave it out.")


async def _roles_install(db: Any, user: UserContext, pid: str, scope: object, *,
                         lock: bool = True) -> tuple[host_store.Install, str, str, store.InstallTarget]:
    """The install at *scope* of the package *pid* that the session member owns,
    with its scope kind, the scope as the wire names it, and the row of the package.

    The apps row ``FOR KEY SHARE`` first, then the org lock of
    ``install_at_scope``: the lock order of a publish (``package_host.md``
    §5.5). A package of another member or org is 404. The GET passes *lock*
    False, because it writes nothing (SHARE-1g-1)."""
    with _store_errors():
        target = await (store.lock_for_install(db, user.email, pid) if lock
                        else store.read_install_target(db, user.email, pid))
    if target is None:
        raise _not_found()
    try:
        kind, subject = studio_app.roles_scope(scope, user.email or "")
        found = await host_store.install_at_scope(
            db, app_id=pid, scope_kind=kind, scope_subject=subject, lock=lock)
        if found is None:
            raise host_store.InstallNotFound("install_not_found", NO_INSTALL_FOR_ROLES)
    except host_store.InstallError as exc:
        raise _refused(user, exc) from None
    return found, kind, "private" if kind == "private" else subject, target


def _roles_gate(user: UserContext, package_id: str) -> str:
    """The two other switches, the id and the right of the roles routes (D180.3).
    The handler checks ``STUDIO_ORGS`` first. The answer names people, so a
    dispatched run gets 404, as on the share routes (SHARE-1g-1)."""
    if not package_host_allowed(user.organization_id) or not app_roles_on(user.organization_id):
        raise _not_found()
    if _acting_agent(user):
        raise _not_found()
    pid = _package_id(package_id)
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_ROLES_RIGHT)
    return pid


async def _role_facts(db: Any, user: UserContext, pid: str,
                      found: host_store.RoleMap) -> dict[str, Any]:
    """The facts beside the map *found*. *db* holds no lock."""
    return await role_facts.facts(db, app_id=pid, owner=user.email or "",
                                  org=user.organization_id, found=found)


def _roles_out(found: host_store.RoleMap, scope: str, facts: dict[str, Any]) -> dict[str, Any]:
    """The ONE answer of the two roles routes."""
    return {"scope": scope, "version": found.version, "roles": list(found.roles),
            "role_map": {role: list(subjects) for role, subjects in found.role_map.items()},
            "map_hash": found.map_hash, "gone": list(found.gone),
            **facts}


@router.get("/packages/{package_id}/install/roles")
async def read_install_roles(
    package_id: str,
    scope: str | None = Query(default=None, max_length=MAX_INSTALL_BODY_BYTES),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The role map of one install of a package of the caller (SHARE-1a).

    *scope* is ``org``, ``group:<slug>`` or ``private``. The answer holds the
    ``version`` of the install, the ``roles`` that a map may name, and the
    ``role_map``.

    SHARE-1g-1 (``ai_studio_rows/SHARE-1g-1.md``): ``map_hash`` is the value that
    a save sends as ``based_on``. ``gone`` names the stored roles that the version
    does not have. ``can`` says what each role opens on each object, with the
    ``where`` field of its row rule. ``core`` true means that no role writes.
    ``changed`` names the objects whose roles a newer version changed. ``reach``
    says for each subject of the map if the role counts, and why not. For a team
    and for ``org`` it counts the people.

    A read: no lock, no audit row and no log line. ⚠️ A name is text of another
    person, so show it as text. A dispatched run gets 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _roles_gate(user, package_id)
    async with _tenant_session() as db:
        install, _kind, name, _target = await _roles_install(db, user, pid, scope, lock=False)
        found = await host_store.read_role_map(db, install_id=install.id)
        if found is None:
            raise _not_found()
        return _roles_out(found, name, await _role_facts(db, user, pid, found))


@router.put("/packages/{package_id}/install/roles")
async def set_install_roles(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Set the role map of one install of a package of the caller (SHARE-1a).

    The body is ``{"scope": "org", "group:<slug>" or "private", "role_map":
    {"<role>": ["<subject>", ...]} or null}``. A body never names the org or the
    caller (R5). 200 with the same answer as the GET. The audit row names the
    roles and the counts of their subjects, and no address. SHARE-1f: a 422 of
    one subject also holds ``place``: its ``role``, and its ``position`` in the
    list that the caller sent, from 1.

    SHARE-1g-1: the body can hold ``based_on``, the ``map_hash`` of the read. The
    store compares it under the row lock, before each other check. A difference is
    409 ``roles_changed`` with nothing written. A null counts as a bad value, so a
    broken caller never saves with no check. The answer reads its facts after the
    commit, so no lock waits for them. When that read fails, the answer is still 200
    with the map and its ``map_hash``, and ``can``, ``core``, ``changed`` and
    ``reach`` are null. A dispatched run gets 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _roles_gate(user, package_id)
    body = _parse_json(await _raw_body(request, MAX_ROLES_BODY_BYTES))
    if "role_map" not in body:
        raise _unprocessable(NO_ROLE_MAP_KEY, [{"path": "$.role_map", "message": NO_ROLE_MAP_KEY}])
    based_on = (_based_on(body["based_on"] or "", message=BAD_MAP_HASH)
                if "based_on" in body else None)
    async with _tenant_session() as db:
        install, kind, name, _target = await _roles_install(db, user, pid, body.get("scope"))
        try:
            found, was = await host_store.set_role_map(
                db, install_id=install.id, role_map=body["role_map"], based_on=based_on)
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the map, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action", app_version=found.version,
            detail={"op": "package.roles", "scope_kind": kind, "scope": name,
                    "install_id": install.id, "was": was,
                    "roles": {role: len(subjects) for role, subjects in found.role_map.items()}})
    # A cached timer title goes with the role that read it.
    await _bump_my_day(user)
    _log.info("studio.packages.roles", package_id=pid, scope_kind=kind,
              roles=len(found.role_map))
    try:
        async with _tenant_session() as db:
            facts = await _role_facts(db, user, pid, found)
    except Exception as exc:  # The save stands, so an error here would be a false one.
        _log.warning("studio.packages.roles_facts_failed", package_id=pid, error=type(exc).__name__)
        facts = dict.fromkeys(role_facts.KEYS)
    return _roles_out(found, name, facts)


@router.post("/packages/{package_id}/install/roles/check")
async def check_install_roles(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """What one change of the roles of an install does, before it happens
    (``ai_studio_rows/SHARE-1c-3a.md``, SHARE-1c-3a).

    The body is ``{"scope": "org", "group:<slug>" or "private", "act": "give" or
    "take", "role": "<role>", "people": [name, address, team or everyone, ...]}``, at
    most 10 entries. ``package_host/role_check.py`` holds the answer and its rules.
    ``role_map`` is the whole map after the act. The caller sends it with
    ``PUT .../install/roles``, and ``map_hash`` as ``based_on``. ``roles_hash`` is a text
    only when each entry names one subject.

    The gates and the refusals are those of the PUT. A read: no lock, no write, no
    audit row, no message and no log line about a person. The answer never repeats an
    entry. ⚠️ A name is text of another person. A dispatched run gets 404."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    pid = _roles_gate(user, package_id)
    body = _parse_json(await _raw_body(request, MAX_SHARE_BODY_BYTES))
    act, role = body.get("act"), body.get("role")
    if act not in role_check.ACTS:
        raise _unprocessable(BAD_ROLE_ACT, [{"path": "$.act", "message": BAD_ROLE_ACT}])
    if not isinstance(role, str) or not role:
        raise _unprocessable(NO_ROLE_KEY, [{"path": "$.role", "message": NO_ROLE_KEY}])
    async with _tenant_session() as db:
        install, _kind, name, target = await _roles_install(
            db, user, pid, body.get("scope"), lock=False)
        try:
            return await role_check.card(
                db, act=act, role=role, people=body.get("people"), app_id=pid,
                install=install, scope=name, paused=target.paused,
                owner=user.email or "", org=user.organization_id)
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None


# ── The per-person unshare (WS-STU J2b-5) ──────────────────────────────────

NO_UNSHARE_RIGHT = ("Only a holder of studio:publish takes a share back from a person. "
                    "Ask the owner of your organization for that right.")


@router.delete("/packages/{package_id}/share/{email}")
async def unshare_package(
    package_id: str,
    email: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Take the share of the private install of a package of the caller back
    from one person (``ai_studio.md`` §14 J2b-5).

    The right is ``studio:publish`` (D180.3), as for the share. Only the
    share row that the caller made for that person goes. A consent row and
    a share of another member stay. A pause never blocks it. 200 with
    ``{removed: bool}``: ``false`` when the person had no share row. An agent
    gets 404 (SHARE-3a-3a).

    SHARE-3a-3b: *email* can also be the ``user_id`` of the check of the unshare,
    so a caller puts no address in a path that a server logs. An id that names no
    member of the org answers ``removed: false``, as a person with no share does,
    so it never says if the person exists."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if _acting_agent(user):
        raise _not_found()
    pid = _package_id(package_id)
    # D180.3: the share verb gates each share to others. Fail closed, before a session.
    if not user.has_permission(SHARE_RIGHT):
        raise _forbidden(NO_UNSHARE_RIGHT)
    member = _member_id(email)
    try:
        person = None if member else promotion.person_address(email, user.email or "")
    except host_store.InstallError as exc:
        raise _share_refused(user, exc) from None
    async with _tenant_session() as db:
        # The apps row FOR KEY SHARE first, then the org lock of the unshare:
        # the lock order of a publish (``package_host.md`` §5.5).
        target, install_id = await _owned_private_install(db, user, pid)
        if install_id is None:
            raise HTTPException(status_code=409, detail={
                "code": PRIVATE_ONLY, "message": NO_PRIVATE_SHARE})
        if member is not None:
            person = await host_store.member_address(db, member)
        if person is None:
            return {"removed": False}
        try:
            removed = await promotion.unshare_person(
                db, install_id=install_id, email=person, sharer=user.email or "")
        except host_store.InstallError as exc:
            raise _share_refused(user, exc) from None
        # The audit row commits with the unshare, or neither does. It holds
        # the address and the result, and no manifest or record value.
        # SBX-F14: it names the live version, as the share row does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action",
            app_version=target.live_version,
            detail={"op": "package.unshare", "install_id": install_id,
                    "removed": removed,
                    # An id that took nothing names no person: the caller never named one.
                    **({"person": person} if removed or member is None else {})})
    _log.info("studio.packages.unshared", package_id=pid, removed=removed)
    return {"removed": removed}


# ── Keep and Restore of the private install (WS-PKG PKG-10d) ───────────────


async def _owned_private_install(db: Any, user: UserContext, pid: str, *, lock: bool = True,
                                 ) -> tuple[store.InstallTarget, str | None]:
    """The ONE owner rule of the private install (PKG-10d, PKG-10e-1). It
    answers the package row that ``lock_for_install`` read, and the id of
    the private install of the session member for the package *pid*, in the
    session *db*. The id is None when the owner has none.

    ``lock_for_install`` first holds the ``apps`` row ``FOR KEY SHARE``: the
    lock order of §5.5, before the org lock of the install store. It answers
    None for a package of another member or org, an App Workshop app and an
    archived package, so each of them is 404 ``Not found``. Keep and Restore
    call it through :func:`_own_private_install`. The lifetime read and the
    unshare call it direct. The share with people reads the row for the
    approval of SBX-6c (:func:`_approval_gate`). The check of a share passes
    *lock* False, because it writes nothing (SHARE-3a-3a)."""
    with _store_errors():
        target = await (store.lock_for_install(db, user.email, pid) if lock
                        else store.read_install_target(db, user.email, pid))
    if target is None:
        raise _not_found()
    found = await host_store.private_install_id(db, app_id=pid, member=user.email or "")
    return target, found


async def _own_private_install(db: Any, user: UserContext, pid: str) -> str:
    """The id of the private install of the session member for the package
    *pid*, through :func:`_owned_private_install`. An owner with no private
    install gets 409 :data:`PRIVATE_ONLY`, because Keep and Restore have no
    row to change."""
    _target, found = await _owned_private_install(db, user, pid)
    if found is None:
        raise HTTPException(status_code=409, detail={
            "code": PRIVATE_ONLY, "message": NO_PRIVATE_INSTALL})
    return found


@router.post("/packages/{package_id}/keep")
async def keep_package(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Keep the private install of a package of the caller: its end date
    becomes NULL (``package_host.md`` §6.2 step 2, PKG-10d).

    The handler takes no body. A keep of an install with no end date changes
    nothing and answers 200 with ``changed`` False."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        install_id = await _own_private_install(db, user, pid)
        try:
            changed = await host_store.keep_install(db, install_id=install_id)
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        if changed:
            # The audit row commits with the keep, or neither does.
            await record_app_audit_in(
                db, app_id=pid, user_email=user.email, kind="action",
                detail={"op": "package.keep", "install_id": install_id})
    _log.info("studio.packages.kept", package_id=pid, changed=changed)
    return {"install": {"id": install_id, "app_id": pid, "ends_at": None}, "changed": changed}


@router.post("/packages/{package_id}/restore")
async def restore_package(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Restore the archived private install of a package of the caller
    (``package_host.md`` §6.2, PKG-10d).

    The restore must come before ``archived_at`` plus 30 days. The install
    keeps its id, version, scope and claims, and ``ends_at`` becomes 30 days
    after now (PKG-Q7). The time is the server clock, never request input
    (R5). The handler takes no body."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        install_id = await _own_private_install(db, user, pid)
        try:
            ends_at = await host_store.restore_install(
                db, install_id=install_id, now=datetime.now(UTC))
        except host_store.InstallError as exc:
            raise _refused(user, exc) from None
        # The audit row commits with the restore, or neither does.
        await record_app_audit_in(
            db, app_id=pid, user_email=user.email, kind="action",
            detail={"op": "package.restore", "install_id": install_id})
    _log.info("studio.packages.restored", package_id=pid)
    return {"install": {"id": install_id, "app_id": pid, "state": "active",
                        "ends_at": ends_at}}


def _iso(at: datetime | None) -> str | None:
    return None if at is None else at.isoformat()


@router.get("/packages/{package_id}/lifetime")
async def package_lifetime(
    package_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The lifetime of the private install of a package of the caller
    (``package_host.md`` §6.2, PKG-10e-1). The end-date bar of PKG-10e-2
    reads it.

    The owner rule is the one of Keep and Restore. An owner with no private
    install gets 200 ``{"install": null}``, so the page shows no bar.
    ``restore_until`` is ``archived_at`` plus 30 days for an archived install.
    ``now`` is the server clock, so the page counts days with no browser
    clock. The handler takes no body and no query (R5). It is a read, so it
    writes no audit row."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        _target, install_id = await _owned_private_install(db, user, pid)
        life = (None if install_id is None
                else await host_store.read_lifetime(db, install_id=install_id))
    if life is None:
        return {"install": None}
    restore_until = (life.archived_at + host_store.RESTORE_DAYS
                     if life.state == "archived" and life.archived_at is not None else None)
    return {"install": {"state": life.state, "ends_at": _iso(life.ends_at),
                        "archived_at": _iso(life.archived_at),
                        "restore_until": _iso(restore_until),
                        "now": datetime.now(UTC).isoformat()}}


# ── The audience of an app (WS-STU SHARE-3a-1) ─────────────────────────────


BAD_PERSON_CURSOR = ("after is the next_after value of the page before. Send it as it is, or "
                     "leave it out for the first page.")


def _member_id(raw: str) -> str | None:
    """*raw* as the id of a member, or None for any other text."""
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


def _person_cursor(raw: str | None) -> str | None:
    """The ``after`` cursor of the audience: the id of a member, or None."""
    if raw is None:
        return None
    if (found := _member_id(raw)) is None:
        raise _unprocessable(BAD_PERSON_CURSOR, [
            {"path": "after", "message": BAD_PERSON_CURSOR}])
    return found


@router.get("/packages/{package_id}/audience")
async def package_audience(
    package_id: str,
    after: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Who can use a package of the caller (``ai_studio_rows/SHARE-3a-1.md``).

    Only the owner reads it, and the owner needs no ``studio:publish``. The
    answer holds the names and the addresses of people, so an agent, a
    dispatched run and a sandbox get the 404 of an app that does not exist.
    So do a viewer, an admin who does not own the app, and another org. The
    handler takes no body. ``store.read_audience`` reads one snapshot, and
    ``audience.audience_out`` gives the words. It is a read, so it writes no
    audit row and no log line.

    A second statement of the same session reads who of the page has AI Studio
    (``acb_auth.access.members_with_feature``). So that right can be newer than
    the installs by one statement.

    ``after`` is the ``next_after`` of the page before: the ``user_id`` of a
    person, and never an address, because a server logs the query. An ``after``
    that is no id, or that names no member of the org, is 422."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if _acting_agent(user):
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        try:
            rows = await host_store.read_audience(
                db, app_id=pid, owner=user.email or "", after=_person_cursor(after))
        except host_store.AudienceCursorUnknown:
            raise _unprocessable(BAD_PERSON_CURSOR, [
                {"path": "after", "message": BAD_PERSON_CURSOR}]) from None
        if rows is None:
            raise _not_found()
        studio = await members_with_feature(db, rows.page_emails(), "studio")
    return {"package_id": pid, **audience.audience_out(rows, user.email or "", studio)}


# ── The approval for the org (WS-STU J2b-1) ────────────────────────────────


def _path_version(raw: str) -> int:
    """The version of the path: a whole number from 1. Each other value is
    422, before any read. It says nothing about the package."""
    if _DIGITS.fullmatch(raw) and 1 <= int(raw) <= store.MAX_VERSION:
        return int(raw)
    raise _unprocessable(BAD_PATH_VERSION, [{"path": "version", "message": BAD_PATH_VERSION}])


def _review_out(found: store.PackageVersion) -> dict[str, Any]:
    return {"package_id": found.package_id, "version": found.version,
            "review_status": found.review_status}


def _pending_out(found: store.PendingVersion) -> dict[str, Any]:
    """One row of the approver's list, with the FULL manifest (J2b-1)."""
    return {"package_id": found.package_id, "name": found.name,
            "owner_email": found.owner_email, "version": found.version,
            "published_by": found.published_by, "published_at": found.published_at,
            "requested_by": found.requested_by, "requested_at": found.requested_at,
            "manifest": found.manifest, "manifest_hash": manifest_hash(found.manifest)}


async def _with_accounts(db: Any, org: str, rows: list[store.PendingVersion],
                         can: bool) -> dict[str, Any]:
    """CONN-2. The rows of the list with the org accounts of each version, and
    the approved versions whose account waits. Only an org on
    ``STUDIO_CONNECTION_READS_ORGS`` gets these keys."""
    needs = await account_queue.needs_of(
        db, org, [(r.package_id, r.version, r.manifest) for r in rows])
    waiting, more = await account_queue.waiting(db, org, can_publish=can)
    return {
        "approvals": [{**_pending_out(r), "accounts": [
            n.out() for n in needs.get((r.package_id, r.version), [])]} for r in rows],
        "account_approvals": [{**_pending_out(r), "accounts": [n.out() for n in found]}
                              for r, found in waiting],
        "accounts_truncated": more}


@router.post("/packages/{package_id}/versions/{version}/approval", status_code=202)
async def request_approval(
    package_id: str,
    version: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The owner asks for the approval of one version for the org (J2b-1).

    ``auto`` moves to ``pending``, with one audit row in the store. A second
    ask of a ``pending`` version writes nothing and answers the same 202. An
    ``approved`` or a ``rejected`` version is 409 ``review_conflict``. G8b
    decision 5: a version that holds TS files is 409 ``review_conflict`` with
    ``store.SCREEN_REVIEW_WAITS``, and nothing is written. CE-4a: with
    ``STUDIO_CODE_APPROVAL_ORGS`` on, a version whose files are all module
    files is asked. Another member, another org and a version that does not
    exist get 404. The handler takes no body."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    v = _path_version(version)
    async with _tenant_session() as db:
        with _store_errors(), _review_errors():
            found = await store.request_org_approval(
                db, user.email, pid, v,
                code_approval=flags.code_approval_allowed(user.organization_id),
                code_screens=flags.code_screens_allowed(user.organization_id))
        if found is None:
            raise _not_found()
    _log.info("studio.packages.approval_asked", package_id=pid, version=v)
    return _review_out(found)


@router.get("/approvals")
async def list_approvals(
    user: UserContext = Depends(get_current_user),
    state: str | None = Query(default=None),
) -> dict[str, Any]:
    """The versions of the bound org that wait for the approval for the org
    (J2b-1), oldest first, each with its full manifest. Only a holder of
    ``studio:publish`` reads it, and each other caller gets 403. ``truncated``
    is True when more rows wait past the page. A read: no audit row.

    CONN-2 (task 7421): while ``STUDIO_CONNECTION_READS_ORGS`` holds the org,
    each row has ``accounts``: the org connections that the version names, and
    whose account each one is. ``account_approvals`` holds the approved
    versions whose account waits (:func:`_with_accounts`)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    if state is not None and state != PENDING:
        raise _unprocessable(BAD_STATE, [{"path": "state", "message": BAD_STATE}])
    # D180.3: the holder of the share verb reads what waits for it. Fail closed.
    can = user.has_permission(SHARE_RIGHT)
    if not can:
        raise _forbidden(NO_REVIEW_RIGHT)
    async with _tenant_session() as db:
        with _store_errors(), _review_errors():
            rows, more = await store.list_pending_versions(db, can_publish=can)
            named = (await _with_accounts(db, str(user.organization_id), rows, can)
                     if connection_reads_on(user.organization_id) else {})
    return {"state": PENDING, "approvals": [_pending_out(r) for r in rows], "truncated": more,
            **named}


def _review_read_out(found: store.VersionForReview) -> dict[str, Any]:
    """The approver's read of one pending version (SBX-6c, decision 11)."""
    return {
        "package_id": found.package_id, "name": found.name, "owner_email": found.owner_email,
        "version": found.version, "published_by": found.published_by,
        "published_at": _iso(found.published_at), "files": found.files,
        "files_sha256": found.files_sha256,
        "scopes": {"read": None if found.read_scopes is None else list(found.read_scopes),
                   "write": None if found.write_scopes is None else list(found.write_scopes)},
        "packages": found.packages,
        "runs": [{"phase": r.phase, "outcome": r.outcome, "version": r.version,
                  "exit_code": r.exit_code, "wall_ms": r.wall_ms, "api_reads": r.api_reads,
                  "writes_held": r.writes_held, "writes_approved": r.writes_approved,
                  "writes_refused": r.writes_refused, "error_class": r.error_class,
                  "started_at": _iso(r.started_at), "ended_at": _iso(r.ended_at)}
                 for r in found.runs]}


@router.get("/approvals/{package_id}/versions/{version}")
async def read_approval(
    package_id: str,
    version: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The files, the ``tool.json`` scopes, the ``runtime.packages`` and the
    last 5 runs of one ``pending`` version of the bound org, for its approver
    (SBX-6c, ``agent_sandbox.md`` §12.7 decision 11). STU-CF-1a: also of an
    ``approved`` version that only its owner approved, so a second holder
    reads its files before ``.../approval/account``.

    Only a holder of ``studio:publish`` reads it, and each other caller gets
    403 with no session. A version in another state, another org and an id
    that names nothing get 404, so a holder learns nothing of a private
    package. A read: no audit row."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    pid = _package_id(package_id)
    v = _path_version(version)
    # D180.3: the holder of the share verb reads what it approves. Fail closed.
    can = user.has_permission(SHARE_RIGHT)
    if not can:
        raise _forbidden(NO_REVIEW_RIGHT)
    async with _tenant_session() as db:
        with _store_errors(), _review_errors():
            found = await store.tool_version_for_review(db, pid, v, can_publish=can)
    if found is None:
        raise _not_found()
    return _review_read_out(found)


async def _decide(user: UserContext, package_id: str, version: str, move: str,
                  can: bool, sent: str | None = None) -> dict[str, Any]:
    """One approve or reject of J2b-1. *can* is the check of the share verb
    that the handler made. The store refuses each other value first.

    CE-4a: an approve also passes the flag ``STUDIO_CODE_APPROVAL_ORGS`` of
    the bound org and *sent*, the ``files_sha256`` of the body. The store
    compares the hash under its row lock."""
    pid = _package_id(package_id)
    v = _path_version(version)
    async with _tenant_session() as db:
        with _store_errors(), _review_errors():
            if move == "approve":
                found = await store.approve_version(
                    db, user.email, pid, v, can_publish=can,
                    code_approval=flags.code_approval_allowed(user.organization_id),
                    files_sha256=sent,
                    code_screens=flags.code_screens_allowed(user.organization_id))
            else:
                found = await store.reject_version(db, user.email, pid, v, can_publish=can)
        if found is None:
            raise _not_found()
    _log.info("studio.packages.reviewed", package_id=pid, version=v, move=move)
    return _review_out(found)


@router.post("/packages/{package_id}/versions/{version}/approval/approve")
async def approve_approval(
    package_id: str,
    version: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A holder of ``studio:publish`` approves one ``pending`` version for the
    org (J2b-1). The publisher and the owner get 403 (PKG-Q10). A version
    that nobody asked for, another org and an id that names nothing get 404.
    A version that is not ``pending`` is 409 ``review_conflict``.

    CE-4a: the body may be empty, or ``{"files_sha256": "<hex>"}`` from
    ``GET /approvals/{id}/versions/{n}``. A version of modules needs it when
    ``STUDIO_CODE_APPROVAL_ORGS`` is on. A missing or wrong hash is 409
    ``review_conflict``, and nothing is written. The handler reads the body
    after the switches, before any session (``_raw_body``)."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    body = _parse_json(await _raw_body(request, MAX_APPROVE_BODY_BYTES), empty_ok=True)
    sent = _files_sha_sent(body.get("files_sha256"))
    return await _decide(user, package_id, version, "approve",
                         user.has_permission(SHARE_RIGHT), sent)


@router.post("/packages/{package_id}/versions/{version}/approval/account")
async def approve_account_approval(
    package_id: str,
    version: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A holder of ``studio:publish`` approves the org ACCOUNT of one version
    (WS-STU I9b-2, ``ai_studio_rows/I9b-2.md``). The body is
    ``{"provider": <name>, "connection_id": <uuid>, "consent_id": <uuid>}``.
    One org can hold more than one org row of a provider, so the body names
    the row. ``consent_id`` is the one that the admin read
    (``GET /integrations/connections``). A connect after that read writes a
    new one, so the route answers 409 ``account_changed`` and writes nothing.

    The store (``studio/account_approvals.approve_account``) does it in ONE
    transaction: the right (the answer of ``user.has_permission`` goes to
    the store as ``can_publish``), the version row ``FOR UPDATE OF v``, the
    refusal of the publisher and the owner (403), the read of the connected
    org row, the review move with ONE audit row, and the upsert of the
    approval. A ``pending`` version moves to ``approved``. An ``approved``
    version keeps its state, and the route writes the record again, so an
    admin can approve a reconnected account. A ``rejected`` version is 409
    ``review_conflict``. A version that nobody asked for (``auto``), another
    org and an id that names nothing get 404, as for the approve (review P3
    of J2b-1). A body that names no connected org row of the provider is
    422, and nothing is written. The handler reads the body after the
    switches, before any session.

    STU-CF-1a (review P2-2): a version that only its owner approved, in the
    org install, holds code that no second holder read. The body then also
    carries ``files_sha256`` from ``GET /approvals/{id}/versions/{n}``, which
    serves such a version. A missing or another hash is 409
    ``review_conflict``, and nothing is written."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    body = _parse_json(await _raw_body(request, MAX_APPROVE_BODY_BYTES))
    sent = _files_sha_sent(body.get("files_sha256"))
    pid = _package_id(package_id)
    v = _path_version(version)
    can = user.has_permission(SHARE_RIGHT)
    async with _tenant_session() as db:
        with _store_errors(), _review_errors():
            try:
                found = await account_approvals.approve_account(
                    db, user.email, pid, v, org=str(user.organization_id),
                    provider=body.get("provider"), connection_id=body.get("connection_id"),
                    consent_id=body.get("consent_id"), can_publish=can,
                    code_approval=flags.code_approval_allowed(user.organization_id),
                    files_sha256=sent,
                    code_screens=flags.code_screens_allowed(user.organization_id))
            except account_approvals.AccountChanged as exc:
                raise HTTPException(status_code=409, detail={
                    "code": ACCOUNT_CHANGED, "message": str(exc)}) from None
        if found is None:
            raise _not_found()
    _log.info("studio.packages.account_approved", package_id=pid, version=v,
              provider=found.provider)
    return {"package_id": found.package_id, "version": found.version,
            "review_status": found.review_status, "provider": found.provider,
            "connection_id": found.connection_id, "consent_id": found.consent_id,
            "approved_scopes": list(found.approved_scopes),
            "approved_by": found.approved_by, "approved_at": _iso(found.approved_at)}


@router.post("/packages/{package_id}/versions/{version}/approval/reject")
async def reject_approval(
    package_id: str,
    version: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A holder of ``studio:publish`` rejects one ``pending`` version for the
    org (J2b-1). The publisher and the owner may reject too. The answers are
    those of the approve."""
    if not flags.studio_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not package_host_allowed(user.organization_id):
        raise _not_found()
    return await _decide(user, package_id, version, "reject",
                         user.has_permission(SHARE_RIGHT))
