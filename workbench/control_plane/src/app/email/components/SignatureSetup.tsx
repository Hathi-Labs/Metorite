"use client";

import { useEffect, useRef, useState } from "react";
import { useSession } from "next-auth/react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { failureWords } from "@/lib/failureWords";

import {
  getMyProfile, getSignatureSettings, previewSignature, saveSignatureSettings,
} from "../lib/api";
import {
  customBody, firstView, layoutBody, layoutName, openSignature, profilePhone, saveAsHtml,
  saveError, startFields, startReply,
  type ReplyMode, type SignatureFields, type SignatureLayout, type SignatureOpen,
  type SignatureProfile, type SignatureSettings, type SignatureView,
} from "../lib/signatureForm";
import { dialogAfterSave, shownError, type SignatureSave } from "../lib/signatureSave";
import type { AssistantSettings } from "../lib/types";
import { Modal } from "./automation/ui";
import { SignatureEditor } from "./SignatureEditor";
import {
  LayoutGallery, PreviewPanel, ReplyChoice, SignatureFieldsForm, useSignaturePreview,
} from "./SignatureForm";

/**
 * The signature window (WS-17 SG-3b, `email_app_master_plan.md` §23.3.9).
 *
 * The first read asks for the signature row. While the form is off for the
 * company it answers 404, and the window of before (`classic`) shows. Else the
 * member picks a layout, sees it with their own name and company, and saves.
 */
interface Props {
  settings: AssistantSettings;
  /** The address of the mailbox, for the name of last resort and the email line. */
  mailbox: string;
  /** Saves the free HTML (`PUT /email/assistant/settings`). */
  onSaveHtml: (signature: string) => Promise<SignatureSave>;
  /** The saved signature changed, so the settings card and the composers read
   *  it again. */
  onChanged: () => void;
  onClose: () => void;
}

export function SignatureSetup({ classic, ...props }: Props & { classic: React.ReactNode }) {
  const accountId = props.settings.account_id;
  const [open, setOpen] = useState<SignatureOpen | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let live = true;
    void openSignature(accountId, { getSignatureSettings, getMyProfile })
      .then((next) => { if (live) setOpen(next); });
    return () => { live = false; };
  }, [accountId, round]);

  if (open?.kind === "off") return <>{classic}</>;
  if (open?.kind === "ready") return <Setup {...props} open={open} />;
  return (
    <Modal title="Email signature" onClose={props.onClose}>
      {open ? (
        <div role="alert" className="flex flex-col items-center gap-3 py-8 text-center">
          <p className="text-sm text-foreground">{open.error}</p>
          <Button variant="secondary" onClick={() => { setOpen(null); setRound((n) => n + 1); }}>
            Try again
          </Button>
        </div>
      ) : (
        <p role="status" className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
          <Icon name="Loader2" size={16} className="animate-spin" /> Loading your signature…
        </p>
      )}
    </Modal>
  );
}

const WORDS: Record<SignatureView, { title: string; description: string }> = {
  gallery: {
    title: "Set up your signature",
    description: "Pick a layout. Each one shows your own details. A grey box is the place for a logo or a photo, which you can add next.",
  },
  form: { title: "Your signature", description: "Check your details. The preview shows what people get." },
  saved: { title: "Your signature", description: "Your new mails carry this signature." },
  html: {
    title: "Email signature",
    description: "Write your own signature, with formatting, links and images.",
  },
};

function Setup({ settings, mailbox, onSaveHtml, onChanged, onClose, open }: Props & {
  open: Extract<SignatureOpen, { kind: "ready" }>;
}) {
  const { data: session } = useSession();
  const { access } = useAccess();
  const profile: SignatureProfile = {
    person: open.person, sessionName: session?.user?.name, mailbox,
    company: access.organization.display_name,
  };
  const accountId = settings.account_id;
  const [row, setRow] = useState<SignatureSettings>(open.row);
  const [views, setViews] = useState<SignatureView[]>(() => [firstView(open.row, settings)]);
  const view = views[views.length - 1];
  const [layout, setLayout] = useState<SignatureLayout | null>(open.row.layout);
  // Null until the member changes a field, so a profile that is still loading
  // fills the form when it comes.
  const [edited, setEdited] = useState<SignatureFields | null>(null);
  const fields = edited ?? startFields(row, profile);
  const [reply, setReply] = useState<ReplyMode>(() => startReply(open.row, settings));
  const [draft, setDraft] = useState(settings.signature || "");
  // The editor rewrites the HTML when it loads it, and it reports that as a
  // change. So a change counts only after the member acts in the editor. Then a
  // save of the reply choice alone sends the HTML as it was.
  const touched = useRef(false);
  const load = (html: string) => {
    touched.current = false;
    setDraft(html);
  };
  const touch = () => { touched.current = true; };
  // True when the text of the editor came from a layout and not from the store.
  const [fromLayout, setFromLayout] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const drawn = useSignaturePreview(layout, fields);
  // Each step takes the focus, so Tab goes to its first control and not to the
  // page behind the window.
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => { body.current?.focus(); }, [view]);

  const go = (next: SignatureView) => {
    setError(null);
    setNotice(null);
    setViews((v) => [...v, next]);
  };
  const back = () => {
    setError(null);
    setNotice(null);
    setViews((v) => v.slice(0, -1));
  };
  const change = (patch: SignatureFields) => {
    setNameError(null);
    setEdited({ ...fields, ...patch });
  };

  const pick = (id: SignatureLayout) => {
    setLayout(id);
    // From the form, a pick goes back to the form, so Back never loops.
    setViews((v) => (v[v.length - 2] === "form" ? v.slice(0, -1) : [...v, "form"]));
  };

  const saveLayout = async () => {
    if (!layout || busy) return;
    if (!fields.name?.trim()) {
      setNameError("Add your name. A signature needs one.");
      if (view !== "form") go("form");
      else document.querySelector<HTMLElement>('[data-signature-field="name"]')?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await saveSignatureSettings(layoutBody(accountId, layout, fields, reply));
      onChanged();
      onClose();
    } catch (e) {
      setError(saveError(e));
      setBusy(false);
    }
  };

  // The editor starts from the HTML of the layout on screen. Nothing saves
  // here, so Back returns to the layout with each field as it was.
  const editAsHtml = async () => {
    if (!layout || busy) return;
    setBusy(true);
    setError(null);
    try {
      load((await previewSignature(layout, layoutBody(accountId, layout, fields, reply).fields)).html);
      setFromLayout(true);
      go("html");
    } catch (e) {
      setError(failureWords(e, "The editor did not open. Try again."));
    } finally {
      setBusy(false);
    }
  };

  const saveHtml = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    const result = await saveAsHtml(draft, customBody(row, { layout, fields: layout ? fields : row.fields, reply }), {
      saveHtml: onSaveHtml, saveSignatureSettings,
    });
    setBusy(false);
    if (result.html) onChanged();
    if (result.ok && result.row) setRow({ ...row, ...result.row });
    if (!result.ok) {
      setError(result.error);
      if (result.html) load(result.html.settings.signature ?? "");
      return;
    }
    const next = dialogAfterSave(draft, result.html);
    load(next.draft);
    setNotice(next.notice);
    if (!next.open) onClose();
  };

  const uploadAvailable = open.row.image_upload !== false;
  const stored = (settings.signature ?? "").trim();
  const errorText = view === "html" ? shownError(error, !uploadAvailable) : error;
  const words = view === "gallery" && (stored || row.mode === "template")
    ? { ...WORDS.gallery, title: "Choose a layout" } : WORDS[view];
  const width = { gallery: "max-w-4xl", form: "max-w-4xl", saved: "max-w-2xl", html: "max-w-3xl" }[view];
  // The free signature that a save of the editor would write over.
  const replaces = fromLayout && !!stored && stored !== draft.trim();

  const backButton = views.length > 1 && (
    <Button variant="ghost" size="lg" onClick={back} disabled={busy}>Back</Button>
  );
  const htmlButton = (
    <Button variant="ghost" size="lg" icon="Code2" onClick={() => void editAsHtml()} disabled={busy}>
      Edit as HTML
    </Button>
  );
  const saveButton = (save: () => Promise<void>, disabled = false) => (
    <Button size="lg" icon="Check" loading={busy} disabled={disabled} onClick={() => void save()}>
      {busy ? "Saving…" : "Save"}
    </Button>
  );
  const footer = {
    gallery: (
      <>
        {views[0] !== "html" && !stored && row.mode !== "template" && (
          <Button variant="ghost" size="lg" icon="PenLine"
            onClick={() => { setFromLayout(false); go("html"); }}>
            Write my own
          </Button>
        )}
        <div className="ml-auto flex gap-2">
          {backButton || <Button variant="ghost" size="lg" onClick={onClose}>Cancel</Button>}
        </div>
      </>
    ),
    form: (
      <>
        {htmlButton}
        <div className="ml-auto flex gap-2">{backButton}{saveButton(saveLayout)}</div>
      </>
    ),
    saved: (
      <>
        {htmlButton}
        <div className="ml-auto flex gap-2">
          {saveButton(saveLayout, reply === row.reply_mode)}
        </div>
      </>
    ),
    html: <div className="ml-auto flex gap-2">{backButton}{saveButton(saveHtml)}</div>,
  }[view];

  return (
    <Modal {...words} onClose={onClose} footer={footer} maxWidth={width}>
      <div ref={body} tabIndex={-1} role="group" aria-label={words.title}
        className="space-y-4 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        data-signature-view={view}>
        {errorText && (
          <p role="alert" data-signature-error className="text-xs text-destructive">{errorText}</p>
        )}
        {notice && (
          <p role="status" data-signature-removed className="text-xs text-muted-foreground">{notice}</p>
        )}
        {view === "gallery" && (
          <LayoutGallery fields={fields} onPick={pick}
            picked={row.mode === "template" || views.includes("form") ? layout : null} />
        )}
        {view === "form" && layout && (
          <div className="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            {/* The preview comes first on a phone, where the two stand in one column. */}
            <div className="space-y-5 md:order-2">
              <PreviewPanel drawn={drawn} />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted-foreground">Layout: {layoutName(layout)}</p>
                <Button variant="secondary" size="sm" icon="LayoutTemplate"
                  onClick={() => (views[views.length - 2] === "gallery" ? back() : go("gallery"))}>
                  Change layout
                </Button>
              </div>
              <ReplyChoice value={reply} onChange={setReply} />
            </div>
            <SignatureFieldsForm layout={layout} fields={fields} onChange={change}
              phone={profilePhone(profile)} mailbox={mailbox} accountId={accountId}
              uploadAvailable={uploadAvailable} nameError={nameError} html={drawn.html} />
          </div>
        )}
        {view === "saved" && (
          <>
            <PreviewPanel drawn={drawn} />
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" icon="Pencil" onClick={() => go("form")}>Edit</Button>
              <Button variant="secondary" icon="LayoutTemplate" onClick={() => go("gallery")}>
                Change layout
              </Button>
            </div>
            <ReplyChoice value={reply} onChange={setReply} />
          </>
        )}
        {view === "html" && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="min-w-0 flex-1 basis-64 text-xs text-muted-foreground">
                {!fromLayout ? "Or pick a layout, and we draw it with your name and company."
                  : replaces
                    ? "Your mail keeps the layout until you save here. Save replaces the earlier signature that you wrote."
                    : "Your mail keeps the layout until you save here. An edit can change its spacing and colours."}
              </p>
              {!fromLayout ? (
                <Button variant="secondary" size="sm" icon="LayoutTemplate"
                  onClick={() => (views.length > 1 ? back() : go("gallery"))}>
                  Try a layout
                </Button>
              ) : replaces && (
                <Button variant="secondary" size="sm" icon="Undo2"
                  onClick={() => load(settings.signature)}>
                  Use my earlier signature
                </Button>
              )}
            </div>
            <div onKeyDownCapture={touch} onPointerDownCapture={touch} onPasteCapture={touch}
              onDropCapture={touch} onInputCapture={touch}>
              <SignatureEditor value={draft} accountId={accountId} uploadAvailable={uploadAvailable}
                onChange={(html) => { if (touched.current) setDraft(html); }} />
            </div>
            <ReplyChoice custom value={reply} onChange={setReply} />
          </>
        )}
      </div>
    </Modal>
  );
}
