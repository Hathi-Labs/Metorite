/**
 * The fields of a confirmation card, as a member reads them.
 *
 * A gated tool sends its card body as `key: value` lines (`writes.py`
 * `_card_lines`, `guarded.py` `_guard_card`, the CRM card). The key is the
 * wire name (`tags_add`, `due_at`), and every member value is fenced in
 * «guillemets». The model never reads this text: the card goes to the
 * member only (`ask_tools.request_confirmation`). So the client owns how it
 * reads, and this module is the ONE place a card key becomes product words.
 *
 * Owner report, 2026-10-07: "tags_add → Bug", "Task 1: #28 «…»", and raw
 * marks on the card. So each key has:
 *
 * - **a label** in product words ("Add tags", "Due"), and
 * - **a kind**, which says how its value draws: a tag pill, a status chip, a
 *   task chip with its number muted, a person chip, a formatted date.
 *
 * ⚠️ **A new key needs a line in `CARD_FIELDS`.** Two fences hold that:
 * `cardFields.test.ts`, and the shared Python fakes
 * (`tests/unit/_projects_agent_fakes.py`, `_crm_agent_fakes.py`), which read
 * the keys out of THIS file and fail every card test that prints a key with
 * no line here. Do not mirror the map in Python. The fakes read it.
 *
 * Pure and framework-free. `components/CardFieldValue.tsx` draws the result.
 */

import { TASK_WORDS } from "@/app/tasks/lib/viewTitles";
import { splitFenced, unfenced } from "@/lib/fencedText";
import { memberText } from "@/lib/memberWords";
import { milestoneFlagOn } from "@/lib/planFlag";

export type FieldKind =
  | "text"
  | "task"
  | "tag"
  | "status"
  | "category"
  | "color"
  | "person"
  | "project"
  | "date"
  | "minutes"
  | "flag"
  | "words"
  /** A stored disposition, drawn as its word in `viewTitles.ts` (§9f.4). */
  | "triage"
  | "markdown";

export interface FieldSpec {
  label: string;
  kind?: FieldKind;
  /** Several values of this kind, one element each. */
  many?: boolean;
  /** The label of a run of numbered keys, when adding "s" reads wrong. */
  plural?: string;
}

/**
 * Every key a card prints. A number in a key reads as `N` (`task 3` is
 * `task N`), and `field <Name>` is `field *`, a custom field by its name.
 *
 * ⚠️ Keep one key per line, quoted, as `"key": {`: the Python fakes parse
 * this literal. A `*_id` key whose value is a UUID is hidden whatever its
 * line says (`isHiddenField`), because a member cannot read an id.
 */
export const CARD_FIELDS: Record<string, FieldSpec> = {
  "N": { label: "Subtask" },
  "Note": { label: "Note" },
  "actual_end": { label: "Ended", kind: "date" },
  "actual_start": { label: "Started", kind: "date" },
  "add task N": { label: "Add task", kind: "task" },
  "after": { label: "After" },
  "amount": { label: "Amount" },
  "answer": { label: "Your answer" },
  // SP-8a: the appetite of an epic contract.
  "appetite credits": { label: "Appetite (credits)" },
  "appetite review hours": { label: "Appetite (review hours)" },
  "archive_after_months": { label: "Archive after (months)" },
  "archived": { label: "Archived", kind: "date" },
  "area": { label: "Area" },
  "assignees": { label: "Assignees", kind: "person", many: true },
  // WS-39 LP-1a: who wrote a project update, on its delete card.
  "author": { label: "Author", kind: "person" },
  "assignees_add": { label: "Assign", kind: "person", many: true },
  "assignees_remove": { label: "Unassign", kind: "person", many: true },
  // WS-CRM CRM-M2h (task 3955): one answer of a batch of best guesses.
  "best guess N": { label: "Best guess", plural: "Best guesses" },
  "body": { label: "Text" },
  // `file_tasks` (2026-10-18): a task the batch leaves out, and why.
  // `link_tasks_batch` (2026-10-19): a link the batch leaves out, and why.
  "cannot link N": { label: "Cannot link", plural: "Cannot link" },
  "cannot move N": { label: "Cannot move", plural: "Cannot move" },
  "cannot change N": { label: "Cannot change", plural: "Cannot change" },
  "cannot open the task": { label: "Cannot open the task", kind: "person", many: true },
  "capacity": { label: "Capacity" },
  "carry to": { label: "Carry over to" },
  "category": { label: "Category", kind: "category" },
  // SP-8a: the checks of an epic contract that a save adds, changes or removes.
  "changed check N": { label: "Changed check", plural: "Changed checks" },
  "checks unchanged": { label: "Checks unchanged" },
  "close_after_months": { label: "Close after (months)" },
  "color": { label: "Colour", kind: "color" },
  "comment": { label: "Comment" },
  "company": { label: "Company" },
  "config": { label: "Settings" },
  "contact": { label: "Contact" },
  "context": { label: "Context" },
  "copied from": { label: "Copied from", kind: "project" },
  "covers": { label: "Covers" },
  "created_at": { label: "Created", kind: "date" },
  // CRX 10f-1 (task 6199): the cards of `crm_add_price` and `crm_change_price`.
  "currency": { label: "Currency" },
  "current triage": { label: "Your triage now", kind: "triage" },
  "cycle": { label: "Cycle" },
  "deal": { label: "Deal" },
  "decision": { label: "Decision", kind: "words" },
  "deep_work": { label: "Deep work", kind: "flag" },
  // PF-1: the card of `defer`. Not "Until", because nothing moves the task on it.
  "defer date": { label: "Defer date", kind: "date" },
  "delegated_at": { label: "Delegated", kind: "date" },
  "dependency warnings": { label: "Order warnings" },
  "description": { label: "Description" },
  // `file_tasks`: one project the batch files into, its count and its drops.
  "destination N": { label: "Destination" },
  "disposition": { label: "Triage", kind: "triage" },
  "dropped links": { label: "Links dropped" },
  "drops (values with no field in the destination)": { label: "Values dropped" },
  "due": { label: "Due", kind: "date" },
  "due_at": { label: "Due", kind: "date" },
  "duplicate of": { label: "Duplicate of", kind: "task" },
  "email": { label: "Email", kind: "person" },
  // SW-121c: the end of a stand-in record, a day and its zone, or "No end date".
  "ends": { label: "Ends" },
  "ends_on": { label: "Ends", kind: "date" },
  "energy": { label: "Energy", kind: "words" },
  "estimate_mins": { label: "Estimate", kind: "minutes" },
  "expected_by": { label: "Expected by", kind: "date" },
  "expected_close_date": { label: "Expected close", kind: "date" },
  // WS-CRM CRM-M4a: the deal pipeline that a new lead pipeline feeds.
  "feeds deals into": { label: "Feeds deals into" },
  "field": { label: "Field" },
  "field *": { label: "Field" },
  "field_type": { label: "Field type", kind: "words" },
  "file": { label: "File" },
  // IMG-2: the files that `create_task` attaches, with their sizes.
  "files": { label: "Files" },
  "filters": { label: "Filters" },
  "first day": { label: "First day" },
  "first due": { label: "First due" },
  "flexible": { label: "Flexible", kind: "flag" },
  // WS-MDC CC-2: the member's mark of today's focus, a date or cleared.
  "focus_on": { label: "Today's focus", kind: "date" },
  // WS-64 OP-10: the folder that `convert_folder_to_project` turns into a project.
  "folder": { label: "Folder" },
  "from": { label: "From", kind: "task" },
  "gives access to": { label: "Gives access to" },
  // SW-121c: the member whose agent questions a stand-in answers.
  "giver": { label: "Questions for" },
  "goal": { label: "Goal" },
  "group by": { label: "Group by", kind: "words" },
  // CRX 10g-7 (task 7538): the card of `crm_set_product_tax`.
  "gst rate": { label: "GST rate" },
  // WS-39 LP-1a: the health of a project update, in words ("At risk").
  "health": { label: "Health", kind: "words" },
  "hsn or sac code": { label: "HSN or SAC code" },
  "icon": { label: "Icon" },
  // WS-SF SF-5b: what Approve and Reject do on the card of a triage verdict.
  "if you approve": { label: "If you approve" },
  "if you reject": { label: "If you reject" },
  "icon_slot": { label: "Icon colour" },
  "impact": { label: "Impact" },
  "important": { label: "Important", kind: "flag" },
  // WS-CRM P-3e (task 3955): the answer in use that a change replaces.
  "in use now": { label: "In use now" },
  // FORGE-W4: the card of `start_agent`. A task, a project or a status pill is one line and
  // cuts a long name, so each row of this card is text and shows whole. `instruction N` is
  // one line of the exact text that the agent gets.
  "in project": { label: "Project" },
  "instruction N": { label: "The agent gets", plural: "The agent gets" },
  "into": { label: "Into", kind: "tag" },
  "is_default": { label: "Default", kind: "flag" },
  "is_epic": { label: "Epic", kind: "flag" },
  "is_hard_date": { label: "Hard date", kind: "flag" },
  "is_two_minute": { label: "Two-minute task", kind: "flag" },
  "kind": { label: "Kind", kind: "words" },
  "lands in": { label: "Lands in" },
  "lanes after": { label: "Lanes after", kind: "status", many: true },
  "last day": { label: "Last day" },
  "last nudged": { label: "Last nudged" },
  "lead": { label: "Lead" },
  "lead_name": { label: "Lead" },
  "leveraged": { label: "Leveraged", kind: "flag" },
  // CRX 10g-4 (task 7297): the card of `crm_make_quote`, one line for each product.
  "line N": { label: "Line", plural: "Lines" },
  "link": { label: "Link" },
  "link_id": { label: "Link" },
  "link_type": { label: "Link type", kind: "words" },
  "links": { label: "Links" },
  "lost_reason_id": { label: "Lost reason" },
  // FORGE-W4: the machine where an agent starts or stops.
  "machine": { label: "Machine" },
  "mailbox": { label: "Mailbox" },
  "marks read": { label: "Marks read" },
  "mode": { label: "Mode", kind: "words" },
  // WS-39 EM-5 (task 7177): the milestones of the plan card of `propose_plan`.
  "milestone N": { label: "Milestone" },
  "milestone N check N": { label: "Done when", plural: "Done when" },
  "milestone N outcome": { label: "Outcome" },
  "milestone N task N": { label: "Task", kind: "task" },
  "move to": { label: "Move to", kind: "status" },
  "moves": { label: "Moves" },
  "name": { label: "Name" },
  // SP-8a: a check that a save adds to, or removes from, an epic contract.
  "new check N": { label: "New check", plural: "New checks" },
  // WS-CRM P-3e (task 3955): the answer that a change of an answer in use writes.
  "new answer": { label: "New answer" },
  // FORGE-W4: the task that the card of `start_agent` makes.
  "new task": { label: "New task" },
  // Task 6102 (CRM-M2j): the card of a pipeline rename.
  "new name": { label: "New name" },
  "next copy": { label: "Next copy" },
  "next_action": { label: TASK_WORDS.toDoFirst },
  // PJM-4: the tasks of a bulk assign that the server will refuse.
  "will fail": { label: "Will fail" },
  // PJM-4: the people whom an assign makes members of the project.
  "joins the project": { label: "Joins the project", kind: "person", many: true },
  "no longer the default": { label: "No longer the default" },
  "not in the directory": { label: "Not in the directory", kind: "person", many: true },
  "note": { label: "Note" },
  "notes": { label: "Notes" },
  "options": { label: "Options", kind: "words", many: true },
  // FORGE-W4: the task that the card of `start_agent` or of `stop_agent` names, whole.
  "on task": { label: "Task" },
  "order": { label: "Order" },
  "organization": { label: "Organisation" },
  "organization_name": { label: "Organisation" },
  // SP-8a: the parts of an epic contract.
  "out of scope": { label: "Out of scope" },
  "outcome": { label: "Outcome" },
  "owner_email": { label: "Owner", kind: "person" },
  "parent": { label: "Parent task", kind: "task" },
  "parent_id": { label: "Parent" },
  "parent_project_id": { label: "Parent project" },
  "parent_task_id": { label: "Parent task" },
  "place": { label: "Place" },
  // WS-CRM CRM-M2i (task 3953): an item of the mapping plan that is not a
  // field rule, such as the module that plays a slot, on an approve or a restore.
  "plan item N": { label: "Plan item", plural: "Plan items" },
  "price of today": { label: "Price of today" },
  "product": { label: "Product" },
  // The field rules of the same cards, one row each. The key is "rule N" and
  // never "field N": `cardKey` reads `field <Name>` as a custom field.
  "rule N": { label: "Rule", plural: "Rules" },
  "people on the list now": { label: "On the list now" },
  // WS-CRM CRM-M2h (task 3955): the picks of members that an admin answer removes.
  "picks that go": { label: "Picks that go" },
  "person": { label: "Person" },
  // SHARE-3a-3b: one row for each person of a share or an unshare of a Studio app.
  "Person N": { label: "Person", plural: "People" },
  // J7-CHAT: one row for each group of a change of who can write code.
  "Group N": { label: "Group", plural: "Groups" },
  // SHARE-1c-3b: the card of a role in a Studio app, with what the role opens.
  "Team N": { label: "Team", plural: "Teams" },
  "Opens N": { label: "Opens", plural: "Opens" },
  // WS-CRM CRM-M3a: the card of `crm_create_pipeline`.
  "pipeline": { label: "Pipeline" },
  // CRM-SET SET-1a (task 6263): one row for each pipeline of `crm_apply_setup`,
  // with its stages in order.
  "pipeline N": { label: "Pipeline", plural: "Pipelines" },
  // CRM-SET SET-1a (task 6263): one row for each change that the Undo of a
  // setup reverses.
  "setup change N": { label: "Change", plural: "Changes" },
  "position": { label: "Position" },
  "priority": { label: "Priority" },
  "project": { label: "Project", kind: "project" },
  "project_id": { label: "Project" },
  "question": { label: "Question" },
  "quote day": { label: "Quote date", kind: "date" },
  "quotes on this deal": { label: "Quotes on this deal" },
  // Task 4894: the question of an agent run, with its marks and breaks. The
  // `question` of another card is text that goes out as written.
  "agent question": { label: "Question", kind: "markdown" },
  "remove task N": { label: "Remove task", kind: "task" },
  "reopens": { label: "Reopens" },
  "repeat day": { label: "Repeat day" },
  "repeats": { label: "Repeats" },
  // WS-AP AP-9d: the words of a reply to a person ask (`answer_decision`).
  "reply": { label: "Your reply" },
  // WS-SF SF-5b: the short reason of a triage verdict.
  "reason": { label: "Reason" },
  "recipient": { label: "Recipient" },
  "removed check N": { label: "Removed check", plural: "Removed checks" },
  "report": { label: "Report" },
  // WS-SF SF-7a: the GitHub repository of a project, as owner/name.
  "repository": { label: "Repository" },
  "required": { label: "Required", kind: "flag" },
  // SW-18c: the named reviewer of agent work on the card of `approve_agent_work`.
  "reviewer": { label: "Reviewer", kind: "person" },
  // SP-8a: the review depth of an epic, which the lead sets.
  "risk tier": { label: "Risk tier", kind: "words" },
  "rule": { label: "Rule" },
  "schedule": { label: "Schedule" },
  "scheduled_end": { label: "Ends", kind: "date" },
  "scheduled_start": { label: "Starts", kind: "date" },
  // WS-64 PJM-2: what a person may do in a project, on the access cards.
  "role": { label: "Role" },
  "scope": { label: "Scope" },
  "seen by": { label: "Seen by" },
  "sent as": { label: "Sent as" },
  "sent to": { label: "Sent to" },
  // FORGE-W4: the agent session that the card of `stop_agent` stops.
  "session": { label: "Session" },
  "size": { label: "Size" },
  "source": { label: "Source", kind: "words" },
  // FORGE-4c-2: the machine that does not call, on the card of `restart_silent_agent`.
  "silent machine": { label: "Silent machine" },
  "source N": { label: "Source", kind: "task" },
  "source_ref": { label: "Reference" },
  // SP-8a: a Knowledge page or a repository file.
  "spec link": { label: "Spec link" },
  "stage": { label: "Stage" },
  // WS-CRM CRM-M3a: each stage of a new pipeline, in order.
  "stage N": { label: "Stage", plural: "Stages" },
  // SW-121c: the admin who answers agent questions for the member.
  "stand_in": { label: "Answered by" },
  "start": { label: "Start", kind: "date" },
  "start_date": { label: "Start", kind: "date" },
  // WS-CRM CRM-M3a: where a new pipeline starts, "new" or "a copy of X".
  "starts from": { label: "Starts from" },
  "starts_on": { label: "Starts", kind: "date" },
  "state": { label: "State", kind: "words" },
  "status": { label: "Status", kind: "status" },
  // WS-CRM CRM-M4a: each lead status of a new lead pipeline, in order.
  "status N": { label: "Status", plural: "Statuses" },
  // FORGE-10b: each task on the card of `restart_agents`, as text, so none is cut.
  "stopped agent N": { label: "Goes on with", plural: "Go on with" },
  "status set": { label: "Status set", kind: "project" },
  "status_category": { label: "Status category", kind: "category" },
  "status_id": { label: "Status" },
  "statuses": { label: "Statuses" },
  "stops going to": { label: "Stops going to" },
  "subject": { label: "Subject" },
  // WS-64 OP-10: the projects inside the folder, which become its subprojects.
  "subprojects": { label: "Become subprojects" },
  "subtasks": { label: "Subtasks" },
  "subtotal": { label: "Subtotal" },
  "survivor": { label: "Keeps", kind: "task" },
  "tag": { label: "Tag", kind: "tag" },
  "tags": { label: "Tags", kind: "tag", many: true },
  "tags_add": { label: "Add tags", kind: "tag", many: true },
  "tags_remove": { label: "Remove tags", kind: "tag", many: true },
  "takes access from": { label: "Takes access from" },
  "task": { label: "Task", kind: "task" },
  "task N": { label: "Task", kind: "task" },
  "task N check": { label: "Check" },
  // FORGE-W4: the status of the task on the card of `start_agent`, whole.
  "task status": { label: "Status" },
  "tasks": { label: "Tasks" },
  "tasks renamed": { label: "Tasks renamed" },
  "tax": { label: "Tax" },
  "timezone": { label: "Time zone" },
  "title": { label: "Title" },
  "to": { label: "To", kind: "task" },
  "total with tax": { label: "Total with tax" },
  "type": { label: "Type", kind: "words" },
  "under": { label: "Under", kind: "project" },
  "undo": { label: "Undo" },
  "unfinished": { label: "Unfinished tasks" },
  "until": { label: "Until", kind: "date" },
  "updated_at": { label: "Updated", kind: "date" },
  "valid until": { label: "Valid until", kind: "date" },
  // WS-SF SF-5b: the word of a triage verdict.
  "verdict": { label: "Verdict", kind: "words" },
  "view": { label: "View" },
  "view_type": { label: "View type", kind: "words" },
  "visible to": { label: "Visible to" },
  "waiting since": { label: "Waiting since" },
  "waiting_on": { label: "Waiting on" },
  // WS-66 RM-3: the time of a reminder, as the member reads it.
  "when": { label: "When" },
  // WS-CRM CRM-M2h (task 3955): what an answer of a CRM question changes.
  "what changes": { label: "What changes" },
  // `file_tasks`: a subtask that moves with its parent's row, not on its own.
  "with parent N": { label: "With parent", plural: "With parent" },
  // SP-8a: the track that owns an epic.
  // FORGE-W4: the card of `start_agent` says that the assistant wrote the text, never the member.
  "who wrote it": { label: "Who wrote it" },
  "workstream": { label: "Workstream" },
  // WS-CRM P-3e (task 3955): the member's own pick that a clear removes.
  "your pick": { label: "Your pick" },
};

/**
 * The spec of one map key, or `undefined`. ⚠️ An OWN key only (MCP-P1b-1
 * re-review P1). A key comes from tool and agent data, and a bare index or
 * `in` reads the prototype chain: `constructor` gave a function with no
 * label, and the card threw. Each read of the map goes through here.
 */
function ownSpec(key: string): FieldSpec | undefined {
  return Object.hasOwn(CARD_FIELDS, key) ? CARD_FIELDS[key] : undefined;
}

/** The map key of a card key: digits read as `N`, a custom field as `field *`. */
export function cardKey(raw: string): string {
  const key = raw.trim();
  if (/^field\s+\S/.test(key) && !ownSpec(key)) return "field *";
  return key.replace(/\d+/g, "N");
}

/** The custom field's own name, for `field <Name>`. */
function customFieldName(raw: string): string | null {
  const m = /^field\s+(.+)$/.exec(raw.trim());
  return m && !ownSpec(raw.trim()) ? m[1] : null;
}

/** The spec of a card key. A key with no line reads as words, never raw. */
export function fieldSpec(raw: string): FieldSpec {
  const custom = customFieldName(raw);
  if (custom) return { label: custom };
  const spec = ownSpec(cardKey(raw));
  // EM-3 — the label of the map stays "Epic". The member reads the org's word.
  if (spec) return { ...spec, label: memberText(spec.label, milestoneFlagOn()) };
  // `__proto__` reads "Proto": the underscores at the ends go with the space.
  const words = raw.trim().replace(/_/g, " ").trim() || raw.trim();
  return { label: words.charAt(0).toUpperCase() + words.slice(1) };
}

/** The kinds a column label may take from this map. A task or a project
 *  needs its link, which a label does not carry, so it stays text. A
 *  "Category" label is text too: a model's "Category" is not a stage. */
const LABEL_KINDS: ReadonlySet<FieldKind> = new Set(["status", "tag", "person", "date"]);

const KIND_BY_LABEL: ReadonlyMap<string, FieldKind> = (() => {
  const out = new Map<string, FieldKind>();
  for (const spec of Object.values(CARD_FIELDS)) {
    const key = spec.label.toLowerCase();
    if (spec.kind && LABEL_KINDS.has(spec.kind) && !out.has(key)) out.set(key, spec.kind);
  }
  return out;
})();

/**
 * The kind a table column draws by, from its label: "Status" is a status,
 * "Tags" a tag, "Assignees" a person, "Due" a date. A label that this map
 * does not hold, or holds with no such kind, is text. The `dataGrid`
 * template reads it when the data names no kinds (`lib/dataGridLayout.ts`).
 */
export function kindForLabel(label: string): FieldKind | undefined {
  return KIND_BY_LABEL.get(label.trim().toLowerCase());
}

/**
 * A person as a name and an address. An assignee is a bare string that
 * nothing validates (D-PM-4), so the tools print "Priya (priya@x.io)",
 * "Priya <priya@x.io>", an address alone, or a name alone. A chip shows the
 * name, and keeps the address for its initials and its tooltip.
 */
export function personOf(text: string): { name: string; email?: string } {
  const value = text.trim();
  const m = /^(.+?)\s*[(<]\s*([^\s()<>@]+@[^\s()<>@]+\.[^\s()<>@]+)\s*[)>]$/.exec(value);
  if (m) return { name: m[1].trim(), email: m[2] };
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) return { name: value, email: value };
  return { name: value };
}

// ── The value ────────────────────────────────────────────────────────────────

/** One element of a value: a name with an optional `#n`, or a plain run. */
export interface ValueItem {
  text: string;
  number?: string;
  /** False for a plain run that no fence marked, such as `None`. */
  named: boolean;
}

/** A value, or a change from one value to another. */
export interface FieldValue {
  after: ValueItem[];
  before?: ValueItem[];
  /** The whole value as plain text, for a tooltip and a compare. */
  plain: string;
}

/**
 * Split at ` → ` outside the marks. Only the LAST arrow is the change: the
 * tools write `before → after`, and an arrow inside a fenced name is data.
 */
function splitChange(value: string): [string, string] | null {
  let depth = 0;
  let at = -1;
  for (let k = 0; k < value.length; k++) {
    const c = value[k];
    if (c === "«") depth += 1;
    else if (c === "»") depth = Math.max(0, depth - 1);
    else if (depth === 0 && value.startsWith(" → ", k)) at = k;
  }
  return at < 0 ? null : [value.slice(0, at), value.slice(at + 3)];
}

/** `['a', 'b']`, the Python form of a list, as its strings. */
function pythonList(side: string): string[] | null {
  const m = /^\[(.*)\]$/.exec(side.trim());
  if (!m) return null;
  return [...m[1].matchAll(/'([^']*)'|"([^"]*)"/g)].map((x) => x[1] ?? x[2]).filter(Boolean);
}

/** One side of a value as its elements. */
function itemsOf(side: string, many: boolean): ValueItem[] {
  const text = side.trim();
  // An empty value (`«»`) reads as none, never as nothing before an arrow.
  if (unfenced(text).trim() === "") return [{ text: "None", named: false }];
  const list = pythonList(text);
  if (list) return list.map((t) => ({ text: t, named: true }));
  const parts = splitFenced(text);
  const names = parts.filter((p) => p.kind === "name");
  const rest = parts
    .filter((p) => p.kind === "text")
    .map((p) => p.text)
    .join("")
    .replace(/[,\s]+/g, "");
  if (names.length > 0 && rest === "" && (many || names.length === 1)) {
    return names.map((p) => ({ text: p.text, number: p.kind === "name" ? p.number : undefined, named: true }));
  }
  if (many && names.length === 0 && text.includes(",")) {
    return text.split(",").map((t) => ({ text: t.trim(), named: true })).filter((i) => i.text);
  }
  return [{ text, named: false }];
}

/** Parse a card value into its elements, and its change when it is one. */
export function parseFieldValue(value: string, many = false): FieldValue {
  const plain = unfenced(value).trim();
  const change = splitChange(value);
  if (change) {
    return { before: itemsOf(change[0], many), after: itemsOf(change[1], many), plain };
  }
  return { after: itemsOf(value, many), plain };
}

// ── Formats ──────────────────────────────────────────────────────────────────

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/;

/**
 * `2026-10-07` → `7 Oct 2026`, and a time when the value has one. Parsed by
 * hand, never through `new Date()`: a calendar date is not an instant, and
 * midnight UTC is the day before west of Greenwich (`outlook.ts` `shortDate`).
 * A value that is not a date is returned as it is.
 */
export function formatCardDate(value: string): string {
  const m = ISO_DAY.exec(value.trim());
  if (!m) return value;
  const month = MONTHS[Number(m[2]) - 1];
  if (!month) return value;
  const day = `${Number(m[3])} ${month} ${m[1]}`;
  return m[4] ? `${day}, ${m[4]}:${m[5]}` : day;
}

/** `90` → `1 h 30 min`. */
export function formatMinutes(value: string): string {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return value;
  const h = Math.floor(n / 60);
  const min = Math.round(n % 60);
  if (h === 0) return `${min} min`;
  return min ? `${h} h ${min} min` : `${h} h`;
}

/** `relates_to` → `Relates to`. */
export function formatWords(value: string): string {
  const words = value.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : words;
}

/** Python's `True`, `False` and `None`, and `yes`/`no`, as words. */
export function formatPlain(value: string): string {
  const v = value.trim();
  if (v === "None" || v === "") return "none";
  if (v === "True" || v.toLowerCase() === "yes") return "Yes";
  if (v === "False" || v.toLowerCase() === "no") return "No";
  return v;
}

/**
 * True when a field only repeats a line the card already shows (owner
 * report, 2026-10-07: "Impact" repeated the detail word for word).
 */
export function repeatsLine(value: string, shown: readonly (string | undefined)[]): boolean {
  const norm = (s: string) => unfenced(s).replaceAll(CARD_LINE_BREAK, " ").replace(/\s+/g, " ").trim().toLowerCase();
  const v = norm(value);
  return v !== "" && shown.some((s) => s !== undefined && norm(s) === v);
}

// ── Markdown values ──────────────────────────────────────────────────────

/** The mark of a line break inside a card value (`writes.py` `CARD_LINE_BREAK`). */
export const CARD_LINE_BREAK = "\u241e";

/**
 * The Markdown of a value of kind `markdown`, when the value is ONE fenced
 * text. Any other value returns null and draws as words (task 4894).
 */
export function cardMarkdown(value: string): string | null {
  const m = /^«([^«»]*)»$/.exec(value.trim());
  return m ? m[1].replaceAll(CARD_LINE_BREAK, "\n") : null;
}

// ── Long values ──────────────────────────────────────────────────────────────

/**
 * A text of more than this many characters is "long": its row stacks (label
 * above value) and a change to it draws as a Before / Now block. 80 is about
 * two lines at 12 px in the 330 px Ask panel, where the value column of a
 * side-by-side row is only about 200 px wide.
 */
export const LONG_VALUE_CHARS = 80;

/** True when a plain text is long: over the limit, or on more than one line. */
export function isLongText(text: string): boolean {
  return text.length > LONG_VALUE_CHARS || text.includes("\n");
}

/** True when any side of a parsed value holds a long text. */
export function valueIsLong(parsed: FieldValue): boolean {
  return [...(parsed.before ?? []), ...parsed.after].some((i) => isLongText(unfenced(i.text).trim()));
}

/**
 * True when a field draws as a Before / Now block: a change to a text field
 * (no chip, no status, no person) with one side long. The server fences each
 * side (`description: «old» → «new»`), so a side is a named item, and in a
 * text field a named item still draws as text.
 */
export function isLongTextChange(parsed: FieldValue, kind: FieldKind): boolean {
  return !!parsed.before && kind === "text" && valueIsLong(parsed);
}
