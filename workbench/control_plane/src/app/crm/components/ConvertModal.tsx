"use client";

/**
 * The convert modal (specs/crm_app.md §5 surface 4, §3.7).
 *
 * Conversion is the one place this app decides that two records are the same
 * person or the same company. The server has a rule for each — email for the
 * contact, exact name for the organization — and this modal is where a human
 * confirms or overrides it BEFORE the server guesses, which is what
 * `contact_id` / `company_id` in the request body are for.
 *
 * The pre-selection IS the server's rule, shown (lib/convert.ts), so the
 * modal reads as a confirmation rather than as a second opinion.
 */

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { firstField } from "../lib/focus";
import { useRef, useState } from "react";
import {
  canConvert,
  convertBody,
  initialChoice,
  matchContact,
  matchOrganization,
  similarOrganizations,
  type ConvertChoice,
  type MatchChoice,
} from "../lib/convert";
import type { Contact, Lead, Organization } from "../lib/types";

export default function ConvertModal({
  lead,
  contacts,
  organizations,
  dealPipeline = null,
  saving,
  onClose,
  onConvert,
}: {
  lead: Lead;
  contacts: Contact[];
  organizations: Organization[];
  /** CRM-M4b: the name of the deal pipeline where the deal opens, when known. */
  dealPipeline?: string | null;
  saving: boolean;
  onClose: () => void;
  onConvert: (body: Record<string, unknown>) => void;
}) {
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const [choice, setChoice] = useState<ConvertChoice>(() =>
    initialChoice(lead, contacts, organizations)
  );

  // The directory loads AFTER the modal opens (it is a picker, not a mirror),
  // so the pre-selection has to be re-seeded once the matches are knowable.
  // Adjusted during render rather than in an effect — React's own "resetting
  // state when a prop changes" pattern: an effect here would render the
  // stale pre-selection first and then correct it, which reads as the modal
  // changing its mind.
  const seed = `${lead.id}:${contacts.length}:${organizations.length}`;
  const [seeded, setSeeded] = useState(seed);
  if (seeded !== seed) {
    setSeeded(seed);
    setChoice(initialChoice(lead, contacts, organizations));
  }

  const matchedContact = matchContact(lead, contacts);
  const matchedOrg = matchOrganization(lead, organizations);
  const similar = similarOrganizations(lead, organizations);

  return (
    // On `Modal` (CRM-U2). The page mounts this only while a lead is being
    // converted, so `open` is always true. Focus returns to the record
    // sheet's Convert button on close.
    <Modal
      open
      onClose={onClose}
      title="Convert lead"
      description="Convert this lead into a deal, a contact and a company."
      icon="ArrowRightLeft"
      size="lg"
      initialFocus={() => firstField(bodyRef.current)}
      className="max-h-[85vh]"
    >
      <div ref={bodyRef} className="contents">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <section>
          <h3 className="mb-1.5 text-[10px] uppercase tracking-wide text-muted-foreground">
            Contact
          </h3>
          {matchedContact ? (
            <Option
              selected={choice.contact.kind === "existing"}
              onSelect={() =>
                setChoice((c) => ({
                  ...c,
                  contact: { kind: "existing", id: matchedContact.id },
                }))
              }
              title={`${matchedContact.first_name} ${matchedContact.last_name ?? ""}`.trim()}
              note={`Already in the CRM — matched on ${matchedContact.email}`}
            />
          ) : null}
          <Option
            selected={choice.contact.kind === "new"}
            onSelect={() =>
              setChoice((c) => ({ ...c, contact: { kind: "new" } }))
            }
            title="Create a new contact"
            note={
              lead.email
                ? `From this lead's own details (${lead.email})`
                : "From this lead's own details"
            }
          />
        </section>

        <section>
          <h3 className="mb-1.5 text-[10px] uppercase tracking-wide text-muted-foreground">
            Company
          </h3>
          {!lead.organization_name?.trim() ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-2 text-xs text-muted-foreground">
              No company on the lead, so none is created.
            </p>
          ) : (
            <>
              {matchedOrg && (
                <Option
                  selected={
                    choice.organization.kind === "existing" &&
                    choice.organization.id === matchedOrg.id
                  }
                  onSelect={() =>
                    setChoice((c) => ({
                      ...c,
                      organization: { kind: "existing", id: matchedOrg.id },
                    }))
                  }
                  title={matchedOrg.name}
                  note="Exact name match"
                />
              )}
              {/* Near-misses are shown but never auto-taken: a fuzzy match
                  that silently attaches a deal to the wrong account is
                  worse than a duplicate somebody can merge. */}
              {similar.map((org) => (
                <Option
                  key={org.id}
                  selected={
                    choice.organization.kind === "existing" &&
                    choice.organization.id === org.id
                  }
                  onSelect={() =>
                    setChoice((c) => ({
                      ...c,
                      organization: { kind: "existing", id: org.id },
                    }))
                  }
                  title={org.name}
                  note="Similar name — pick it only if it is the same company"
                />
              ))}
              <Option
                selected={choice.organization.kind === "new"}
                onSelect={() =>
                  setChoice((c) => ({ ...c, organization: { kind: "new" } }))
                }
                title={`Create “${lead.organization_name}”`}
                note="A new company from this lead's company fields"
              />
            </>
          )}
        </section>

        <section className="space-y-2">
          <h3 className="text-[10px] uppercase tracking-wide text-muted-foreground">
            Deal
          </h3>
          <Input
            inputSize="sm"
            value={choice.deal.name}
            onChange={(e) =>
              setChoice((c) => ({
                ...c,
                deal: { ...c.deal, name: e.target.value },
              }))
            }
            placeholder="Deal name"
            aria-label="Deal name"
            className="w-full"
          />
          <div className="grid grid-cols-2 gap-2">
            <Input
              inputSize="sm"
              value={choice.deal.amount}
              onChange={(e) =>
                setChoice((c) => ({
                  ...c,
                  deal: { ...c.deal, amount: e.target.value },
                }))
              }
              inputMode="decimal"
              placeholder="Amount (₹)"
              aria-label="Amount"
              className="w-full min-w-0"
            />
            <Input
              inputSize="sm"
              type="date"
              value={choice.deal.expected_close_date}
              onChange={(e) =>
                setChoice((c) => ({
                  ...c,
                  deal: { ...c.deal, expected_close_date: e.target.value },
                }))
              }
              aria-label="Expected close"
              className="w-full min-w-0"
            />
          </div>
          <p className="text-[10px] text-muted-foreground">
            {dealPipeline
              ? `The deal opens in the pipeline ${dealPipeline}.`
              : "The deal starts in the default stage."}{" "}
            It keeps the notes and calls of this lead.
          </p>
        </section>
      </div>

      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button variant="secondary" size="sm" onClick={onClose}>
          Cancel
        </Button>
        <Button
          size="sm"
          loading={saving}
          onClick={() => onConvert(convertBody(choice) as Record<string, unknown>)}
          disabled={saving || !canConvert(choice)}
        >
          Convert
        </Button>
      </footer>
      </div>
    </Modal>
  );
}

function Option({
  selected,
  onSelect,
  title,
  note,
}: {
  selected: boolean;
  onSelect: () => void;
  title: string;
  note: string;
}) {
  return (
    <button
      onClick={onSelect}
      className={`mb-1.5 w-full rounded-lg border p-2.5 text-left tech-transition ${
        selected
          ? "border-primary bg-primary/5 ring-1 ring-primary/20"
          : "border-border bg-card hover:border-primary/40 hover:bg-secondary/30"
      }`}
    >
      <span className="block truncate text-xs font-medium text-foreground">
        {title}
      </span>
      <span className="block truncate text-[10px] text-muted-foreground">
        {note}
      </span>
    </button>
  );
}

export type { MatchChoice };
