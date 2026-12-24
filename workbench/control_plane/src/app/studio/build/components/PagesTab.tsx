"use client";

/**
 * The Pages tab of the Studio IDE (`ai_studio.md` §5.5, slice AF-8b-2). It shows only under
 * `NEXT_PUBLIC_STUDIO_APP_FRAME`. The page decides that, and this file knows no flag.
 *
 * Reading this as: a member who builds an app sees its pages and its rail, and changes them
 * without JSON. Interaction: the member adds, renames, orders or deletes a page, and does the same
 * for the sections and the rows of the rail. Each act changes the draft once, and the bar then shows
 * "Unsaved changes". A delete asks first. A closed Layout shows the tabs and cells as one read-only
 * line. An open Layout edits them (`CellsEditor`, AF-8b-3b).
 *
 * Each page card also edits the `header` of the page: one sentence and an optional count (task 4365).
 * A blank text is refused with one sentence, and Remove header deletes the header with its count.
 * A refused field is marked invalid and points at its sentence, as in the sections editor (STU-AF7f).
 *
 * ONE-4: the form of one page in the one IDE passes `only`. The tab then shows that page alone, with
 * no Add page, no move and no rail, because the order and the rail belong to the app.
 *
 * Every act calls one function of `frameEdit.ts` or `pagesTabModel.ts` through `applyFrame`. This file edits nothing
 * by itself, so a bad request sends nothing. It never calls the network. The toolbar of the page saves.
 */
import { useEffect, useId, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import SelectButton from "@/components/ui/SelectButton";
import {
  addPage, addRow, addSection, materializePages, moveRow, movePage, moveSection, removePage, removeRow,
  removeSection, renamePage, renameSection, setPageCols, setRowIcon, setRowLabel,
} from "@/lib/studio/frameEdit";
import { NAV_ICONS } from "@/lib/studio/manifest";
import { PAGE_CAPS } from "@/lib/studio/pageModel";
import {
  CAP_NOTE, COUNT_NO_OBJECT, MATERIALIZE_NOTE, PAGES_TAB_LINE, applyFrame, colsOptions, countLabelWhy, countListNote,
  headerTextWhy, headerView, layoutView, pagesView, railView, removeHeader, removeHeaderCount, setCountLabel,
  setHeaderCount, setHeaderText, viewChoices,
} from "@/lib/studio/pagesTabModel";
import { removeTab } from "@/lib/studio/tabEdit";
import CellsEditor from "./CellsEditor";
import CommitInput from "./CommitInput";

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

export interface PagesTabProps {
  manifest: unknown;
  onChange: (manifest: unknown) => void;
  /** The Code tab holds JSON that does not parse, so an edit here would drop it. */
  locked: boolean;
  /** The page that an Explorer click put in focus. Local state of the page, never the URL. */
  focusPage?: string | null;
  /** ONE-4: the id of the one page to show, as the form of that page. Absent, the tab shows each page and the rail. */
  only?: string;
}

type Ask = { kind: "page"; id: string } | { kind: "section"; index: number } | { kind: "tab"; page: string; tab: string } | null;

const cardClass = "flex flex-col gap-2 rounded-xl border border-border bg-card px-3 py-2";

/** The header of one page: the text, Remove header, and the count with its label (task 4365). */
function HeaderEditor({ manifest, pageId, locked, act }: {
  manifest: unknown; pageId: string; locked: boolean; act: (fn: (m: unknown) => unknown) => boolean;
}) {
  const h = headerView(manifest, pageId);
  // One message for each field, under its field. It goes when the member types again.
  const [why, setWhy] = useState<{ field: "text" | "label"; say: string } | null>(null);
  const commit = (field: "text" | "label", check: string | null, fn: (m: unknown) => unknown) => {
    setWhy(check === null ? null : { field, say: check });
    if (check === null) act(fn);
  };
  const clear = () => setWhy(null);
  const whyId = `${useId()}-why`;
  const refusal = (field: "text" | "label") => why?.field === field
    ? <p id={whyId} role="alert" className="text-xs text-destructive">{why.say}</p> : null;
  const invalidOf = (field: "text" | "label") => (why?.field === field ? whyId : undefined);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <CommitInput className="min-w-0 flex-1 basis-48" label={`Header of the ${pageId} page`} value={h.text} maxChars={PAGE_CAPS.headerText}
          invalid={invalidOf("text")} placeholder="Add a header, such as Open orders this week" disabled={locked} onEdit={clear}
          onCommit={(t) => commit("text", headerTextWhy(t), (m) => setHeaderText(m, pageId, t))} />
        {h.has ? (
          <Button size="sm" variant="ghost" icon="X" aria-label={`Remove header of the ${pageId} page`} disabled={locked}
            onClick={() => { clear(); act((m) => removeHeader(m, pageId)); }}>
            Remove header
          </Button>
        ) : null}
      </div>
      {refusal("text")}
      {h.has ? (
        <div className="flex flex-wrap items-center gap-2">
          <SelectButton label={`Count of the ${pageId} page`} value={h.count?.object ?? ""} widthClass="w-40" prompt="No count"
            disabled={locked || h.objects.length === 0} options={h.objects}
            onChange={(v) => act((m) => setHeaderCount(m, pageId, v))} />
          {h.count ? (
            <>
              <CommitInput className="w-40" label={`Label of the count of the ${pageId} page`} value={h.count.label} maxChars={PAGE_CAPS.countLabel}
                invalid={invalidOf("label")} placeholder="Label, such as orders" disabled={locked} onEdit={clear}
                onCommit={(t) => commit("label", countLabelWhy(t), (m) => setCountLabel(m, pageId, t))} />
              <Button size="icon-sm" variant="ghost" icon="X" aria-label={`Remove the count of the ${pageId} page`} disabled={locked}
                onClick={() => act((m) => removeHeaderCount(m, pageId))} />
            </>
          ) : null}
          {h.objects.length === 0 ? <span className="text-xs text-muted-foreground">{COUNT_NO_OBJECT}</span> : null}
        </div>
      ) : null}
      {h.count && !h.countShows ? <p className="text-xs text-muted-foreground">{countListNote(h.count.object)}</p> : null}
      {refusal("label")}
    </div>
  );
}

export default function PagesTab({ manifest, onChange, locked, focusPage = null, only }: PagesTabProps) {
  const every = pagesView(manifest);
  const pages = only === undefined ? every : { ...every, pages: every.pages.filter((p) => p.id === only) };
  const rail = railView(manifest);
  const views = isObject(manifest) && Array.isArray(manifest.views)
    ? manifest.views.filter(isObject).map((v) => str(v.id)).filter(Boolean)
    : [];
  const [newTitle, setNewTitle] = useState("");
  const [newView, setNewView] = useState("");
  const [sectionTitle, setSectionTitle] = useState("");
  const [rowPick, setRowPick] = useState<Record<number, string>>({});
  const [ask, setAsk] = useState<Ask>(null);
  const [open, setOpen] = useState<Set<string>>(() => new Set(focusPage ? [focusPage] : []));
  const choices = viewChoices(manifest);

  const act = (fn: (m: unknown) => unknown) => applyFrame(manifest, onChange, fn);
  const viewChoice = views.includes(newView) ? newView : views[0] ?? "";
  const pageChoices = every.pages.map((p) => ({ value: p.id, label: p.title || p.id, hint: p.title ? p.id : undefined }));
  const canMaterialize = materializePages(manifest) !== manifest;

  // An Explorer click on a page scrolls the card of that page into view.
  useEffect(() => {
    if (focusPage) document.getElementById(`pages-tab-${focusPage}`)?.scrollIntoView?.({ block: "nearest" });
  }, [focusPage]);

  // The page in focus opens its Layout. A page that the member closed stays closed until the focus moves.
  useEffect(() => {
    if (focusPage) setOpen((s) => (s.has(focusPage) ? s : new Set(s).add(focusPage)));
  }, [focusPage]);
  const toggleOpen = (id: string) => setOpen((s) => {
    const next = new Set(s);
    if (!next.delete(id)) next.add(id);
    return next;
  });
  const askLayout = ask?.kind === "tab" ? layoutView(manifest, ask.page, choices) : null;
  const askTab = askLayout?.lists.find((l) => l.tabId === (ask?.kind === "tab" ? ask.tab : null));
  const askCount = askTab?.cells.length ?? 0;
  const askCells = `${askCount} ${askCount === 1 ? "cell" : "cells"}`;

  const pagesBlock = !pages.declared ? (
    <>
      <EmptyState icon="Layers" message="This app uses the built-in pages."
        hint={MATERIALIZE_NOTE}
        action={{
          label: "Edit the pages", icon: "Pencil", onClick: () => act(materializePages),
          disabled: locked || !canMaterialize, disabledReason: locked || canMaterialize ? undefined : "Add a view first.",
        }} />
      <ul className="flex flex-col gap-2">
        {pages.pages.map((p) => (
          <li key={p.id} className={cardClass}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm">{p.title || p.id}</span>
              <span className="text-xs text-muted-foreground">{p.id}</span>
            </div>
            {p.parts.length ? <p className="break-words text-xs text-muted-foreground">{p.parts.join(" · ")}</p> : null}
          </li>
        ))}
      </ul>
    </>
  ) : (
    <>
      <ul className="flex flex-col gap-2">
        {pages.pages.map((p, i) => (
          <li key={p.id} id={`pages-tab-${p.id}`} aria-current={focusPage === p.id ? "true" : undefined}
            className={`${cardClass} ${focusPage === p.id ? "border-primary" : ""}`}>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="flex min-w-0 flex-1 items-center gap-2">
                <CommitInput className="min-w-0 flex-1" label={`Title of the ${p.id} page`} value={p.title} placeholder={p.id}
                  disabled={locked} onCommit={(t) => act((m) => renamePage(m, p.id, t))} />
                <span className="shrink-0 text-xs text-muted-foreground">{p.id}</span>
              </div>
              <div className="flex flex-nowrap items-center gap-2">
                <SelectButton label={`Columns of the ${p.id} page`} value={String(p.cols)} widthClass="w-20"
                  disabled={locked || p.colsWhy !== null} describedBy={p.colsWhy ? `pages-tab-${p.id}-cols-why` : undefined}
                  options={colsOptions(p.floor)} onChange={(v) => act((m) => setPageCols(m, p.id, Number(v)))} />
                {only === undefined ? (
                  <>
                    <Button size="icon-sm" variant="ghost" icon="ChevronUp" aria-label={`Move the ${p.id} page up`}
                      disabled={locked || i === 0} onClick={() => act((m) => movePage(m, p.id, -1))} />
                    <Button size="icon-sm" variant="ghost" icon="ChevronDown" aria-label={`Move the ${p.id} page down`}
                      disabled={locked || i === pages.pages.length - 1} onClick={() => act((m) => movePage(m, p.id, 1))} />
                  </>
                ) : null}
                <Button size="icon-sm" variant="ghost" icon="Trash2" aria-label={`Delete the ${p.id} page`} disabled={locked}
                  onClick={() => setAsk({ kind: "page", id: p.id })} />
              </div>
            </div>
            {p.colsWhy ? <p id={`pages-tab-${p.id}-cols-why`} className="text-xs text-muted-foreground">{p.colsWhy}</p> : null}
            <HeaderEditor manifest={manifest} pageId={p.id} locked={locked} act={act} />
            {p.parts.length && !open.has(p.id) ? <p className="break-words text-xs text-muted-foreground">{p.parts.join(" · ")}</p> : null}
            <CellsEditor page={{ ...layoutView(manifest, p.id, choices), id: p.id, title: p.title }} views={choices} manifest={manifest} act={act}
              locked={locked} open={open.has(p.id)} onToggle={() => toggleOpen(p.id)}
              onRemoveTab={(tab) => setAsk({ kind: "tab", page: p.id, tab })} />
          </li>
        ))}
      </ul>
      {only === undefined ? <div className="flex flex-wrap items-center gap-2">
        <CommitInput className="w-48" label="Title of the new page" value={newTitle} placeholder="Title, such as Orders"
          disabled={locked || pages.full} onCommit={setNewTitle} />
        <SelectButton label="View of the new page" value={viewChoice} widthClass="w-44" prompt="No view yet"
          disabled={locked || pages.full || views.length === 0} options={views.map((v) => ({ value: v, label: v }))} onChange={setNewView} />
        <Button size="sm" icon="Plus" disabled={locked || pages.full || !viewChoice} onClick={() => {
          if (act((m) => addPage(m, newTitle, viewChoice))) setNewTitle("");
        }}>Add page</Button>
        {pages.full ? <span className="text-xs text-muted-foreground">{CAP_NOTE}</span> : null}
      </div> : null}
    </>
  );

  const addSectionRow = (
    <div className="flex flex-wrap items-center gap-2">
      <CommitInput className="w-48" label="Title of the new section" value={sectionTitle} placeholder="Title, such as Work"
        disabled={locked || rail.full} onCommit={setSectionTitle} />
      <Button size="sm" icon="Plus" disabled={locked || rail.full || !sectionTitle.trim()} onClick={() => {
        if (act((m) => addSection(m, sectionTitle))) setSectionTitle("");
      }}>Add a section</Button>
      {rail.full ? <span className="text-xs text-muted-foreground">The rail holds at most 4 sections.</span> : null}
    </div>
  );

  const railBlock = !rail.declared ? (
    <>
      <EmptyState icon="PanelLeft" message="The rail follows the default."
        hint="It lists each page in order. Add a section to set your own rail." />
      {rail.sections.map((s, i) => (
        <div key={i} className={cardClass}>
          <p className="text-xs text-muted-foreground">{s.rows.map((r) => r.label || r.pageName).join(" · ") || "No page yet"}</p>
        </div>
      ))}
      {addSectionRow}
    </>
  ) : (
    <>
      <ul className="flex flex-col gap-2">
        {rail.sections.map((s, si) => {
          const pick = pageChoices.some((c) => c.value === rowPick[si]) ? rowPick[si] : pageChoices[0]?.value ?? "";
          return (
            <li key={si} className={cardClass}>
              <div className="flex flex-wrap items-center gap-2">
                <CommitInput className="w-48" label={`Title of section ${si + 1}`} value={s.title}
                  disabled={locked} onCommit={(t) => act((m) => renameSection(m, si, t))} />
                <span className="flex-1" />
                <Button size="icon-sm" variant="ghost" icon="ChevronUp" aria-label={`Move section ${s.title} up`}
                  disabled={locked || si === 0} onClick={() => act((m) => moveSection(m, si, -1))} />
                <Button size="icon-sm" variant="ghost" icon="ChevronDown" aria-label={`Move section ${s.title} down`}
                  disabled={locked || si === rail.sections.length - 1} onClick={() => act((m) => moveSection(m, si, 1))} />
                <Button size="icon-sm" variant="ghost" icon="Trash2" aria-label={`Delete section ${s.title}`} disabled={locked}
                  onClick={() => setAsk({ kind: "section", index: si })} />
              </div>
              {s.rows.length === 0 ? <p className="text-xs text-muted-foreground">No row yet. Add a page below.</p> : null}
              <ul className="flex flex-col gap-1">
                {s.rows.map((r, ri) => (
                  <li key={`${r.page}-${ri}`} className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                    <span className="w-24 shrink-0 truncate text-xs text-muted-foreground" title={r.pageName}>{r.pageName}</span>
                    <CommitInput className="w-40 shrink-0" label={`Label of row ${ri + 1} in ${s.title}`} value={r.label} placeholder={r.pageName}
                      disabled={locked} onCommit={(t) => act((m) => setRowLabel(m, si, ri, t || null))} />
                    <SelectButton label={`Icon of row ${ri + 1} in ${s.title}`} value={r.icon} widthClass="w-36" disabled={locked}
                      options={NAV_ICONS.map((n) => ({ value: n, label: n }))} onChange={(v) => act((m) => setRowIcon(m, si, ri, v))} />
                    <span className="hidden min-w-0 flex-1 sm:block" />
                    <Button size="icon-sm" variant="ghost" icon="ChevronUp" aria-label={`Move row ${ri + 1} in ${s.title} up`}
                      disabled={locked || ri === 0} onClick={() => act((m) => moveRow(m, si, ri, -1))} />
                    <Button size="icon-sm" variant="ghost" icon="ChevronDown" aria-label={`Move row ${ri + 1} in ${s.title} down`}
                      disabled={locked || ri === s.rows.length - 1} onClick={() => act((m) => moveRow(m, si, ri, 1))} />
                    <Button size="icon-sm" variant="ghost" icon="X" aria-label={`Remove row ${ri + 1} from ${s.title}`} disabled={locked}
                      onClick={() => act((m) => removeRow(m, si, ri))} />
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-center gap-2">
                <SelectButton label={`Page of the new row in ${s.title}`} value={pick} widthClass="w-44" prompt="No page yet"
                  disabled={locked || s.full || pageChoices.length === 0} options={pageChoices}
                  onChange={(v) => setRowPick((p) => ({ ...p, [si]: v }))} />
                <Button size="sm" icon="Plus" disabled={locked || s.full || !pick} onClick={() => act((m) => addRow(m, si, pick))}>
                  Add row
                </Button>
                {s.full ? <span className="text-xs text-muted-foreground">A section holds at most 12 rows.</span> : null}
              </div>
            </li>
          );
        })}
      </ul>
      {addSectionRow}
    </>
  );

  return (
    <div className="flex flex-col gap-4 p-3">
      <p className="text-xs text-muted-foreground">{PAGES_TAB_LINE}</p>
      <section aria-label="Pages" className="flex flex-col gap-3">
        <h3 className="text-sm font-medium">Pages</h3>
        {pagesBlock}
      </section>
      {only === undefined ? (
        <section aria-label="Rail" className="flex flex-col gap-3">
          <h3 className="text-sm font-medium">Rail</h3>
          {railBlock}
        </section>
      ) : null}
      <p className="text-xs text-muted-foreground">A change is a draft until you press Save. A page holds no records, so a delete never touches data.</p>
      <ConfirmDialog open={ask !== null} title={ask?.kind === "section" ? "Delete this section?" : ask?.kind === "tab" ? "Remove this tab?" : "Delete this page?"}
        subject={ask?.kind === "page" ? ask.id : ask?.kind === "section" ? rail.sections[ask.index]?.title ?? null : ask?.kind === "tab" ? askTab?.title ?? ask.tab : null}
        body={ask?.kind === "section"
          ? "The section leaves this draft with its rows. The pages stay. The live app keeps the section until you publish."
          : ask?.kind === "tab"
          ? (askLayout?.tabCount === 1
            ? `The tab goes. Its ${askCells} stay on the page, with no tab.`
            : `The tab and its ${askCells} leave this draft. The views stay.`)
          : "The page leaves this draft, and so do the rail rows that name it. The views stay. The live app keeps the page until you publish."}
        confirmLabel={ask?.kind === "tab" ? "Remove" : "Delete"} cancelLabel="Keep it" icon="Trash2"
        onConfirm={() => {
          if (ask?.kind === "page") act((m) => removePage(m, ask.id));
          else if (ask?.kind === "section") act((m) => removeSection(m, ask.index));
          else if (ask?.kind === "tab") act((m) => removeTab(m, ask.page, ask.tab));
          setAsk(null);
        }} onCancel={() => setAsk(null)} />
    </div>
  );
}
