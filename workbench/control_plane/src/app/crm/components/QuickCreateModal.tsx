"use client";

/**
 * Quick-create — about six fields per entity (specs/crm_app.md §5 surface 5).
 *
 * Six, not thirty: capture in a CRM competes with a WhatsApp message, and a
 * form long enough to need scrolling is a form that gets skipped in favour of
 * one. Everything else is filled in on the record sheet, inline.
 *
 * `owner_email` is deliberately absent: the gateway defaults an ABSENT owner
 * to the person creating the record (B1), and an explicit null stays
 * unassigned. Offering a picker here would make the common case a decision.
 *
 * WS-53 CRM-C4b (`crm_platform.md` section 20.7): with the field studio on
 * (`studio` of the layout), the form also shows each visible custom field
 * through `FieldInput`, in section order, with its default filled in. A
 * required field blocks the save, except a boolean. The rules live in
 * `lib/recordForm.ts`.
 *
 * CRM-U16 (`crm_platform.md` section 20.20): a deal form also has a Company
 * and a Contact picker, and a contact form has a Company picker. The company
 * narrows the contact list to its own contacts first. The deal saves with
 * `company_id`, and the store attaches the contact as the primary one. In
 * Mirror mode the pickers are absent.
 *
 * The 422 rule holds in every case: a refused save keeps the form open, with
 * the typed values. The message shows beside the field that it names, or at
 * the top of the form.
 */

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { firstField } from "../lib/focus";
import { useId, useRef, useState, type ComponentType, type ReactNode, type RefObject } from "react";
import type { FieldGroup } from "../lib/fields";
import { useCrmModeValue } from "../lib/modeContext";
import { linkFields, pickerNoun, pickerPlural, type Pick } from "../lib/recordPicker";
import {
  createGroups,
  createSubmission,
  createValue,
  missingRequired,
  placeRefusal,
} from "../lib/recordForm";
import type { CrmRefusal } from "../lib/store";
import { DEFAULT_LEAD_LIST, leadPipelineOptions } from "../lib/pipelines";
import type { DealPipeline, EntitySlug } from "../lib/types";
import { useFieldLayout, usePlacesFlag, useSourceLabels } from "../lib/useCrmMode";
import { EMPTY_FORM, formEmpty, placeBodyNew, type PlaceForm } from "../lib/places";
import FieldInput from "./FieldInput";
import PlaceGroup from "./PlaceGroup";
import RecordPicker from "./RecordPicker";

type FixedField = {
  key: string;
  label: string;
  placeholder?: string;
  kind?: "text" | "number" | "date";
  required?: boolean;
};

type FieldLabelProps = { className: string; children: ReactNode };

/**
 * The guide's anchors on the fixed fields of the create form (GD-10b-2,
 * `assistant_guide.md` §5.7). The tour rings a field by its anchor, and F1
 * reads each attribute as a literal, so each anchored field has its own label
 * here. The key is the entity and the field. A field with no entry draws a
 * plain `label`.
 */
const GUIDE_LABEL: Record<string, ComponentType<FieldLabelProps>> = {
  "deals.name": (p) => <label data-guide="crm.form-name" {...p} />,
  "deals.amount": (p) => <label data-guide="crm.form-amount" {...p} />,
  "leads.first_name": (p) => <label data-guide="crm.form-first-name" {...p} />,
  "leads.organization_name": (p) => <label data-guide="crm.form-company" {...p} />,
  "leads.email": (p) => <label data-guide="crm.form-email" {...p} />,
};
const PlainLabel = (p: FieldLabelProps) => <label {...p} />;

const FORMS: Record<EntitySlug, { title: string; fields: FixedField[] }> = {
  deals: {
    title: "New deal",
    fields: [
      { key: "name", label: "Deal name", required: true, placeholder: "Bosch — 2 printers" },
      { key: "amount", label: "Amount (₹)", kind: "number" },
      { key: "expected_close_date", label: "Expected close", kind: "date" },
      { key: "next_step", label: "Next step" },
      { key: "description", label: "Notes" },
    ],
  },
  leads: {
    title: "New lead",
    fields: [
      { key: "first_name", label: "First name" },
      { key: "last_name", label: "Last name" },
      { key: "organization_name", label: "Company" },
      { key: "email", label: "Email" },
      { key: "phone", label: "Phone" },
      { key: "lead_source", label: "Source", placeholder: "Referral, website, call…" },
    ],
  },
  contacts: {
    title: "New contact",
    fields: [
      { key: "first_name", label: "First name", required: true },
      { key: "last_name", label: "Last name" },
      { key: "title", label: "Title" },
      { key: "email", label: "Email" },
      { key: "phone", label: "Phone" },
      { key: "mobile", label: "Mobile" },
    ],
  },
  organizations: {
    title: "New company",
    fields: [
      { key: "name", label: "Name", required: true },
      { key: "website", label: "Website" },
      { key: "industry", label: "Industry" },
      { key: "phone", label: "Phone" },
      { key: "email", label: "Email" },
    ],
  },
};

type CreateProps = {
  entity: EntitySlug;
  saving: boolean;
  /** The refusal of the last save (CRM-C4b, the 422 rule), from the store. */
  refusal?: CrmRefusal | null;
  /** CRM-M4b: the lead pipelines that a new lead may join. None: no picker. */
  leadPipelines?: DealPipeline[] | null;
  /** The lead pipeline on screen, which the picker starts on. */
  leadPipelineId?: string | null;
  onClose: () => void;
  onCreate: (body: Record<string, unknown>) => void | Promise<void>;
};

export default function QuickCreateModal(props: CreateProps) {
  const bodyRef = useRef<HTMLDivElement | null>(null);
  return (
    // On `Modal` (CRM-U2): the scrim, the focus trap, Escape and the return
    // of focus to the "New" button come from the primitive. The page mounts
    // this only while it is open, so `open` is always true here.
    <Modal
      open
      onClose={props.onClose}
      title={FORMS[props.entity].title}
      icon="Plus"
      size="md"
      initialFocus={() => firstField(bodyRef.current)}
      className="max-h-[85vh]"
    >
      <QuickCreateForm {...props} bodyRef={bodyRef} />
    </Modal>
  );
}

/**
 * The body of the create form. It holds the state and the layout read, and
 * `QuickCreateModal` puts it in the `Modal`. Exported so a test draws it
 * without a DOM.
 */
export function QuickCreateForm({
  entity,
  saving,
  refusal = null,
  leadPipelines = null,
  leadPipelineId = null,
  onClose,
  onCreate,
  bodyRef,
}: CreateProps & { bodyRef?: RefObject<HTMLDivElement | null> }) {
  const form = FORMS[entity];
  const { layout } = useFieldLayout(entity);
  // Mirror mode: Zoho owns the fields, so a custom field reads only until
  // CRM-C5 (the C4p lock).
  const locked = useCrmModeValue() === "mirror";
  const groups: FieldGroup[] = layout?.studio === true ? createGroups(layout) : [];
  const customDefs = groups.flatMap((g) => g.fields);

  const labels = useSourceLabels(true);
  // CRM-U16: the company and the contact of a new deal, and the company of a
  // new contact. Mirror mode has none of them.
  const takesCompany = !locked && (entity === "deals" || entity === "contacts");
  const takesContact = !locked && entity === "deals";
  const [company, setCompany] = useState<Pick | null>(null);
  const [contact, setContact] = useState<Pick | null>(null);

  // CRX 11a: the Place group of a lead, a contact and a company, on the flag
  // only. A deal reads the place of its company.
  const takesPlace = usePlacesFlag(!locked) && entity !== "deals";
  const [place, setPlace] = useState<PlaceForm>(EMPTY_FORM);
  // False while a typed PIN waits for its lookup: Create waits too.
  const [placeReady, setPlaceReady] = useState(true);

  const pipes = entity === "leads" && !locked && leadPipelines?.length ? leadPipelines : null;
  const [pipe, setPipe] = useState(leadPipelineId ?? DEFAULT_LEAD_LIST);

  const [values, setValues] = useState<Record<string, string>>({});
  /** The custom values that the member changed. The rest show their default. */
  const [edited, setEdited] = useState<Record<string, unknown>>({});
  /** The client check of the last save, by key. */
  const [checked, setChecked] = useState<Record<string, string>>({});
  /** A save went out, so a refusal of the store belongs to this form. */
  const [sent, setSent] = useState(false);
  /** The keys that the member changed after the refusal. Its message leaves them. */
  const [changedSince, setChangedSince] = useState<string[]>([]);

  const valueOf = (def: (typeof customDefs)[number]) => createValue(def, edited);
  const missing = [
    ...form.fields.filter((f) => f.required && !(values[f.key] ?? "").trim()).map((f) => f.label),
    ...(locked ? [] : missingRequired(customDefs, valueOf)),
  ];
  const keys = [...form.fields.map((f) => f.key), ...customDefs.map((d) => d.key)];
  const placed = sent && !saving ? placeRefusal(refusal, keys) : placeRefusal(null, keys);
  const serverError = (key: string) =>
    placed.field === key && !changedSince.includes(key) ? placed.message : null;

  function changed(key: string) {
    setChangedSince((list) => (list.includes(key) ? list : [...list, key]));
    setChecked((errors) => {
      if (!(key in errors)) return errors;
      const next = { ...errors };
      delete next[key];
      return next;
    });
  }

  function submit() {
    if (missing.length || (takesPlace && !placeReady)) return;
    const body: Record<string, unknown> = {};
    for (const field of form.fields) {
      const value = (values[field.key] ?? "").trim();
      // An untouched field is OMITTED rather than sent as null: omitting asks
      // for the column's default, and `null` on a defaulted NOT NULL column
      // is a 422 by design.
      if (!value) continue;
      body[field.key] =
        field.kind === "number" ? Number.parseFloat(value) : value;
    }
    Object.assign(body, linkFields(entity, takesCompany ? company : null, takesContact ? contact : null));
    if (pipes?.some((p) => p.id === pipe)) body.pipeline_id = pipe;
    const { custom, errors } = createSubmission(customDefs, edited, locked);
    setChecked(errors);
    if (Object.keys(errors).length > 0) return;
    if (custom) body.custom = custom;
    // What the group shows: an input cleared beside a PIN stays empty.
    if (takesPlace && !formEmpty(place)) body.place = placeBodyNew(place);
    setSent(true);
    setChangedSince([]);
    void onCreate(body);
  }

  return (
    <div ref={bodyRef} className="contents">
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {placed.top && (
          <p role="alert" className="text-[11px] text-destructive">
            {placed.top}
          </p>
        )}
        {pipes && (
          <PickerRow label="Lead pipeline">
            <SelectButton
              label="Lead pipeline"
              value={pipe}
              options={leadPipelineOptions(pipes).filter((o) => o.value)}
              onChange={setPipe}
              disabled={saving}
              widthClass="w-full"
            />
          </PickerRow>
        )}
        {form.fields.map((field) => {
          const error = serverError(field.key);
          const Label = GUIDE_LABEL[`${entity}.${field.key}`] ?? PlainLabel;
          return (
            <Label key={field.key} className="block">
              <span className="mb-1 block text-[10px] uppercase tracking-wide text-muted-foreground">
                {field.label}
                {field.required && <span className="text-destructive"> *</span>}
              </span>
              <Input
                inputSize="sm"
                type={
                  field.kind === "date"
                    ? "date"
                    : field.kind === "number"
                      ? "number"
                      : "text"
                }
                value={values[field.key] ?? ""}
                placeholder={field.placeholder}
                aria-invalid={error ? true : undefined}
                onChange={(e) => {
                  setValues((v) => ({ ...v, [field.key]: e.target.value }));
                  if (sent) changed(field.key);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") submit();
                }}
                className="w-full"
              />
              {error && (
                <span role="alert" className="mt-1 block text-[11px] text-destructive">
                  {error}
                </span>
              )}
            </Label>
          );
        })}
        {takesCompany && (
          <PickerRow label={pickerNoun("organizations", labels)} anchor="company">
            <RecordPicker
              target="organizations"
              label={pickerNoun("organizations", labels)}
              plural={pickerPlural("organizations", labels)}
              value={company}
              onChange={setCompany}
            />
          </PickerRow>
        )}
        {takesContact && (
          <PickerRow label={pickerNoun("contacts", labels)} anchor="contact">
            <RecordPicker
              target="contacts"
              label={pickerNoun("contacts", labels)}
              plural={pickerPlural("contacts", labels)}
              value={contact}
              onChange={setContact}
              companyId={company?.id ?? null}
              companyName={company?.name ?? null}
            />
          </PickerRow>
        )}
        {takesPlace && (
          <PlaceGroup value={place} onChange={setPlace} disabled={saving} onReady={setPlaceReady} />
        )}
        {groups.length > 0 && (
          <CustomFieldGroups
            groups={groups}
            valueOf={valueOf}
            errorOf={(key) => checked[key] ?? serverError(key)}
            locked={locked}
            onChange={(key, next) => {
              setEdited((v) => ({ ...v, [key]: next }));
              changed(key);
            }}
          />
        )}
        {entity === "leads" && (
          <p className="text-[10px] text-muted-foreground">
            A lead needs nothing at all — its display name is derived from
            whatever you give it, falling back through company and email.
          </p>
        )}
      </div>

      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button variant="secondary" size="sm" onClick={onClose}>
          Cancel
        </Button>
        <Button
          size="sm"
          data-guide="crm.form-create"
          loading={saving}
          disabled={saving || missing.length > 0 || (takesPlace && !placeReady)}
          onClick={submit}
        >
          Create
        </Button>
      </footer>
    </div>
  );
}

/** A picker of the create form, under the caption that the fixed fields use. */
function PickerRow({
  label,
  children,
  anchor,
}: {
  label: string;
  children: React.ReactNode;
  /** The guide's anchor of this row (GD-10b-2). F1 needs a literal for each. */
  anchor?: "company" | "contact";
}) {
  const caption = (
    <span className="mb-1 block text-[10px] uppercase tracking-wide text-muted-foreground">
      {label}
    </span>
  );
  if (anchor === "company") {
    return (
      <div data-guide="crm.form-company">
        {caption}
        {children}
      </div>
    );
  }
  if (anchor === "contact") {
    return (
      <div data-guide="crm.form-contact">
        {caption}
        {children}
      </div>
    );
  }
  return (
    <div>
      {caption}
      {children}
    </div>
  );
}

/**
 * The custom fields of the create form, by section (CRM-C4b done-when 1).
 * Props only, so a test draws it. A section draws its label as a heading,
 * and the fields of no section come first with no heading.
 */
export function CustomFieldGroups({
  groups,
  valueOf,
  errorOf,
  locked = false,
  onChange,
}: {
  groups: FieldGroup[];
  valueOf: (def: FieldGroup["fields"][number]) => unknown;
  errorOf: (key: string) => string | null;
  locked?: boolean;
  onChange: (key: string, next: unknown) => void;
}) {
  return (
    <>
      {groups.map((group) => (
        <fieldset
          key={group.section?.id ?? "none"}
          className="space-y-3 border-t border-border pt-3"
        >
          {group.section && (
            <legend className="pr-2 text-[11px] font-medium text-foreground">
              {group.section.label}
            </legend>
          )}
          {group.fields.map((def) => (
            <CustomField
              key={def.key}
              def={def}
              value={valueOf(def)}
              error={errorOf(def.key)}
              locked={locked}
              onChange={(next) => onChange(def.key, next)}
            />
          ))}
        </fieldset>
      ))}
    </>
  );
}

function CustomField({
  def,
  value,
  error,
  locked,
  onChange,
}: {
  def: FieldGroup["fields"][number];
  value: unknown;
  error: string | null;
  locked: boolean;
  onChange: (next: unknown) => void;
}) {
  const id = useId();
  return (
    <div>
      <label
        htmlFor={id}
        className="mb-1 block text-[10px] uppercase tracking-wide text-muted-foreground"
      >
        {def.label}
        {def.required && def.type !== "boolean" && <span className="text-destructive"> *</span>}
      </label>
      <FieldInput id={id} def={def} value={value} onChange={onChange} error={error} locked={locked} />
    </div>
  );
}
