# SHARE-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a

## What

**The reach half of C9 (task 6553).** A field takes `sensitivity`: `normal`, `personal` or `restricted` (§19.7). The stored field spec holds it. A publish may raise the level. It never lowers the level while the object holds records.

- **The right.** The owner of the app has the right to each sensitive field. A viewer has it when a grant of one of their roles names the field in `reveal`. A role with no `reveal` does not get the value. An open object gives the value of a `personal` field in the app only. A restricted field needs `access`, so an open object never holds one.
- **The reach.** Without the right, the value is absent from the app read, the search snippet and title, the chat read, the CSV export and the PDF. A filter and a sort on it are refused. With the right, a `restricted` value still goes to no model: a chat read holds `[restricted]`.
- **One place.** The store decides it beside the `hide` keys of C8a (`_View.hidden`), so no reader can skip it. The caller names its surface: `app`, `chat`, `search` or `export`.
- **Taint.** A formula, a roll-up or a lookup over a sensitive field takes its level.
- **Not here.** The encryption at rest and the audit row for each read stay in row C9.

## Decisions of the audit

**Two tests, one place.** The right says who may read a field. The surface says where a value may go. The store holds both, and no reader holds a copy.

**The right.** A grant takes `reveal`, a list of field keys. `scope_for` adds each sensitive key that a grant does not reveal to the `hide` of that grant. So `hidden_for`, `maybe_hidden`, `shows_all`, `unwritable`, taint and blocked keys follow with no second path. A key in both `hide` and `reveal` stays hidden. The owner has each right.

**The surface.** `Viewer` takes `surface`: `app`, `chat`, `search`, `export` or `logic`. The default is None, and None is as strict as `export`. `_View` applies the surface after the right, for the owner and for open objects too. It never sits behind `scope.open`.

| Surface | `personal`, with the right | `restricted`, with the right |
|---|---|---|
| `app` | value | value |
| `chat` | value, absent on an open object | `[restricted]` |
| `search`, `export`, `logic`, None | absent | absent |

Without the right, the value is absent on each surface. An open object has no roles. Each member reads its `personal` values on `app` only.

**Who is `app`.** Only the door gives `app`, and only when `_is_direct` is true. An internal bearer, an outside agent and a run with no viewer never get `app`. With no `STUDIO_DIRECT_KEY`, no call is `app`. The CSV import route gives `app` on the same proof.

**Filter, sort, group and measure.** A key that the right or the surface hides refuses each one. A `restricted` key refuses each one for each viewer, the owner too.

**`[restricted]`.** The store writes the mark in the record answer, the history (`_change`) and the lines. A write that sends the mark as a value is refused. A relation title or a record title never holds a sensitive value. It uses the record id.

**Writes.** The right decides a write, and the surface does not. A viewer without the right cannot set the key. A create may send no value or null. A required sensitive field so blocks a create without the right.

A role that only reveals gives no right to write. The write answer passes the same two tests as a read. On an open object, an `editor` may write a `personal` field, and a non-`app` answer drops it.

**Refusal texts.** On each surface but `app`, a rule that reads a sensitive key gives the masked text. No error text holds a stored value.

**Derived fields.** A formula or a lookup that reads a sensitive field takes the highest input level. So does a roll-up over a sensitive source field. A chain keeps the level. The publish stores the level on the target field, and the level never goes down with the rule. A restricted source needs a restricted target, so a `normal` or `personal` declaration on that target is refused.

Sources of a roll-up or lookup are in the same package today.

**Never lowered.** A level never goes down while the object holds records or change history. A removed field keeps its level. A rollback to an older manifest keeps the stored level. The stored level binds each installed version.

**The publish refuses:**
- a `restricted` field on an object with no `access`, also through `set_access`
- a `restricted` field that is hot, also through `set_field_hot`
- a `restricted` key in a `unique`, `group_sum_min`, `hierarchy` or timer rule
- any sensitivity on a `where` field, a lines link, a lines field, or a tree parent
- any sensitivity on a timer due, pause or person field
- any sensitivity on a `file` field, because the file GET has no proof of the surface
- a `reveal` that names no field of the object

**Storage.** `sensitivity` goes in the `spec` JSON of the field. `reveal` goes in the `access` JSON of the object. No migration. `_GRANT_KEYS`, `Grant.stored`, `stored_access` and `same_access` take `reveal`.

`_SPEC_KEYS`, `stored_spec`, `stored_field`, `FieldDef`, the golden schema, `manifest.ts` and `draftProblems.ts` take both keys. The sync gets its own step that raises a level.

**R6.** Old code drops a grant that has `reveal`, so that role reads nothing. Old code ignores `sensitivity` and shows the value. So no org gets the flag until each box runs part 2c.

**Flag.** `STUDIO_FIELD_SENSITIVITY_ORGS`, default empty. It gates only a new `sensitivity` or `reveal` at publish. A stored level binds with the flag on or off. A flag turned off never shows a value again.

**Not covered.** The values stay as plain text in the database and in backups until C9. A member with the right may copy a value into a `normal` field. Screen code with `ai:ask` or an outbound call can send a value that it read on `app`.

A PDF or a chat from before a raise keeps the old value. A rule bound, a rule constant and a filter of the manifest are the words of the builder, and each viewer reads them.

**A backup that leaves Metorite** holds no field with a level other than `normal`. Lane stu-mcp builds it (task 6507).

**Parts.** Each part is at most about 800 changed lines.
- **2a, declare and store:** the grammar, the validators, the TS twin, the sync, the derived level, the publish refusals and the flag.
- **2b, the right:** `scope_for`, roll-up sources, writes, filters, history and refusal texts.
- **2c, the surfaces:** `Viewer.surface`, the door, chat, search, logic, PDF, `[restricted]` and the fences.

2c has five parts. They are the server (2c-1), the screens (2c-2a) and the saved views with the publish check (2c-2b). The words of Mira (2c-2c) and the MCP answer (2c-2d) follow. Only all five let the flag go on. Stop and report if a part grows past 800 lines.

## The readers (origin/main, 2026-12-23)

Paths are under `apps/services/gateway/gateway/`.

The audit made this table before the build, so its lines and notes are of that day. Read the rows 2a to 2c for what is built.

| Reader | file:line | Through `_View`? | Note |
|---|---|---|---|
| get | studio/objects_store.py:2775, 2836, invoke.py:1700 | Passes (`shown`) | open and owner short-circuit |
| list, find, lines | objects_store.py:3910, 3944, 3967, invoke.py:1736 | Passes | a filter on a cold field needs the explicit refusal |
| aggregate, group by (dashboards) | objects_store.py:4525, invoke.py:1796 | Refusal by `maybe_hidden` | no `shown`, so the refusal is the only guard |
| tree | objects_store.py:6549, invoke.py:1930 | Passes | |
| roll-up, lookup taint | objects_store.py:2714 | Returns empty for the owner | owner on chat needs the static derived level |
| lookup read at write | objects_store.py:7178 | No, reads source values | value is stored, so the derived level must be stored |
| formula | `with_formulas` inside `hidden` | Passes | |
| history | objects_store.py:3037, 3049, invoke.py:1853 | `maybe_hidden`, plus `hidden` | `_change` sends raw values. Owner reads deleted records |
| run lines of a record | objects_store.py:2891, record_runs.py:138, invoke.py:2004 | `record_gate` | no values |
| record and relation titles | objects_store.py:3114, invoke.py:1494, 3422 | Passes | title falls back to the id |
| saved views | routes/studio/views.py:293, objects_store.py:2745 | `maybe_hidden` | names only |
| search | studio/search.py:207 | Passes, with title and snippet from `shown` | needs surface `search`. No vectors or index exist |
| file download | routes/studio/files.py:524 | Passes | GET has no proof. Refuse sensitivity on files |
| write echo | objects_store.py:5683 and the end of `_run_steps` | Passes (`shown`) | |
| write refusals and cap | objects_store.py:5273, 5425, 6194 | Scope, not `_View` | follows the right once `scope_for` adds the keys |
| logic modules | studio/logic/apply.py:324, 348 | Passes with the caller's viewer | laundering path. Surface `logic` |
| approval card (before values) | invoke.py:3036, 3145 | Passes | surface `chat` |
| PDF render | invoke.py:4311, record_document.py:294, 325, objects_store.py:2809 | `maybe_hidden` of `ANY_READER` | open object shows all today. Needs surface `export` |
| bell | studio/timer_bell.py:67, objects_store.py:6926, 7023 | `maybe_hidden` | due time shown, so refuse sensitive timer fields |
| timer scan | routes/workflows/scheduler.py:540, objects_store.py:6748 | SKIPS | no viewer. Refuse at publish |
| chat tools | acb_skills/studio_tools.py (`studio_record_list`, history mode) | Through the door | must be surface `chat` |
| outside agent MCP | the door | Never direct | gets the non-`app` answer |
| `run_as_read` | invoke.py:3762 | Through the door executors | no caller exists. Never `app` |
| workflow steps | invoke.py `plan_workflow_write` | Title only | write only today |
| record events | invoke.py:2499 | No values | ids and keys only |
| CSV export | none exists | n/a | rule: surface `export` |
| publish seeds | none found. packages.py gives counts only | n/a | |
| backups | database dump | SKIPS | plain text until C9 |
| record graph | studio/graph_records.py | No surface | no value, no title and no edge of a sensitive field |
| stored view filters | routes/studio/views.py, studio/views_store.py | `_shown` | a condition holds a typed value, so each answer drops it |
| audit rows | invoke.py | No record data | the approval request store holds the write body |
| error texts | objects_store.py:6194 | `_masked` | I found no value in a `FieldError` text (grep only, not a full proof) |

## Files

packages/acb_common/acb_common/{studio_access,studio_fields,studio_manifest,studio_flags,flag_registry}.py. apps/services/gateway/gateway/studio/{objects_store,search,record_document,timer_bell}.py, studio/logic/apply.py. routes/studio/{invoke,files,views,csv_import,packages}.py. package_host/viewer.py. PR 4862 made the two test files.

## Done when

SHARE-2a, SHARE-2b and SHARE-2c are done. Then lane stu-brain (task 6529) gets a comment that search and vectors must not take a sensitive value
