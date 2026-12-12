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
import { defaultKind, frameOffset, frameScale, frameWidth, NARROW_PANE, PREVIEW_DELAY_MS, previewInput, SIDE_PANE, startPreview, type FrameKind, WIDE_PANE } from "../../lib/forms/livePreview";
import { partOf, PICK_SANDBOX, pickAt, type PagePick } from "../../lib/forms/pagePick";
import { previewModel, type PreviewField } from "../../lib/forms/previewModel";
import type { ConsentWording, FormIn, FormPreviewIn } from "../../lib/forms/types";

type PreviewSource = Pick<FormIn, "name" | "fields" | "show_marketing_box" | "thank_you" | "design">;

export const LOCAL_PREVIEW_NOTE =
  "The page did not load, so this is a simple drawing of it. It may look different. Your next change tries again.";
export const PREVIEW_LOADING = "Loading the preview";
export const PICK_HINT = "Click a part of the page to change it.";
export const TAP_HINT = "Tap a part of the page to change it.";
/** The layer is for a pointer. The list of the questions is the way of the keyboard. */
export const PICK_LABEL = "Picture of the page. Use the list of questions to change it.";
/** How often the app looks for a new document in the frame, in ms. The app may not listen in it. */
const LOOK_MS = 200;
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
  if (field.input === "many") {
    return (
      <fieldset className="space-y-1">
        <legend className="text-xs font-medium text-foreground">
          {field.label}
          {field.required ? <span className="text-destructive" aria-hidden> *</span> : null}
        </legend>
        {field.options.map((o) => (
          <label key={o} className="flex items-start gap-2 text-sm text-foreground">
            <Checkbox className="mt-0.5" />
            <span>{o}</span>
          </label>
        ))}
      </fieldset>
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
        // A new right needs a new frame: it counts from the load of a document.
        key={pick ? "pick" : "still"}
        sandbox={pick ? PICK_SANDBOX : ""}
        referrerPolicy="no-referrer"
        // The page takes no input at all, from its first byte: no pointer, no focus, no key. The layer does.
        inert={pick ? true : undefined}
        tabIndex={pick ? -1 : undefined}
        className="mx-auto block border-0 bg-white"
        style={{ width, height: FRAME_HEIGHT / scale, colorScheme: "light", ...(scale < 1
            ? {
                transform: `scale(${scale})`,
                transformOrigin: "top left",
                // A frame wider than its room cannot centre with auto margins, so the offset is written (WF-6b).
                ...(kind === "phone" ? { marginLeft: frameOffset(room, kind, scale, wide) } : {}),
              }
            : {}) }}
      />
      {pick ? <PickMarks frame={frame} box={box} room={room} scale={scale} pick={pick} /> : null}
    </div>
  );
}

/** What a click on the page does, and the part that is open now. */
export type PickOnPage = { picked: PagePick | null; onPick: (pick: PagePick) => void };

/** The room between a part and its outline. */
const MARK_GAP = 5;
type Mark = { left: number; top: number; width: number; height: number };
/** Where the frame stands in its box, and how tall its page is, in pixels of the app. */
type Place = { left: number; width: number; tall: number };

/**
 * The layer over the page, and the outlines (WF-3b). The frame is `inert`, so no pointer and no key reaches
 * the page, and no link of it can be followed. The layer takes the pointer, and the document of the frame only
 * says which element is at that point. The app puts no listener on that document: WebKit runs none on a page
 * with no script, and a page shows before it has loaded. The layer scrolls, and the page
 * follows it, so a wheel, a finger and the keys work as on any box, and the place stays when the page loads again.
 */
function PickMarks({ frame, box, room, scale, pick }: { frame: React.RefObject<HTMLIFrameElement | null>; box: React.RefObject<HTMLDivElement | null>; room: number; scale: number; pick: PickOnPage }) {
  const layer = useRef<HTMLDivElement>(null);
  const hovered = useRef<Element | null>(null);
  const [place, setPlace] = useState<Place | null>(null);
  const [marks, setMarks] = useState<{ over: Mark | null; picked: Mark | null }>({ over: null, picked: null });

  /** The page and its measures, or null while it loads or does not show. */
  const look = () => {
    const f = frame.current;
    const doc = f?.contentDocument;
    const win = f?.contentWindow;
    const b = box.current;
    // The empty document that a new frame starts with has no children in its body.
    if (!f || !doc || doc.readyState === "loading" || !doc.body?.childElementCount || !win || !b || !f.offsetWidth) return null;
    const outer = f.getBoundingClientRect();
    const base = b.getBoundingClientRect();
    return { doc, win, outer, by: outer.width / f.offsetWidth, left: outer.left - base.left + b.scrollLeft, top: outer.top - base.top + b.scrollTop };
  };

  const drawNow = () => {
    const at = look();
    if (!at) return;
    const { doc, outer, by, left, top } = at;
    const mark = (el: Element | null): Mark | null => {
      if (!el) return null;
      const r = el.getBoundingClientRect();
      // The outline of the whole page stands inside its edge, so it shows.
      const gap = el === doc.documentElement ? -2 : MARK_GAP;
      // A part as wide as the page has no room for a gap, so its sides stand inside the frame.
      const x = Math.max(left + 1, left + r.left * by - gap);
      const end = Math.min(left + outer.width - 1, left + r.right * by + gap);
      return { left: x, top: top + r.top * by - gap, width: end - x, height: r.height * by + 2 * gap };
    };
    const tall = doc.documentElement.scrollHeight * by;
    setPlace((p) => (p && p.left === left && p.width === outer.width && p.tall === tall ? p : { left, width: outer.width, tall }));
    const picked = partOf(doc, pick.picked);
    setMarks({ over: hovered.current === picked ? null : mark(hovered.current), picked: mark(picked) });
  };

  /** Put the page at the place of the layer. */
  const followNow = () => {
    const at = look();
    if (!at) return;
    // The first time there is no layer yet. `drawNow` makes it.
    if (layer.current) at.win.scrollTo({ top: layer.current.scrollTop / at.by, behavior: "instant" });
    drawNow();
  };
  const draw = useEffectEvent(drawNow);
  const follow = useEffectEvent(followNow);

  // A pick from the list brings its part into view in the page. A click on the page moves nothing. A page that
  // is still loading, or that a narrow pane hides, shows the part when it can.
  const wanted = useRef(false);
  const clicked = useRef(false);
  const reveal = useEffectEvent(() => {
    const at = look();
    const r = at ? partOf(at.doc, pick.picked)?.getBoundingClientRect() : null;
    if (!wanted.current || !at || !r || !layer.current) return;
    wanted.current = false;
    if (r.top >= 0 && r.bottom <= at.win.innerHeight) return;
    layer.current.scrollTop = (at.win.scrollY + r.top - 80) * at.by;
    follow();
  });

  // The page of the server loads again after each edit. Each load is a new document.
  useEffect(() => {
    const f = frame.current;
    if (!f) return;
    let seen: Document | null = null;
    const start = () => {
      seen = f.contentDocument;
      hovered.current = null;
      follow();
    };
    f.addEventListener("load", start);
    // A page with a slow picture shows long before its load, or its load may be over already. So look for it too.
    const watch = setInterval(() => {
      const doc = f.contentDocument;
      if (doc && doc !== seen && doc.readyState !== "loading" && doc.body?.childElementCount) start();
    }, LOOK_MS);
    return () => {
      f.removeEventListener("load", start);
      clearInterval(watch);
    };
  }, [frame]);

  useEffect(() => {
    wanted.current = pick.picked !== null && !clicked.current;
    clicked.current = false;
  }, [pick.picked]);
  useLayoutEffect(() => draw(), [pick.picked, room, scale]);
  // After the layer has its height: the page stands where the layer stands, and then the picked part shows.
  useLayoutEffect(() => follow(), [place]);
  useEffect(() => reveal(), [pick.picked, place]);

  const foundAt = (e: { clientX: number; clientY: number }) => {
    const at = look();
    return at ? pickAt(at.doc, (e.clientX - at.outer.left) / at.by, (e.clientY - at.outer.top) / at.by) : null;
  };
  const over = (el: Element | null) => {
    if (el === hovered.current) return;
    hovered.current = el;
    drawNow();
  };
  return (
    <>
      {place ? (
        <div
          ref={layer}
          role="group"
          aria-label={PICK_LABEL}
          tabIndex={0}
          data-forms-layer=""
          className="absolute top-0 cursor-pointer overflow-x-hidden overflow-y-auto"
          style={{ left: place.left, width: place.width, height: FRAME_HEIGHT }}
          onScroll={followNow}
          onPointerMove={(e) => over(e.pointerType === "mouse" ? (foundAt(e)?.box ?? null) : null)}
          onPointerLeave={() => over(null)}
          onClick={(e) => {
            const found = foundAt(e);
            if (!found) return;
            // A question and its answer on a landing page: the answer opens and closes, as for a visitor.
            if (found.details) {
              found.details.open = !found.details.open;
              drawNow();
            }
            clicked.current = true;
            pick.onPick(found.pick);
          }}
        >
          <div style={{ height: place.tall }} />
        </div>
      ) : null}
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
  // A landing page on a desktop is 1,040 px, and the column beside the settings is too small for it.
  const beside = !!pick && pane >= SIDE_PANE && (pane < WIDE_PANE || (landing && !!form.landing));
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
      {pick && !thanks && !page.failed ? <p className="border-b border-border px-4 py-1.5 text-xs text-muted-foreground"><span className="pointer-coarse:hidden">{PICK_HINT}</span><span className="hidden pointer-coarse:inline">{TAP_HINT}</span></p> : null}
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
