"use client";

/**
 * The Share tab (the url key stays `embed`, so old links work) of a saved form (CRM-M10, tasks 4934, 4942 and 4939).
 *
 * Slice S6 (task 4939) restored it from commit aa0021d995, when the gateway
 * began to serve the codes.
 *
 * Every code comes from `GET /crm/forms/{id}/embed`: the script, the iframe,
 * and a link and a QR code for each source tag. The browser builds no snippet.
 * A draft has no code. A closed form takes no answers, so it shows no code.
 * The token is public. "Make new code" replaces it, after a confirm.
 */

import { useEffect, useRef, useState } from "react";

import Tabs from "@/components/Tabs";
import { StatusChip } from "@/components/StatusChip";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { Input, Textarea } from "@/components/ui/Input";
import { Skeleton } from "@/components/ui/Skeleton";
import { getFormsApi } from "../../lib/forms/formsApi";
import { formsErrorMessage } from "../../lib/forms/formsErrors";
import { embedAs, SHOW_HELP, SHOWS, type ShowId } from "../../lib/forms/platforms";
import { STATUS_WORDS, statusAccentOf } from "../../lib/forms/listModel";
import type { Form, FormEmbed, FormStatus, FormsLists, SeenOn } from "../../lib/forms/types";
import { Card } from "../SettingsCards";
import ConnectedMark from "./ConnectedMark";
import SharePicker from "./SharePicker";
import TestDialog from "./TestDialog";

const COPIED_MS = 2000;

export const STATUS_LINES: Record<FormStatus, string> = {
  draft: "A draft has no code. Publish the form to get it.",
  live: "Anyone with the link can send you a submission.",
  paused: "The form takes no answers now. The code stays the same for when you resume.",
  closed: "A closed form takes no answers, and it cannot open again.",
};

export const ROTATE_WORDS = "The old code stops working at once. You must paste the new code on your website and share the new links.";

/** Copy text. Resolves to an error line, or null on success. */
export async function copyText(text: string): Promise<string | null> {
  try {
    await navigator.clipboard.writeText(text);
    return null;
  } catch {
    return "Could not copy. Select the text and copy it by hand.";
  }
}

export function CopyButton({ text, label, caption = "Copy" }: { text: string; label: string; caption?: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);
  async function click() {
    const failed = await copyText(text);
    setState(failed ? "failed" : "copied");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setState("idle"), COPIED_MS);
  }
  return (
    <div className="flex items-center gap-2">
      <Button variant="secondary" size="sm" icon={state === "copied" ? "Check" : "Copy"} onClick={() => void click()} aria-label={`Copy ${label}`}>
        {state === "copied" ? "Copied" : caption}
      </Button>
      <span className="text-xs text-muted-foreground" role="status" aria-live="polite">
        {state === "copied" ? "Copied" : state === "failed" ? "Could not copy. Select the text and copy it by hand." : ""}
      </span>
    </div>
  );
}

export function CodeBox({ text, label }: { text: string; label: string }) {
  return (
    <Textarea
      readOnly
      aria-label={label}
      value={text}
      rows={Math.min(5, Math.max(2, Math.ceil(text.length / 60)))}
      onFocus={(e) => e.currentTarget.select()}
      className="w-full resize-none font-mono text-xs"
    />
  );
}

const fileName = (name: string, tag: string | null) =>
  `${[name.replace(/[^A-Za-z0-9_-]+/g, "-") || "form", tag, "qr"].filter(Boolean).join("-")}.svg`;

/** The plain link of a form: the one with no source tag. */
export const linkOf = (embed: FormEmbed): string | null => (embed.links.find((l) => !l.tag) ?? embed.links[0])?.url ?? null;

/** The link of the form with its Copy button, at the top of Share. It holds its place while the code loads. */
function YourLink({ url, waiting }: { url: string | null; waiting: boolean }) {
  if (!url && !waiting) return null;
  return (
    <Card title="Your link" note="Send it to anyone, or put it in an ad or an email.">
      <div className="space-y-2 p-4" data-forms-your-link="">
        {url ? (
          <>
            <Input readOnly aria-label="The link of the form" value={url} onFocus={(e) => e.currentTarget.select()} className="w-full font-mono text-xs" />
            <CopyButton text={url} label="the link of the form" caption="Copy link" />
          </>
        ) : (
          <Skeleton className="h-16 w-full" />
        )}
      </div>
    </Card>
  );
}

/** Inline, a popup or a side tab (WF-3e, task 6094). It changes the script code of the cards under it. */
export function ShowCard({ embed, show, onShow }: { embed: FormEmbed; show: ShowId; onShow: (show: ShowId) => void }) {
  if (!embed.popup_snippet) return null;
  const script = embedAs(embed, show).script_snippet;
  return (
    <Card title="How it shows on your website" note="In the page, or behind a button. It never opens by itself.">
      <div className="space-y-2 p-4" data-forms-show={show}>
        <Tabs tabs={SHOWS.map(({ id, label }) => ({ id, label }))} activeTab={show} onTabChange={(id) => onShow(id as ShowId)} variant="segmented" chrome="inline" />
        <p className="text-sm text-foreground">{SHOWS.find((s) => s.id === show)?.note}</p>
        {show !== "inline" ? (
          <>
            <CodeBox text={script} label="Script code" />
            <CopyButton text={script} label="the line" caption="Copy the line" />
            <p className="text-xs text-muted-foreground">{SHOW_HELP}</p>
          </>
        ) : null}
      </div>
    </Card>
  );
}

/** The code cards of one embed answer. */
export function EmbedCodes({ formId, name, embed }: { formId: string; name: string; embed: FormEmbed }) {
  const api = getFormsApi();
  return (
    <>
      <Card title="Script" note="Recommended. Paste this one line where the form should appear. It sizes itself.">
        <div className="space-y-2 p-4">
          <CodeBox text={embed.script_snippet} label="Script code" />
          <CopyButton text={embed.script_snippet} label="the script" />
          <p className="text-xs text-muted-foreground">To tag the leads of one page, add data-tag=&quot;your-tag&quot; to this line.</p>
        </div>
      </Card>

      <Card title="iframe" note="For a site builder that takes an HTML block but not a script.">
        <div className="space-y-2 p-4">
          <CodeBox text={embed.iframe_snippet} label="iframe code" />
          <CopyButton text={embed.iframe_snippet} label="the iframe" />
        </div>
      </Card>

      <Card title="Links and QR codes" note="One for each source tag. Share the link, or print the QR code on a poster.">
        <ul className="divide-y divide-border">
          {embed.links.map(({ tag, url }) => {
            const label = tag || "No tag";
            const qr = embed.qr.some((q) => (q.tag || "") === (tag || "")) ? api.qrUrl(formId, tag) : null;
            return (
              <li key={tag ?? ""} className="flex flex-wrap items-start gap-4 p-4" data-forms-link={tag ?? ""}>
                <div className="min-w-0 flex-1 basis-64 space-y-2">
                  <p className="text-xs font-semibold text-foreground">{label}</p>
                  <CodeBox text={url} label={`Link: ${label}`} />
                  <CopyButton text={url} label={`the link: ${label}`} />
                </div>
                {qr ? (
                  <div className="flex flex-col items-center gap-2">
                    {/* An image of the SVG: nothing is injected into the page. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img alt={`QR code of the link: ${label}`} src={qr} className="h-32 w-32 rounded-lg border border-border bg-white p-1" />
                    <Button variant="secondary" size="sm" icon="Download" href={qr} download={fileName(name, tag)} aria-label={`Download SVG: ${label}`}>
                      Download SVG
                    </Button>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      </Card>
    </>
  );
}

export default function EmbedTab({ form, dirty, onRotate, lists, onSeen, linkFirst = false, drafts = false }: { /** The link of the form stands above all else (WF-3b). */ linkFirst?: boolean; /** The test runs the changes that wait (WF-3c). */ drafts?: boolean; form: Form; dirty: boolean; onRotate: () => Promise<void>; lists?: FormsLists; onSeen?: (seen: SeenOn[]) => void }) {
  const hasCode = form.status === "live" || form.status === "paused";
  const [attempt, setAttempt] = useState(0);
  const key = `${form.id}:${form.version}:${form.token ?? ""}:${attempt}`;
  const [loaded, setLoaded] = useState<{ key: string; embed: FormEmbed | null; error: string | null } | null>(null);
  const [asking, setAsking] = useState(false);
  const [testing, setTesting] = useState(false);
  const [show, setShow] = useState<ShowId>("inline");
  useEffect(() => {
    if (!hasCode) return;
    let live = true;
    getFormsApi()
      .embed(form.id)
      .then((embed) => live && setLoaded({ key, embed, error: null }))
      .catch((e: unknown) => live && setLoaded({ key, embed: null, error: formsErrorMessage(e, "The code did not load.") }));
    return () => {
      live = false;
    };
  }, [hasCode, form.id, key]);
  const current = loaded?.key === key ? loaded : null;

  return (
    <div className="space-y-4" data-forms-embed="">
      <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>This form is</span>
        <StatusChip accent={statusAccentOf(form.status)} label={STATUS_WORDS[form.status]} />
        <span>{STATUS_LINES[form.status]}</span>
      </p>
      {dirty ? <p className="text-xs font-medium text-warning" role="status">You have changes that are not saved. The code is for the saved form.</p> : null}

      {linkFirst && hasCode ? <YourLink url={current?.embed ? linkOf(current.embed) : null} waiting={!current} /> : null}

      {form.status !== "closed" ? (
        <Card title="Send a test" note="See what a real answer would do. Nothing is saved.">
          <div className="space-y-2 p-4">
            <Button variant="secondary" size="sm" icon="FlaskConical" disabled={dirty} onClick={() => setTesting(true)}>
              Send a test
            </Button>
            {dirty ? <p className="text-xs text-muted-foreground">Save or discard your changes first. The test uses the saved form.</p> : null}
          </div>
        </Card>
      ) : null}

      {!hasCode ? null : current?.error ? (
        <div className="space-y-2" role="alert">
          <p className="text-sm text-destructive">{current.error}</p>
          <Button variant="secondary" size="sm" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </Button>
        </div>
      ) : !current?.embed ? (
        <div className="space-y-2" role="status" aria-label="Loading the code">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      ) : (
        <>
          <ShowCard embed={current.embed} show={show} onShow={setShow} />
          <SharePicker
            formName={form.name}
            embed={embedAs(current.embed, show)}
            // A new code starts the wait again, so the key holds the token.
            top={form.status === "live" ? <ConnectedMark key={`${form.id}:${form.token ?? ""}`} form={form} embed={current.embed} onSeen={onSeen} /> : null}
          />
          <h3 className="pt-2 text-sm font-semibold text-foreground">Other ways</h3>
          <EmbedCodes formId={form.id} name={form.name} embed={embedAs(current.embed, show)} />
          <Card title="Replace the code" note="Use this when the form gets spam through an old link.">
            <div className="p-4">
              <Button variant="secondary" size="sm" icon="RefreshCw" disabled={dirty} onClick={() => setAsking(true)}>
                Make new code
              </Button>
              {dirty ? <p className="mt-2 text-xs text-muted-foreground">Save or discard your changes first.</p> : null}
            </div>
          </Card>
        </>
      )}

      {testing ? <TestDialog open onClose={() => setTesting(false)} form={form} lists={lists} drafts={drafts} /> : null}
      <ConfirmDialog
        open={asking}
        title="Make new code?"
        subject={form.name}
        body={ROTATE_WORDS}
        confirmLabel="Make new code"
        icon="RefreshCw"
        onConfirm={() => {
          setAsking(false);
          void onRotate();
        }}
        onCancel={() => setAsking(false)}
      />
    </div>
  );
}
