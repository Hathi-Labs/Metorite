"use client";

/**
 * The move prompt — everything the gateway will demand before it lets a deal
 * into a stage, asked once (specs/crm_app.md §5.1 system 3, WS-26h).
 *
 * Two gates guard the same PATCH and both answer 422 BEFORE any of the
 * transition's three effects: a `lost`-type stage needs a `lost_reason_id`
 * (WS-26a), and any stage may demand entry requirements (WS-26h). This is one
 * modal rather than two because a lost stage can also be a gated one, and two
 * sequential dialogs — each raised by its own refusal — is the shape where a
 * user answers a question, is refused again, and reads it as the app being
 * broken.
 *
 * Everything it collects rides in the SAME request as the status change.
 * Filling the fields first and moving second would be two requests, and the
 * half that lands is the one that moved the deal.
 *
 * ⚠️ It supersedes `LostReasonModal`, which it absorbed rather than sat beside:
 * a second surface that also knows how to ask for a lost reason is the second
 * copy that stops agreeing with the first.
 *
 * **CRX 9d (task 6150).** Behind `CRM_STAGE_RULES_ORGS`, the page passes
 * `needs` in place of `missing`: the fields of a deal stage or of a lead
 * status, with the fields that the company made (`lib/stageRules.ts`). A
 * company field gets its own input (`FieldInput`), and its value goes in
 * `custom` of the same PATCH. The page keeps the dialog open while the move
 * saves, and a refusal shows in `error`. Off the flag, `needs` is absent and
 * the dialog is the dialog of before.
 */

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { pickable } from "../lib/emptyStages";
import { firstField } from "../lib/focus";
import { useRef, useState } from "react";
import {
  REQUIREABLE_FIELD_LABELS,
  type RequireableField,
} from "../lib/board";
import {
  needMessage,
  needsAnswered,
  needsPayload,
  type NeedAnswers,
  type StageNeed,
} from "../lib/stageRules";
import type { LostReason, Organization } from "../lib/types";
import FieldInput from "./FieldInput";

export type MovePayload = Record<string, unknown>;

export default function MoveModal({
  statusName,
  needsReason,
  missing,
  reasons,
  organizations,
  saving,
  onCancel,
  onConfirm,
  needs,
  noun = "deal",
  error = null,
}: {
  statusName: string;
  /** The target is a lost-type stage and the deal carries no reason yet. */
  needsReason: boolean;
  /** Entry requirements the deal does not satisfy, in the stage's own order. */
  missing: RequireableField[];
  reasons: LostReason[];
  /** Loaded on open — the picker for an `company_id` requirement. */
  organizations: Organization[];
  saving: boolean;
  onCancel: () => void;
  onConfirm: (payload: MovePayload) => void;
  /** CRX 9d: what the stage needs, on `CRM_STAGE_RULES_ORGS`. It replaces `missing`. */
  needs?: StageNeed[];
  /** CRX 9d: the record that moves, in the words of the summary. */
  noun?: "deal" | "lead";
  /** CRX 9d: why the last save was refused. The dialog stays open with it. */
  error?: string | null;
}) {
  // CRM-C3: a hidden reason is never offered. The dialog opens only for a
  // deal with no reason, so no hidden reason is a current value here.
  const offered = pickable(reasons);
  const [reasonId, setReasonId] = useState<string>(offered[0]?.id ?? "");
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const [note, setNote] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [answers, setAnswers] = useState<NeedAnswers>({});

  const value = (field: RequireableField): string => fields[field] ?? "";
  const set = (field: RequireableField, next: string) =>
    setFields((f) => ({ ...f, [field]: next }));

  // Every requirement answered, and a reason chosen if one is owed. Judged on
  // what will be SENT rather than on what has been typed anywhere: a blank box
  // is what the server would refuse, so the button that would earn that
  // refusal is the one that stays disabled.
  const complete =
    (needs
      ? needsAnswered(needs, answers)
      : missing.every((field) => value(field).trim().length > 0)) &&
    (!needsReason || Boolean(reasonId));

  function confirm(): void {
    const payload: MovePayload = {};
    if (needsReason) {
      payload.lost_reason_id = reasonId;
      if (note.trim()) payload.lost_note = note.trim();
    }
    if (needs) {
      // CRX 9d: each column at the top, each company field in `custom`.
      Object.assign(payload, needsPayload(needs, answers));
      onConfirm(payload);
      return;
    }
    for (const field of missing) {
      const raw = value(field).trim();
      // `amount` is the one numeric requirement; sending "400000" as text
      // would reach a NUMERIC column as a string the driver has to guess at.
      payload[field] = field === "amount" ? Number(raw) : raw;
    }
    onConfirm(payload);
  }

  const asked = needs ? needs.length : missing.length;
  // Off the flag (no `needs`), the words of before, which say "deal" for both kinds.
  const who = needs ? noun : "deal";
  const summary =
    needsReason && asked > 0
      ? `This stage needs a reason and a few details before a ${who} can enter it.`
      : needsReason
        ? `A lost ${who} needs a reason — it is what the funnel report is for.`
        : needs
          ? `${statusName} needs these before a ${noun} can enter it.`
          : `${statusName} does not accept a deal without these.`;

  return (
    // On `Modal` (CRM-U2). The page mounts this only while a move waits for
    // its answers, so `open` is always true. Escape, the close button and an
    // outside press all cancel the move.
    <Modal
      open
      onClose={onCancel}
      title={`Moving to ${statusName}`}
      description={summary}
      icon="ArrowRight"
      size="sm"
      closeLabel="Cancel"
      initialFocus={() => firstField(bodyRef.current)}
      className="max-h-[85vh]"
    >
      <div ref={bodyRef} className="contents">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        {needsReason && (
          <section className="space-y-2">
            {offered.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No lost reasons are configured. Add one in Pipeline settings
                before closing deals as lost — the gateway will refuse the
                move without it.
              </p>
            ) : (
              <div className="space-y-1">
                {[...offered]
                  .sort((a, b) => a.position - b.position)
                  .map((reason) => (
                    <button
                      key={reason.id}
                      onClick={() => setReasonId(reason.id)}
                      className={`w-full rounded-lg border px-3 py-2 text-left text-xs tech-transition ${
                        reasonId === reason.id
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border text-muted-foreground hover:border-primary/40 hover:text-foreground"
                      }`}
                    >
                      {reason.label}
                    </button>
                  ))}
              </div>
            )}
            <Textarea
              inputSize="sm"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
              placeholder="Anything worth remembering (optional)"
              aria-label="Lost note"
              className="w-full"
            />
          </section>
        )}

        {needs?.map((need) => (
          <NeedInput
            key={need.key}
            need={need}
            value={answers[need.key]}
            organizations={organizations}
            onChange={(next) => setAnswers((a) => ({ ...a, [need.key]: next }))}
          />
        ))}

        {!needs && missing.map((field) => (
          <section key={field} className="space-y-1.5">
            <label className="text-[10px] uppercase tracking-wide text-muted-foreground">
              {REQUIREABLE_FIELD_LABELS[field]}
            </label>
            {field === "company_id" ? (
              <OrganizationPicker
                organizations={organizations}
                selected={value(field)}
                onSelect={(id) => set(field, id)}
              />
            ) : (
              <Input
                inputSize="sm"
                type={
                  field === "expected_close_date"
                    ? "date"
                    : field === "amount"
                      ? "number"
                      : "email"
                }
                inputMode={field === "amount" ? "decimal" : undefined}
                value={value(field)}
                onChange={(e) => set(field, e.target.value)}
                placeholder={
                  field === "amount"
                    ? "Amount (₹)"
                    : field === "owner_email"
                      ? "owner@example.com"
                      : undefined
                }
                className="w-full"
              />
            )}
          </section>
        ))}
      </div>

      {error ? (
        <p role="alert" className="shrink-0 px-4 pb-2 text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button variant="secondary" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          size="sm"
          loading={saving}
          disabled={saving || !complete}
          onClick={confirm}
        >
          {needsReason ? "Mark lost" : "Move"}
        </Button>
      </footer>
      </div>
    </Modal>
  );
}

/**
 * One need of the stage (CRX 9d), with the input of its kind. A column keeps
 * the text that the member types, and a company field keeps its JSON value
 * (`FieldInput`). A typed value that the gateway would refuse says why under
 * the input.
 */
function NeedInput({
  need,
  value,
  organizations,
  onChange,
}: {
  need: StageNeed;
  value: unknown;
  organizations: Organization[];
  onChange: (next: unknown) => void;
}) {
  const problem = needMessage(need, value);
  return (
    <section className="space-y-1.5">
      <label className="block text-xs font-medium text-foreground">{need.label}</label>
      {need.input === "custom" ? (
        <>
          <FieldInput def={need.def} value={value ?? null} onChange={onChange} error={problem} />
          {/* The space of the error line, so a message does not move the dialog. */}
          {problem ? null : <p aria-hidden="true" className="text-[11px]">{"\u00a0"}</p>}
        </>
      ) : need.input === "company" ? (
        <OrganizationPicker
          organizations={organizations}
          selected={typeof value === "string" ? value : ""}
          onSelect={(id) => onChange(id)}
        />
      ) : (
        <>
          <Input
            inputSize="sm"
            // The amount is a plain text box, as `FieldInput` draws a number:
            // no spin box of the browser, and `inputMode="text"` because the
            // number keypad of iOS has no minus key. `needError` reads it by
            // the number rule of `toWire`.
            type={
              need.input === "date"
                ? "date"
                : need.input === "email"
                  ? "email"
                  : need.input === "phone"
                    ? "tel"
                    : "text"
            }
            inputMode={need.input === "amount" ? "text" : undefined}
            value={typeof value === "string" ? value : ""}
            onChange={(e) => onChange(e.target.value)}
            aria-label={need.label}
            aria-invalid={problem ? true : undefined}
            placeholder={
              need.input === "amount"
                ? "Amount (₹)"
                : need.key === "owner_email"
                  ? "owner@example.com"
                  : need.input === "email"
                    ? "name@example.com"
                    : undefined
            }
            className="w-full"
          />
          {/* One line kept for the message, so it does not move the dialog. */}
          <p aria-hidden={problem ? undefined : true} className={problem ? "text-[11px] text-destructive" : "text-[11px]"}>
            {problem ?? "\u00a0"}
          </p>
        </>
      )}
    </section>
  );
}

/**
 * A short, searchable account list.
 *
 * A picker and not a free-text box because `company_id` is a foreign key:
 * a typed name reaches the gateway as an invalid UUID and comes back as a 422
 * about a cast, which is not an answer to "which company is this".
 */
function OrganizationPicker({
  organizations,
  selected,
  onSelect,
}: {
  organizations: Organization[];
  selected: string;
  onSelect: (id: string) => void;
}) {
  const [query, setQuery] = useState("");
  const needle = query.trim().toLowerCase();
  const shown = organizations
    .filter((org) => !needle || org.name.toLowerCase().includes(needle))
    .slice(0, 8);

  return (
    <div className="space-y-1.5">
      <Input
        inputSize="sm"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search accounts"
        className="w-full"
      />
      {organizations.length === 0 ? (
        <p className="text-[10px] text-muted-foreground">
          No companies loaded yet.
        </p>
      ) : (
        <div className="space-y-1">
          {shown.map((org) => (
            <button
              key={org.id}
              onClick={() => onSelect(org.id)}
              className={`flex w-full items-center gap-1.5 rounded-lg border px-3 py-2 text-left text-xs tech-transition ${
                selected === org.id
                  ? "border-primary bg-primary/10 text-primary"
                  : "border-border text-muted-foreground hover:border-primary/40 hover:text-foreground"
              }`}
            >
              <Icon name="Building2" className="w-3 h-3 shrink-0" />
              <span className="truncate">{org.name}</span>
            </button>
          ))}
          {shown.length === 0 && (
            <p className="text-[10px] text-muted-foreground">
              Nothing matches “{query}”.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
