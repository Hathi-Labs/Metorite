"use client";

/**
 * The editor of one form (CRM-FORMS-UI, task 4934).
 *
 * Two tabs, Edit and Embed. Edit has the settings on the left and the live
 * preview on the right (a Settings and Preview switch on a phone). A Save bar
 * pins to the bottom with Save and Discard and a mark for edits not saved.
 * The rules are in `lib/forms/editorState.ts`. This file only draws them.
 */

import { useEffect, useId, useMemo, useRef, useState } from "react";

import UnsavedMark from "@/components/UnsavedMark";
import { StatusChip } from "@/components/StatusChip";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import {
  addField,
  blankModel,
  CAP_MAX,
  CAP_MIN,
  commonField,
  COMMON_FIELDS,
  dealTarget,
  DEFAULT_THANKS,
  canSave,
  isDirty,
  saveNote,
  MESSAGE_MAX,
  modelOf,
  moveField,
  NAME_MAX,
  newField,
  patchField,
  patchModel,
  removeField,
  setKind,
  setMapping,
  setTarget,
  targetSentence,
  toDraft,
  URL_MAX,
  validate,
  type FormModel,
  type Issue,
  type IssueSection,
} from "../../lib/forms/editorState";
import { FormsApiError } from "../../lib/forms/formsApiError";
import { installBackGuard, restoreBackGuard } from "../../lib/forms/backGuard";
import { setFormsDirty } from "../../lib/forms/leaveGuard";
import { STATUS_WORDS, statusAccentOf } from "../../lib/forms/listModel";
import type { FormDef, FormDraft, FormStatus, FormsHost, FormsLists } from "../../lib/forms/types";
import type { FormTab } from "../../lib/urlState";
import { Card } from "../SettingsCards";
import DomainsInput from "./DomainsInput";
import EmbedTab from "./EmbedTab";
import FieldRow from "./FieldRow";
import FormPreview from "./FormPreview";

export const LIVE_WORDS = "Anyone with the link can send you a submission.";
const LIVE_ACK_KEY = "crm:forms:live-ack";

function liveAcked(): boolean {
  try {
    return window.localStorage.getItem(LIVE_ACK_KEY) === "1";
  } catch {
    return false;
  }
}

function IssueLines({ issues }: { issues: Issue[] }) {
  return (
    <>
      {issues.map((i) => (
        <p key={i.message} className="text-xs text-destructive" role="alert">
          {i.message}
        </p>
      ))}
    </>
  );
}

export default function FormEditor({
  form,
  lists,
  tab,
  host,
  onTab,
  onSave,
  onStatus,
  onBack,
}: {
  /** Null makes a new form. */
  form: FormDef | null;
  lists: FormsLists;
  tab: FormTab;
  host?: FormsHost;
  onTab: (tab: FormTab) => void;
  onSave: (draft: FormDraft) => Promise<FormDef>;
  onStatus: (status: FormStatus) => Promise<FormDef>;
  onBack: () => void;
}) {
  const uid = useId();
  const initial = useMemo(() => (form ? modelOf(form) : blankModel(lists)), [form, lists]);
  const [baseline, setBaseline] = useState<FormModel>(initial);
  const [model, setModel] = useState<FormModel>(initial);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [clash, setClash] = useState(false);
  const [mobilePreview, setMobilePreview] = useState(false);
  const [leaving, setLeaving] = useState(false);
  // True when the dialog came from the browser Back button, so "Leave" goes back once more.
  const [fromBrowser, setFromBrowser] = useState(false);
  const leaveForGood = useRef(false);
  const [goLive, setGoLive] = useState(false);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [saved, setSaved] = useState<FormDef | null>(form);

  const dirty = isDirty(model, baseline);
  const issues = useMemo(() => validate(model, lists), [model, lists]);
  const bySection = (s: IssueSection) => (tried ? issues.filter((i) => i.section === s) : []);
  const fieldIssues = (id: string) => (tried ? issues.filter((i) => i.fieldId === id).map((i) => i.message) : []);
  const looseFieldIssues = bySection("fields").filter((i) => !i.fieldId);

  useEffect(() => {
    setFormsDirty(dirty);
    return () => setFormsDirty(false);
  }, [dirty]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  // The browser Back button asks first (`lib/forms/backGuard.ts`).
  useEffect(() => {
    if (!dirty) return;
    return installBackGuard(window, () => {
      if (leaveForGood.current) return;
      setFromBrowser(true);
      setLeaving(true);
    });
  }, [dirty]);

  const set = (patch: Partial<FormModel>) => {
    setModel((m) => patchModel(m, patch));
    setClash(false);
  };

  async function save() {
    setTried(true);
    setError(null);
    if (issues.length > 0) return;
    setSaving(true);
    try {
      const out = await onSave(toDraft(model));
      const next = modelOf(out);
      setSaved(out);
      setBaseline(next);
      setModel(next);
      setTried(false);
    } catch (e) {
      if (e instanceof FormsApiError && e.code === "name_clash") setClash(true);
      else setError(e instanceof Error ? e.message : "The form was not saved.");
    } finally {
      setSaving(false);
    }
  }

  function discard() {
    setModel(baseline);
    setTried(false);
    setError(null);
    setClash(false);
  }

  async function changeStatus(next: FormStatus, confirmed = false) {
    if (!saved || next === model.status) return;
    if (next === "live" && !confirmed && !liveAcked()) {
      setGoLive(true);
      return;
    }
    setStatusError(null);
    try {
      const out = await onStatus(next);
      setSaved(out);
      setModel((m) => ({ ...m, status: out.status }));
      setBaseline((b) => ({ ...b, status: out.status }));
    } catch (e) {
      setStatusError(e instanceof Error ? e.message : "The status did not change.");
    }
  }

  const note = saveNote(!!saved, dirty);
  const title = saved?.name || model.name.trim() || "New form";
  const target = model.target;
  const pipelines = [...lists.pipelines].sort((a, b) => a.position - b.position);
  const stages =
    target.kind === "deal"
      ? [...(pipelines.find((p) => p.id === target.pipeline_id)?.stages ?? [])].sort((a, b) => a.position - b.position)
      : [];

  const settings = (
    <div className="space-y-4">
      <Card title="Name" note="Only you see this name.">
        <div className="space-y-1 p-4">
          <label htmlFor={`${uid}-name`} className="block text-xs font-medium text-foreground">Form name</label>
          <Input
            id={`${uid}-name`}
            value={model.name}
            maxLength={NAME_MAX}
            placeholder="Website contact form"
            aria-required
            aria-invalid={clash || bySection("name").length > 0 ? true : undefined}
            onChange={(e) => set({ name: e.target.value })}
          />
          {clash ? <p className="text-xs text-destructive" role="alert">A form with this name already exists. Pick another name.</p> : null}
          <IssueLines issues={bySection("name")} />
        </div>
      </Card>

      <Card title="Where do submissions go?">
        <div className="space-y-3 p-4">
          <Tabs
            tabs={[
              { id: "lead", label: "Lead" },
              { id: "deal", label: "Deal" },
            ]}
            activeTab={model.target.kind}
            onTabChange={(id) => setModel((m) => setTarget(m, id === "lead" ? { kind: "lead" } : dealTarget(lists)))}
            variant="segmented"
            chrome="inline"
          />
          {target.kind === "deal" ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor={`${uid}-pipe`} className="block text-xs font-medium text-foreground">Pipeline</label>
                <SelectButton
                  id={`${uid}-pipe`}
                  label="Pipeline"
                  value={target.pipeline_id}
                  options={pipelines.map((p) => ({ value: p.id, label: p.name }))}
                  onChange={(v) => setModel((m) => patchModel(m, { target: dealTarget(lists, v) }))}
                  widthClass="w-full"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor={`${uid}-stage`} className="block text-xs font-medium text-foreground">Stage</label>
                <SelectButton
                  id={`${uid}-stage`}
                  label="Stage"
                  value={target.stage_id}
                  options={stages.map((s) => ({ value: s.id, label: s.name }))}
                  onChange={(v) => setModel((m) => patchModel(m, { target: { kind: "deal", pipeline_id: target.pipeline_id, stage_id: v } }))}
                  widthClass="w-full"
                />
              </div>
            </div>
          ) : null}
          <p className="text-sm text-muted-foreground">{targetSentence(model, lists)}</p>
          <IssueLines issues={bySection("target")} />
        </div>
      </Card>

      <Card title="Fields" note="What the visitor fills in. Saves to says where each answer goes in your CRM.">
        <div className="space-y-3 p-4">
          <ul className="space-y-3">
            {model.fields.map((f, i) => (
              <FieldRow
                key={f.id}
                field={f}
                index={i}
                count={model.fields.length}
                target={model.target}
                lists={lists}
                issues={fieldIssues(f.id)}
                onPatch={(patch) => setModel((m) => patchField(m, f.id, patch))}
                onKind={(kind) => setModel((m) => setKind(m, f.id, kind, lists))}
                onMap={(t) => setModel((m) => setMapping(m, f.id, t))}
                onMove={(dir) => setModel((m) => moveField(m, f.id, dir))}
                onRemove={() => setModel((m) => removeField(m, f.id))}
              />
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" icon="Plus" onClick={() => setModel((m) => addField(m, newField(m.fields)))}>
              Add field
            </Button>
            <span className="text-xs text-muted-foreground">Or add:</span>
            {COMMON_FIELDS.map((c) => (
              <Button
                key={c.id}
                variant="ghost"
                size="sm"
                onClick={() => setModel((m) => addField(m, commonField(c.id, m.target, m.fields)))}
              >
                {c.label}
              </Button>
            ))}
          </div>
          <IssueLines issues={looseFieldIssues} />
        </div>
      </Card>

      <Card title="Owner of new submissions">
        <div className="space-y-3 p-4">
          <Tabs
            tabs={[
              { id: "member", label: "One member" },
              { id: "round_robin", label: "Take turns" },
            ]}
            activeTab={model.owner_rule.kind}
            onTabChange={(id) =>
              set({
                owner_rule:
                  id === "member"
                    ? { kind: "member", email: lists.owners[0]?.email ?? "" }
                    : { kind: "round_robin", emails: lists.owners.slice(0, 2).map((o) => o.email) },
              })
            }
            variant="segmented"
            chrome="inline"
          />
          {model.owner_rule.kind === "member" ? (
            <div className="space-y-1">
              <label htmlFor={`${uid}-owner`} className="block text-xs font-medium text-foreground">Owner</label>
              <SelectButton
                id={`${uid}-owner`}
                label="Owner"
                value={model.owner_rule.email}
                options={lists.owners.map((o) => ({ value: o.email, label: o.name ?? o.email }))}
                onChange={(email) => set({ owner_rule: { kind: "member", email } })}
                widthClass="w-full sm:w-72"
              />
            </div>
          ) : (
            <fieldset className="space-y-1.5">
              <legend className="text-xs font-medium text-foreground">Members who take turns (pick two or more)</legend>
              <p className="text-xs text-muted-foreground">Each new lead goes to the next member in turn.</p>
              {lists.owners.map((o) => {
                const rule = model.owner_rule;
                const emails = rule.kind === "round_robin" ? rule.emails : [];
                return (
                  <label key={o.email} className="flex items-center gap-2 text-sm text-foreground">
                    <Checkbox
                      checked={emails.includes(o.email)}
                      onChange={(e) =>
                        set({
                          owner_rule: {
                            kind: "round_robin",
                            emails: e.target.checked ? [...emails, o.email] : emails.filter((x) => x !== o.email),
                          },
                        })
                      }
                    />
                    {o.name ?? o.email}
                  </label>
                );
              })}
            </fieldset>
          )}
          <IssueLines issues={bySection("owner")} />
        </div>
      </Card>

      <Card title="Where may the form show up?" note="Leave this empty to allow any website.">
        <div className="space-y-2 p-4">
          <DomainsInput domains={model.allowed_domains} onChange={(allowed_domains) => set({ allowed_domains })} />
          <IssueLines issues={bySection("domains")} />
        </div>
      </Card>

      <Card title="After the visitor sends it">
        <div className="space-y-3 p-4">
          <Tabs
            tabs={[
              { id: "message", label: "Show a message" },
              { id: "redirect", label: "Go to a web page" },
            ]}
            activeTab={model.thank_you.kind}
            onTabChange={(id) =>
              set({ thank_you: id === "message" ? { kind: "message", text: DEFAULT_THANKS } : { kind: "redirect", url: "https://" } })
            }
            variant="segmented"
            chrome="inline"
          />
          {model.thank_you.kind === "message" ? (
            <div className="space-y-1">
              <label htmlFor={`${uid}-thanks`} className="block text-xs font-medium text-foreground">Message</label>
              <Textarea
                id={`${uid}-thanks`}
                rows={3}
                maxLength={MESSAGE_MAX}
                value={model.thank_you.text}
                onChange={(e) => set({ thank_you: { kind: "message", text: e.target.value } })}
              />
              <p className="text-xs text-muted-foreground">{model.thank_you.text.length} of {MESSAGE_MAX} letters</p>
            </div>
          ) : (
            <div className="space-y-1">
              <label htmlFor={`${uid}-url`} className="block text-xs font-medium text-foreground">Web page address</label>
              <Input
                id={`${uid}-url`}
                type="url"
                inputMode="url"
                value={model.thank_you.url}
                maxLength={URL_MAX}
                placeholder="https://example.com/thanks"
                onChange={(e) => set({ thank_you: { kind: "redirect", url: e.target.value } })}
              />
              <p className="text-xs text-muted-foreground">Use https:// only.</p>
            </div>
          )}
          <IssueLines issues={bySection("thanks")} />
        </div>
      </Card>

      <Card title="Consent and limits">
        <div className="space-y-3 p-4">
          <div className="flex items-center justify-between gap-3">
            <span id={`${uid}-mk`} className="text-sm text-foreground">Show the marketing opt-in box</span>
            <Switch
              checked={model.show_marketing_box}
              onChange={(show_marketing_box) => set({ show_marketing_box })}
              label="Show the marketing opt-in box"
            />
          </div>
          <p className="text-xs text-muted-foreground">
            The box starts unticked for the visitor. The privacy notice and the opt-in text come from your organization&apos;s settings.
          </p>
          <div className="space-y-1">
            <label htmlFor={`${uid}-cap`} className="block text-xs font-medium text-foreground">Daily cap (optional)</label>
            <Input
              id={`${uid}-cap`}
              type="number"
              min={CAP_MIN}
              max={CAP_MAX}
              value={model.daily_cap ?? ""}
              placeholder="Server default"
              onChange={(e) => set({ daily_cap: e.target.value === "" ? null : Number(e.target.value) })}
              className="w-40"
            />
            <p className="text-xs text-muted-foreground">The most submissions that this form takes in one day. {CAP_MIN} to {CAP_MAX}. Empty uses the default.</p>
          </div>
          <IssueLines issues={bySection("consent")} />
        </div>
      </Card>
    </div>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col" data-forms-editor="">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-2.5">
        <Button
          variant="ghost"
          size="icon-sm"
          icon="ArrowLeft"
          aria-label="Back to forms"
          onClick={() => {
            if (!dirty) return onBack();
            setFromBrowser(false);
            setLeaving(true);
          }}
        />
        <h2 className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground" title={title}>{title}</h2>
        {dirty ? <UnsavedMark /> : null}
        {saved ? (
          <Tabs
            tabs={(["draft", "live", "closed"] as FormStatus[]).map((s) => ({ id: s, label: STATUS_WORDS[s] }))}
            activeTab={model.status}
            onTabChange={(id) => void changeStatus(id as FormStatus)}
            variant="segmented"
            chrome="inline"
          />
        ) : (
          <span className="inline-flex items-center gap-2 text-xs text-muted-foreground">
            <StatusChip accent={statusAccentOf("draft")} label={STATUS_WORDS.draft} />
            Save the form to take it live.
          </span>
        )}
      </header>
      {statusError ? <p className="border-b border-border px-4 py-1.5 text-xs text-destructive" role="alert">{statusError}</p> : null}
      <div className="border-b border-border px-4">
        <Tabs
          tabs={[
            { id: "edit", label: "Edit" },
            { id: "embed", label: "Embed", disabled: !saved, note: saved ? undefined : "Save the form first" },
          ]}
          activeTab={tab}
          onTabChange={(id) => {
            if (id === "embed" && !saved) return;
            onTab(id as FormTab);
          }}
          variant="underline"
          chrome="inline"
        />
        {!saved ? <p className="pb-2 text-xs text-muted-foreground">Save the form first. Then the Embed tab opens.</p> : null}
      </div>

      {tab === "embed" && saved ? (
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <div className="mx-auto max-w-3xl">
            <EmbedTab form={saved} host={host} />
          </div>
        </div>
      ) : (
        <>
          <div className="flex items-center gap-2 border-b border-border px-4 py-2 lg:hidden">
            <Tabs
              tabs={[
                { id: "settings", label: "Settings" },
                { id: "preview", label: "Preview" },
              ]}
              activeTab={mobilePreview ? "preview" : "settings"}
              onTabChange={(id) => setMobilePreview(id === "preview")}
              variant="segmented"
              chrome="inline"
            />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-4">
            <div className="mx-auto grid max-w-6xl items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
              <div className={mobilePreview ? "hidden lg:block" : ""}>{settings}</div>
              <div className={`${mobilePreview ? "" : "hidden lg:block"} lg:sticky lg:top-0`}>
                <FormPreview form={model} />
              </div>
            </div>
          </div>
          <footer className="flex flex-wrap items-center gap-3 border-t border-border bg-card px-4 py-2.5">
            <div className="min-w-0 flex-1 text-xs">
              {error ? (
                <span className="text-destructive" role="alert">{error} Your edits are kept.</span>
              ) : tried && issues.length > 0 ? (
                <span className="text-destructive" role="alert">
                  {issues.length === 1 ? "1 thing to fix before you save." : `${issues.length} things to fix before you save.`}
                </span>
              ) : note === "dirty" ? (
                <UnsavedMark label />
              ) : (
                <span className="text-muted-foreground">{note === "not_saved" ? "Not saved yet" : "All changes saved."}</span>
              )}
            </div>
            <Button variant="ghost" size="md" onClick={discard} disabled={!dirty || saving}>
              Discard
            </Button>
            <Button variant="primary" size="md" onClick={() => void save()} loading={saving} disabled={!canSave(!!saved, dirty)}>
              {saved ? "Save" : "Save form"}
            </Button>
          </footer>
        </>
      )}

      <ConfirmDialog
        open={leaving}
        title="Leave without saving?"
        body="You have changes that are not saved. If you leave now, you lose them."
        confirmLabel="Leave"
        cancelLabel="Keep editing"
        icon="LogOut"
        onConfirm={() => {
          setLeaving(false);
          if (fromBrowser) {
            // Drop the dirty state, so the guard is gone, then step back past the guard entry.
            leaveForGood.current = true;
            setFormsDirty(false);
            window.history.back();
          } else onBack();
        }}
        onCancel={() => {
          setLeaving(false);
          if (fromBrowser) restoreBackGuard(window);
          setFromBrowser(false);
        }}
      />
      <ConfirmDialog
        open={goLive}
        title="Go live?"
        body={LIVE_WORDS}
        confirmLabel="Go live"
        confirmVariant="primary"
        icon="Radio"
        onConfirm={() => {
          try {
            window.localStorage.setItem(LIVE_ACK_KEY, "1");
          } catch {
            /* A browser with no storage asks again. */
          }
          setGoLive(false);
          void changeStatus("live", true);
        }}
        onCancel={() => setGoLive(false)}
      />
    </div>
  );
}
