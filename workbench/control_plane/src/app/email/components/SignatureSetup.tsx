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
  cleanFields, customBody, layoutBody, layoutName, openSignature, profilePhone, saveAsHtml,
  saveError, startFields,
  type ReplyMode, type SignatureFields, type SignatureOpen, type SignatureProfile,
  type SignatureView,
} from "../lib/signatureForm";
import { dialogAfterSave, runSave, shownError, type SignatureSave } from "../lib/signatureSave";
import {
  changeFields, draftOf, dropChanges, editDraft, editorLine, goBack, goTo, hasOpenChanges,
  htmlHalfSaved, htmlSaved, htmlSource, keepRow, openDrawing, openOwnText, openWindow, pickLayout,
  replacesOwnText, savedBody, touchDraft, viewOf, withOwnText,
} from "../lib/signatureWindow";
import type { AssistantSettings } from "../lib/types";
import { Modal } from "./automation/ui";
import { SignatureEditor } from "./SignatureEditor";
import {
  LayoutGallery, PreviewPanel, hiddenUploads, ReplyChoice, SignatureFieldsForm, usePictureUploads, useSignaturePreview,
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

function SaveButton({ save, busy, disabled }: { save: () => Promise<void>; busy: boolean; disabled: boolean }) {
  return (
    <Button size="lg" icon="Check" loading={busy} disabled={disabled} onClick={() => void save()}>
      {busy ? "Saving…" : "Save"}
    </Button>
  );
}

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
  // Each step and each edit is a pure function of `signatureWindow.ts`.
  const [w, setW] = useState(() => openWindow(open.row, settings));
  const { row, views, layout, reply } = w;
  const view = viewOf(w);
  const start = startFields(row, profile);
  const fields = w.edited ?? start;
  const openChanges = hasOpenChanges(w);
  const draft = draftOf(w).html;
  const [error, setError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The form draws what the member types. The saved view draws the store.
  const formDrawn = useSignaturePreview(view === "form" ? layout : null, fields);
  const savedDrawn = useSignaturePreview(view === "saved" ? row.layout : null, row.fields);
  // Each step takes the focus, so Tab goes to its first control and not to the
  // page behind the window.
  // A wait makes the body inert, and that takes the focus. So the end of a wait
  // gives it back.
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => { if (!busy) body.current?.focus(); }, [view, busy]);
  // For the code after a wait. `latest` is the state of the last render. `alive`
  // is false after Escape, and a late answer then closes no other window.
  const latest = useRef(w);
  useEffect(() => { latest.current = w; });
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  const close = () => { if (alive.current) onClose(); };

  const clear = () => { setError(null); setNotice(null); };
  const go = (next: SignatureView) => { clear(); setW((now) => goTo(now, next)); };
  const back = () => { clear(); setW(goBack); };
  const setReply = (next: ReplyMode) => setW((now) => ({ ...now, reply: next }));
  // An upload calls this when it ends, some renders later. So the change builds
  // on the state of now, and the start fields come from the last render.
  const startNow = useRef(start);
  useEffect(() => { startNow.current = start; });
  const change = (patch: SignatureFields) => {
    if ("name" in patch) setNameError(null);
    setW((now) => changeFields(now, startNow.current, patch));
  };
  const uploads = usePictureUploads(accountId, change);
  const hidden = hiddenUploads(uploads, view === "form" ? layout : null);

  // The saved view saves the reply choice on the stored signature. Changes that
  // the member left in the form keep the window open, so they are not lost.
  const saveReply = async () => {
    const next = savedBody(w);
    if (!next || busy || uploads.busy) return;
    setBusy(true);
    clear();
    try {
      const saved = await runSave(accountId, saveSignatureSettings(next));
      onChanged();
      if (!hasOpenChanges(latest.current)) return close();
      setW((now) => keepRow(now, saved));
      setNotice("Your choice for replies is saved.");
    } catch (e) {
      setError(saveError(e));
    }
    setBusy(false);
  };

  // With no name, the server can draw nothing, and a save would then store an
  // empty signature. So Save and "Edit as HTML" ask for it first.
  const needsName = () => {
    if (fields.name?.trim()) return false;
    setNameError("Add your name. A signature needs one.");
    document.querySelector<HTMLElement>('[data-signature-field="name"]')?.focus();
    return true;
  };

  const saveLayout = async () => {
    if (!layout || busy || uploads.busy) return;
    if (needsName()) return;
    setBusy(true);
    clear();
    try {
      await runSave(accountId, saveSignatureSettings(layoutBody(accountId, layout, fields, reply)));
      onChanged();
      close();
    } catch (e) {
      setError(saveError(e));
      setBusy(false);
    }
  };

  // The editor starts from the signature on screen. Nothing saves here. Back
  // keeps each field, and an edit of the text waits for the next "Edit as HTML".
  const editAsHtml = async () => {
    const from = view === "saved" ? row : { layout, fields };
    if (!from.layout || busy || uploads.busy) return;
    if (view === "form" && needsName()) return;
    setBusy(true);
    clear();
    try {
      const asked = view;
      const source = { layout: from.layout, fields: cleanFields(from.fields) };
      const { html } = await previewSignature(source.layout, source.fields);
      setW((now) => openDrawing(now, asked, source, html));
    } catch (e) {
      setError(failureWords(e, "The editor did not open. Try again."));
    } finally {
      setBusy(false);
    }
  };

  const saveHtml = async () => {
    if (busy || uploads.busy) return;
    setBusy(true);
    clear();
    const sent = draft;
    const result = await runSave(accountId, saveAsHtml(
      sent, customBody(row, { ...htmlSource(w, { layout, fields: layout ? fields : row.fields }), reply }), row.mode,
      { saveHtml: onSaveHtml, saveSignatureSettings },
    ));
    setBusy(false);
    if (result.html) onChanged();
    if (!result.ok) {
      setError(result.error);
      const kept = result.html?.settings.signature;
      if (result.html) setW((now) => htmlHalfSaved(now, kept ?? ""));
      return;
    }
    const next = dialogAfterSave(sent, result.html);
    setW((now) => htmlSaved(now, next.draft, result.row));
    setNotice(next.notice);
    if (!next.open) close();
  };

  const touch = () => setW(touchDraft);
  const uploadAvailable = open.row.image_upload !== false;
  const stored = (settings.signature ?? "").trim();
  const errorText = view === "html" ? shownError(error, !uploadAvailable) : error;
  const words = view === "gallery" && (stored || row.mode === "template")
    ? { ...WORDS.gallery, title: "Choose a layout" } : WORDS[view];
  const width = { gallery: "max-w-4xl", form: "max-w-4xl", saved: "max-w-2xl", html: "max-w-3xl" }[view];
  const backButton = views.length > 1 && (
    <Button variant="ghost" size="lg" onClick={back} disabled={busy}>Back</Button>
  );
  const htmlButton = (
    <Button variant="ghost" size="lg" icon="Code2" onClick={() => void editAsHtml()} disabled={busy || uploads.busy}>
      Edit as HTML
    </Button>
  );
  const footer = {
    gallery: (
      <>
        {views[0] !== "html" && !stored && row.mode !== "template" && (
          <Button variant="ghost" size="lg" icon="PenLine" disabled={busy}
            onClick={() => { clear(); setW(openOwnText); }}>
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
        <div className="ml-auto flex gap-2">{backButton}<SaveButton save={saveLayout} busy={busy} disabled={uploads.busy} /></div>
      </>
    ),
    saved: (
      <>
        {htmlButton}
        <div className="ml-auto flex gap-2">
          <SaveButton save={saveReply} busy={busy} disabled={uploads.busy || reply === row.reply_mode} />
        </div>
      </>
    ),
    html: <div className="ml-auto flex gap-2">{backButton}<SaveButton save={saveHtml} busy={busy} disabled={uploads.busy} /></div>,
  }[view];

  return (
    <Modal {...words} onClose={onClose} footer={footer} maxWidth={width}>
      {/* Inert during a save and during the wait for a drawing: a change there
          would go with the window, with no word to the member. */}
      <div ref={body} tabIndex={-1} role="group" aria-label={words.title} inert={busy}
        className="space-y-4 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
        data-signature-view={view}>
        {errorText && (
          <p role="alert" data-signature-error className="text-xs text-destructive">{errorText}</p>
        )}
        {hidden.errors.map(({ kind, words }) => (
          <p key={kind} role="alert" data-signature-upload-error className="text-xs text-destructive">{words}</p>
        ))}
        {hidden.busy && (
          <p role="status" data-signature-uploading className="text-xs text-muted-foreground">
            Your picture is still uploading.
          </p>
        )}
        {notice && (
          <p role="status" data-signature-removed className="text-xs text-muted-foreground">{notice}</p>
        )}
        {w.redrawn && (
          <p role="status" data-signature-redrawn className="text-xs text-muted-foreground">
            You changed the details, so the editor starts from the new drawing. Your earlier edit of the text is gone.
          </p>
        )}
        {view === "gallery" && (
          <LayoutGallery fields={fields} onPick={(id) => { clear(); uploads.clearErrors(); setW((now) => pickLayout(now, id)); }}
            picked={row.mode === "template" || views.includes("form") ? layout : null} />
        )}
        {view === "form" && layout && (
          <div className="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            {/* The preview comes first on a phone, where the two stand in one column. */}
            <div className="space-y-5 md:order-2">
              <PreviewPanel drawn={formDrawn} />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted-foreground">Layout: {layoutName(layout)}</p>
                <Button variant="secondary" size="sm" icon="LayoutTemplate" disabled={busy}
                  onClick={() => (views[views.length - 2] === "gallery" ? back() : go("gallery"))}>
                  Change layout
                </Button>
              </div>
              <ReplyChoice value={reply} onChange={setReply} />
            </div>
            <SignatureFieldsForm layout={layout} fields={fields} onChange={change}
              phone={profilePhone(profile)} mailbox={mailbox} uploads={uploads}
              uploadAvailable={uploadAvailable} nameError={nameError} html={formDrawn.html} />
          </div>
        )}
        {view === "saved" && (
          <>
            {openChanges && (
              <div data-signature-open-changes
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-secondary/40 px-3 py-2">
                <p className="min-w-0 flex-1 basis-64 text-xs text-foreground">
                  You have changes that are not saved. Your mail still carries the signature below. Press Edit to go on.
                </p>
                <Button variant="secondary" size="sm" icon="Undo2" disabled={uploads.busy}
                  onClick={() => { clear(); setW(dropChanges); }}>
                  Drop my changes
                </Button>
              </div>
            )}
            <PreviewPanel drawn={savedDrawn} />
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" icon="Pencil" disabled={busy} onClick={() => go("form")}>Edit</Button>
              <Button variant="secondary" icon="LayoutTemplate" disabled={busy} onClick={() => go("gallery")}>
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
                {editorLine(w, stored)}
              </p>
              {w.editing === "own" ? (
                <Button variant="secondary" size="sm" icon="LayoutTemplate"
                  onClick={() => (views.length > 1 ? back() : go("gallery"))}>
                  Try a layout
                </Button>
              ) : replacesOwnText(w) && (
                <Button variant="secondary" size="sm" icon="Undo2"
                  onClick={() => setW(withOwnText)}>
                  Use my earlier signature
                </Button>
              )}
            </div>
            <div onKeyDownCapture={touch} onPointerDownCapture={touch} onPasteCapture={touch}
              onDropCapture={touch} onInputCapture={touch}>
              <SignatureEditor key={w.editing} value={draft} accountId={accountId} uploadAvailable={uploadAvailable}
                onChange={(html) => setW((now) => editDraft(now, html))} />
            </div>
            <ReplyChoice custom value={reply} onChange={setReply} />
          </>
        )}
      </div>
    </Modal>
  );
}
