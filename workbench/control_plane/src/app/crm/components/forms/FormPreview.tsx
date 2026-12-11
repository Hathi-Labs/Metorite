"use client";

/**
 * The preview of a form (CRM-M10, tasks 4934, 4942 and 5891).
 *
 * It is the page of the server for the edits that are not saved yet
 * (`POST /crm/forms/preview`), in a frame with no right at all: no script, no
 * post and no link. The page loads again when the member stops typing. When it
 * does not load, the old local drawing of `previewModel(form)` shows, and a line
 * says so. "Preview the thank-you" shows the message, or the web page as text.
 * It never follows the address.
 */

import { useEffect, useEffectEvent, useId, useLayoutEffect, useRef, useState } from "react";

import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input, Textarea } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import type { FormModel } from "../../lib/forms/editorState";
import { getFormsApi } from "../../lib/forms/formsApi";
import { defaultKind, frameScale, frameWidth, NARROW_PANE, PREVIEW_DELAY_MS, previewInput, SIDE_PANE, startPreview, type FrameKind, WIDE_PANE } from "../../lib/forms/livePreview";
import { listenPage, partOf, PICK_SANDBOX, type PagePick } from "../../lib/forms/pagePick";
import { previewModel, type PreviewField } from "../../lib/forms/previewModel";
import type { ConsentWording, FormIn, FormPreviewIn } from "../../lib/forms/types";

type PreviewSource = Pick<FormIn, "name" | "fields" | "show_marketing_box" | "thank_you" | "design">;

export const LOCAL_PREVIEW_NOTE =
  "The page did not load, so this is a simple drawing of it. It may look different. Your next change tries again.";
export const PREVIEW_LOADING = "Loading the preview";
export const PICK_HINT = "Click a part of the page to change it.";
/** The height of the frame, in CSS pixels of the app. */
const FRAME_HEIGHT = 560;

/** A dropdown list. The preview keeps the pick in memory and sends nothing. */
function PreviewChoice({ id, label, placeholder, options }: { id: string; label: string; placeholder: string; options: string[] }) {
  const [value, setValue] = useState("");
  return (
    <SelectButton
      id={id}
      label={label}
      value={value}
      prompt={placeholder}
      options={options.map((o) => ({ value: o, label: o }))}
      onChange={setValue}
      widthClass="w-full"
    />
  );
}

function PreviewInput({ field, uid }: { field: PreviewField; uid: string }) {
  const id = `${uid}-${field.key}`;
  const common = { id, required: false, "aria-required": field.required ? true : undefined } as const;
  if (field.input === "checkbox") {
    return (
      <label htmlFor={id} className="flex items-start gap-2 text-sm text-foreground">
        <Checkbox id={id} className="mt-0.5" aria-required={field.required ? true : undefined} />
        <span>
          {field.label}
          {field.required ? <span className="text-destructive" aria-hidden> *</span> : null}
        </span>
      </label>
    );
  }
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-xs font-medium text-foreground">
        {field.label}
        {field.required ? <span className="text-destructive" aria-hidden> *</span> : null}
        {field.required ? <span className="sr-only"> (required)</span> : null}
      </label>
      {field.input === "textarea" ? (
        <Textarea {...common} rows={3} placeholder={field.placeholder} />
      ) : field.input === "select" ? (
        <PreviewChoice id={id} label={field.label} placeholder={field.placeholder || "Choose one"} options={field.options} />
      ) : (
        <Input {...common} type={field.input} placeholder={field.placeholder} />
      )}
    </div>
  );
}

/** The old drawing, for a page that did not load. Inert: it never submits. */
export function LocalFormPreview({ form, wording }: { form: PreviewSource; wording?: ConsentWording | null }) {
  const uid = useId();
  const model = previewModel(form, wording);
  return (
    // Enter in an input does nothing.
    <form className="space-y-3 px-4 py-4" onSubmit={(e) => e.preventDefault()} noValidate>
      <p className="rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground" data-forms-local-preview="">{LOCAL_PREVIEW_NOTE}</p>
      <h4 className="text-base font-semibold text-foreground">{model.title}</h4>
      {model.fields.map((f) => (
        <PreviewInput key={f.key} field={f} uid={uid} />
      ))}
      {model.fields.length === 0 ? <p className="text-xs text-muted-foreground">Add a field to see it here.</p> : null}
      {model.marketing ? (
        <label htmlFor={`${uid}-marketing`} className="flex items-start gap-2 text-xs text-muted-foreground">
          <Checkbox id={`${uid}-marketing`} className="mt-0.5" />
          <span>{model.marketing.label}</span>
        </label>
      ) : null}
      <p className="text-[11px] text-muted-foreground">{model.notice}</p>
      <Button type="button" variant="primary" size="md" aria-disabled onClick={(e) => e.preventDefault()}>
        {model.submit}
      </Button>
    </form>
  );
}

/**
 * The page of the server, in a frame. `sandbox=""` gives it nothing: no script,
 * no form post, no link and an origin of its own. With `pick`, the editor may read it, and it still
 * runs no script (`lib/forms/pagePick.ts`). The page also says its own
 * CSP in a tag, because a `srcDoc` frame has no response header.
 */
export function PageFrame({ html, kind, narrow = false, wide = false, pick }: { html: string; kind: FrameKind; narrow?: boolean; wide?: boolean; /** The editor only (WF-3b): a click picks a part. It is the one thing that gives the frame a right. */ pick?: PickOnPage }) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const [room, setRoom] = useState(0);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const watch = new ResizeObserver(([entry]) => setRoom(entry.contentRect.width));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const width = frameWidth(kind, wide);
  const scale = frameScale(room, kind, narrow, wide);
  return (
    <div ref={box} className={`w-full min-w-0 overflow-hidden rounded-b-xl bg-secondary/40${pick ? " relative" : ""}`} style={{ height: FRAME_HEIGHT }} data-forms-page={kind}>
      <iframe
        ref={frame}
        title="Form preview"
        srcDoc={html}
        sandbox={pick ? PICK_SANDBOX : ""}
        referrerPolicy="no-referrer"
        className="mx-auto block border-0 bg-white"
        style={{ width, height: FRAME_HEIGHT / scale, colorScheme: "light", ...(scale < 1 ? { transform: `scale(${scale})`, transformOrigin: kind === "phone" ? "top center" : "top left" } : {}) }}
      />
      {pick ? <PickMarks frame={frame} box={box} room={room} scale={scale} pick={pick} /> : null}
    </div>
  );
}

/** What a click on the page does, and the part that is open now. */
export type PickOnPage = { picked: PagePick | null; onPick: (pick: PagePick) => void; onEscape: () => void };

/** The room between a part and its outline. */
const MARK_GAP = 5;
type Mark = { left: number; top: number; width: number; height: number };

/**
 * The listeners of the page, and the outlines over it (WF-3b). The outlines are elements of the APP on top of
 * the frame, so nothing is written into the page. Its scroll place is kept when the page loads again.
 */
function PickMarks({ frame, box, room, scale, pick }: { frame: React.RefObject<HTMLIFrameElement | null>; box: React.RefObject<HTMLDivElement | null>; room: number; scale: number; pick: PickOnPage }) {
  const hovered = useRef<Element | null>(null);
  const scrolled = useRef(0);
  const [marks, setMarks] = useState<{ over: Mark | null; picked: Mark | null }>({ over: null, picked: null });

  const place = (el: Element | null): Mark | null => {
    const f = frame.current;
    const b = box.current;
    if (!el || !f || !b || !f.offsetWidth) return null;
    const outer = f.getBoundingClientRect();
    const base = b.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    const by = outer.width / f.offsetWidth;
    return { left: outer.left - base.left + b.scrollLeft + r.left * by - MARK_GAP, top: outer.top - base.top + b.scrollTop + r.top * by - MARK_GAP, width: r.width * by + 2 * MARK_GAP, height: r.height * by + 2 * MARK_GAP };
  };

  const onPick = useEffectEvent((p: PagePick) => pick.onPick(p));
  const onEscape = useEffectEvent(() => pick.onEscape());
  const draw = useEffectEvent(() => {
    const doc = frame.current?.contentDocument;
    const picked = doc ? partOf(doc, pick.picked) : null;
    const over = hovered.current === picked ? null : hovered.current;
    setMarks({ over: place(over), picked: place(picked) });
  });

  // A pick from the list brings its part into view in the page. Only the page scrolls. A page that is still
  // loading, or that a narrow pane hides, shows the part when it can.
  const wanted = useRef(false);
  const reveal = useEffectEvent(() => {
    const doc = frame.current?.contentDocument;
    const win = frame.current?.contentWindow;
    const r = doc && frame.current?.offsetWidth ? partOf(doc, pick.picked)?.getBoundingClientRect() : null;
    if (!wanted.current || !r || !win) return;
    wanted.current = false;
    if (r.top < 0 || r.bottom > win.innerHeight) win.scrollTo({ top: win.scrollY + r.top - 80, behavior: "instant" });
    // The scroll event comes a frame later, and the page may load again before it.
    scrolled.current = win.scrollY;
  });

  // The page of the server loads again after each edit. Each load is a new document.
  useEffect(() => {
    const f = frame.current;
    if (!f) return;
    let off = () => {};
    const start = () => {
      off();
      const doc = f.contentDocument;
      const win = f.contentWindow;
      if (!doc || !win) return;
      hovered.current = null;
      win.scrollTo({ top: scrolled.current, behavior: "instant" });
      const onScroll = () => {
        scrolled.current = win.scrollY;
        draw();
      };
      doc.addEventListener("scroll", onScroll);
      const quiet = listenPage(doc, {
        pick: (p) => onPick(p),
        over: (el) => {
          if (el === hovered.current) return;
          hovered.current = el;
          draw();
        },
        escape: () => onEscape(),
      });
      off = () => {
        quiet();
        doc.removeEventListener("scroll", onScroll);
      };
      reveal();
      draw();
    };
    f.addEventListener("load", start);
    // The load may be over before this effect runs.
    if (f.contentDocument?.readyState === "complete" && f.contentDocument.body?.childElementCount) start();
    return () => {
      off();
      f.removeEventListener("load", start);
    };
  }, [frame]);

  useLayoutEffect(() => draw(), [pick.picked, room, scale]);

  useEffect(() => {
    wanted.current = pick.picked !== null;
  }, [pick.picked]);
  const seen = room > 0;
  useEffect(() => {
    if (seen) reveal();
  }, [pick.picked, seen]);

  return (
    <>
      {marks.over ? <span aria-hidden="true" data-forms-over="" className="pointer-events-none absolute rounded-md border border-dashed border-primary" style={marks.over} /> : null}
      {marks.picked ? <span aria-hidden="true" data-forms-picked="" className="pointer-events-none absolute rounded-md border-2 border-primary ring-2 ring-background/60" style={marks.picked} /> : null}
    </>
  );
}

/** The last page that loaded, and true after a load that failed. */
type Page = { html: string | null; failed: boolean };

/** The page of the server for `input`. It loads at once, then after each pause in the typing. */
function usePreviewPage(input: FormPreviewIn): Page {
  const [page, setPage] = useState<Page>({ html: null, failed: false });
  const first = useRef(true);
  const body = JSON.stringify(input);
  useEffect(() => {
    const delay = first.current ? 0 : PREVIEW_DELAY_MS;
    first.current = false;
    return startPreview((signal) => getFormsApi().preview(JSON.parse(body) as FormPreviewIn, signal), delay, {
      page: (html) => setPage({ html, failed: false }),
      fail: () => setPage((p) => ({ ...p, failed: true })),
    });
  }, [body]);
  return page;
}

export default function FormPreview({ form, wording, landing = false, pick }: { form: FormModel; wording?: ConsentWording | null; landing?: boolean; /** The editor with the steps on (WF-3b): a click on the page picks a part. */ pick?: PickOnPage }) {
  const [thanks, setThanks] = useState(false);
  const [picked, setPicked] = useState<FrameKind | null>(null);
  // The pane decides the first page: a narrow pane shows the Phone page, at true size (no window breakpoint).
  const section = useRef<HTMLElement>(null);
  const [pane, setPane] = useState(0);
  useEffect(() => {
    const el = section.current?.closest("[data-forms-pane]") ?? section.current?.parentElement;
    if (!el) return;
    const watch = new ResizeObserver(([entry]) => setPane(entry.contentRect.width));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const narrow = pane > 0 && pane < NARROW_PANE;
  // Beside the settings in a small pane, the Phone page shows at true size, so a member can read and click it (WF-3b).
  const beside = !!pick && pane >= SIDE_PANE && pane < WIDE_PANE;
  const kind = picked ?? (beside ? "phone" : defaultKind(pane));
  const page = usePreviewPage(previewInput(form));
  const model = previewModel(form, wording);
  return (
    <section ref={section} aria-label="Form preview" className="min-w-0 rounded-xl border border-border bg-card" data-forms-preview="">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2.5">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Preview</h3>
        <div className="flex flex-wrap items-center gap-2">
          {thanks || page.failed ? null : (
            <Tabs
              tabs={[
                { id: "desktop", label: "Desktop" },
                { id: "phone", label: "Phone" },
              ]}
              activeTab={kind}
              onTabChange={(id) => setPicked(id as FrameKind)}
              variant="segmented"
              chrome="inline"
            />
          )}
          <Button variant="ghost" size="sm" onClick={() => setThanks((v) => !v)} aria-pressed={thanks}>
            {thanks ? "Back to the form" : "Preview the thank-you"}
          </Button>
        </div>
      </header>
      {pick && !thanks && !page.failed ? <p className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground">{PICK_HINT}</p> : null}
      {thanks ? (
        <div className="space-y-2 px-4 py-6" role="status" data-forms-thanks="">
          {model.thanks.kind === "message" ? (
            <p className="text-sm text-foreground">{model.thanks.text || "Write a message to see it here."}</p>
          ) : (
            <>
              <p className="text-sm text-foreground">The visitor goes to this web page:</p>
              <p className="break-all rounded-lg bg-secondary px-3 py-2 font-mono text-xs text-foreground">
                {model.thanks.url || "Add a web page address."}
              </p>
              <p className="text-xs text-muted-foreground">The preview does not open it.</p>
            </>
          )}
        </div>
      ) : page.failed ? (
        <LocalFormPreview form={form} wording={wording} />
      ) : page.html === null ? (
        <p className="px-4 py-6 text-sm text-muted-foreground" role="status" style={{ height: FRAME_HEIGHT }}>{PREVIEW_LOADING}</p>
      ) : (
        <PageFrame html={page.html} kind={kind} narrow={narrow || beside} wide={landing && !!form.landing} pick={pick} />
      )}
    </section>
  );
}
