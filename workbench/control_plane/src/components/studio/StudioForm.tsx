"use client";

/**
 * The Form block (`ai_studio.md` §5.1, slice STU-D2a).
 *
 * One form from the 16 field types of §3.1. `FormView` draws it from props,
 * and `StudioForm` holds the state. A field checks on blur, with the same
 * rules as the server (`lib/studio/fieldCheck.ts`). A submit that fails the
 * check sets `aria-invalid` and `aria-describedby` on each bad control and
 * moves focus to the first. A submit that passes goes through `door.run`
 * once (`lib/studio/formModel.ts`). A refusal of the server shows under its
 * field. Controls are the house ones in `components/ui/`.
 *
 * STU-L4b-2: the kit of a custom screen exports this file too. The record picker comes from
 * `formPicker.ts`, which the kit build swaps. There a relation is read-only, and the form
 * submits itself, because the sandbox of the frame blocks a native submission. In the frame a
 * save goes through `cc.door.run` (STU-L1c): the parent asks the member on a card, and nothing
 * is saved before Approve. While the save waits, the form shows `WAITING_SENTENCE`, and a second
 * press sends nothing and clears nothing. The app form keeps its behaviour.
 */
import { type KeyboardEvent, type ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";

import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import Checkbox from "@/components/ui/Checkbox";
import { Input, Textarea } from "@/components/ui/Input";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import SelectButton from "@/components/ui/SelectButton";
import { accentForHue } from "@/lib/statusAccent";
import {
  FLAG_HUE, type Draft, type RelationNames, isLines, joinLinks, labelOf, manyUnsupported, quantityReading,
  linkText, relationText, splitLinks,
} from "@/lib/studio/blocks";
import { MAX_CODED_CHARS, MAX_QR_CHARS, ratingRange } from "@/lib/studio/fieldCheck";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
// The kit build of a custom screen swaps this module (`frameBuild.ts`, STU-L4b-2).
import {
  NATIVE_SUBMIT, RELATIONS_READ_ONLY, SAVE_WAITS_FOR_APPROVAL, noPickWords, pickTarget, pickerOf,
} from "@/components/studio/formPicker";
import StudioFileControl, { FormFiles, useFormFiles } from "@/components/studio/StudioFileControl";
import { WAITING_SENTENCE } from "@/lib/studio/doorWords";
import { STILL_UPLOADING, objectOfAction } from "@/lib/studio/formFile";
import { draftIds, idsDraft } from "@/lib/studio/relationDraft";
// Types only: the build erases them, so the frame bundle holds no part of the app picker.
import type { PickTarget, RelationTargets } from "@/lib/studio/relationPick";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { asOpened } from "@/lib/studio/memberCan";
import { HIDDEN_WORD, isWithheld } from "@/lib/studio/fieldLevel";
import {
  type Drafts, type LogicFormSpec, type LogicState, type StoredLinks, addRow, afterLogicSend, afterSend, blurProblem,
  checkForm, checkLogicForm, editInput, editRow, initialDrafts, initialLogicState, removeRow, rowFieldKey, sendArgs,
  sendRecord, shownFields, storedLinks,
} from "@/lib/studio/formModel";

type Parts = Record<string, string>;

/**
 * The line under the button: a saved note, or a refusal with no field. `waiting` is the line of a
 * save that waits for the member to approve a card (STU-L1c). Only the frame form sets it.
 */
export interface FormStatus {
  ok: boolean;
  text: string;
  waiting?: boolean;
}

/** STU-L1c. The line of a frame save that waits for the card of the member. It is not a save. */
const WAITING_STATUS: FormStatus = { ok: true, waiting: true, text: WAITING_SENTENCE };

interface ControlProps {
  field: FieldSpec;
  draft: Draft;
  id: string;
  /** Set when the field is bad: the id of the sentence under it. */
  errorId?: string;
  onChange: (d: Draft) => void;
  onBlur: () => void;
  /** The stored links of a relation field of an edit (REL-R2), and the names of the records. */
  links?: StoredLinks;
  names?: RelationNames;
  /** REL-R3. The door and the objects that a relation field picks from. */
  pick?: RelationPick;
  /** SHARE-2c-2. The server kept the stored value back. */
  withheld?: boolean;
}

/** REL-R3. What a relation field needs to pick a record by name: the door and the objects of the app. */
export interface RelationPick {
  door: StudioDataDoor;
  targets: RelationTargets;
  /**
   * REL-R4c-3. The names of ALL the objects that the manifest declares (`PackageDetail.objectNames`).
   * A bare `task`, `person` or `project` that it does not hold picks from Projects or People.
   * Absent: such a relation keeps its id box.
   */
  declared?: readonly string[];
}

/** REL-R3. The placeholder of the picker of a relation. */
export const PICK_PLACEHOLDER = "Search by name…";

/**
 * REL-R2. The hint of a field of many links that holds stored links. Only a target that no picker
 * serves shows it: `crm.product`, a held target, and a form with no `targets` or no declared names.
 */
export const MORE_LINKS_HINT = "To add a link, type the id of a record on its own line";

/** SHARE-2c-2. The hint of a control over a value that the server kept back. A blank control keeps that value. */
export const KEEP_HINT = "Hidden. Leave it empty to keep the value that the record holds";

/** REL-R2. The warning under an empty box that replaced a stored link. */
export const UNLINK_WARNING = "If you save with an empty box, the form removes the current link";

const HINTS: Partial<Record<FieldSpec["type"], string>> = {
  phone: "+ then 8 to 15 digits, as +919876543210",
  person: "The email address of a member, in lower case",
  relation: "The id of the linked record",
  file: "The id of an uploaded file",
  money: "An amount and a currency code, as 1999.50 INR",
  geo: "Latitude from -90 to 90, longitude from -180 to 180",
  richText: "Markdown: # heading, **bold**, - list. HTML tags are not allowed",
  duration: "Hours, minutes and seconds, as 1h 30m, 45m or 1:30:00",
  percent: "A percent with up to 2 decimals, as 12.5",
};

/** The hint under a field. A rating and a barcode state their own rule. */
function hintOf(f: FieldSpec): string | undefined {
  if (f.type === "rating") {
    const [lo, hi] = ratingRange(f);
    return `A whole number from ${lo} to ${hi}`;
  }
  if (f.type === "barcode") {
    return f.format === "ean13" ? "13 digits, the last one a check digit"
      : f.format === "code128" ? "Printable ASCII characters, up to 80"
      : `Any text, up to ${MAX_QR_CHARS.toLocaleString("en-US")} characters`;
  }
  if (f.type === "coded") return `A code of the system ${f.system ?? ""}, up to ${MAX_CODED_CHARS} characters`;
  return HINTS[f.type];
}

/**
 * REL-R2. A relation that holds stored links. The form names each one and never shows its id.
 * One value is the name as read-only text with "Change", which opens an empty input. The name
 * wraps, so a long name shows whole, and it looks like no input. Many values are
 * a list with a remove button each, and a box for new ids. "Keep the current link" undoes both.
 * Since REL-R4b-2 this control serves only a target that no picker serves: `crm.product`, a held
 * target, and a form that gets no `targets`. Such a new link is still typed as an id. A target of
 * this app and a CRM core target take `PickedControl`. Since REL-R4c-3 a bare `task`, `person` or
 * `project` that the app declares as no object takes it too, when the form gets the declared names.
 */
function LinkedControl({ field, draft, id, errorId, onChange, onBlur, links, names }: ControlProps & { links: StoredLinks }) {
  const bad = errorId ? { "aria-invalid": true as const, "aria-describedby": errorId } : {};
  const common = { id, onBlur, "aria-required": field.required || undefined, ...bad };
  const { kept, typed } = splitLinks(String(draft), links.known);
  // A button that changes the links takes itself off the screen, so the focus goes to the control.
  const [pressed, setPressed] = useState(0);
  useEffect(() => { if (pressed > 0) document.getElementById(id)?.focus(); }, [pressed, id]);
  const press = (next: string) => { onChange(next); setPressed((n) => n + 1); };
  const gone = links.stored.some((s) => !kept.includes(s));
  const label = labelOf(field);
  if (!field.many) {
    // "Change" opens an empty box, and a save of an empty box removes the link. Say so first.
    // A required field refuses the empty box, so it needs no warning.
    const unlinks = gone && kept.length === 0 && typed.trim() === "" && !field.required;
    const warnId = `${id}-unlink`;
    return (
      <div className="space-y-1.5">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {kept.length > 0 ? (
            <>
              <div key="linked" id={id} role="group" tabIndex={-1} onBlur={onBlur} data-linked-record=""
                aria-label={`${label}: ${relationText(field, kept[0], names)}`} aria-describedby={errorId}
                className="cc-link min-w-0 grow basis-0 break-words rounded-md bg-muted px-2 py-1.5 text-xs text-foreground">
                {relationText(field, kept[0], names)}
              </div>
              <Button type="button" variant="secondary" size="md" aria-label={`Change ${label}`}
                aria-describedby={id} onClick={() => press("")}>
                Change
              </Button>
            </>
          ) : (
            <>
              {/* On a phone the button drops below, so a typed id has the whole width. */}
              <Input {...common} key="typed" type="text" className="min-w-0 grow basis-80" value={typed}
                aria-describedby={[errorId, unlinks ? warnId : undefined].filter(Boolean).join(" ") || undefined}
                onChange={(e) => onChange(e.target.value)} />
              {gone ? (
                <Button type="button" variant="secondary" size="md" onClick={() => press(links.stored[0])}>
                  Keep the current link
                </Button>
              ) : null}
            </>
          )}
        </div>
        {unlinks ? (
          <p id={warnId} className={`text-xs ${accentForHue("amber").text}`}>{UNLINK_WARNING}</p>
        ) : null}
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      {kept.length > 0 ? (
        <ul aria-label={`Linked records of ${label}`} className="space-y-1">
          {kept.map((rid, i) => (
            <li key={rid} data-linked-record="" className="flex min-w-0 items-center justify-between gap-2">
              <span className="min-w-0 break-words text-xs text-foreground">{relationText(field, rid, names)}</span>
              <Button type="button" variant="ghost" size="icon-xs" icon="X"
                aria-label={`Remove link ${i + 1}, ${relationText(field, rid, names)}`}
                onClick={() => press(joinLinks(kept.filter((k) => k !== rid), typed))} />
            </li>
          ))}
        </ul>
      ) : null}
      <Textarea {...common} rows={2} value={typed} placeholder="One id on each line"
        onChange={(e) => onChange(joinLinks(kept, e.target.value))} />
      {gone ? (
        <Button type="button" variant="secondary" size="sm" onClick={() => press(joinLinks(links.stored, typed))}>
          Keep the current links
        </Button>
      ) : null}
    </div>
  );
}

/**
 * REL-R3. A relation that picks its record by name in the shared `SearchPicker`. No box asks for an
 * id. `pickerOf` gives the search: the door for an object of this app, the CRM list for a CRM core
 * target (REL-R4b-2), and Projects or People for a bare core name (REL-R4c-3). The control is the
 * same for each. It makes the picker once, so the picker of a project keeps the tree that it read.
 * One value: the name as text with "Change", which opens the picker. Many values: a list with a
 * remove button each, and the picker adds one. "Keep the current link" undoes a change.
 */
function PickedControl({ field, draft, id, errorId, onChange, onBlur, links, names, door, target }:
  ControlProps & { door: StudioDataDoor; target: PickTarget }) {
  const to = field.to as string;
  const source = useMemo(() => pickerOf(door, to, target), [door, to, target]);
  const ids = draftIds(String(draft));
  // The names of the records that the member picked here. A pick names its record at once.
  const [picked, setPicked] = useState<Record<string, string>>({});
  // A button that changes the links takes itself off the screen, so the focus goes to the control.
  const [pressed, setPressed] = useState(0);
  useEffect(() => { if (pressed > 0) document.getElementById(id)?.focus(); }, [pressed, id]);
  const press = (next: string) => { onChange(next); setPressed((n) => n + 1); };
  const stored = links?.stored ?? [];
  const gone = stored.some((s) => !ids.includes(s));
  const label = labelOf(field);
  const words = (rid: string) => picked[rid] ?? linkText(field, rid, names, "fields" in target ? target.fields : []);
  const choose = (hit: SearchHit | null) => {
    if (!hit) return;
    setPicked((p) => ({ ...p, [hit.id]: hit.name }));
    press(field.many ? idsDraft([...ids, hit.id]) : hit.id);
  };
  const picker = (describedBy?: string) => (
    <SearchPicker id={id} label={source.label} placeholder={PICK_PLACEHOLDER} searchEmpty searchKey={to}
      search={(q) => source.search(q, ids)} errorText={source.failed}
      value={null} onChange={choose} onBlur={onBlur} invalid={errorId !== undefined}
      describedBy={describedBy} required={field.required} />
  );
  if (!field.many) {
    // A save with no link removes the stored one. Say so first. A required field refuses it.
    const unlinks = gone && ids.length === 0 && !field.required;
    const warnId = `${id}-unlink`;
    return (
      <div className="space-y-1.5">
        {/* Above the box, so the open list of the picker never covers it. */}
        {unlinks ? (
          <p id={warnId} className={`text-xs ${accentForHue("amber").text}`}>{UNLINK_WARNING}</p>
        ) : null}
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {ids.length > 0 ? (
            <>
              <div key="linked" id={id} role="group" tabIndex={-1} onBlur={onBlur} data-linked-record=""
                aria-label={`${label}: ${words(ids[0])}`} aria-describedby={errorId}
                className="cc-link min-w-0 grow basis-0 break-words rounded-md bg-muted px-2 py-1.5 text-xs text-foreground">
                {words(ids[0])}
              </div>
              <Button type="button" variant="secondary" size="md" aria-label={`Change ${label}`}
                aria-describedby={id} onClick={() => press("")}>
                Change
              </Button>
            </>
          ) : (
            <>
              {/* On a phone the button drops below, so the box has the whole width. */}
              <div key="pick" className="min-w-0 grow basis-80">
                {picker([errorId, unlinks ? warnId : undefined].filter(Boolean).join(" ") || undefined)}
              </div>
              {gone ? (
                <Button type="button" variant="secondary" size="md" onClick={() => press(stored[0])}>
                  Keep the current link
                </Button>
              ) : null}
            </>
          )}
        </div>
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      {ids.length > 0 ? (
        <ul aria-label={`Linked records of ${label}`} className="space-y-1">
          {ids.map((rid, i) => (
            <li key={rid} data-linked-record="" className="flex min-w-0 items-center justify-between gap-2">
              <span className="min-w-0 break-words text-xs text-foreground">{words(rid)}</span>
              <Button type="button" variant="ghost" size="icon-xs" icon="X"
                aria-label={`Remove link ${i + 1}, ${words(rid)}`}
                onClick={() => press(idsDraft(ids.filter((k) => k !== rid)))} />
            </li>
          ))}
        </ul>
      ) : null}
      {picker(errorId)}
      {gone ? (
        <Button type="button" variant="secondary" size="sm" onClick={() => press(idsDraft([...stored, ...ids]))}>
          Keep the current links
        </Button>
      ) : null}
    </div>
  );
}

/**
 * STU-L4b-2. A relation in the frame of a custom screen. No picker works there, and nobody
 * types an id. So the form shows the name of each stored link as text, with no input and no
 * button. A field with no stored link shows a dash. The element takes the focus, so a submit
 * that fails on this field still moves there.
 *
 * It shows the draft, because the draft is what a save sends. A new `initial` does not change
 * the draft, so the stored links of `initial` can differ from it. A name shows only when `names`
 * holds the same id (`relationText`). Fence: `kitFormPicker.test.ts`.
 */
function ReadOnlyRelation({ field, draft, id, errorId, onBlur, names, withheld }: ControlProps) {
  const ids = draftIds(String(draft ?? ""));
  const words = ids.map((rid) => relationText(field, rid, names)).join(", ") || (withheld ? HIDDEN_WORD : "—");
  return (
    <div id={id} role="group" tabIndex={-1} onBlur={onBlur} data-linked-record="" data-read-only=""
      aria-label={`${labelOf(field)}: ${words}`} aria-describedby={errorId}
      className="cc-link min-w-0 break-words rounded-md bg-muted px-2 py-1.5 text-xs text-foreground">
      {words}
    </div>
  );
}

/**
 * SHARE-1i (task 6851). A relation of a member who cannot pick from its object. A stored link shows as text, and no
 * button changes it. With no link, `words` says why there is nothing to pick. No box asks for the id of a record.
 */
function HiddenRelation({ words, ...props }: ControlProps & { words: string }) {
  if (props.withheld || draftIds(String(props.draft ?? "")).length > 0) return <ReadOnlyRelation {...props} />;
  return <p id={props.id} tabIndex={-1} data-no-pick="" className="cc-link break-words rounded-md text-xs text-muted-foreground">{words}</p>;
}

function Control(props: ControlProps) {
  const { field, draft, id, errorId, onChange, onBlur, links, pick } = props;
  const files = useFormFiles();
  if (field.type === "file" && files) return <StudioFileControl field={field} draft={draft} id={id} errorId={errorId} files={files} stored={props.names} onChange={onChange} />;
  if (RELATIONS_READ_ONLY && field.type === "relation") return <ReadOnlyRelation {...props} />;
  const target = pick ? pickTarget(field, pick.targets, pick.declared) : null;
  const noPick = noPickWords(target);
  if (noPick) return <HiddenRelation {...props} words={noPick} />;
  if (pick && target) return <PickedControl {...props} door={pick.door} target={target} />;
  const bad = errorId ? { "aria-invalid": true as const, "aria-describedby": errorId } : {};
  const common = { id, onBlur, "aria-required": field.required || undefined, ...bad };
  if (field.type === "relation" && links) return <LinkedControl {...props} links={links} />;
  if (manyUnsupported(field)) {
    return <p className="text-xs text-muted-foreground">This list of values has no editor yet.</p>;
  }
  if (isLines(field)) {
    return (
      <Textarea {...common} rows={3} value={String(draft)} placeholder="One value on each line"
        onChange={(e) => onChange(e.target.value)} />
    );
  }
  switch (field.type) {
    case "longText":
      return <Textarea {...common} rows={4} value={String(draft)} onChange={(e) => onChange(e.target.value)} />;
    case "checkbox":
      return (
        <span className="inline-flex size-6 items-center justify-center">
          <Checkbox id={id} onBlur={onBlur} aria-required={field.required || undefined} {...bad}
            checked={draft === true} onChange={(e) => onChange(e.target.checked)} />
        </span>
      );
    case "select":
      return (
        <SelectButton id={id} label={labelOf(field)} value={String(draft)} prompt="Choose one"
          widthClass="w-full" invalid={errorId !== undefined} describedBy={errorId}
          options={[
            ...(field.required ? [] : [{ value: "", label: "No choice" }]),
            ...(field.options ?? []).map((o) => ({ value: o, label: o })),
          ]}
          onChange={onChange} />
      );
    case "multiSelect": {
      const picked = Array.isArray(draft) ? draft : [];
      return (
        <div role="group" aria-label={labelOf(field)} aria-required={field.required || undefined}
          {...bad} className="flex flex-wrap gap-x-4 gap-y-1.5">
          {(field.options ?? []).map((o, i) => (
            <label key={o} className="inline-flex min-h-6 items-center gap-1.5 text-xs text-foreground">
              <Checkbox id={i === 0 ? id : undefined} onBlur={onBlur} checked={picked.includes(o)}
                aria-invalid={errorId ? true : undefined}
                onChange={(e) => onChange(e.target.checked ? [...picked, o] : picked.filter((x) => x !== o))} />
              {o}
            </label>
          ))}
        </div>
      );
    }
    case "money": {
      const p = (draft ?? {}) as Parts;
      return (
        <div className="flex gap-2">
          <Input {...common} inputMode="decimal" value={p.amount ?? ""} placeholder="0.00"
            aria-label={`${labelOf(field)} amount`} className="min-w-0 flex-1"
            onChange={(e) => onChange({ ...p, amount: e.target.value })} />
          <Input onBlur={onBlur} {...bad} value={p.currency ?? ""} maxLength={3} className="w-16 uppercase"
            aria-label={`${labelOf(field)} currency`}
            onChange={(e) => onChange({ ...p, currency: e.target.value })} />
        </div>
      );
    }
    case "richText":
      return <Textarea {...common} rows={5} value={String(draft)} onChange={(e) => onChange(e.target.value)} />;
    case "rating":
    case "percent":
      return (
        <Input {...common} inputMode={field.type === "percent" ? "decimal" : "numeric"} value={String(draft)}
          className={field.type === "rating" ? "w-24" : "w-32"} onChange={(e) => onChange(e.target.value)} />
      );
    case "duration":
      return (
        <Input {...common} value={String(draft)} placeholder="1h 30m" className="w-40"
          onChange={(e) => onChange(e.target.value)} />
      );
    case "barcode":
      return (
        <Input {...common} inputMode={field.format === "ean13" ? "numeric" : undefined} value={String(draft)}
          className="font-mono" onChange={(e) => onChange(e.target.value)} />
      );
    case "coded":
      return <Input {...common} value={String(draft)} className="font-mono" onChange={(e) => onChange(e.target.value)} />;
    case "quantity": {
      const p = (draft ?? {}) as Parts;
      return (
        <div className="flex gap-2">
          <Input {...common} inputMode="decimal" value={p.value ?? ""} placeholder="0"
            aria-label={`${labelOf(field)} value`} className="min-w-0 flex-1"
            onChange={(e) => onChange({ ...p, value: e.target.value })} />
          <SelectButton label={`${labelOf(field)} unit`} value={p.unit ?? ""} prompt="Unit"
            widthClass="w-24" invalid={errorId !== undefined}
            options={(field.units ?? []).map((u) => ({ value: u, label: u }))}
            onChange={(unit) => onChange({ ...p, unit })} />
        </div>
      );
    }
    case "geo": {
      const p = (draft ?? {}) as Parts;
      return (
        <div className="flex gap-2">
          <Input {...common} inputMode="decimal" value={p.lat ?? ""} placeholder="Latitude"
            aria-label={`${labelOf(field)} latitude`} className="min-w-0 flex-1"
            onChange={(e) => onChange({ ...p, lat: e.target.value })} />
          <Input onBlur={onBlur} {...bad} inputMode="decimal" value={p.lng ?? ""} placeholder="Longitude"
            aria-label={`${labelOf(field)} longitude`} className="min-w-0 flex-1"
            onChange={(e) => onChange({ ...p, lng: e.target.value })} />
        </div>
      );
    }
    default: {
      const type = {
        number: "text", date: "date", datetime: "datetime-local", email: "email", url: "url", phone: "tel",
      }[field.type as string] ?? "text";
      return (
        <Input {...common} type={type} inputMode={field.type === "number" ? "decimal" : undefined}
          value={String(draft)} onChange={(e) => onChange(e.target.value)} />
      );
    }
  }
}

export interface FormViewProps {
  fields: readonly FieldSpec[];
  drafts: Drafts;
  errors: Record<string, string>;
  /** Makes the control ids. Two forms on one page need two. */
  formId: string;
  title?: string;
  submitLabel?: string;
  submitting?: boolean;
  /** The line under the button: a saved note, or a refusal with no field. */
  status?: FormStatus | null;
  /**
   * WFC-4a-2b-1. A control beside the label of each field, such as the remove
   * button of a field that a workflow step changes. Absent: the label stands
   * alone, and the markup is the same as before.
   */
  fieldAction?: (field: FieldSpec) => ReactNode;
  /**
   * BRAIN-5d-2. What stands in the place of the control and its hint, such as the words of a value that a
   * workflow step takes from a record. The node carries *id*, so the label names it. Null, or absent: the control.
   */
  fieldValue?: (field: FieldSpec, id: string, errorId?: string) => ReactNode;
  /** REL-R2. The stored relation links of an edit, by field key, and the names of the records. */
  links?: Readonly<Record<string, StoredLinks>>;
  names?: RelationNames;
  /** REL-R3. The door and the objects that a relation field picks from. Absent: no field picks. */
  pick?: RelationPick;
  /** SHARE-2c-2. The fields of an edit whose stored value the server kept back. */
  withheld?: ReadonlySet<string>;
  /** SHARE-1f-2. One muted line over the button, such as the fields that the role of the member does not set. */
  note?: string;
  /** SHARE-1i. Why no save of this form can work. It stands over the fields, and the button is off. */
  blocked?: string;
  onDraft: (key: string, d: Draft) => void;
  onBlur: (key: string) => void;
  onSubmit: () => void;
}

export const controlId = (formId: string, key: string): string => `${formId}-${key}`;
export const errorIdOf = (formId: string, key: string): string => `${formId}-${key}-err`;

/**
 * STU-C24a. The live flag of a quantity draft, as a line of words under the input. The
 * colour comes from `statusAccent` and the word is always there. It is advice, not a diagnosis.
 */
function QuantityFlagLine({ field, draft }: { field: FieldSpec; draft: Draft }) {
  if (field.type !== "quantity" || field.many) return null;
  const q = quantityReading(field, draft);
  const hue = q ? FLAG_HUE[q.flag] : undefined;
  const shown = q && q.word && hue ? { q, hue } : null;
  // The live region always exists, and only its text changes: a region that appears with
  // its text is announced unreliably. It is empty (and hidden) when no flag shows.
  return (
    <p role="status" aria-live="polite" data-flag={shown?.q.flag}
      className={`text-xs empty:hidden ${shown ? accentForHue(shown.hue).text : ""}`}>
      {shown ? `Flag: ${shown.q.word}` : null}
    </p>
  );
}

interface FieldRowProps {
  field: FieldSpec;
  draft: Draft;
  /** The id of the control. */
  id: string;
  /** The id of the error sentence under the control. */
  errId: string;
  message?: string;
  fieldAction?: (field: FieldSpec) => ReactNode;
  fieldValue?: (field: FieldSpec, id: string, errorId?: string) => ReactNode;
  linked?: StoredLinks;
  names?: RelationNames;
  pick?: RelationPick;
  withheld?: boolean;
  onDraft: (d: Draft) => void;
  onBlur: () => void;
}

/** One field of a form: its label, its control, its hint and its error. Both forms draw it. */
function FieldRow({ field: f, draft, id, errId, message, fieldAction, fieldValue, linked, names, pick, withheld, onDraft, onBlur }: FieldRowProps) {
  const errorId = message ? errId : undefined;
  const value = fieldValue?.(f, id, errorId) ?? null;
  // The control of a file states its own line.
  const takesFile = useFormFiles() !== null && f.type === "file";
  // A picked relation names its records and needs no hint (REL-R3, REL-R4b-2, REL-R4c-3). A named
  // link has no id to type. A field of many links that no picker serves says how to add one.
  // A read-only relation (STU-L4b-2) has no box, so it takes no hint about an id.
  // So does a relation that the member cannot pick (SHARE-1i): its control says the one sentence.
  const noPick = f.type === "relation" && !!pick && noPickWords(pickTarget(f, pick.targets, pick.declared)) !== null;
  const hint = withheld && !noPick && !(RELATIONS_READ_ONLY && f.type === "relation") ? KEEP_HINT : (RELATIONS_READ_ONLY && f.type === "relation") || (pick && pickTarget(f, pick.targets, pick.declared))
    ? undefined : !linked ? hintOf(f) : f.many ? MORE_LINKS_HINT
    : splitLinks(String(draft), linked.known).kept.length > 0 ? undefined : hintOf(f);
  const label = (
    <label htmlFor={id} className="block text-xs font-medium text-foreground">
      {labelOf(f)}
      {f.required && !withheld && <span className="font-normal text-muted-foreground"> (required)</span>}
    </label>
  );
  return (
    <div className="space-y-1" data-field={f.key} data-type={f.type}>
      {fieldAction ? (
        <div className="flex min-w-0 items-center justify-between gap-2">
          {label}
          {fieldAction(f)}
        </div>
      ) : label}
      {value ?? <Control field={withheld ? { ...f, required: false } : f} draft={draft} id={id} errorId={errorId} links={linked} names={names} pick={pick} withheld={withheld}
        onChange={onDraft} onBlur={onBlur} />}
      {hint && !message && !value && !takesFile && <p className="text-xs text-muted-foreground">{hint}</p>}
      <QuantityFlagLine field={f} draft={draft} />
      {message && (
        <p id={errorId} role="alert" className="text-xs text-destructive">{message}</p>
      )}
    </div>
  );
}

/**
 * The submit events of a `<form>`. With no native submit (STU-L4b-2), Enter in a box of the form
 * submits, as the browser does it. A box in a portal, such as the search of a select, is not in
 * the form element, so its Enter stays its own. The Enter that commits an IME text submits
 * nothing: `isComposing`, or the key code 229 on a browser that does not set it (`recordNav.ts`).
 */
function formEvents(onSubmit: () => void) {
  return {
    onSubmit: (e: { preventDefault: () => void }) => { e.preventDefault(); onSubmit(); },
    onKeyDown: NATIVE_SUBMIT ? undefined : (e: KeyboardEvent<HTMLFormElement>) => {
      if (e.key !== "Enter" || e.defaultPrevented || e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
      const box = e.target;
      if (!(box instanceof HTMLInputElement) || !e.currentTarget.contains(box)) return;
      e.preventDefault();
      onSubmit();
    },
  };
}

/**
 * STU-L4b-2. The fields of a form in the frame of a custom screen. While a save waits for the card
 * of the member (up to 300 s), `locked` disables each control in it: the boxes, the selects, the
 * ticks and the line buttons. The answer of the card writes back the drafts of the press, so an
 * edit in that time would be lost or not saved. The app form has no wait, so it draws no fieldset
 * and its markup does not change. Fence: `kitFormPicker.test.ts` and `e2e/studio-kit-frame.spec.ts`.
 */
function FieldsLock({ locked, children }: { locked: boolean; children: ReactNode }) {
  if (!SAVE_WAITS_FOR_APPROVAL) return <>{children}</>;
  return (
    <fieldset disabled={locked} aria-busy={locked || undefined} data-fields-lock=""
      className="m-0 min-w-0 space-y-3 border-0 p-0">
      {children}
    </fieldset>
  );
}

/** The submit button and the line beside it. Both forms draw it. */
function SubmitRow({ submitLabel, submitting, status, disabled = false, onSubmit }: {
  submitLabel: string; submitting: boolean; disabled?: boolean; status?: FormStatus | null; onSubmit: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button type={NATIVE_SUBMIT ? "submit" : "button"} onClick={NATIVE_SUBMIT ? undefined : onSubmit}
        variant="primary" size="md" loading={submitting} disabled={disabled || undefined}>{submitLabel}</Button>
      {status && (
        <span role={status.ok ? "status" : "alert"}
          className={`text-xs ${status.waiting ? "text-muted-foreground" : status.ok ? "text-success" : "text-destructive"}`}>
          {status.text}
        </span>
      )}
    </div>
  );
}

/** The form, drawn from props. No state, so a test can draw each case. */
export function FormView({
  fields, drafts, errors, formId, title, submitLabel = "Save", submitting = false, status, fieldAction, fieldValue,
  links, names, pick, withheld, note, blocked, onDraft, onBlur, onSubmit,
}: FormViewProps) {
  return (
    <form noValidate aria-label={title ?? "Record form"} className="space-y-3" {...formEvents(onSubmit)}>
      {title && <h2 className="text-sm font-semibold text-foreground">{title}</h2>}
      {blocked ? <p role="status" className="break-words text-sm text-destructive" data-form-blocked="">{blocked}</p> : null}
      <FieldsLock locked={submitting}>
        {fields.map((f) => (
          <FieldRow key={f.key} field={f} draft={drafts[f.key]} id={controlId(formId, f.key)}
            errId={errorIdOf(formId, f.key)} message={errors[f.key]} fieldAction={fieldAction} fieldValue={fieldValue}
            linked={f.type === "relation" ? links?.[f.key] : undefined} names={names} pick={pick} withheld={withheld?.has(f.key)}
            onDraft={(d) => onDraft(f.key, d)} onBlur={() => onBlur(f.key)} />
        ))}
      </FieldsLock>
      {note ? <p className="text-xs text-muted-foreground" data-form-note="">{note}</p> : null}
      <SubmitRow submitLabel={submitLabel} submitting={submitting} status={status} disabled={!!blocked} onSubmit={onSubmit} />
    </form>
  );
}

export interface StudioFormProps {
  fields: readonly FieldSpec[];
  door: StudioDataDoor;
  /** The typed action that saves: `object:<name>.create` or `.update`. */
  action: string;
  /** Task 6781. The object that the form writes, for an `action` that is a declared id. A typed action names its own. */
  object?: string;
  /** The stored record of an edit. Omit it for a new record. */
  initial?: Record<string, unknown>;
  /** Sent with the record, as `{ id }` for an update. */
  extraArgs?: Record<string, unknown>;
  /**
   * STU-E3-2a. The id of the form view that draws this form. The submit sends it, so the gateway can
   * check the call against the view. A dialog has no view, so it passes none.
   */
  view?: string;
  title?: string;
  submitLabel?: string;
  /** The names of the linked records of the stored record (REL-R2). */
  names?: RelationNames;
  /**
   * REL-R3. The objects of the app, by name, that a relation field picks from through `door`.
   * Absent: a relation keeps the plain control.
   */
  targets?: RelationTargets;
  /**
   * REL-R4c-3. The names of ALL the objects that the manifest declares. With `targets`, a bare
   * `task`, `person` or `project` that it does not hold picks from Projects or People. Absent: such
   * a relation keeps its id box.
   */
  declared?: readonly string[];
  /** The toast sentence after a save that worked. */
  savedMessage?: string;
  /** Called after the door says ok. */
  onSaved?: () => void;
}

export function StudioForm({
  fields: now, door, action, object: written, initial, extraArgs, view, title, submitLabel, names, targets, declared, savedMessage = "Saved",
  onSaved,
}: StudioFormProps) {
  const toast = useToast();
  const formId = useId().replace(/:/g, "");
  // SHARE-1f-2: a field that was closed or hidden at the open stays so, also when a later read widens the role.
  const [atOpen, setAtOpen] = useState({ action, fields: now });
  if (atOpen.action !== action) setAtOpen({ action, fields: now });
  const all = useMemo(() => asOpened(now, atOpen.fields), [now, atOpen]);
  // A field that no write of the member sets has no control here, and no save holds it.
  const fields = useMemo(() => all.filter((f) => !f.closed), [all]);
  const locked = useMemo(() => new Set(all.filter((f) => f.closed).map((f) => f.key)), [all]);
  const [opened] = useState(initial);
  // SHARE-2c-2: what the member last saw or saved. "Touched" compares with it (`leaveOut`), so a second save counts too.
  // An update names its record in `extraArgs.id`. Without one, `initial` holds the prefilled values of a new record.
  const create = action.endsWith(".create") || extraArgs?.id === undefined;
  const [drafts, setDrafts] = useState<Drafts>(() => initialDrafts(all, initial, create));
  const [base, setBase] = useState(create ? undefined : initial);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<FormStatus | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // The ref blocks a second press before the state commits (M3).
  const busy = useRef(false);
  // The key to focus once the errors are on screen.
  const [focusKey, setFocusKey] = useState<string | null>(null);
  // Task 6781: a file field sends its file through the door, for the object that this form writes.
  const [pending] = useState(() => new Set<string>());
  const object = written ?? objectOfAction(action);
  const files = useMemo(() => (object ? { door, object, pending, saving: submitting } : null), [door, object, pending, submitting]);

  useEffect(() => {
    if (!focusKey) return;
    document.getElementById(controlId(formId, focusKey))?.focus();
    setFocusKey(null);
  }, [focusKey, formId]);

  const setError = (key: string, message: string | null) =>
    setErrors((prev) => {
      const next = { ...prev };
      if (message) next[key] = message;
      else delete next[key];
      return next;
    });

  // SHARE-1i: a required link that the member cannot pick. The check of `submit` refuses it, so Enter sends nothing too.
  // The field itself says why, so the line at the top names the field only.
  const stuck = fields.flatMap((f) => {
    const words = f.type === "relation" && targets ? noPickWords(pickTarget(f, targets, declared)) : null;
    return words && blurProblem(all, drafts, f.key, initial, { opened: base, create, locked }) ? [`${labelOf(f)} is required.`] : [];
  });
  const blocked = stuck.length > 0 ? `You cannot save this form now. ${stuck.join(" ")}` : undefined;

  const submit = async () => {
    // STU-L1c. In the frame a save can wait 300 s for the card of the member. A second Enter or
    // click in that time sends nothing, and it keeps the errors, the waiting line and the busy
    // button. `sendRecord` would only answer `busy`, after this code had cleared them.
    if (SAVE_WAITS_FOR_APPROVAL && busy.current) return;
    if (pending.size > 0) {
      setStatus({ ok: false, text: STILL_UPLOADING });
      return;
    }
    const check = checkForm(all, drafts, initial, { opened: base, create, locked });
    if (!check.ok) {
      setErrors(check.errors);
      setStatus(null);
      setFocusKey(check.first);
      return;
    }
    setErrors({});
    setStatus(SAVE_WAITS_FOR_APPROVAL ? WAITING_STATUS : null);
    setSubmitting(true);
    const out = await sendRecord(door, action, check.value, busy, extraArgs, view ? { view } : undefined);
    setSubmitting(false);
    if (out.kind === "busy") return;
    if (out.ok) setBase((prev) => prev && { ...prev, ...check.value });
    const next = afterSend(fields, drafts, out, { savedMessage, reset: initial === undefined });
    setDrafts(next.drafts);
    setErrors(next.errors);
    setStatus(next.status);
    setFocusKey(next.focus);
    if (next.toast) {
      toast.show({ variant: "success", title: next.toast });
      onSaved?.();
    }
  };

  return (
    <FormFiles.Provider value={files}>
    <FormView fields={fields} drafts={drafts} errors={errors} formId={formId} title={title}
      note={locked.size ? `Your role cannot change these fields: ${all.filter((f) => f.closed).map(labelOf).join(", ")}.` : undefined}
      submitLabel={submitLabel} submitting={submitting} status={status} blocked={blocked}
      links={storedLinks(fields, initial, opened)} names={names} pick={targets ? { door, targets, declared } : undefined}
      withheld={base ? new Set(fields.filter((f) => isWithheld(f, base[f.key])).map((f) => f.key)) : undefined}
      onDraft={(key, d) => {
        // STU-L4b-2. The fields are locked while a frame save waits. A control that the lock
        // missed still changes nothing, so the screen never shows an edit that the save drops.
        if (SAVE_WAITS_FOR_APPROVAL && busy.current) return;
        setDrafts((prev) => ({ ...prev, [key]: d }));
        // A field that shows an error checks again as the member fixes it.
        if (errors[key]) setError(key, blurProblem(all, { ...drafts, [key]: d }, key, initial, { opened: base, create, locked }));
      }}
      onBlur={(key) => setError(key, blurProblem(all, drafts, key, initial, { opened: base, create, locked }))}
      onSubmit={() => { void submit(); }} />
    </FormFiles.Provider>
  );
}

export interface LogicFormViewProps {
  spec: LogicFormSpec;
  state: LogicState;
  errors: Record<string, string>;
  formId: string;
  title?: string;
  submitLabel?: string;
  submitting?: boolean;
  status?: { ok: boolean; text: string } | null;
  pick?: RelationPick;
  onInput: (key: string, d: Draft) => void;
  onRow: (index: number, key: string, d: Draft) => void;
  onBlur: (key: string) => void;
  onRowBlur: (index: number, key: string) => void;
  onAddRow: () => void;
  onRemoveRow: (index: number) => void;
  onSubmit: () => void;
}

/**
 * STU task 4848. The form of a logic action, drawn from props: its own inputs, then its lines
 * group, one bordered block for each row. An input with a `when` shows only while its select
 * holds a listed value. "Add line" stops at the cap of the group, and the last row stays.
 */
export function LogicFormView({
  spec, state, errors, formId, title, submitLabel = "Submit", submitting = false, status, pick,
  onInput, onRow, onBlur, onRowBlur, onAddRow, onRemoveRow, onSubmit,
}: LogicFormViewProps) {
  const lines = spec.lines;
  return (
    <form noValidate aria-label={title ?? "Form"} className="space-y-3" {...formEvents(onSubmit)}>
      {title && <h2 className="text-sm font-semibold text-foreground">{title}</h2>}
      <FieldsLock locked={submitting}>
        {shownFields(spec, state.drafts, state.drafts).map((f) => (
          <FieldRow key={f.key} field={f} draft={state.drafts[f.key]} id={controlId(formId, f.key)}
            errId={errorIdOf(formId, f.key)} message={errors[f.key]} pick={pick}
            onDraft={(d) => onInput(f.key, d)} onBlur={() => onBlur(f.key)} />
        ))}
        {lines ? (
          <fieldset className="min-w-0 space-y-2" data-lines={lines.key}>
            <legend className="text-xs font-medium text-foreground">{lines.label}</legend>
            {state.rows.map((row, i) => (
              <div key={row.id} role="group" aria-label={`${lines.label}, line ${i + 1}`} data-line={i}
                className="min-w-0 space-y-3 rounded-md border border-border p-3">
                <div className="flex min-w-0 items-center justify-between gap-2">
                  <span className="text-xs text-muted-foreground">Line {i + 1}</span>
                  {state.rows.length > 1 ? (
                    <Button type="button" variant="ghost" size="icon-xs" icon="X"
                      aria-label={`Remove line ${i + 1}`} onClick={() => onRemoveRow(i)} />
                  ) : null}
                </div>
                {shownFields(lines, row.drafts, state.drafts).map((f) => {
                  const k = rowFieldKey(lines.key, i, f.key);
                  return (
                    <FieldRow key={f.key} field={f} draft={row.drafts[f.key]} id={controlId(formId, k)}
                      errId={errorIdOf(formId, k)} message={errors[k]} pick={pick}
                      onDraft={(d) => onRow(i, f.key, d)} onBlur={() => onRowBlur(i, f.key)} />
                  );
                })}
              </div>
            ))}
            <div className="flex flex-wrap items-center gap-3">
              <Button type="button" variant="secondary" size="sm" icon="Plus"
                disabled={state.rows.length >= lines.max} onClick={onAddRow}>
                Add line
              </Button>
              <span className="text-xs text-muted-foreground">{state.rows.length} of {lines.max} lines</span>
            </div>
          </fieldset>
        ) : null}
      </FieldsLock>
      <SubmitRow submitLabel={submitLabel} submitting={submitting} status={status} onSubmit={onSubmit} />
    </form>
  );
}

export interface StudioLogicFormProps {
  spec: LogicFormSpec;
  door: StudioDataDoor;
  /** The id of the declared logic action that the form submits to. */
  action: string;
  /** STU-E3-2a. The id of the form view that draws this form. The submit sends it. */
  view?: string;
  title?: string;
  submitLabel?: string;
  /** REL-R3. The objects of the app that a relation input picks from. */
  targets?: RelationTargets;
  declared?: readonly string[];
  savedMessage?: string;
  onSaved?: () => void;
}

/**
 * STU task 4848. The state of a form of a logic action. It sends one body with the client key
 * (`formModel.checkLogicForm`). The key stays on a resend after a refusal, a lost answer or a
 * 503. A success or an edit makes a new key. A refusal shows the `message` of the door.
 */
export function StudioLogicForm({
  spec, door, action, view, title, submitLabel, targets, declared, savedMessage = "Sent", onSaved,
}: StudioLogicFormProps) {
  const toast = useToast();
  const formId = useId().replace(/:/g, "");
  const [state, setStateRaw] = useState<LogicState>(() => initialLogicState(spec));
  // The newest state, for the code after the await of a send. An edit while the send is pending
  // must survive its answer (verifier finding P2), so that code never uses the state of the press.
  const latest = useRef(state);
  const setState = (fn: (prev: LogicState) => LogicState) =>
    setStateRaw((prev) => {
      const next = fn(prev);
      latest.current = next;
      return next;
    });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const busy = useRef(false);
  const [focusKey, setFocusKey] = useState<string | null>(null);

  useEffect(() => {
    if (!focusKey) return;
    document.getElementById(controlId(formId, focusKey))?.focus();
    setFocusKey(null);
  }, [focusKey, formId]);

  const setError = (key: string, message: string | null) =>
    setErrors((prev) => {
      const next = { ...prev };
      if (message) next[key] = message;
      else delete next[key];
      return next;
    });

  const submit = async () => {
    const check = checkLogicForm(spec, state);
    if (!check.ok) {
      setErrors(check.errors);
      setStatus(null);
      setFocusKey(check.first);
      return;
    }
    setErrors({});
    setStatus(null);
    setSubmitting(true);
    const sentKey = state.key;
    const out = await sendArgs(door, action, check.body, busy, view ? { view } : undefined);
    setSubmitting(false);
    if (out.kind === "busy") return;
    const current = latest.current;
    const next = afterLogicSend(spec, current, out, { savedMessage, sentKey });
    // An edit after this line wins: the answer replaces only the state that it read.
    setState((prev) => (prev === current ? next.state : prev));
    setErrors(next.errors);
    setStatus(next.status);
    setFocusKey(next.focus);
    if (next.toast) {
      toast.show({ variant: "success", title: next.toast });
      onSaved?.();
    }
  };

  return (
    <LogicFormView spec={spec} state={state} errors={errors} formId={formId} title={title}
      submitLabel={submitLabel} submitting={submitting} status={status}
      pick={targets ? { door, targets, declared } : undefined}
      onInput={(key, d) => {
        setState((prev) => editInput(prev, key, d));
        if (errors[key]) setError(key, blurProblem(spec.fields, { ...state.drafts, [key]: d }, key));
      }}
      onRow={(i, key, d) => {
        setState((prev) => editRow(prev, i, key, d));
        const k = spec.lines ? rowFieldKey(spec.lines.key, i, key) : key;
        if (errors[k] && spec.lines) setError(k, blurProblem(spec.lines.fields, { ...state.rows[i]?.drafts, [key]: d }, key));
      }}
      onBlur={(key) => setError(key, blurProblem(spec.fields, state.drafts, key))}
      onRowBlur={(i, key) => {
        if (!spec.lines) return;
        setError(rowFieldKey(spec.lines.key, i, key), blurProblem(spec.lines.fields, state.rows[i]?.drafts ?? {}, key));
      }}
      onAddRow={() => setState((prev) => addRow(prev, spec))}
      onRemoveRow={(i) => {
        setState((prev) => removeRow(prev, i));
        // The rows after it move up, so the errors of the rows no longer fit them.
        setErrors((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => !spec.lines || !k.startsWith(`${spec.lines.key}-`))));
      }}
      onSubmit={() => { void submit(); }} />
  );
}

export default StudioForm;
