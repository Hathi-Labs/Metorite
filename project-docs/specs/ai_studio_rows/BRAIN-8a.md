# BRAIN-8a

Tier: HIGH

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_CORE_READS_ORGS` is OWNER-GATE

Task: 6541

## What

**A Studio app reads CRM records and project tasks through the action door, as the viewer.** This slice is the server half, and it only reads. BRAIN-8b opens the reads to app screens. BRAIN-8c adds the writes.

- **The list.** A row of `app_manifests/crm.py` or `projects.py` joins with `studio_op="<name>"` on its own line, as `sandbox=True` does (SBX-2). No second table of routes exists (D136).
- **The ops.** `crm.list_<kind>` and `crm.get_<kind>` for leads, deals, contacts and organizations. `projects.list_tasks` and `projects.get_task`.
- **Not the MCP door.** `APPS` does not change, so an outside agent gets no new op. MCP-P2a (task 866) and MCP-G24b keep that work.
- **The caller.** The door runs the op through `door_op.py`, the loopback of B2b-2b. So the app decides what the member reads. The caps of 50 rows and 256 KiB stay. The door lowers `page_size` before the call, so the row cap skips no row between two pages. When the byte cap cuts a page, the answer holds `page_size_fits`. The caller then starts again at page 1 with that size. An answer with `truncated` true, no such key and no rows means that one record alone is over the cap.
- **The catalog.** The org flag opens the rows. The list of a member hides the rows of an app whose feature the member does not hold.
- **No save for other members.** The owner decided this on 2026-12-23, on task 6541. An app that declares a core read saves no record for a member who is not its owner. A private view of the member stays open, because only that member reads it. A saved copy would reach the owner of the app, who may not open the deal in the CRM. The rule is `studio_manifest.outside_reads`, and `invoke._check` asks it.
- **The words.** Under "What it reads", the install card says "With the access of the person who uses it: CRM deals, project tasks."
- **The flag.** `STUDIO_CORE_READS_ORGS`, default empty. The door also needs `STUDIO_DOOR_OPS_ORGS`.

**Known limit.** The task list holds the private tasks of the member, because the member can see them. The answer stays in the browser of that member.

## Done when

1. An app reads a deal and a task. The JSON is the one that the route of that app gives the same member.
2. A viewer of an install reads as the viewer. The viewer and the owner get different tasks from one app.
3. A member with no CRM feature, or outside the access rule of the CRM, gets the 403 of the CRM.
4. Another organization gets 404 for each record.
5. An outside agent gets no new op, and the scopes do not change.
6. The ten pairs are pinned by hand. A row that is not a GET of class A cannot join.
7. Two pages of a list with `page_size` 200 give each row once. A page over the byte cap names the size that fits.
8. A viewer cannot create, update or delete in an app that declares a core read. The owner can.
9. With the flag off, the door answers `not_in_catalog`. The catalog does not change.
10. Each call writes one audit row with no record data.
11. A Studio skill cannot name a core read, because it brings no chat tool.

## Verify with

`uv run pytest tests/unit/test_studio_core_reads.py tests/unit/test_studio_core_reads_r8.py`
