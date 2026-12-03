"use client";

/**
 * The Forms tab of the CRM (CRM-FORMS-UI, task 4934).
 *
 * It owns the loads and the writes and picks what to draw from the address:
 * the list (`?tab=forms`), the editor of one form (`&form=<id>`, `&ftab=`) or
 * a new form (`&form=new`). Nothing here knows the gateway. It talks to
 * `FormsApi`, and `formsApi.ts` says which one.
 *
 * A Mirror org and an org with the flag off get one honest line, never a
 * broken editor (`lib/forms/formsFlag.ts`).
 */

import { useEffect, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import type { FormsGate } from "../../lib/forms/formsFlag";
import { getFormsApi } from "../../lib/forms/formsApi";
import type { RowAction } from "../../lib/forms/listModel";
import type { FormDef, FormDraft, FormStatus, FormsLists } from "../../lib/forms/types";
import { closeForm, NEW_FORM, openForm, selectFormTab, type CrmView } from "../../lib/urlState";
import FormEditor, { LIVE_WORDS } from "./FormEditor";
import FormsList from "./FormsList";

export const GATE_LINES: Record<"mirror" | "off", { message: string; hint: string }> = {
  mirror: {
    message: "Forms are not available while your CRM is synced from Zoho.",
    hint: "A form adds new leads to the CRM, and a synced CRM takes new records from Zoho only.",
  },
  off: {
    message: "Forms are not turned on for your organization yet.",
    hint: "Ask the person who manages your account to turn them on.",
  },
};

const message = (e: unknown, fallback: string) => (e instanceof Error ? e.message : fallback);

export default function FormsSection({
  gate,
  view,
  onNavigate,
  reloadToken = 0,
}: {
  gate: FormsGate;
  view: CrmView;
  /** Push a view, or replace the address when `replace` is true. */
  onNavigate: (next: CrmView, replace?: boolean) => void;
  /** The Refresh button of the page bumps it. */
  reloadToken?: number;
}) {
  const toast = useToast();
  const [forms, setForms] = useState<FormDef[] | null>(null);
  const [lists, setLists] = useState<FormsLists | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [asking, setAsking] = useState<{ kind: "delete" | "live"; form: FormDef } | null>(null);
  const on = gate === "on";

  const [attempt, setAttempt] = useState(0);
  const retry = () => {
    setError(null);
    setLoading(true);
    setAttempt((n) => n + 1);
  };

  useEffect(() => {
    if (!on) return;
    let live = true;
    const api = getFormsApi();
    Promise.all([api.list(), api.lists()])
      .then(([rows, vocab]) => {
        if (!live) return;
        setForms(rows);
        setLists(vocab);
        setError(null);
        setLoading(false);
      })
      .catch((e: unknown) => {
        if (!live) return;
        setError(message(e, "The forms did not load."));
        setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [on, reloadToken, attempt]);

  if (gate === "mirror" || gate === "off") {
    const line = GATE_LINES[gate];
    return <EmptyState icon="ClipboardList" message={line.message} hint={line.hint} />;
  }
  if (gate === "unknown") {
    return (
      <div className="space-y-2 p-4" role="status" aria-label="Loading forms">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-10 w-full" />
      </div>
    );
  }

  const put = (form: FormDef) => setForms((rows) => (rows ? rows.map((r) => (r.id === form.id ? form : r)) : rows));

  async function setStatus(form: FormDef, status: FormStatus): Promise<FormDef> {
    const out = await getFormsApi().setStatus(form.id, status);
    put(out);
    return out;
  }

  async function onRowAction(id: string, action: RowAction) {
    const form = forms?.find((f) => f.id === id);
    if (!form) return;
    if (action === "edit") return onNavigate(openForm(view, id));
    if (action === "embed") return onNavigate(openForm(view, id, "embed"));
    if (action === "delete") return setAsking({ kind: "delete", form });
    if (action === "reopen") return setAsking({ kind: "live", form });
    try {
      await setStatus(form, action === "pause" ? "draft" : "closed");
      toast.show({ key: "crm:forms", variant: "success", title: action === "pause" ? "Form paused" : "Form closed" });
    } catch (e) {
      toast.show({ key: "crm:forms", variant: "error", title: message(e, "The status did not change.") });
    }
  }

  async function confirm() {
    const ask = asking;
    setAsking(null);
    if (!ask) return;
    try {
      if (ask.kind === "delete") {
        await getFormsApi().remove(ask.form.id);
        setForms((rows) => (rows ? rows.filter((r) => r.id !== ask.form.id) : rows));
        toast.show({ key: "crm:forms", variant: "success", title: "Form deleted" });
      } else {
        await setStatus(ask.form, "live");
        toast.show({ key: "crm:forms", variant: "success", title: "Form is live" });
      }
    } catch (e) {
      toast.show({ key: "crm:forms", variant: "error", title: message(e, "That did not work.") });
    }
  }

  const dialogs = (
    <>
      <ConfirmDialog
        open={asking?.kind === "delete"}
        title="Delete this form?"
        subject={asking?.form.name}
        body="The form stops taking submissions, and the embed code stops working. Leads that it made stay in your CRM."
        confirmLabel="Delete form"
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={asking?.kind === "live"}
        title="Go live?"
        subject={asking?.form.name}
        body={LIVE_WORDS}
        confirmLabel="Go live"
        confirmVariant="primary"
        icon="Radio"
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(null)}
      />
    </>
  );

  if (view.form) {
    if (!lists || !forms) {
      return error ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center" role="alert">
          <p className="text-sm text-muted-foreground">{error}</p>
          <Button variant="secondary" size="sm" onClick={retry}>
            Try again
          </Button>
        </div>
      ) : (
        <div className="space-y-2 p-4" role="status" aria-label="Loading the form">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      );
    }
    const current = view.form === NEW_FORM ? null : (forms.find((f) => f.id === view.form) ?? undefined);
    if (current === undefined) {
      return (
        <EmptyState
          icon="ClipboardList"
          message="This form does not exist any more."
          action={{ label: "Back to forms", onClick: () => onNavigate(closeForm(view)) }}
        />
      );
    }
    return (
      <>
        <FormEditor
          key={view.form === NEW_FORM ? NEW_FORM : current?.id}
          form={current}
          lists={lists}
          tab={view.formTab ?? "edit"}
          onTab={(tab) => onNavigate(selectFormTab(view, tab), true)}
          onBack={() => onNavigate(closeForm(view))}
          onSave={async (draft: FormDraft) => {
            const api = getFormsApi();
            if (!current) {
              const made = await api.create(draft);
              setForms((rows) => [made, ...(rows ?? [])]);
              toast.show({ key: "crm:forms", variant: "success", title: "Form saved. Set it to Live when you are ready." });
              onNavigate(openForm(view, made.id), true);
              return made;
            }
            const out = await api.update(current.id, draft);
            put(out);
            toast.show({ key: "crm:forms", variant: "success", title: "Form saved" });
            return out;
          }}
          onStatus={(status) => (current ? setStatus(current, status) : Promise.reject(new Error("Save the form first.")))}
        />
        {dialogs}
      </>
    );
  }

  return (
    <>
      <FormsList
        forms={forms}
        lists={lists}
        loading={loading}
        error={error}
        onRetry={retry}
        onNew={() => onNavigate(openForm(view, NEW_FORM))}
        onAction={(id, action) => void onRowAction(id, action)}
      />
      {dialogs}
    </>
  );
}
