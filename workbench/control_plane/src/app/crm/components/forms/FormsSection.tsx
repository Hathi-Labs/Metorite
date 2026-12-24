"use client";

/**
 * The Forms tab of the CRM (CRM-M10, tasks 4934 and 4942).
 *
 * It owns the loads and the writes and picks what to draw from the address:
 * the list (`?tab=forms`), the editor of one form (`&form=<id>`, `&ftab=`) or
 * a new form (`&form=new`). It talks to `FormsApi`, and `formsApi.ts` gives it.
 *
 * WF-6a (task 5905): a form is built by talking too. The open form follows a
 * write of the chat, a form that the chat made opens here, and the assistant
 * knows which form is open (`followServer.ts`, `assistantFacts.ts`).
 *
 * WF-3a (task 6089): with `CRM_FORM_STUDIO_ORGS` on (`studio`), the list has a start box, each row can be
 * copied, and the editor has four steps. A sentence goes to the chat. A template and a copy save a draft here.
 *
 * A Mirror org and an org with the flag off get one honest line, never a
 * broken editor (`lib/forms/formsFlag.ts`).
 */

import { useEffect, useRef, useState } from "react";

import { shellChatOn } from "@/lib/shell/chatFlag";

import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Skeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useFrontendTool } from "@/hooks/useFrontendTool";
import { useAssistantFacts } from "@/lib/shell/assistant";
import { formsAssistantFacts } from "../../lib/forms/assistantFacts";
import { setShownForm } from "../../lib/forms/formCard";
import { newerDetail, OPEN_FORM_TOOL, openFormPlan, startSide } from "../../lib/forms/followServer";
import type { FormsGate } from "../../lib/forms/formsFlag";
import { getFormsApi } from "../../lib/forms/formsApi";
import { codeOfError, FORM_GONE, formsErrorMessage, PRIVACY_CODE } from "../../lib/forms/formsErrors";
import { formsDirty, mayOpenLate } from "../../lib/forms/leaveGuard";
import type { RowAction } from "../../lib/forms/listModel";
import { makeModuleOf, withTarget, type NewModuleAsk } from "../../lib/forms/moduleFromForm";
import { copyInput, sendSentence, templateModel, type TemplateId } from "../../lib/forms/templates";
import { toInput } from "../../lib/forms/editorState";
import { type moduleBody } from "../../lib/ownModules";
import { publishWords } from "../../lib/forms/publishWords";
import type { Form, FormIn, FormSummary, FormsLists } from "../../lib/forms/types";
import { closeForm, NEW_FORM, openForm, selectFormRange, selectFormTab, type CrmView } from "../../lib/urlState";
import { CrmError } from "../../lib/api";
import type { CreateRefusal } from "../NewModuleDialog";
import FormEditor, { CLOSE_WORDS, type StatusAction } from "./FormEditor";
import FormBanners from "./FormBanners";
import FormModuleDialog from "./FormModuleDialog";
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

/** The answer of the "New module" dialog when someone else saved the form. */
export const VERSION_WORDS = "Someone else saved this form. Close this window and look at their changes, then try again.";

export const STATUS_DONE: Record<StatusAction, string> = { publish: "Form is live", pause: "Form paused", close: "Form closed" };

/** The list of forms is on screen, with no form open. */
const stillOnList = (v: CrmView) => v.tab === "forms" && !v.form;

/** The list row of a full form. The 7 day count comes from the list only. */
function rowOf(form: Form, old?: FormSummary): FormSummary {
  const { id, name, target, status, updated_at } = form;
  return {
    id, name, target, status, updated_at,
    submissions_7d: old?.submissions_7d ?? 0,
    submissions_total: form.submissions_total,
    seen_host: form.seen_on?.[0]?.host ?? null,
    ...("pending" in form ? { has_pending: !!form.pending } : {}),
  };
}

export default function FormsSection({
  gate,
  landing = false,
  canMakeModule = false,
  studio = false,
  banners = false,
  drafts = false,
  kit = false,
  admin = false,
  memberEmail = null,
  view,
  onNavigate,
  reloadToken = 0,
}: {
  gate: FormsGate;
  /** `form_landing` of `GET /crm/mode`: the Page card shows (WF-4). */
  landing?: boolean;
  /** The member may make a module (`makeModuleOffered`), so "Where do submissions go?" offers one (WF-2d). */
  canMakeModule?: boolean;
  /** `form_studio` of `GET /crm/mode`: the start box and the four steps (WF-3a). */
  studio?: boolean;
  /** `form_retry` of `GET /crm/mode`: the editor shows the banners of FX-7 to FX-11 (task 5567). */
  banners?: boolean;
  /** `form_draft` of `GET /crm/mode`: a live form keeps its changes until Update (WF-3c). */
  drafts?: boolean;
  /** `form_kit` of `GET /crm/mode`: choose many, a rating and "show only if" (WF-3d). */
  kit?: boolean;
  /** A CRM admin. Only an admin changes a form in use, so each other member reads "Ask a CRM admin". */
  admin?: boolean;
  /** The address of the member. A template and a copy use it as the privacy contact (WF-3a). */
  memberEmail?: string | null;
  view: CrmView;
  /** Push a view, or replace the address when `replace` is true. */
  onNavigate: (next: CrmView, replace?: boolean) => void;
  /** The Refresh button of the page bumps it. */
  reloadToken?: number;
}) {
  const toast = useToast();
  const [fixPart, setFixPart] = useState<{ id: string; part: "target" | "fields" | "owner"; n: number } | null>(null);
  // A press on a banner belongs to the form on screen.
  useEffect(() => setFixPart(null), [view.form]);
  const [rows, setRows] = useState<FormSummary[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [lists, setLists] = useState<FormsLists | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // The full form that the editor opens. `form: null` with an `error` says why not.
  const [detail, setDetail] = useState<{ id: string; form: Form | null; error: string | null } | null>(null);
  const [asking, setAsking] = useState<
    { kind: "delete" | "close"; row: FormSummary } | { kind: "publish"; row: FormSummary; form: Form } | null
  >(null);
  const on = gate === "on";
  // The form that a publish from the list refused for its privacy contact.
  const [contactFor, setContactFor] = useState<string | null>(null);

  // The form that the chat opened last. The editor of that form starts on the Preview in a narrow pane.
  const [chatOpened, setChatOpened] = useState<string | null>(null);

  // WF-2d: the form that "New module" was picked in, and the version that the dialog saved.
  const [making, setMaking] = useState<NewModuleAsk | null>(null);
  const [makingNow, setMakingNow] = useState(false);
  const [madeForm, setMadeForm] = useState<Pick<Form, "id" | "version"> | null>(null);
  // The dialog is for one form. Another form in the URL closes it. The draft that this flow
  // makes is the same form, so it stays.
  useEffect(() => {
    setMaking((was) => {
      if (!was) return was;
      return view.form === (was.form ? was.form.id : NEW_FORM) ? was : null;
    });
  }, [view.form]);

  // WF-3a: the template that a save is making now.
  const [starting, setStarting] = useState<TemplateId | null>(null);
  // A copy is on its way. One mark for the templates and the copy, so a second press makes no second form.
  const [copying, setCopying] = useState(false);
  // The view that is on screen now, for an answer that comes late.
  const viewNow = useRef(view);
  viewNow.current = view;
  // Without the chat of the shell, "Make it" would open nothing.
  const [chatOn] = useState(() => shellChatOn());

  const [attempt, setAttempt] = useState(0);
  const retry = () => {
    setError(null);
    setDetail(null);
    setLoading(true);
    setAttempt((n) => n + 1);
  };

  useEffect(() => {
    if (!on) return;
    let live = true;
    const api = getFormsApi();
    Promise.all([api.list(), api.lists()])
      .then(([page, vocab]) => {
        if (!live) return;
        setRows(page.items);
        setCursor(page.next_cursor);
        setLists(vocab);
        setError(null);
        setLoading(false);
      })
      .catch((e: unknown) => {
        if (!live) return;
        setError(formsErrorMessage(e, "The forms did not load."));
        setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [on, reloadToken, attempt]);

  const openId = view.form && view.form !== NEW_FORM ? view.form : null;
  const held = openId !== null && detail?.id === openId;
  // WF-6b: a card of the chat for this form draws nothing while the tab shows the form.
  useEffect(() => {
    setShownForm(on ? openId : null);
    return () => setShownForm(null);
  }, [on, openId]);
  useEffect(() => {
    if (!on || !openId || held) return;
    let live = true;
    getFormsApi()
      .get(openId)
      .then((form) => live && setDetail({ id: openId, form, error: null }))
      .catch((e: unknown) => live && setDetail({ id: openId, form: null, error: formsErrorMessage(e, "The form did not load.") }));
    return () => {
      live = false;
    };
  }, [on, openId, held, attempt]);

  // WF-6a: a reload (a write of the chat, a return to the tab) reads the open form again. The editor
  // decides what to show. A read that fails keeps what is on screen, except a form that is gone.
  const readAt = useRef(reloadToken);
  useEffect(() => {
    if (!on || !openId || !held || readAt.current === reloadToken) return;
    readAt.current = reloadToken;
    let live = true;
    getFormsApi()
      .get(openId)
      .then((form) => live && setDetail((was) => newerDetail(was, form)))
      .catch((e: unknown) => live && formsErrorMessage(e) === FORM_GONE && setDetail({ id: openId, form: null, error: FORM_GONE }));
    return () => {
      live = false;
    };
  }, [on, openId, held, reloadToken]);

  useAssistantFacts(on ? formsAssistantFacts(held ? detail.form : null) : null);

  useFrontendTool({
    name: OPEN_FORM_TOOL,
    description: "Open a web form in the Forms tab of the CRM.",
    dispatched: true,
    handler: (args) => {
      const plan = openFormPlan(args, { on, openId, dirty: formsDirty() });
      if ("stay" in plan) return plan.stay;
      setChatOpened(plan.open);
      onNavigate(openForm(view, plan.open));
      return "opened";
    },
  });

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

  /** Take a form that the server answered into the list and the editor. */
  function adopt(form: Form): Form {
    setRows((all) => {
      if (!all) return all;
      return all.some((r) => r.id === form.id)
        ? all.map((r) => (r.id === form.id ? rowOf(form, r) : r))
        : [rowOf(form), ...all];
    });
    setDetail({ id: form.id, form, error: null });
    return form;
  }

  const say = (title: string, variant: "success" | "error" = "success") => toast.show({ key: "crm:forms", variant, title });

  /** `version` is the one that the member saw before a publish. */
  async function status(id: string, action: StatusAction, version: number): Promise<Form> {
    const api = getFormsApi();
    const out = adopt(await (action === "publish" ? api.publish(id, version) : api[action](id)));
    say(STATUS_DONE[action]);
    return out;
  }

  /**
   * Make the module of the dialog, and send the answers of the form there (WF-2d). A form that nobody saved
   * yet is saved as a draft first (`makeModuleOf`).
   */
  async function makeModule(body: ReturnType<typeof moduleBody>): Promise<CreateRefusal | null> {
    if (!making) return null;
    const api = getFormsApi();
    setMakingNow(true);
    let form = making.form;
    try {
      const made = await makeModuleOf(api, making, body, (draft) => {
        form = adopt(draft);
        setMaking({ form: draft, model: making.model, dirty: false });
        onNavigate(openForm(view, draft.id), true);
      });
      setLists((was) => (was ? withTarget(was, made.target) : was));
      setMadeForm(made.form);
      adopt(made.form);
      setMaking(null);
      say(`Made ${made.target.label}. This form sends its answers there.`);
      return null;
    } catch (e) {
      // Show the newer version of the form behind the dialog, so the next try starts from it.
      if (codeOfError(e) === "version_conflict" && form) {
        const id = form.id;
        void api.get(id).then((read) => setDetail((was) => newerDetail(was, read))).catch(() => undefined);
        return { message: VERSION_WORDS };
      }
      // The server says it in plain words, and it names the part.
      const said = e instanceof CrmError && e.status < 500 && e.status !== 404 ? e.message : formsErrorMessage(e);
      return { message: said, field: e instanceof CrmError ? (e.field ?? null) : null };
    } finally {
      setMakingNow(false);
    }
  }

  /** Ask before a publish, with what the form does now (WF-6a). The row of the list does not hold it. */
  async function askPublish(row: FormSummary) {
    try {
      setAsking({ kind: "publish", row, form: await getFormsApi().get(row.id) });
    } catch (e) {
      say(formsErrorMessage(e, "The form did not load."), "error");
    }
  }

  /** A draft from a template: no model call. It opens in the editor. */
  async function startFrom(id: TemplateId) {
    if (!lists || starting || copying) return;
    setStarting(id);
    try {
      const made = adopt(await getFormsApi().create(toInput(templateModel(id, lists, memberEmail))));
      // The member may have gone elsewhere while it saved. Then the draft waits in the list, and nothing moves.
      if (stillOnList(viewNow.current)) {
        say("Draft made. Change what you need, then publish it.");
        setChatOpened(null);
        onNavigate(openForm(viewNow.current, made.id));
      } else say("Draft made. It is in the list of forms.");
    } catch (e) {
      say(formsErrorMessage(e, "The form was not made."), "error");
    } finally {
      setStarting(null);
    }
  }

  /** A copy of a form, as a draft: it takes the editable part of the form, and no thank-you mail. */
  async function duplicate(row: FormSummary) {
    if (starting || copying) return;
    setCopying(true);
    try {
      const api = getFormsApi();
      const made = adopt(await api.create(copyInput(await api.get(row.id), memberEmail)));
      if (stillOnList(viewNow.current)) {
        say("Copy made as a draft.");
        setChatOpened(null);
        onNavigate(openForm(viewNow.current, made.id));
      } else say("Copy made as a draft. It is in the list of forms.");
    } catch (e) {
      say(formsErrorMessage(e, "The copy was not made."), "error");
    } finally {
      setCopying(false);
    }
  }

  function onRowAction(id: string, action: RowAction) {
    const row = rows?.find((r) => r.id === id);
    if (!row) return;
    // Open from a fresh read, so the editor holds the newest version.
    if (action === "edit" || action === "embed") {
      setChatOpened(null);
      setDetail(null);
      return onNavigate(openForm(view, id, action === "embed" ? "embed" : "edit"));
    }
    if (action === "pause") {
      void status(id, "pause", 0).catch((e: unknown) => say(formsErrorMessage(e), "error"));
      return;
    }
    if (action === "publish") return void askPublish(row);
    if (action === "duplicate") return void duplicate(row);
    setAsking({ kind: action, row });
  }

  async function confirm() {
    const ask = asking;
    setAsking(null);
    if (!ask) return;
    try {
      if (ask.kind === "delete") {
        await getFormsApi().remove(ask.row.id);
        setRows((all) => (all ? all.filter((r) => r.id !== ask.row.id) : all));
        say("Form deleted");
      } else {
        await status(ask.row.id, ask.kind, ask.kind === "publish" ? ask.form.version : 0);
        // With the steps on, a form that went live opens on Share, where the link and the code are (WF-3a).
        if (ask.kind === "publish" && studio && mayOpenLate(viewNow.current, ask.row.id)) onNavigate(openForm(viewNow.current, ask.row.id, "embed"));
      }
    } catch (e) {
      say(formsErrorMessage(e), "error");
      // Someone saved the form while the question was open. Ask again, with what it does now.
      if (codeOfError(e) === "version_conflict") return void askPublish(ask.row);
      // Take the member to the field. A fresh read gives the editor the newest version.
      if (codeOfError(e) === PRIVACY_CODE) {
        // Edits that began while the publish ran stay on screen. The toast says what is missing.
        if (studio && (formsDirty() || !mayOpenLate(viewNow.current, ask.row.id))) return;
        setContactFor(ask.row.id);
        setDetail(null);
        onNavigate(openForm(view, ask.row.id));
      }
    }
  }

  async function more() {
    try {
      const page = await getFormsApi().list(cursor);
      setRows((all) => [...(all ?? []), ...page.items.filter((r) => !all?.some((o) => o.id === r.id))]);
      setCursor(page.next_cursor);
    } catch (e) {
      say(formsErrorMessage(e), "error");
    }
  }

  const dialogs = (
    <>
      <ConfirmDialog
        open={asking?.kind === "delete"}
        title="Delete this form?"
        subject={asking?.row.name}
        body="The form and its code stop working. Leads that it made stay in your CRM."
        confirmLabel="Delete form"
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={asking?.kind === "publish"}
        title="Go live?"
        subject={asking?.row.name}
        body={asking?.kind === "publish" ? publishWords(asking.form, landing) : ""}
        confirmLabel="Go live"
        confirmVariant="primary"
        icon="Radio"
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={asking?.kind === "close"}
        title="Close this form?"
        subject={asking?.row.name}
        body={CLOSE_WORDS}
        confirmLabel="Close form"
        icon="CircleX"
        onConfirm={() => void confirm()}
        onCancel={() => setAsking(null)}
      />
    </>
  );

  if (view.form) {
    const isNew = view.form === NEW_FORM;
    const failed = error ?? (!isNew && held ? detail.error : null);
    if (failed === FORM_GONE) {
      return (
        <EmptyState
          icon="ClipboardList"
          message={FORM_GONE}
          action={{ label: "Back to forms", onClick: () => onNavigate(closeForm(view)) }}
        />
      );
    }
    if (failed) {
      return (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center" role="alert">
          <p className="text-sm text-muted-foreground">{failed}</p>
          <Button variant="secondary" size="sm" onClick={retry}>
            Try again
          </Button>
        </div>
      );
    }
    const current = !isNew && held ? detail.form : null;
    if (!lists || (!isNew && !current)) {
      return (
        <div className="space-y-2 p-4" role="status" aria-label="Loading the form">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      );
    }
    return (
      <>
        {banners && current ? (
          <FormBanners form={current} lists={lists} canFix={admin} onFix={(part) => setFixPart((p) => ({ id: current.id, part, n: (p?.n ?? 0) + 1 }))} />
        ) : null}
        <FormEditor
          key={view.form}
          form={current}
          failedAnswers={view.failedAnswers ?? false}
          fixPart={fixPart?.id === view.form ? fixPart : null}
          onFixed={() => setFixPart(null)}
          onAllAnswers={() => onNavigate({ ...view, failedAnswers: false }, true)}
          landingOn={landing}
          lists={lists}
          tab={view.formTab ?? "edit"}
          onTab={(tab) => onNavigate(selectFormTab(view, tab), true)}
          range={view.formRange ?? "all"}
          onRange={(range) => onNavigate(selectFormRange(view, range), true)}
          contactRefused={contactFor === view.form}
          startOn={startSide(chatOpened, isNew ? null : view.form)}
          onBack={() => {
            setChatOpened(null);
            setContactFor(null);
            setDetail(null);
            onNavigate(closeForm(view));
          }}
          onSayGone={(words) => say(words, "error")}
          onSeen={(id, seen) =>
            setRows((all) => all?.map((r) => (r.id === id ? { ...r, seen_host: seen[0]?.host ?? null } : r)) ?? all)
          }
          onSave={async (input: FormIn, version: number | null) => {
            const api = getFormsApi();
            if (!current || version === null) {
              const made = adopt(await api.create(input));
              say("Form saved as a draft. Publish it when you are ready.");
              onNavigate(openForm(view, made.id), true);
              return made;
            }
            const out = adopt(await api.update(current.id, input, version));
            setContactFor(null);
            say("Form saved");
            return out;
          }}
          drafts={drafts}
          kit={kit}
          canUpdate={admin}
          changeLog={studio && admin}
          onHistory={() => toast.dismiss("crm:forms")}
          onSaveDraft={async (keys, version, rebase) => {
            const out = adopt(await getFormsApi().savePending(view.form as string, keys, version, rebase));
            setContactFor(null);
            say(out.pending ? "Saved. Visitors do not see it yet." : "Saved. The form is the same as the live one.");
            return out;
          }}
          onUpdate={async (version) => {
            const out = adopt(await getFormsApi().updateLive(view.form as string, version));
            say(out.status === "paused" ? "Form updated" : "Your changes are live");
            return out;
          }}
          onDiscardDraft={async (version) => {
            const out = adopt(await getFormsApi().dropPending(view.form as string, version));
            say("Changes discarded");
            return out;
          }}
          onRestore={async (number, version) => {
            const out = await getFormsApi().restore(view.form as string, number, version);
            const { missing_pictures: _m, left_out: _l, ...form } = out;
            adopt(form as Form);
            say("You went back. Visitors do not see it yet.");
            return out;
          }}
          onStatus={(action, version) =>
            current ? status(current.id, action, version) : Promise.reject(new Error("Save the form first."))
          }
          onReload={async () => adopt(await getFormsApi().get(view.form as string))}
          onApproveMail={async (version) => adopt(await getFormsApi().approveMail(view.form as string, version))}
          studio={studio}
          memberEmail={memberEmail}
          onAskPublish={(made) => setAsking({ kind: "publish", row: rowOf(made), form: made })}
          onNewModule={canMakeModule ? setMaking : undefined}
          madeVersion={madeForm?.id === view.form ? madeForm.version : null}
          onRotate={async () => {
            const api = getFormsApi();
            const id = view.form as string;
            await api.rotateToken(id);
            say("New code made");
            return adopt(await api.get(id));
          }}
        />
        <FormModuleDialog ask={making} lists={lists} saving={makingNow} onClose={() => setMaking(null)} onMake={makeModule} />
        {dialogs}
      </>
    );
  }

  return (
    <>
      <FormsList
        forms={rows}
        targets={lists?.targets ?? []}
        hasMore={cursor !== null}
        onMore={() => void more()}
        loading={loading}
        error={error}
        onRetry={retry}
        onNew={() => onNavigate(openForm(view, NEW_FORM))}
        onAction={onRowAction}
        start={
          studio
            ? {
                onSentence: (words) => void sendSentence(words),
                onTemplate: (id) => void startFrom(id),
                busy: starting,
                sentence: chatOn,
              }
            : undefined
        }
      />
      {dialogs}
    </>
  );
}
