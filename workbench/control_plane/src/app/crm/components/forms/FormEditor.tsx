"use client";

/**
 * The editor of one form (CRM-M10, tasks 4934 and 4942).
 *
 * Three tabs, Edit, Share (the url key is `embed`) and Results. With the start box on (`studio`, WF-3a, task 6089)
 * they are four steps: Design (`edit`), Answers, Publish (`embed`) and Results, and one Publish button saves
 * and then asks. Edit has the settings on the left and the preview
 * on the right (a Settings and Preview switch on a phone). A Save bar pins to
 * the bottom with Save and Discard and a mark for edits not saved. A click on the page shows the settings of one
 * part only (WF-3b, `lib/forms/pagePick.ts`), and Escape shows the list of the questions again.
 *
 * The status changes only through Publish, Pause and Close. They are off while
 * there are unsaved edits, so a status change never hides the work of another
 * person. A form never goes back to draft, and a closed form cannot open again.
 * The rules are in `lib/forms/editorState.ts`. This file only draws them.
 */

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";

import UnsavedMark from "@/components/UnsavedMark";
import { StatusChip } from "@/components/StatusChip";
import Tabs from "@/components/Tabs";
import { useOrgBranding } from "@/components/OrgBrandLockup";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import Switch from "@/components/ui/Switch";
import {
  addField,
  blankModel,
  CAP_DEFAULT,
  CAP_MAX,
  CAP_MIN,
  commonField,
  COMMON_FIELDS,
  dealPlace,
  openStages,
  DEFAULT_THANKS,
  canSave,
  closesAtOf,
  closesDay,
  isDirty,
  isModuleTarget,
  saveNote,
  MESSAGE_MAX,
  modelOf,
  moveField,
  NAME_MAX,
  newField,
  patchField,
  pastCloseIssue,
  patchModel,
  PRIVACY_STEP,
  STEP_OF,
  removeField,
  requiredIssues,
  setMapping,
  setTarget,
  setType,
  stepToShow,
  targetSentence,
  toInput,
  URL_MAX,
  validate,
  type FormModel,
  type Issue,
  type IssueSection,
} from "../../lib/forms/editorState";
import { ownedBy } from "../../lib/forms/templates";
import { addSwitchQuestion, asksBeforeMove, followChoices, moveWords, retarget, routingIssues, rulesSentence } from "../../lib/forms/routing";
import { clashKeys, codeOfError, FORM_ERROR_WORDS, formsErrorMessage, PRIVACY_CODE } from "../../lib/forms/formsErrors";
import { clashesOf, draftBody, draftChanges, keepsDraft, restoredWords, shownForm, updateBody, updateNotes, savedWords, updateTitle, withoutKeys } from "../../lib/forms/drafts";
import { followRead, keepEdits, landAnswer, takeRead, type Held } from "../../lib/forms/followServer";
import { followRules, sourcesFor } from "../../lib/forms/kit";
import { LATE_PICTURE, placePicture } from "../../lib/forms/landing";
import { setFormsDirty } from "../../lib/forms/leaveGuard";
import { STATUS_WORDS, statusAccentOf } from "../../lib/forms/listModel";
import { livePick, type PagePick } from "../../lib/forms/pagePick";
import { FIX_FIRST, moduleIssues, type NewModuleAsk } from "../../lib/forms/moduleFromForm";
import { publishAsks, publishWords } from "../../lib/forms/publishWords";
import type { Form, FormIn, FormsLists } from "../../lib/forms/types";
import type { FormRange, FormTab } from "../../lib/urlState";
import { Card } from "../SettingsCards";
import ConsentWordingView from "./ConsentWordingView";
import ChipsInput, { ANY_SITE_WARNING, takeOrigins, takeTags } from "./ChipsInput";
import EmbedTab from "./EmbedTab";
import LeadPipelinePicker from "./LeadPipelinePicker";
import PlacePicker from "./PlacePicker";
import ResultsTab from "./ResultsTab";
import RoutingRules from "./RoutingRules";
import FieldRow from "./FieldRow";
import { MOVE_NOTE } from "./FormModuleDialog";
import FormPreview from "./FormPreview";
import LandingCard from "./LandingCard";
import PageLink from "./PageLink";
import LookCard from "./LookCard";
import PartSettings, { pickTitle, QuestionList, QUESTIONS_NOTE } from "./PartSettings";
import { ThankYouMailSection } from "./ThankYouMailCard";
import NewerVersionNotice from "./NewerVersionNotice";
import DraftBar, { ChangeList, ClashList } from "./DraftBar";
import HistoryPanel from "./HistoryPanel";

export const CLOSE_WORDS = "Closing is final. The form takes no more answers, and it cannot open again.";
export const CLOSED_NOTE = "A closed form cannot open again.";
export const DISCARD_WORDS = "Nobody but your team saw these changes. The form goes back to what visitors see now. You cannot undo this.";
export const DISCARD_BOTH = "The edits that you did not save go too.";
export const MODULE_WAITS = "This form has changes that are not published. Publish or discard them first. Then make the module.";
export const SAVE_FIRST = "Save or discard your changes first.";
export const PRIVACY_HINT = "Publish needs this address. The privacy notice tells visitors to write to it.";
export const NAME_HIDDEN = "Your page shows the headline, not this name.";
export const NAME_SHOWS = "Visitors read this name until you write a headline.";
export const MOVE_TITLE = "Change where answers go?";
export { MOVE_NOTE };
export type StatusAction = "publish" | "pause" | "close";
const LIVE_ACK_KEY = "crm:forms:live-ack";

function liveAcked(): boolean {
  try {
    return window.localStorage.getItem(LIVE_ACK_KEY) === "1";
  } catch {
    return false;
  }
}

/** A form with no privacy contact gets the address of the member. The publish question names it. */
function withContact(model: FormModel, email: string | null): FormModel {
  return email && !model.privacy_contact?.trim() ? { ...model, privacy_contact: email } : model;
}

function IssueLines({ issues }: { issues: Issue[] }) {
  return (
    <>
      {issues.map((i, n) => (
        <p key={`${n}-${i.message}`} className="text-xs text-destructive" role="alert">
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
  onTab,
  range = "all",
  onRange,
  onSave,
  onStatus,
  onReload,
  onRotate,
  onApproveMail,
  onBack,
  onSeen,
  onSayGone,
  contactRefused = false,
  landingOn = false,
  startOn = "settings",
  onNewModule,
  madeVersion = null,
  studio = false,
  memberEmail = null,
  onAskPublish,
  failedAnswers = false,
  onAllAnswers,
  fixPart = null,
  onFixed,
  drafts = false,
  kit = false,
  canUpdate = true,
  changeLog = false,
  onHistory,
  onSaveDraft,
  onUpdate,
  onDiscardDraft,
  onRestore,
}: {
  /** Null makes a new form. A newer version of the open form follows `lib/forms/followServer.ts`. */
  form: Form | null;
  lists: FormsLists;
  tab: FormTab;
  onTab: (tab: FormTab) => void;
  /** The range of dates of the Results step. The link holds it (task 6103). */
  range?: FormRange;
  onRange?: (range: FormRange) => void;
  /** `version` is null for a new form. */
  onSave: (input: FormIn, version: number | null) => Promise<Form>;
  /** `form_draft` of `GET /crm/mode` (WF-3c): a live form keeps its changes until Update. Off: a save is live, as before. */
  drafts?: boolean;
  /** `form_kit` of `GET /crm/mode` (WF-3d, task 6093): choose many, a rating and "show only if". */
  kit?: boolean;
  /** Keep `keys`, the whole draft of a live form. */
  onSaveDraft?: (keys: Partial<FormIn>, version: number, rebase?: string[]) => Promise<Form>;
  /** A CRM admin: Update, Discard and "Go back" show (WF-3c). */
  canUpdate?: boolean;
  /** History also shows who changed the form (task 5671). For a CRM admin with `studio`. */
  changeLog?: boolean;
  /** History opens. A message that is over the page goes away. */
  onHistory?: () => void;
  onUpdate?: (version: number) => Promise<Form>;
  onDiscardDraft?: (version: number) => Promise<Form>;
  onRestore?: (number: number, version: number) => Promise<Form & { missing_pictures: string[]; left_out: string[] }>;
  /** `version` is the one that the member saw, for a publish. */
  onStatus: (action: StatusAction, version: number) => Promise<Form>;
  /** Read the form again, after a version conflict. */
  onReload: () => Promise<Form>;
  /** Replace the public token, and answer the form after it. */
  onRotate: () => Promise<Form>;
  /** Approve the saved thank-you mail (S13d). It answers the form after it. */
  onApproveMail?: (version: number) => Promise<Form>;
  onBack: () => void;
  /** The Share tab read which websites loaded the form (UX-5). */
  onSeen?: (id: string, seen: NonNullable<Form["seen_on"]>) => void;
  /** Words that come after this editor is gone, so it cannot show them itself. */
  onSayGone?: (words: string) => void;
  /** A publish from the list got 422 `privacy_contact_required`. Open at the field. */
  contactRefused?: boolean;
  /** `form_landing` of `GET /crm/mode`: the Page card shows (WF-4). Off: no card. */
  landingOn?: boolean;
  /** The side of a narrow pane that the editor opens on. It is read once, so it never moves under a member who types. */
  startOn?: "settings" | "preview";
  /** Open the "New module" dialog for this form (WF-2d). Absent: the member may not make a module. */
  onNewModule?: (ask: NewModuleAsk) => void;
  /**
   * The version that the "New module" dialog saved. The editor shows it, over edits too, because the edits
   * of this screen are in it.
   */
  madeVersion?: number | null;
  /** `form_studio` of `GET /crm/mode` (WF-3a): the four steps and the one Publish button. Off: the three tabs, as before. */
  studio?: boolean;
  /** The address of the member. Publish needs a privacy contact, and a form with none gets this one (WF-3a). */
  memberEmail?: string | null;
  /** A new form was saved by Publish, so this editor is gone. The section shows the question of the publish. */
  onAskPublish?: (form: Form) => void;
  /** The Results step shows the failed answers only (task 5568). `onAllAnswers` shows each answer. */
  failedAnswers?: boolean;
  onAllAnswers?: () => void;
  /** A banner was pressed: show that part. `n` counts the presses (task 5567). */
  fixPart?: { part: "target" | "fields" | "owner"; n: number } | null;
  /** The part is on screen, so the press is done. */
  onFixed?: () => void;
}) {
  const uid = useId();
  const branding = useOrgBranding();
  const initial = useMemo(
    () => (form ? modelOf(shownForm(form, drafts)) : studio ? ownedBy(withContact(blankModel(lists), memberEmail), lists, memberEmail) : blankModel(lists)),
    [form, lists, studio, memberEmail, drafts],
  );
  const [baseline, setBaseline] = useState<FormModel>(initial);
  const [model, setModel] = useState<FormModel>(initial);
  // Bumps when the model is replaced, so a field row drops its typed text.
  const [generation, setGeneration] = useState(0);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [mobilePreview, setMobilePreview] = useState(startOn === "preview");
  const [leaving, setLeaving] = useState(false);
  // A publish holds the form that its question shows, so a newer save of the chat does not go live unseen (WF-6a).
  const [asking, setAsking] = useState<"close" | "move" | "discard" | { publish: Form } | { update: Form } | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  // WF-3c: the keys that an Update refused because the live form changed, what a "Go back" did, and History.
  const [clash, setClash] = useState<string[]>([]);
  const [restored, setRestored] = useState<string[]>([]);
  const [history, setHistory] = useState(false);
  const [changing, setChanging] = useState(false);
  const [saved, setSaved] = useState<Form | null>(form);
  // The server answered 409 `mail_off`: the thank-you mail is off for the org (S13d).
  const [mailOff, setMailOff] = useState(false);
  // "New module" was picked while the form has something to fix (WF-2d).
  const [fixFirst, setFixFirst] = useState(false);
  // Counts the refusals that name the privacy contact. 0: none. Each new one moves the focus again.
  const [contactAsk, setContactAsk] = useState(contactRefused ? 1 : 0);

  // The step on screen. Without the flag, Answers is Edit. A form that is not saved has no Results, and with no flag no Share.
  const step: FormTab = studio
    ? !saved && (tab === "results" || tab === "embed") ? "edit" : tab
    : tab === "answers" || (!saved && tab !== "edit") ? "edit" : tab;

  const dirty = isDirty(model, baseline);
  const ruleIssues = useMemo(() => routingIssues(model, lists), [model, lists]);
  const past = useMemo(() => pastCloseIssue(model, baseline), [model, baseline]);
  const issues = useMemo(() => [...validate(model, lists), ...ruleIssues, ...(past ? [past] : [])], [model, lists, ruleIssues, past]);
  // WF-3a: what a publish needs and a save does not. A publish without it gets 422 `required_unmapped`.
  const [gate, setGate] = useState<Issue[]>([]);
  useEffect(() => setGate((g) => (g.length > 0 ? [] : g)), [model]);
  // WF-3b: the part that the member picked on the page or in the list of the questions. Null shows the list.
  const [pick, setPick] = useState<PagePick | null>(null);
  // The scroll box of Design and Answers. A new step starts at the top.
  const scroller = useRef<HTMLDivElement>(null);
  useEffect(() => scroller.current?.scrollTo?.({ top: 0 }), [tab]);
  // Another step ends the pick, so a return to Design shows the list and takes no focus (WF-3b).
  useEffect(() => setPick(null), [step]);
  // A banner of the form points at one part. Go to its step and end the pick, then bring the part into view ONCE.
  useEffect(() => {
    if (!fixPart) return;
    setMobilePreview(false);
    setPick(null);
    const home = studio ? STEP_OF[fixPart.part] : "edit";
    if (step !== home) onTab(home);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fixPart]);
  useEffect(() => {
    if (!fixPart || mobilePreview || pick || step !== (studio ? STEP_OF[fixPart.part] : "edit")) return;
    const part = scroller.current?.querySelector(`[data-forms-part="${fixPart.part}"]`);
    if (!part) return;
    part.scrollIntoView({ block: "start" });
    onFixed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fixPart, step, mobilePreview, pick]);
  // A publish that the CRM would refuse shows its words. Bring them into view.
  useEffect(() => {
    if (gate.length > 0) scroller.current?.querySelector("[data-forms-gate]")?.scrollIntoView({ block: "center" });
  }, [gate, tab]);
  const bySection = (s: IssueSection) => (tried ? issues.filter((i) => i.section === s) : []);
  const fieldIssues = (key: string) => (tried ? issues.filter((i) => i.fieldKey === key).map((i) => i.message) : []);
  const looseFieldIssues = bySection("fields").filter((i) => !i.fieldKey);

  const at = studio && step === "edit" ? livePick(landingOn || pick?.kind !== "page" ? pick : null, model) : null;
  const root = useRef<HTMLDivElement>(null);
  function pickPart(next: PagePick) {
    setPick(next);
    setMobilePreview(false);
    scroller.current?.scrollTo?.({ top: 0 });
  }
  // The question that was open, for the focus after Escape. Empty: the first one.
  const backTo = useRef<string | null>(null);
  /** Show the list again, with the focus on the question that was open. */
  const unpick = useCallback(() => {
    if (pick) backTo.current = pick.kind === "question" ? pick.key : "";
    setPick(null);
  }, [pick]);
  useEffect(() => {
    if (pick || backTo.current === null) return;
    const rows = [...(root.current?.querySelectorAll<HTMLElement>("[data-forms-question]") ?? [])];
    const row = rows.find((r) => r.dataset.formsQuestion === backTo.current) ?? rows[0];
    backTo.current = null;
    row?.querySelector("button")?.focus();
  }, [pick]);
  // A picked question that is gone ends the pick, so a new question with its key does not open by itself.
  const dead = pick !== null && step === "edit" && at === null;
  useEffect(() => {
    if (!dead) return;
    // The chat can take a question away while the member types there. Then the focus stays where it is.
    const el = document.activeElement;
    if (!el || el === document.body || root.current?.contains(el)) unpick();
    else setPick(null);
  }, [dead, unpick]);
  const picked = at !== null;
  useEffect(() => {
    if (!picked) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      // Not for a dialog, an open list or the chat: they take Escape for themselves.
      const mine = el === document.body ? !document.querySelector('[aria-modal="true"]') : !!el && !!root.current?.contains(el);
      if (e.key !== "Escape" || e.isComposing || !mine || el?.closest('[aria-expanded="true"]')) return;
      unpick();
    };
    // In the capture phase, so a list that closes on this key still reads as open.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [picked, unpick]);

  /** Show the Edit settings, then the effect below moves to the field. */
  function pointToContact(e: unknown) {
    // The member may have pressed Back while the call ran. Then nothing pulls the member back.
    if (codeOfError(e) !== PRIVACY_CODE || !here.current) return;
    setContactAsk((n) => n + 1);
    setMobilePreview(false);
    const at = studio ? PRIVACY_STEP : "edit";
    if (step !== at) onTab(at);
  }
  // A step that the privacy field is on: Answers with the flag on, else Edit.
  const privacyStep = studio ? PRIVACY_STEP : "edit";
  useEffect(() => {
    if (!contactAsk || step !== privacyStep) return;
    // The question of the publish may still be closing. WebKit gives its focus back late, so wait until it is gone.
    let frame = requestAnimationFrame(function point() {
      if (document.querySelector('[aria-modal="true"]')) {
        frame = requestAnimationFrame(point);
        return;
      }
      const input = document.getElementById(`${uid}-privacy`);
      input?.scrollIntoView({ block: "center" });
      input?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [contactAsk, step, privacyStep, uid]);
  // A publish from the list opens the editor on Design. The field is on another step, so go there once.
  useEffect(() => {
    if (studio && contactRefused && step !== privacyStep) onTab(privacyStep);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
  // Browser Back from an edited form is not guarded. A router-level leave guard is a later slice.

  // The model on screen now, for an answer that comes after more typing (the save race).
  const latest = useRef(model);
  latest.current = model;

  // The first save of a new form opens another editor, and Back closes this one. A picture can still arrive then.
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  const sayLate = (words: string) => (here.current ? setError(words) : onSayGone?.(words));

  /** Take the answer of a call that began with `started`. Words typed since then stay, and show as unsaved. */
  function land(started: FormModel, out: Form): Form {
    const held = landAnswer(started, latest.current, out, drafts);
    hold(held);
    if (!isDirty(held.model, held.baseline)) setGeneration((n) => n + 1);
    setTried(false);
    setError(null);
    setContactAsk(0);
    return out;
  }

  function hold(next: Held) {
    setSaved(next.saved);
    setBaseline(next.baseline);
    setModel(next.model);
  }

  /** Take the form of the server as the new saved state. */
  function replace(out: Form) {
    hold(takeRead(out, drafts));
    setGeneration((n) => n + 1);
    setTried(false);
    setError(null);
    setContactAsk(0);
  }

  // WF-6a: the chat saved a newer version of this form. With no edits it shows at once, in the same
  // tab and place. A save or a status change of this editor answers with its own version.
  const follow = saving || changing ? "none" : followRead({ saved, baseline, model }, form, drafts);
  if (form && follow === "take") replace(form);
  else if (form && follow !== "none" && form.version === madeVersion) replace(form);
  else if (form && follow === "keep") hold(keepEdits({ saved, baseline, model }, form, drafts));

  const set = (patch: Partial<FormModel>) => setModel((m) => patchModel(m, patch));

  /**
   * Save the edits. A save that moves a form in use asks first (WF-2a). It answers the saved form, or null
   * when nothing was saved. With the steps on, a problem opens the step that holds it (WF-3a).
   */
  async function save(moveAgreed = false, base: FormModel = model): Promise<Form | null> {
    setTried(true);
    setError(null);
    setStatusError(null);
    const found = base === model ? issues : [...validate(base, lists), ...routingIssues(base, lists), ...[pastCloseIssue(base, baseline)].filter((i): i is Issue => !!i)];
    if (found.length > 0) {
      if (studio) {
        // The preview may cover the settings in a narrow pane. Show the step that holds the problem.
        setMobilePreview(false);
        setPick(null);
        onTab(stepToShow(found, step));
      }
      return null;
    }
    // WF-3c: a change of a live form moves nothing before Update, and Update says where answers go.
    const draft = keepsDraft(saved, drafts) && onSaveDraft ? saved : null;
    if (!moveAgreed && !draft && asksBeforeMove(saved, base, baseline)) {
      setAsking("move");
      return null;
    }
    setSaving(true);
    try {
      const started = base;
      if (draft && onSaveDraft) {
        const out = await onSaveDraft(draftBody(draft, baseline, base), draft.version);
        setRestored([]);
        return land(started, out);
      }
      return land(started, await onSave(toInput(base), saved?.version ?? null));
    } catch (e) {
      if (codeOfError(e) === "version_conflict") setConflict(true);
      else setError(formsErrorMessage(e, "The form was not saved."));
      // The rest of the form must still save, so the mail goes back to what is saved.
      if (codeOfError(e) === "mail_off") {
        setMailOff(true);
        setModel((m) => patchModel(m, { confirmation_mail: baseline.confirmation_mail }));
      }
      pointToContact(e);
      return null;
    } finally {
      setSaving(false);
    }
  }

  /** "New module": the dialog opens when nothing in the form stops the save of it (WF-2d). */
  function newModule() {
    if (keepsDraft(saved, drafts) && (dirty || saved?.pending)) return setStatusError(MODULE_WAITS);
    const stop = moduleIssues(model, lists, !saved);
    if (stop.length > 0) {
      setTried(true);
      setFixFirst(true);
      // The marked question may be on another step (WF-3a).
      if (studio) {
        setMobilePreview(false);
        setPick(null);
        onTab(stepToShow(stop, step));
      }
      return;
    }
    setFixFirst(false);
    onNewModule?.({ form: saved, model, dirty });
  }

  function discard() {
    setModel(baseline);
    setGeneration((n) => n + 1);
    setTried(false);
    setError(null);
    setStatusError(null);
    setContactAsk(0);
  }

  async function reload() {
    setConflict(false);
    try {
      replace(await onReload());
    } catch (e) {
      setError(formsErrorMessage(e, "The form did not load."));
    }
  }

  /** Run a status change or a token change, and adopt what the server answers. */
  async function act(run: () => Promise<Form>, ask: "publish" | null = null, live = false) {
    setStatusError(null);
    setChanging(true);
    try {
      const started = model;
      land(started, await run());
      // A form that went live opens on Share, where its link and its code are (WF-3a).
      if (live && studio && here.current) {
        setMobilePreview(false);
        scroller.current?.scrollTo?.({ top: 0 });
        onTab("embed");
      }
      if (ask === "publish") {
        try {
          window.localStorage.setItem(LIVE_ACK_KEY, "1");
        } catch {
          /* A browser with no storage asks again. */
        }
      }
    } catch (e) {
      if (codeOfError(e) === "version_conflict") setConflict(true);
      // A key that this editor cannot show as a choice has its own words.
      else if (codeOfError(e) === "live_changed" && saved && clashesOf(saved, clashKeys(e), lists).length > 0) setClash(clashKeys(e));
      else setStatusError(formsErrorMessage(e, "The status did not change."));
      pointToContact(e);
    } finally {
      setChanging(false);
    }
  }

  function publish() {
    if (!saved) return;
    if (publishAsks(saved, liveAcked())) setAsking({ publish: saved });
    else void act(() => onStatus("publish", saved.version), null, true);
  }

  /**
   * The one Publish button (WF-3a): it saves what changed, then shows the question of a publish. A form with
   * no privacy contact takes the address of the member first, and the question names it.
   */
  async function publishNow() {
    setStatusError(null);
    const base = withContact(model, memberEmail);
    const need = requiredIssues(base, lists);
    if (need.length > 0) {
      setTried(true);
      setGate(need);
      setMobilePreview(false);
      setPick(null);
      return onTab(stepToShow(need, step));
    }
    let ready = saved;
    if (!saved || dirty || base !== model) {
      if (base !== model) {
        // The edits that the member makes from now on go on top of this model.
        latest.current = base;
        setModel(base);
      }
      const isNew = !saved;
      const out = await save(false, base);
      if (!out) return;
      // A new form opens a second editor after its first save, and this one is gone. The section asks.
      if (isNew) return onAskPublish?.(out);
      ready = out;
    }
    if (!ready) return;
    if (publishAsks(ready, liveAcked())) setAsking({ publish: ready });
    else void act(() => onStatus("publish", ready.version), null, true);
  }

  /** Make the draft of a live form live (WF-3c): save what changed, check what a publish needs, then ask. */
  async function updateNow() {
    setStatusError(null);
    const need = requiredIssues(model, lists);
    if (need.length > 0) {
      setTried(true);
      setGate(need);
      setMobilePreview(false);
      setPick(null);
      return onTab(stepToShow(need, step));
    }
    const ready = dirty ? await save() : saved;
    // Edits that end where the live form is leave nothing to update.
    if (ready?.pending) setAsking({ update: ready });
  }

  /** Take parts out of the draft, or keep them over what is live now, after the live form changed. */
  async function settle(keys: string[], mine: boolean) {
    if (!saved || !onSaveDraft) return;
    const held = saved.pending ?? {};
    await act(async () => {
      // One request, so a request that fails loses no change.
      const out = mine ? await onSaveDraft(held, saved.version, keys) : await onSaveDraft(withoutKeys(held, keys), saved.version);
      setClash((all) => all.filter((k) => !keys.includes(k)));
      return out;
    });
  }

  async function goBack(number: number) {
    if (!saved || !onRestore) return;
    // The answer of the call is the form on screen, so the read of the section waits.
    setChanging(true);
    try {
      const { missing_pictures, left_out, ...out } = await onRestore(number, saved.version);
      replace(out as Form);
      setClash([]);
      setPick(null);
      setRestored(restoredWords(out as Form, missing_pictures, left_out));
      setHistory(false);
      onTab("edit");
      setMobilePreview(true);
    } catch (e) {
      if (codeOfError(e) !== "version_conflict") throw e;
      setHistory(false);
      setConflict(true);
    } finally {
      setChanging(false);
    }
  }

  const asked = asking !== null && typeof asking === "object" && "publish" in asking ? asking.publish : null;
  const updating = asking !== null && typeof asking === "object" && "update" in asking ? asking.update : null;
  const keeps = keepsDraft(saved, drafts);
  const waiting = keeps && (dirty || !!saved?.pending);
  const clashes = saved && clash.length > 0 ? clashesOf(saved, clash, lists) : [];
  // The last choice is made, so Update is next. It takes the focus when it is on again.
  const chose = useRef(false);
  useEffect(() => {
    if (clashes.length > 0) chose.current = true;
    else if (chose.current && !changing) {
      chose.current = false;
      root.current?.querySelector<HTMLElement>("[data-forms-update]")?.focus();
    }
  }, [clashes.length, changing]);
  const note = saveNote(!!saved, dirty);
  const title = saved?.name || model.name.trim() || "New form";
  const pipelines = [...lists.pipelines].sort((a, b) => a.position - b.position);
  const stages = openStages(pipelines.find((p) => p.id === model.deal_pipeline_id));
  // A closed form takes no answers, so the route refuses a move of it (WF-2a).
  const placeLocked = saved?.status === "closed";

  const staleContact = (model.privacy_contact?.trim() || null) !== (saved?.privacy_contact ?? null);

  // Only the notice depends on the contact, so a typed change drops the notice alone.
  const wording = saved?.consent_wording;
  const previewWording = wording && staleContact ? { ...wording, notice: null } : wording;

  const lookCard = (
    <LookCard noLogo={branding !== null && !branding.logo}
      only={at?.kind === "words" ? "words" : at?.kind === "look" ? "look" : undefined}
      design={model.design ?? {}}
      formName={model.name}
      onChange={(patch) => setModel((m) => patchModel(m, { design: { ...m.design, ...patch } }))}
      kit={kit}
      landing={landingOn && !!model.landing}
      onPicture={(id, was) => {
        // A save, another picture or another tab can come while the file goes up.
        const now = latest.current.design ?? {};
        if (here.current && (now.picture ?? "") === was && now.look === "picture") set({ design: { ...now, picture: id } });
        else sayLate(LATE_PICTURE);
      }}
      onSay={sayLate}
      pageLink={kit && saved?.status === "live" ? <PageLink formId={saved.id} token={saved.token} /> : null}
    >
      <IssueLines issues={bySection("look")} />
    </LookCard>
  );

  const landingCard =
    landingOn ? (
      <LandingCard
        landing={model.landing ?? null}
        onChange={(landing) => setModel((m) => patchModel(m, { landing }))}
        onLate={(was, id) => {
          const landing = here.current ? placePicture(latest.current.landing, was, id) : null;
          if (landing) set({ landing });
          else sayLate(LATE_PICTURE);
        }}
        onSay={sayLate}
      >
        <IssueLines issues={bySection("landing")} />
      </LandingCard>
    ) : null;

  const nameCard = (
    <Card title="Name" note={model.design?.headline?.trim() ? NAME_HIDDEN : NAME_SHOWS}>
      <div className="space-y-1 p-4">
        <label htmlFor={`${uid}-name`} className="block text-xs font-medium text-foreground">Form name</label>
        <Input
          id={`${uid}-name`}
          value={model.name}
          maxLength={NAME_MAX}
          placeholder="Website contact form"
          aria-required
          aria-invalid={bySection("name").length > 0 ? true : undefined}
          onChange={(e) => set({ name: e.target.value })}
        />
        <IssueLines issues={bySection("name")} />
      </div>
    </Card>
  );

  const placeCard = (
    <Card title="Where do submissions go?">
      <div className="space-y-3 p-4">
        <PlacePicker
          id={`${uid}-place`}
          target={model.target}
          targets={lists.targets}
          locked={placeLocked}
          onPick={(id) => setModel((m) => retarget(setTarget(m, id, lists), lists))}
          onNew={onNewModule && !placeLocked ? newModule : undefined}
        />
        {fixFirst && moduleIssues(model, lists, !saved).length > 0 ? (
          <p className="text-xs text-destructive" role="alert">{FIX_FIRST}</p>
        ) : null}
        {isModuleTarget(model.target) ? null : (
          <RoutingRules
            key={generation}
            model={model}
            lists={lists}
            locked={placeLocked}
            issues={ruleIssues}
            onStart={setModel}
            onChange={(routing) => set({ routing })}
            onAddQuestion={() => setModel((m) => addSwitchQuestion(m, lists))}
          >
            {model.target === "lead" ? (
              <LeadPipelinePicker
                id={`${uid}-leadpipe`}
                pipelines={lists.leadPipelines ?? []}
                value={model.lead_pipeline_id}
                locked={placeLocked}
                onChange={(v) => set({ lead_pipeline_id: v })}
              />
            ) : null}
            {model.target === "deal" ? (
              <div className="grid gap-3 @md:grid-cols-2">
                <div className="space-y-1">
                  <label htmlFor={`${uid}-pipe`} className="block text-xs font-medium text-foreground">Pipeline</label>
                  <SelectButton
                    id={`${uid}-pipe`}
                    label="Pipeline"
                    value={model.deal_pipeline_id ?? ""}
                    options={pipelines.map((p) => ({ value: p.id, label: p.name }))}
                    onChange={(v) => set(dealPlace(lists, v))}
                    disabled={placeLocked}
                    widthClass="w-full"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor={`${uid}-stage`} className="block text-xs font-medium text-foreground">Stage</label>
                  <SelectButton
                    id={`${uid}-stage`}
                    label="Stage"
                    value={model.deal_stage_id ?? ""}
                    options={stages.map((s) => ({ value: s.id, label: s.name }))}
                    onChange={(v) => set({ deal_stage_id: v })}
                    disabled={placeLocked}
                    widthClass="w-full"
                  />
                </div>
              </div>
            ) : null}
          </RoutingRules>
        )}
        <p className="break-words text-sm text-muted-foreground">{model.routing ? rulesSentence(model, lists) : targetSentence(model, lists)}</p>
        <IssueLines issues={bySection("target")} />
      </div>
    </Card>
  );

  const fieldRow = (key: string, as?: "div") => {
    const i = model.fields.findIndex((x) => x.key === key);
    const f = model.fields[i];
    if (!f) return null;
    return (
      <FieldRow
        key={`${generation}:${f.key}`}
        as={as}
        field={f}
        index={i}
        count={model.fields.length}
        target={model.target}
        lists={lists}
        issues={fieldIssues(f.key)}
        kit={kit}
        sources={model.routing?.field_key === f.key ? [] : sourcesFor(model.fields, f.key)}
        onPatch={(patch) =>
          setModel((m) => {
            const next = patchField(m, f.key, patch);
            return followRules(m, followChoices(m, next));
          })
        }
        onType={(type) => setModel((m) => setType(m, f.key, type, lists))}
        onMap={(mapping) => setModel((m) => setMapping(m, f.key, mapping))}
        onMove={(dir) => setModel((m) => moveField(m, f.key, dir))}
        onRemove={() => setModel((m) => removeField(m, f.key))}
      />
    );
  };

  const fieldsCard = (
    <Card
      title={studio ? "Questions" : "Fields"}
      note={studio ? QUESTIONS_NOTE : "What the visitor fills in. Saves to says where each answer goes in your CRM."}
    >
      <div className="space-y-3 p-4">
        {studio ? (
          model.fields.length > 0 ? (
            <QuestionList
              fields={model.fields}
              issuesOf={fieldIssues}
              onPick={(key) => pickPart({ kind: "question", key })}
              onMove={(key, dir) => setModel((m) => moveField(m, key, dir))}
              onRemove={(key) => setModel((m) => removeField(m, key))}
            />
          ) : null
        ) : (
          <ul className="space-y-3">{model.fields.map((f) => fieldRow(f.key))}</ul>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            icon="Plus"
            onClick={() => {
              if (!studio) return setModel((m) => addField(m, newField(m.fields)));
              // The new question has no words yet, so its settings open at once.
              const made = newField(latest.current.fields);
              setModel((m) => addField(m, made));
              pickPart({ kind: "question", key: made.key });
            }}
          >
            {studio ? "Add question" : "Add field"}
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
        <div data-forms-gate="">
          <IssueLines issues={gate} />
        </div>
      </div>
    </Card>
  );

  const ownerCard = (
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
              widthClass="w-full @md:w-72"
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
  );

  const originsCard = (
    <Card title="Where may the form show up?" note="Leave this empty to allow any website.">
      <div className="space-y-2 p-4">
        <ChipsInput
          label="Websites that may show the form"
          listLabel="Allowed websites"
          values={model.allowed_origins}
          onChange={(allowed_origins) => set({ allowed_origins })}
          take={takeOrigins}
          placeholder="www.example.com"
          hint="Press Enter or type a comma to add one. www and the bare name are two different websites."
          emptyWarning={ANY_SITE_WARNING}
        />
        <IssueLines issues={bySection("origins")} />
      </div>
    </Card>
  );

  const tagsCard = (
    <Card title="Source tags" note="Optional. A tag tells you which link brought a lead, such as poster or newsletter.">
      <div className="space-y-2 p-4">
        <ChipsInput
          label="Tags"
          listLabel="Source tags"
          values={model.source_tags}
          onChange={(source_tags) => set({ source_tags })}
          take={takeTags}
          placeholder="poster"
          hint="The Share tab gives a link and a QR code for each tag."
        />
        <IssueLines issues={bySection("tags")} />
      </div>
    </Card>
  );

  const afterCard = (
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
  );

  const mailCard = (
    <ThankYouMailSection
      mail={model.confirmation_mail ?? null}
      saved={saved}
      fields={model.fields}
      formName={model.name}
      dirty={dirty}
      waits={keeps && !!saved?.pending && "confirmation_mail" in saved.pending}
      unavailable={mailOff}
      issues={bySection("mail").map((i) => i.message)}
      onChange={(confirmation_mail) => set({ confirmation_mail })}
      onApprove={async (version) => {
        if (!onApproveMail) return;
        const started = model;
        land(started, await onApproveMail(version));
      }}
      onUnavailable={() => setMailOff(true)}
    />
  );

  const consentCard = (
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
          The box starts unticked for the visitor. It shows only when the form has an Email field.
        </p>
        <div className="space-y-1">
          <label htmlFor={`${uid}-cap`} className="block text-xs font-medium text-foreground">Daily cap</label>
          <Input
            id={`${uid}-cap`}
            type="number"
            min={CAP_MIN}
            max={CAP_MAX}
            value={model.daily_cap ?? ""}
            placeholder={String(CAP_DEFAULT)}
            onChange={(e) => set({ daily_cap: e.target.value === "" ? null : Number(e.target.value) })}
            className="w-40"
          />
          <p className="text-xs text-muted-foreground">The most submissions that this form takes in one day. {CAP_MIN} to {CAP_MAX}. Empty uses {CAP_DEFAULT}.</p>
        </div>
        <div className="space-y-1">
          <label htmlFor={`${uid}-privacy`} className="block text-xs font-medium text-foreground">Privacy contact email</label>
          <Input
            id={`${uid}-privacy`}
            type="email"
            value={model.privacy_contact ?? ""}
            placeholder="privacy@example.com"
            aria-invalid={contactAsk ? true : undefined}
            aria-describedby={contactAsk ? `${uid}-privacy-refused ${uid}-privacy-hint` : `${uid}-privacy-hint`}
            onChange={(e) => {
              setContactAsk(0);
              set({ privacy_contact: e.target.value || null });
            }}
            className="w-full @md:w-72"
          />
          {contactAsk ? (
            <p id={`${uid}-privacy-refused`} className="text-xs text-destructive" role="alert">
              {FORM_ERROR_WORDS[PRIVACY_CODE]}
            </p>
          ) : null}
          <p id={`${uid}-privacy-hint`} className="text-xs text-muted-foreground">{PRIVACY_HINT}</p>
        </div>
        <IssueLines issues={bySection("consent")} />
        {saved?.consent_wording ? (
          <ConsentWordingView wording={saved.consent_wording} form={model} stale={staleContact} />
        ) : null}
      </div>
    </Card>
  );

  const saveBar = (
    <footer className="pb-askbar flex flex-wrap items-center gap-3 border-t border-border bg-card px-4 py-2.5">
      <div className="min-w-0 flex-1 text-xs">
        {error ? (
          <span className="text-destructive" role="alert">{error} Your edits are kept.</span>
        ) : tried && issues.length + gate.length > 0 ? (
          <span className="text-destructive" role="alert">
            {issues.length + gate.length === 1 ? `1 thing to fix before you ${gate.length ? "publish" : "save"}.` : `${issues.length + gate.length} things to fix before you ${gate.length ? "publish" : "save"}.`}
          </span>
        ) : note === "dirty" ? (
          <UnsavedMark label />
        ) : (
          <span className="text-muted-foreground">{note === "not_saved" ? "Not saved yet" : keeps && saved?.pending ? "Saved, and not live yet." : "All changes saved."}</span>
        )}
      </div>
      <Button variant="ghost" size="md" onClick={discard} disabled={!dirty || saving}>
        {/* The bar of a live form has "Discard changes", for what is saved. */}
        {keeps ? "Undo edits" : "Discard"}
      </Button>
      {/* With the steps on, Publish is the one main button, so Save is the quiet one. */}
      <Button variant={studio ? "secondary" : "primary"} size="md" onClick={() => void save()} loading={saving} disabled={!canSave(!!saved, dirty)}>
        {saved ? "Save" : "Save form"}
      </Button>
    </footer>
  );

  // The day that the form stops taking answers (WF-3a, Publish). The server keeps the time, in UTC.
  const closesCard = (
    <Card title="Close on a day" note="Optional. The form takes no answers after this day.">
      <div className="space-y-1 p-4">
        <label htmlFor={`${uid}-closes`} className="block text-xs font-medium text-foreground">Last day</label>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            id={`${uid}-closes`}
            type="date"
            value={closesDay(model.closes_at)}
            onChange={(e) => set({ closes_at: closesAtOf(e.target.value) })}
            className="w-44"
          />
          {model.closes_at ? (
            <Button variant="ghost" size="sm" onClick={() => set({ closes_at: null })}>
              Clear
            </Button>
          ) : null}
        </div>
        <p className="text-xs text-muted-foreground">The form closes at the end of this day, in UTC time.</p>
        <IssueLines issues={bySection("closes")} />
      </div>
    </Card>
  );

  // Design with the steps on: a click on the page picks a part (WF-3b).
  const design = studio && step === "edit";

  // With the flag off: one long column, as before. With it on: the steps of WF-3a.
  const settings = (
    <div className="space-y-4">
      {!studio ? (
        <>
          {lookCard}
          {landingCard}
          {nameCard}
          <div data-forms-part="target">{placeCard}</div>
          <div data-forms-part="fields">{fieldsCard}</div>
          <div data-forms-part="owner">{ownerCard}</div>
          {originsCard}
          {tagsCard}
          {afterCard}
          {mailCard}
          {consentCard}
        </>
      ) : step === "answers" ? (
        <>
          <div data-forms-part="target">{placeCard}</div>
          <div data-forms-part="owner">{ownerCard}</div>
          {afterCard}
          {mailCard}
          {consentCard}
        </>
      ) : at ? (
        <PartSettings pick={at} title={pickTitle(at, model.fields)} onBack={unpick}>
          {at.kind === "question" ? fieldRow(at.key, "div") : null}
          {at.kind === "words" || at.kind === "look" ? lookCard : null}
          {at.kind === "words" ? nameCard : null}
          {at.kind === "page" ? landingCard : null}
          {at.kind === "consent" ? consentCard : null}
        </PartSettings>
      ) : (
        <>
          {nameCard}
          <div data-forms-part="fields">{fieldsCard}</div>
          {lookCard}
          {landingCard}
        </>
      )}
    </div>
  );

  return (
    <div ref={root} className="flex min-h-0 flex-1 flex-col" data-forms-editor="">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-2.5">
        <Button
          variant="ghost"
          size="icon-sm"
          icon="ArrowLeft"
          aria-label="Back to forms"
          onClick={() => {
            if (!dirty) return onBack();
            setLeaving(true);
          }}
        />
        <h2 className="min-w-0 flex-1 basis-40 truncate text-sm font-semibold text-foreground" title={title}>{title}</h2>
        {dirty ? <UnsavedMark /> : null}
        <span className="inline-flex flex-wrap items-center gap-2" data-forms-status="">
          {/* The bar below says the state in full. */}
          {waiting ? null : <StatusChip accent={statusAccentOf(saved?.status ?? "draft")} label={STATUS_WORDS[saved?.status ?? "draft"]} />}
          {waiting && canUpdate ? (
            <Button variant="primary" data-forms-update="" size="sm" icon="Radio" disabled={changing || saving} onClick={() => void updateNow()}>
              Update
            </Button>
          ) : null}
          {keeps && saved?.status === "paused" ? (
            // The draft stays a draft: this makes the form that was live take answers again.
            <Button variant={waiting ? "secondary" : "primary"} size="sm" icon="Radio" disabled={dirty || changing} onClick={publish}>
              Resume
            </Button>
          ) : null}
          {studio && !keeps && (!saved || saved.status === "draft" || saved.status === "paused") ? (
            <Button variant="primary" size="sm" icon="Radio" disabled={changing || saving} onClick={() => void publishNow()}>
              {saved?.status === "paused" ? "Resume" : "Publish"}
            </Button>
          ) : null}
          {!studio && !keeps && saved && (saved.status === "draft" || saved.status === "paused") ? (
            <Button variant="primary" size="sm" icon="Radio" disabled={dirty || changing} onClick={publish}>
              {saved.status === "paused" ? "Resume" : "Publish"}
            </Button>
          ) : null}
          {saved?.status === "live" ? (
            <Button variant="secondary" size="sm" icon="CirclePause" disabled={dirty || changing} onClick={() => void act(() => onStatus("pause", saved.version))}>
              Pause
            </Button>
          ) : null}
          {saved && (saved.status === "live" || saved.status === "paused") ? (
            <Button variant="ghost" size="sm" icon="CircleX" disabled={dirty || changing} onClick={() => setAsking("close")}>
              Close
            </Button>
          ) : null}
          {saved && ((drafts && saved.status !== "draft") || changeLog) ? (
            <Button variant="ghost" size="sm" icon="History" onClick={() => {
              onHistory?.();
              setHistory(true);
            }}>
              History
            </Button>
          ) : null}
        </span>
      </header>
      {!saved && !studio ? <p className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">Save the form to publish it.</p> : null}
      {saved?.status === "closed" ? <p className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">{CLOSED_NOTE}</p> : null}
      {waiting && saved ? (
        <DraftBar form={saved} lists={lists} dirty={dirty} busy={changing || saving} notice={saved.pending ? restored : []} canUpdate={canUpdate} onDiscard={() => setAsking("discard")} />
      ) : restored.length > 0 ? (
        <p role="status" className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">{restored.join(" ")}</p>
      ) : null}
      {clashes.length > 0 && canUpdate ? (
        <ClashList changes={clashes} busy={changing || dirty} onKeepLive={(keys) => void settle(keys, false)} onUseMine={(keys) => void settle(keys, true)} />
      ) : null}
      {saved && dirty && !keeps && saved.status !== "closed" && (!studio || saved.status === "live") ? (
        <p className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">
          {SAVE_FIRST} {studio ? "Then you can pause or close the form." : "Then you can change the status."}
        </p>
      ) : null}
      {form && follow === "ask" ? (
        <NewerVersionNotice onShow={() => replace(form)} onKeep={() => hold(keepEdits({ saved, baseline, model }, form, drafts))} />
      ) : null}
      {statusError ? <p className="border-b border-border px-4 py-1.5 text-xs text-destructive" role="alert">{statusError}</p> : null}
      {/* Results has no save bar, so a Publish that fails there says why here. */}
      {studio && step === "results" && error ? <p className="border-b border-border px-4 py-1.5 text-xs text-destructive" role="alert">{error} Your edits are kept.</p> : null}
      <div className="border-b border-border px-4">
        <Tabs
          tabs={
            studio
              ? [
                  { id: "edit", label: "Design" },
                  { id: "answers", label: "Answers" },
                  { id: "embed", label: "Share", disabled: !saved, note: saved ? undefined : "Save the form first" },
                  { id: "results", label: "Results", disabled: !saved, note: saved ? undefined : "Save the form first" },
                ]
              : [
                  { id: "edit", label: "Edit" },
                  { id: "embed", label: "Share", disabled: !saved, note: saved ? undefined : "Save the form first" },
                  { id: "results", label: "Results", disabled: !saved, note: saved ? undefined : "Save the form first" },
                ]
          }
          activeTab={step}
          onTabChange={(id) => {
            if ((id === "results" || id === "embed") && !saved) return;
            onTab(id as FormTab);
          }}
          variant="underline"
          chrome="inline"
        />
        {!saved ? (
          <p className="pb-2 text-xs text-muted-foreground">
            {studio ? "Publish saves the form. Then Share and Results open." : "Save the form first. Then the Share and Results tabs open."}
          </p>
        ) : null}
      </div>

      {studio && step === "embed" && saved ? (
        <>
          <div ref={scroller} className="@container min-h-0 flex-1 overflow-y-auto p-4">
            <div className="mx-auto max-w-3xl space-y-4">
              {/* The link and the code come first: after "Go live" they are what the member came for. */}
              <EmbedTab
                form={saved}
                drafts={drafts}
                linkFirst
                dirty={dirty}
                onRotate={() => act(onRotate)}
                lists={lists}
                onSeen={(seen_on) => {
                  setSaved((f) => (f ? { ...f, seen_on } : f));
                  onSeen?.(saved.id, seen_on);
                }}
              />
              {originsCard}
              {tagsCard}
              {closesCard}
            </div>
          </div>
          {saveBar}
        </>
      ) : step === "embed" && saved ? (
        <div className="@container min-h-0 flex-1 overflow-y-auto p-4">
          <div className="mx-auto max-w-3xl">
            <EmbedTab
              form={saved}
              drafts={drafts}
              dirty={dirty}
              onRotate={() => act(onRotate)}
              lists={lists}
              // Only what the server saw changes. The model and the version stay (UX-5).
              onSeen={(seen_on) => {
                setSaved((f) => (f ? { ...f, seen_on } : f));
                onSeen?.(saved.id, seen_on);
              }}
            />
          </div>
        </div>
      ) : step === "results" && saved ? (
        <div className="@container min-h-0 flex-1 overflow-y-auto p-4">
          <div className="mx-auto max-w-3xl">
            <ResultsTab form={saved} range={range} onRange={onRange} onShare={() => onTab("embed")} failedOnly={failedAnswers} onAll={onAllAnswers} />
          </div>
        </div>
      ) : (
        <>
          {/* The pane decides, not the window: the docked chat can leave the editor 500 px wide on a 1440 px screen. */}
          <div data-forms-pane="" className="@container flex min-h-0 flex-1 flex-col">
            <div className={`flex items-center gap-2 border-b border-border px-4 py-2 ${design ? "@3xl:hidden" : "@4xl:hidden"}`}>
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
            <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto p-4">
              <div className={`mx-auto grid max-w-6xl grid-cols-[minmax(0,1fr)] items-start gap-6 ${design ? "@3xl:grid-cols-[minmax(18rem,1fr)_minmax(0,24rem)] " : ""}@4xl:grid-cols-[minmax(22rem,1fr)_minmax(0,28rem)]`}>
                <div className={`@container ${mobilePreview ? (design ? "hidden @3xl:block" : "hidden @4xl:block") : ""}`}>{settings}</div>
                <div className={`min-w-0 ${mobilePreview ? "" : design ? "hidden @3xl:block" : "hidden @4xl:block"} ${design ? "@3xl:sticky @3xl:top-0" : "@4xl:sticky @4xl:top-0"}`}>
                  <FormPreview form={model} wording={previewWording} landing={landingOn} pick={design ? { picked: at, onPick: pickPart } : undefined} />
                </div>
              </div>
            </div>
          </div>
          {saveBar}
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
          onBack();
        }}
        onCancel={() => setLeaving(false)}
      />
      <ConfirmDialog
        open={asked !== null}
        title="Go live?"
        body={asked ? publishWords(asked, landingOn) : ""}
        confirmLabel="Go live"
        confirmVariant="primary"
        icon="Radio"
        onConfirm={() => {
          setAsking(null);
          if (asked) void act(() => onStatus("publish", asked.version), "publish", true);
        }}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={updating !== null}
        title={updating ? updateTitle(updating) : "Update the live form?"}
        body={updating ? updateBody(updating) : ""}
        confirmLabel="Update"
        confirmVariant="primary"
        icon="Radio"
        onConfirm={() => {
          setAsking(null);
          if (updating && onUpdate) {
            void act(async () => {
              const out = await onUpdate(updating.version);
              setClash([]);
              setRestored([]);
              return out;
            });
          }
        }}
        onCancel={() => setAsking(null)}
      >
        {updating ? (
          <>
            <div className="max-h-64 overflow-y-auto">
              <ChangeList changes={draftChanges(updating, lists)} label="What Update changes" />
            </div>
            {updateNotes(updating, lists).map((line) => (
              <p key={line} className="text-xs text-foreground">{line}</p>
            ))}
            <p className="text-xs text-muted-foreground">{savedWords(updating, lists)}</p>
          </>
        ) : null}
      </ConfirmDialog>
      <ConfirmDialog
        open={asking === "discard"}
        title="Discard your changes?"
        body={[saved ? savedWords(saved, lists) : "", dirty ? DISCARD_BOTH : "", DISCARD_WORDS].filter(Boolean).join(" ")}
        confirmLabel="Discard changes"
        cancelLabel="Keep them"
        icon="Undo2"
        onConfirm={() => {
          setAsking(null);
          if (!saved || !onDiscardDraft) return;
          void act(async () => {
            const out = await onDiscardDraft(saved.version);
            setClash([]);
            setRestored([]);
            return out;
          });
        }}
        onCancel={() => setAsking(null)}
      />
      {history && saved ? (
        <HistoryPanel versions={drafts && saved.status !== "draft"} changes={changeLog} form={saved} lists={lists} unpublished={waiting} canGoBack={keeps && canUpdate} onClose={() => setHistory(false)} onRestore={goBack} />
      ) : null}
      <ConfirmDialog
        open={asking === "move"}
        title={MOVE_TITLE}
        body={moveWords(model, lists, saved?.submissions_total ?? 0)}
        note={MOVE_NOTE}
        confirmLabel="Send new answers there"
        confirmVariant="primary"
        icon="GitBranch"
        onConfirm={() => {
          setAsking(null);
          void save(true);
        }}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={asking === "close"}
        title="Close this form?"
        body={CLOSE_WORDS}
        confirmLabel="Close form"
        icon="CircleX"
        onConfirm={() => {
          setAsking(null);
          void act(() => onStatus("close", saved?.version ?? 0));
        }}
        onCancel={() => setAsking(null)}
      />
      <ConfirmDialog
        open={conflict}
        title="Reload this form?"
        body={`${FORM_ERROR_WORDS.version_conflict} Reload to get their version. You then lose the changes on this screen.`}
        confirmLabel="Reload"
        cancelLabel="Keep editing"
        icon="RefreshCw"
        onConfirm={() => void reload()}
        onCancel={() => setConflict(false)}
      />
    </div>
  );
}
