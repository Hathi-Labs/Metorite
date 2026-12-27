"use client";

/**
 * The record page of a Studio app (STU-AF5, `ai_studio.md` §5.5): the body of a record, with its
 * tabs. The app frame shows it in the side panel or as the full page (`StudioPage`).
 *
 * Details draws the Detail block of the record, read through the door with `object:<name>.get`.
 * Related draws a table for each relation field that points here, read through the door with a
 * filter on the link, so the rows are what the viewer reads. "New" opens the Form block over the
 * create action of the child, with the link filled by `linkedDoor`. Files lists the file fields.
 * Activity (STU-C4b, STU-D22c-2, STU-D22b-2) is the last tab, when the app declares
 * `object:<name>.history`, `object:<name>.runs`, or the list of a notes object of `<name>`. It lists
 * the changes, the workflow runs and the comments of the record through the door, and the door
 * drops each item and key that the viewer may not read.
 * Lines draws the sheet of each `lines` field (`StudioSheet`, STU-D17a): the lines of the record edit
 * in a buffer and save with the record in one call.
 * It reuses `Tabs`, `StudioDetail`, `StudioForm` and `GenerativeUINode`, and holds no control of
 * its own. No CRM file is imported: `RecordShell.tsx` and `RelatedLists.tsx` are the model only.
 */
import { useEffect, useMemo, useState } from "react";

import GenerativeUINode from "@/components/GenerativeUINode";
import Tabs from "@/components/Tabs";
import RecordsStatus from "@/components/studio/RecordsStatus";
import StudioActivity from "@/components/studio/StudioActivity";
import StudioRecordFiles from "@/components/studio/StudioRecordFiles";
import StudioDetail, { Value as DetailValue } from "@/components/studio/StudioDetail";
import StudioBlockState from "@/components/studio/StudioBlockState";
import DeleteRecordButton from "@/components/studio/DeleteRecordButton";
import StudioFormDialog from "@/components/studio/StudioFormDialog";
import StudioSheet from "@/components/studio/StudioSheet";
import Button from "@/components/ui/Button";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type Row, type StudioDataDoor, moreLine, rowsMeta, sourceKey } from "@/lib/studio/dataDoor";
import { fileIds, labelOf, tableBlock } from "@/lib/studio/blocks";
import { editTitle, recordButtons } from "@/lib/studio/dialogModel";
import { computedKeys } from "@/lib/studio/inlineEdit";
import { titleFieldOf, titleSlot, withheldWord } from "@/lib/studio/fieldLevel";
import { type MemberCan, hiddenWords, hidesRecords, maySet, mayWrite } from "@/lib/studio/memberCan";
import { type RelationTargets, relationTargets } from "@/lib/studio/relationPick";
import { detailFields, fieldSpecs, formFields, recordName, tableFields } from "@/lib/studio/packagePreview";
import {
  type RelatedList, activityReads, activityShown, fileCount, fileFields, linkedDoor, recordFacts, linesFields, newButtonState, pickRecordTab, recordTabs, relatedArgs, relatedLists,
} from "@/lib/studio/recordPageModel";
import { type DeclaredAction, type ObjectRow, verbMap } from "@/lib/studio/realDoor";
import { useCachedResource } from "@/lib/useCachedResource";

export interface StudioRecordProps {
  object: ObjectRow;
  objects: readonly ObjectRow[];
  /**
   * REL-R4c-3. The names of ALL the objects that the manifest declares (`PackageDetail.objectNames`).
   * A form of the record picks a bare `task`, `person` or `project` by name only with them.
   */
  declared?: readonly string[];
  recordId: string;
  door: StudioDataDoor;
  actions: readonly DeclaredAction[];
  /** The owner may write. A viewer writes only what `can` opens (J2a, SHARE-1f-2). */
  owner: boolean;
  can?: MemberCan;
  /** The wanted tab. An unknown tab shows the first one. */
  tab: string | null;
  onTab: (tab: string) => void;
  /** The start of the record link of a child row, or null. */
  recordBase: (object: string) => string | null;
  /** The title of the record, once it is read. */
  onTitle?: (title: string) => void;
  /** The record is gone (Delete, STU-AF6). The shell closes the record. */
  onDeleted?: () => void;
}

const NOTE = "text-xs text-muted-foreground";

/** One read of the record, shared by Details and Files (the same cache key). */
function useRecordRead(object: ObjectRow, recordId: string, door: StudioDataDoor, actions: readonly DeclaredAction[]) {
  const declared = verbMap(actions)[`object:${object.name}.get`] !== undefined;
  const source = { action: `object:${object.name}.get`, args: { id: recordId } };
  const read = useCachedResource<Row[]>(declared ? sourceKey(door, source) : null, () => door.read(source));
  return { declared, read, record: read.data?.[0], names: rowsMeta(read.data)?.names, stored: rowsMeta(read.data)?.files };
}

function Details({ object, recordId, door, actions, owner, can, onDeleted, targets, declared: objectNames }: Pick<StudioRecordProps, "object" | "recordId" | "door" | "actions" | "owner" | "can" | "onDeleted" | "declared"> & { targets: RelationTargets }) {
  const fields = useMemo(() => detailFields(fieldSpecs(object)), [object]);
  const [editing, setEditing] = useState(false);
  const buttons = recordButtons(object.name, actions, owner, can);
  const form = useMemo(() => formFields(fieldSpecs(object), computedKeys(object.rules)), [object]);
  const { declared, read, record, names } = useRecordRead(object, recordId, door, actions);
  if (!declared) {
    return <p role="status" className={NOTE}>This app does not declare a read of one {object.label ?? object.name}, so it cannot open one.</p>;
  }
  if (record) {
    return (
      <div className="space-y-3">
        {buttons.edit || buttons.remove ? (
          <div className="flex flex-wrap items-center gap-2" data-record-actions>
            {buttons.edit ? (
              <Button variant="secondary" size="sm" icon="Pencil" onClick={() => setEditing(true)}>Edit</Button>
            ) : null}
            {buttons.remove ? (
              <DeleteRecordButton door={door} object={object.name} id={recordId}
                title={recordName(fields, record, names)} onDeleted={onDeleted} />
            ) : null}
          </div>
        ) : null}
        <StudioDetail fields={fields} record={record} names={names} />
        {buttons.edit ? (
          <StudioFormDialog open={editing} onClose={() => setEditing(false)} title={editTitle(object)}
            fields={form} door={door} action={`object:${object.name}.update`} initial={record} names={names} targets={targets} declared={objectNames}
            extraArgs={{ id: recordId }} submitLabel="Save changes" savedMessage="Changes saved" />
        ) : null}
      </div>
    );
  }
  if (read.error) {
    // A record that is gone, or that the viewer may not read, says so in plain words.
    return /gone|not found/i.test(read.error)
      ? <StudioBlockState loading={false} error={null} forbidden={false} missing rows={0} filtersActive={false}
        noun={(object.label ?? object.name).toLowerCase()} />
      : <RecordsStatus loading={false} error={read.error} onRetry={read.refresh} />;
  }
  return <RecordsStatus loading error={null} onRetry={read.refresh} />;
}

/** SHARE-1g-2. A related table or a sheet of lines of an object that the member does not see. It makes no read, so it draws no 0. */
function HiddenList({ title, words }: { title: string; words: string }) {
  return (
    <section aria-label={title} className="space-y-2" data-hidden-records>
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      <p role="status" className={NOTE}>{words}</p>
    </section>
  );
}

function RelatedTable({ list, recordId, door, actions, owner, can, recordBase, child, targets, declared }: {
  targets: RelationTargets;
  declared?: readonly string[];
  list: RelatedList; recordId: string; door: StudioDataDoor; actions: readonly DeclaredAction[];
  owner: boolean; can?: MemberCan; recordBase: (object: string) => string | null; child: ObjectRow | undefined;
}) {
  const [adding, setAdding] = useState(false);
  const verbs = verbMap(actions);
  const listAction = `object:${list.object}.list`;
  const createAction = `object:${list.object}.create`;
  const canList = verbs[listAction] !== undefined;
  const canCreate = verbs[createAction] !== undefined;
  // The dialog fills the link (`linkedDoor`), so a member who may not set the link makes no child here.
  const newState = newButtonState(mayWrite({ owner, can }, list.object, "create") && maySet({ owner, can }, list.object, list.field), canCreate);
  const specs = useMemo(() => (child ? fieldSpecs(child) : []), [child]);
  const others = useMemo(() => specs.filter((f) => f.key !== list.field), [specs, list.field]);
  const source = useMemo(() => ({ action: listAction, args: relatedArgs(list, recordId) }), [listAction, list, recordId]);
  const base = recordBase(list.object);
  const node = useMemo(
    // No title on the table: the heading above it names it.
    () => tableBlock(tableFields(others), source, undefined, { openBase: base ?? undefined }),
    [others, source, base]);
  const formDoor = useMemo(() => linkedDoor(door, list.field, recordId), [door, list.field, recordId]);
  const form = useMemo(() => formFields(others, computedKeys(child?.rules)), [others, child]);
  const rows = useCachedResource<Row[]>(canList ? sourceKey(door, source) : null, () => door.read(source));
  const more = moreLine(rows.data);
  return (
    <section aria-label={list.title} className="space-y-2" data-related={list.object}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">{list.title}</h3>
        {newState !== "hidden" ? (
          <Button variant="secondary" size="sm" icon="Plus" aria-haspopup="dialog"
            disabled={!canCreate}
            onClick={() => setAdding(true)}>
            New
          </Button>
        ) : null}
      </div>
      {newState === "off" ? (
        <p role="status" className={NOTE}>This app does not declare a create action for {list.objectLabel}, so New is off.</p>
      ) : null}
      {canCreate && newState === "on" ? (
        // The same dialog as "New" on a page, with the link filled by `linkedDoor` (STU-AF6).
        <StudioFormDialog open={adding} onClose={() => setAdding(false)} title={`New ${list.objectLabel}`}
          fields={form} door={formDoor} action={createAction} targets={targets} declared={declared} submitLabel="Add record" savedMessage="Record added" />
      ) : null}
      {canList ? <GenerativeUINode spec={node} /> : (
        <p role="status" className={NOTE}>This app does not declare a list of {list.objectLabel}, so it cannot show them.</p>
      )}
      {more ? <p role="status" className={NOTE}>{more}</p> : null}
    </section>
  );
}

function Files({ object, recordId, door, actions }: Pick<StudioRecordProps, "object" | "recordId" | "door" | "actions">) {
  const { declared, read, record, stored } = useRecordRead(object, recordId, door, actions);
  const specs = useMemo(() => fieldSpecs(object), [object]);
  if (!record) {
    return read.error
      ? <RecordsStatus loading={false} error={read.error} onRetry={read.refresh} />
      : declared ? <RecordsStatus loading error={null} onRetry={read.refresh} />
        : <p role="status" className={NOTE}>This app does not declare a read of one {object.label ?? object.name}, so it cannot open one.</p>;
  }
  const files = fileFields(object).flatMap((f) => specs.filter((s) => s.key === f.key));
  return (
    <ul className="space-y-2" aria-label="Files">
      {files.map((f) => {
        const raw = record[f.key];
        return (
          <li key={f.key} data-field={f.key} className="rounded-lg border border-border bg-card px-3 py-2">
            <p className="text-xs font-medium text-muted-foreground">{labelOf(f)}</p>
            {fileIds(raw).length ? <StudioRecordFiles door={door} object={object.name} record={recordId.toLowerCase()} field={f.key} label={labelOf(f)} value={raw} files={stored} /> : <p className={`mt-1 ${NOTE}`}>{withheldWord(f, raw) ?? "No file yet"}</p>}
          </li>
        );
      })}
    </ul>
  );
}

export default function StudioRecord({ object, objects, declared, recordId, door, actions, owner, can, tab, onTab, recordBase, onTitle, onDeleted }: StudioRecordProps) {
  const reads = useMemo(() => {
    const found = activityReads(verbMap(actions), object.name, objects);
    // SHARE-1f-2: a comment sets `on` and `body`, so the box needs both.
    const note = found.notes;
    // SHARE-1g-2: with no read of the comments, the tab says nothing of them.
    if (note && hidesRecords({ owner, can }, note.object, objects)) return { ...found, notes: null };
    const may = !note || (["on", "body"].every((k) => maySet({ owner, can }, note.object, k)) && mayWrite({ owner, can }, note.object, "create"));
    return may || !note ? found : { ...found, notes: { ...note, create: false } };
  }, [actions, object.name, objects, owner, can]);
  const activityDeclared = activityShown(reads);
  const tabs = useMemo(() => recordTabs(object, objects, activityDeclared), [object, objects, activityDeclared]);
  const active = pickRecordTab(tabs, tab);
  const lists = useMemo(() => relatedLists(object.name, objects), [object.name, objects]);
  const sheets = useMemo(() => linesFields(object.name, objects), [object.name, objects]);
  const targets = useMemo(() => relationTargets(objects, actions, { owner, can }), [objects, actions, owner, can]);
  // The title of the record shows on every tab, so the shell reads the record, not only Details.
  const { record, names } = useRecordRead(object, recordId, door, actions);
  const title = record ? recordName(detailFields(fieldSpecs(object)), record, names) : null;
  useEffect(() => { if (title !== null) onTitle?.(title); }, [title, onTitle]);
  // The header facts (STU-LY-3): the few values a member needs first, on every tab, above the tabs.
  const facts = useMemo(() => {
    if (!record) return [];
    const specs = fieldSpecs(object);
    return recordFacts(detailFields(specs) as never, record, titleSlot(titleFieldOf(detailFields(specs))));
  }, [record, object]);
  const files = fileCount(fieldSpecs(object), record);
  return (
    <StudioDataContext.Provider value={door}>
      <div className="min-w-0 space-y-3" data-record={recordId} data-record-tab={active}>
        {/* The Details tab lists every field, so the header would repeat it there (capture finding, task 3316). */}
        {facts.length > 0 && active !== "details" ? (
          <dl aria-label="Key facts" data-record-facts className="flex flex-wrap gap-x-5 gap-y-2 rounded-lg border border-border bg-card px-3 py-2">
            {facts.map((f) => (
              <div key={f.key} className="min-w-0">
                <dt className="text-xs text-muted-foreground">{f.label}</dt>
                <dd className="text-sm text-foreground"><DetailValue field={f.field as never} value={f.value} names={names} /></dd>
              </div>
            ))}
          </dl>
        ) : null}
        {tabs.length > 1 ? (
          <Tabs variant="underline" activeTab={active} onTabChange={onTab}
            tabs={tabs.map((t) => ({ id: t.id, label: t.id === "files" && files > 0 ? `${t.title} (${files})` : t.title }))} />
        ) : null}
        {active === "details" ? <Details object={object} recordId={recordId} door={door} actions={actions} owner={owner} can={can} onDeleted={onDeleted} targets={targets} declared={declared} /> : null}
        {active === "lines" ? (
          <div className="space-y-5">
            {sheets.map((l) => {
              const child = objects.find((o) => o.name === l.child);
              return child && hidesRecords({ owner, can }, child.name, objects) ? <HiddenList key={l.key} title={l.label} words={hiddenWords({ owner, can }, child.name)} />
              : child ? (
                <StudioSheet key={l.key} parent={object} lines={l} child={child} recordId={recordId} door={door}
                  actions={actions} owner={owner} can={can} record={record} />
              ) : null;
            })}
          </div>
        ) : null}
        {active === "related" ? (
          lists.length ? (
            <div className="space-y-5">
              {lists.map((l) => (hidesRecords({ owner, can }, l.object, objects) ? <HiddenList key={`${l.object}.${l.field}`} title={l.title} words={hiddenWords({ owner, can }, l.object)} /> :
                <RelatedTable key={`${l.object}.${l.field}`} list={l} recordId={recordId} door={door} actions={actions}
                  owner={owner} can={can} recordBase={recordBase} child={objects.find((o) => o.name === l.object)} targets={targets} declared={declared} />
              ))}
            </div>
          ) : <p role="status" className={NOTE}>No other object of this app links to {object.label ?? object.name}.</p>
        ) : null}
        {active === "files" ? <Files object={object} recordId={recordId} door={door} actions={actions} /> : null}
        {active === "activity" ? <StudioActivity object={object} recordId={recordId} door={door} reads={reads} /> : null}
      </div>
    </StudioDataContext.Provider>
  );
}
