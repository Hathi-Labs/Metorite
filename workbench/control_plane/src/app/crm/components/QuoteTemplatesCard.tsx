"use client";

/**
 * Settings, Quote templates (CRX 10j-5, task 7565): a CRM admin reads, renames and deletes the quote templates of
 * the company. A delete asks first. The page mounts it while `quotes` of `GET /crm/mode` is true only.
 *
 * There is no editor here. An admin saves a quote over a template (`QuoteTemplates.tsx`).
 */

import { useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input } from "@/components/ui/Input";
import { failureWords } from "@/lib/failureWords";

import { TRY_AGAIN } from "../lib/api";
import { discountText, OPTIONAL } from "../lib/quotes";
import {
  deleteTemplate,
  freeWords,
  readTemplate,
  renameTemplate,
  TEMPLATE_DELETE,
  TEMPLATE_NAME_MAX,
  templateLine,
  TEMPLATES_EMPTY,
  TEMPLATES_MIRROR,
  TEMPLATES_NOTE,
  tried,
  useTemplates,
  type Template,
  type TemplateBody,
} from "../lib/quoteTemplates";
import { FreeWords } from "./QuoteTemplates";
import { Card, STATE_ROW } from "./SettingsCards";

function Body({ body }: { body: TemplateBody }) {
  const words = freeWords(body);
  return (
    <div className="mt-2 space-y-3 rounded-lg border border-border p-3" data-template-body="">
      <ul className="space-y-1 text-xs">
        {body.lines.map((l, n) =>
          l.kind === "item" ? (
            <li key={n} className="break-words text-foreground">
              <bdi>{l.name || l.sku}</bdi>{" "}
              <span className="text-muted-foreground">
                × {l.qty}
                {l.discount_bp ? ` · ${discountText(l.discount_bp)}% discount` : ""}
              </span>
              {l.optional ? (
                <Badge tone="info" size="xs" className="ml-2">
                  {OPTIONAL}
                </Badge>
              ) : null}
            </li>
          ) : null,
        )}
      </ul>
      {words.length > 0 ? <FreeWords words={words} /> : null}
    </div>
  );
}

function Row({ template, mirror, busy, onRename, onDelete }: {
  template: Template;
  mirror: boolean;
  busy: boolean;
  /** False: it did not save, so the box stays with the name. */
  onRename: (template: Template, name: string) => Promise<boolean>;
  onDelete: (template: Template) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [body, setBody] = useState<TemplateBody | string | null>(null);
  const name = (draft ?? "").trim();
  /** The press that the next answer belongs to. A "Hide" during the read drops that answer. */
  const turn = useRef(0);
  const show = async () => {
    const mine = ++turn.current;
    if (body !== null) return setBody(null);
    setBody("Loading…");
    const read = await readTemplate(template.id).catch((e: unknown) => failureWords(e, TRY_AGAIN));
    if (mine === turn.current) setBody(read);
  };
  if (draft !== null) {
    return (
      <li className="px-4 py-3">
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy || !name) return;
            if (name === template.name || (await onRename(template, name))) setDraft(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape") setDraft(null);
          }}
        >
          <Input autoFocus className="min-w-0 flex-1 basis-40" value={draft} maxLength={TEMPLATE_NAME_MAX} aria-label={`New name of ${template.name}`} onChange={(e) => setDraft(e.target.value)} />
          <Button type="submit" size="sm" disabled={busy || !name}>
            Save name
          </Button>
          <Button variant="ghost" size="sm" type="button" onClick={() => setDraft(null)}>
            Cancel
          </Button>
        </form>
      </li>
    );
  }
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <div className="min-w-0 flex-1 basis-40">
          <p className="break-words text-xs font-medium text-foreground">
            <bdi>{template.name}</bdi>
          </p>
          <p className="text-xs text-muted-foreground">{templateLine(template)}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button variant="ghost" size="sm" aria-expanded={body !== null} aria-label={`${body === null ? "Show" : "Hide"} ${template.name}`} onClick={() => void show()}>
            {body === null ? "Show" : "Hide"}
          </Button>
          {mirror ? null : (
            <Button variant="ghost" size="sm" disabled={busy} aria-label={`Rename ${template.name}`} onClick={() => setDraft(template.name)}>
              Rename
            </Button>
          )}
          <Button variant="ghost" size="sm" disabled={busy} aria-label={`Delete ${template.name}`} onClick={() => onDelete(template)}>
            Delete
          </Button>
        </div>
      </div>
      {typeof body === "string" ? (
        <p role="status" className="mt-2 text-xs text-muted-foreground">
          {body}
        </p>
      ) : body ? (
        <Body body={body} />
      ) : null}
    </li>
  );
}

/** `mirror`: the CRM reads from Zoho, so an admin can read and delete a template, and not change it. */
export default function QuoteTemplatesCard({ mirror = false }: { mirror?: boolean }) {
  const list = useTemplates();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [going, setGoing] = useState<Template | null>(null);
  const write = async (doing: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    const failed = await tried(doing);
    setError(failed);
    setBusy(false);
    list.refresh();
    return failed === null;
  };
  const templates = list.data?.templates ?? null;
  const words = error ?? (templates === null ? list.error : null);
  return (
    <div className="flex-1 space-y-6 overflow-y-auto p-4 sm:p-6">
      <Card title="Quote templates" note={mirror ? TEMPLATES_MIRROR : TEMPLATES_NOTE}>
        {words ? (
          <div className={STATE_ROW} role="alert">
            <span className="text-destructive">{words}</span>
            {templates === null ? (
              <Button size="sm" variant="secondary" onClick={list.refresh}>
                Retry
              </Button>
            ) : null}
          </div>
        ) : null}
        {templates === null ? (
          words ? null : (
            <p className={STATE_ROW} role="status">
              Loading…
            </p>
          )
        ) : templates.length === 0 ? (
          <p className="px-4 py-3 text-xs text-muted-foreground">{TEMPLATES_EMPTY}</p>
        ) : (
          <ul className="divide-y divide-border/60">
            {templates.map((t) => (
              <Row key={`${t.id}:${t.updated_at}`} template={t} mirror={mirror} busy={busy} onRename={(old, name) => write(() => renameTemplate(old, name))} onDelete={setGoing} />
            ))}
          </ul>
        )}
      </Card>
      <ConfirmDialog
        open={going !== null}
        title="Delete this template?"
        subject={going?.name ?? null}
        body={TEMPLATE_DELETE}
        confirmLabel="Delete the template"
        confirmVariant="destructive"
        onConfirm={() => {
          const old = going;
          setGoing(null);
          if (old) void write(() => deleteTemplate(old.id));
        }}
        onCancel={() => setGoing(null)}
      />
    </div>
  );
}
