"use client";

/**
 * The card `formPreview` (CRM-M10 WF-6b, task 5906): a form that Mira made, as a picture of itself, with
 * Open. Its data is the form id and nothing else. The page is `GET /crm/forms/{id}/preview` through the CRM
 * proxy, the page that a visitor sees with submit off, in the `PageFrame` of the editor: `sandbox=""`, so
 * no script, no post and no link. A page that reads 404 says the form is not here. The page reads when the card comes into view. A member with no CRM, or no
 * access, reads a plain sentence. While the Forms tab shows the same form, the card draws nothing.
 */

import { useEffect, useState } from "react";

import { PageFrame } from "@/app/crm/components/forms/FormPreview";
import {
  FORM_CARD_FAILED,
  FORM_CARD_LOADING,
  formCardHref,
  formCardId,
  formCardRetry,
  formCardTitle,
  formCardWords,
  useShownForm,
} from "@/app/crm/lib/forms/formCard";
import { useCardFold } from "@/components/ui/Collapsible";
import { Skeleton } from "@/components/ui/Skeleton";
import { CARD_BOX, G_FRAME, MUTED, T_INDIGO, TemplateBody, TemplateHead } from "@/components/genui/templateFrame";

/** The most of the page that the card shows, in CSS pixels. The card is a picture, not the form. */
const PICTURE_HEIGHT = 300;

type Got = { html: string; title: string } | { words: string; again: boolean };

/**
 * True once `box` is near the screen. The box is a node in state, so a card that mounts hidden, or that hides
 * and returns, starts to watch when its node appears. A browser with no observer reads at once.
 */
function useSeen(box: HTMLElement | null): boolean {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (seen || !box) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    const watch = new IntersectionObserver((hits) => hits.some((h) => h.isIntersecting) && setSeen(true), { rootMargin: "200px" });
    watch.observe(box);
    return () => watch.disconnect();
  }, [box, seen]);
  return seen;
}

export default function FormPreviewCard({ data }: { data: Record<string, unknown> }) {
  const id = formCardId(data);
  const shown = useShownForm();
  const fold = useCardFold();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const seen = useSeen(root);
  const [attempt, setAttempt] = useState(0);
  const [read, setRead] = useState<{ id: string; attempt: number; got: Got } | null>(null);
  const hidden = id !== null && shown === id;
  useEffect(() => {
    if (!id || hidden || !seen) return;
    const stop = new AbortController();
    fetch(`/api/crm/forms/${encodeURIComponent(id)}/preview`, { signal: stop.signal })
      .then(async (res): Promise<Got> => {
        const page = res.headers.get("content-type")?.startsWith("text/html") && !res.redirected;
        if (res.ok && page) {
          const html = await res.text();
          return { html, title: formCardTitle(html) };
        }
        return { words: formCardWords(res.ok ? 0 : res.status), again: res.ok || formCardRetry(res.status) };
      })
      .catch((): Got | null => (stop.signal.aborted ? null : { words: FORM_CARD_FAILED, again: true }))
      .then((got) => got && setRead({ id, attempt, got }));
    return () => stop.abort();
  }, [id, hidden, seen, attempt]);
  if (hidden) return null;
  const got = read && read.id === id && read.attempt === attempt ? read.got : null;
  const page = got && "html" in got ? got : null;
  // A failed read that may work later keeps Open, so the member still reaches the form.
  const open = id && (page || (got && "again" in got && got.again)) ? formCardHref(id) : null;
  const openLink = open ? (
    <a href={open} data-form-preview-open="" className="cc-control rounded px-2 py-1 text-xs font-medium text-primary hover:underline">
      Open
    </a>
  ) : undefined;
  return (
    <div ref={setRoot} className={fold ? `${G_FRAME} ${T_INDIGO}` : undefined} style={fold ? CARD_BOX : undefined} data-form-preview-card="">
      <TemplateHead icon="ClipboardList" title={page ? page.title : "Web form"} actions={openLink} />
      <TemplateBody>
        {page ? (
          // The picture is not a form: no tab stop, no typing and no scroll of its own.
          <div inert style={{ maxHeight: PICTURE_HEIGHT, overflow: "hidden", pointerEvents: "none", borderRadius: "var(--radius)" }} data-form-preview-picture="">
            <PageFrame html={page.html} kind="phone" narrow />
          </div>
        ) : !got && id ? (
          <div role="status" aria-label={FORM_CARD_LOADING} data-form-preview-said="">
            <Skeleton className="h-[300px] w-full" />
          </div>
        ) : (
          <div role="status" style={{ ...MUTED, display: "flex", alignItems: "center", gap: 8 }} data-form-preview-said="">
            <span>{!id ? FORM_CARD_FAILED : "words" in got! ? got.words : FORM_CARD_FAILED}</span>
            {got && "again" in got && got.again ? (
              <button type="button" className="cc-control rounded px-2 py-1 text-xs font-medium text-primary hover:underline" onClick={() => setAttempt((n) => n + 1)} data-form-preview-again="">
                Try again
              </button>
            ) : null}
          </div>
        )}
      </TemplateBody>
    </div>
  );
}
