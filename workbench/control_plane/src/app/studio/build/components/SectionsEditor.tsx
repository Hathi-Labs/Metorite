"use client";

/**
 * The sections editor of one page card in the Pages tab (STU-AF7e, task 4861).
 *
 * Reading this as: a member who builds an app edits the folding sections of a page with fields and
 * buttons, and writes no JSON. Interaction: the member renames, orders, adds or removes a section,
 * and adds, removes or moves a cell to another section. Each act changes the draft once. A refused
 * act shows its reason as a sentence, and its button is off. A refused title changes nothing, and
 * the sentence sits under its field until the member types again.
 *
 * Each act calls one pure function of `sectionEdit.ts` through `act`. This file sends nothing by
 * itself, and it never calls the network. A section leaves only after the member confirms.
 *
 * STU-AF7f (task 4865): a refused title marks its field invalid and points it at the sentence. A
 * Remove that is off carries its reason as the tip of the button. "A section needs one cell" is only
 * that tip, so it never repeats under each section.
 */
import { useId, useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import SelectButton from "@/components/ui/SelectButton";
import { PAGE_CAPS } from "@/lib/studio/pageModel";
import {
  SECTION_FULL, SECTION_HINT, SECTION_LAST_CELL_WHY, addPageSection, addSectionCell, movePageSection, moveSectionCell, newSectionTitleWhy,
  removePageSection, removeSectionCell, renamePageSection, sectionTitleWhy, sectionsView,
} from "@/lib/studio/sectionEdit";
import CommitInput from "./CommitInput";

export interface SectionsEditorProps {
  manifest: unknown;
  pageId: string;
  views: { id: string; label: string }[];
  /** The one sender of the Pages tab. A bad request sends nothing. */
  act: (fn: (m: unknown) => unknown) => unknown;
  locked: boolean;
}

const rowClass = "flex flex-wrap items-center gap-2";
const noteClass = "break-words text-xs text-muted-foreground";
const alertClass = "break-words text-xs text-destructive";

export default function SectionsEditor({ manifest, pageId, views, act, locked }: SectionsEditorProps) {
  const view = sectionsView(manifest, pageId, views);
  const [pick, setPick] = useState<Record<string, string>>({});
  const [newTitle, setNewTitle] = useState("");
  const [ask, setAsk] = useState<string | null>(null);
  // One message for each field, under its field. It goes when the member types again.
  const [why, setWhy] = useState<{ field: string; say: string } | null>(null);
  const whyId = `${useId()}-why`;
  if (!view) return null;
  const clear = () => setWhy(null);
  const refusal = (field: string) => (why?.field === field ? <p id={whyId} role="alert" className={alertClass}>{why.say}</p> : null);
  const invalidOf = (field: string) => (why?.field === field ? whyId : undefined);
  const choiceOf = (key: string) => (views.some((v) => v.id === pick[key]) ? pick[key] : views[0]?.id ?? "");
  const viewOptions = views.map((v) => ({ value: v.id, label: v.label }));
  const newChoice = choiceOf("");
  const asked = view.sections.find((s) => s.id === ask);

  return (
    <div className="flex flex-col gap-2">
      <ul className="flex flex-col gap-2">
        {view.sections.map((s) => {
          const choice = choiceOf(s.id);
          return (
            <li key={s.id} data-section={s.id} className="flex flex-col gap-1 rounded-lg border border-border px-2 py-2">
              <div className="flex flex-nowrap items-center gap-2">
                <CommitInput className="min-w-0 flex-1" label={`Title of the ${s.id} section`} value={s.title}
                  maxChars={PAGE_CAPS.sectionTitle} invalid={invalidOf(s.id)} disabled={locked} onEdit={clear}
                  onCommit={(t) => {
                    const say = sectionTitleWhy(t);
                    setWhy(say === null ? null : { field: s.id, say });
                    if (say === null) act((m) => renamePageSection(m, pageId, s.id, t));
                  }} />
                <Button size="icon-sm" variant="ghost" icon="ChevronUp" aria-label={`Move the ${s.title} section up`}
                  disabled={locked || !s.canUp} onClick={() => act((m) => movePageSection(m, pageId, s.id, -1))} />
                <Button size="icon-sm" variant="ghost" icon="ChevronDown" aria-label={`Move the ${s.title} section down`}
                  disabled={locked || !s.canDown} onClick={() => act((m) => movePageSection(m, pageId, s.id, 1))} />
                <Button size="icon-sm" variant="ghost" icon="Trash2" aria-label={`Remove the ${s.title} section`}
                  title={s.removeWhy ?? undefined} disabled={locked || s.removeWhy !== null} onClick={() => setAsk(s.id)} />
              </div>
              {refusal(s.id)}
              {s.removeWhy ? <p className={noteClass}>{s.removeWhy}</p> : null}
              <ul className="flex flex-col gap-1">
                {s.cells.map((c) => (
                  <li key={c.index} className="flex flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 sm:flex-nowrap">
                      <span className="min-w-0 basis-full truncate text-xs sm:flex-1 sm:basis-0" title={c.view}>{c.viewLabel}</span>
                      {s.targets.length > 0 ? (
                        <SelectButton label={`Move cell ${c.index + 1} in ${s.title} to a section`} value="" widthClass="w-40"
                          prompt="Move to section" disabled={locked || s.cells.length <= 1}
                          options={s.targets.map((t) => ({ value: t.id, label: t.title, ...(t.full ? { disabled: true, hint: SECTION_FULL } : {}) }))}
                          onChange={(v) => act((m) => moveSectionCell(m, pageId, s.id, c.index, v))} />
                      ) : null}
                      <Button size="icon-sm" variant="ghost" icon="X" aria-label={`Remove cell ${c.index + 1} from ${s.title}`}
                        title={c.removeWhy ?? undefined} disabled={locked || c.removeWhy !== null}
                        onClick={() => act((m) => removeSectionCell(m, pageId, s.id, c.index))} />
                    </div>
                    {c.removeWhy && c.removeWhy !== SECTION_LAST_CELL_WHY ? <p className={noteClass}>{c.removeWhy}</p> : null}
                  </li>
                ))}
              </ul>
              <div className={rowClass}>
                <SelectButton label={`View of the new cell in ${s.title}`} value={choice} widthClass="w-44" prompt="No view yet"
                  disabled={locked || s.full || views.length === 0} options={viewOptions}
                  onChange={(v) => setPick((p) => ({ ...p, [s.id]: v }))} />
                <Button size="sm" icon="Plus" aria-label={`Add a cell to ${s.title}`} disabled={locked || s.full || !choice}
                  onClick={() => act((m) => addSectionCell(m, pageId, s.id, choice))}>Add cell</Button>
              </div>
              {s.full ? <p className={noteClass}>{view.cellsFullWhy ?? SECTION_FULL}</p> : null}
            </li>
          );
        })}
      </ul>
      {/* Once for the page: a disabled button has no hover on touch and no focus, so its title is not enough. */}
      {view.sections.some((x) => x.cells.some((c) => c.removeWhy === SECTION_LAST_CELL_WHY)) ? (
        <p className={noteClass}>{SECTION_LAST_CELL_WHY}</p>
      ) : null}
      <div className={rowClass}>
        <CommitInput className="w-48" label={`Title of the new section of the ${pageId} page`} value={newTitle}
          maxChars={PAGE_CAPS.sectionTitle} invalid={invalidOf("")} placeholder="Title, such as Done" disabled={locked || view.addWhy !== null} onEdit={clear}
          onCommit={(t) => {
            const say = newSectionTitleWhy(t);
            setWhy(say === null ? null : { field: "", say });
            if (say === null) setNewTitle(t);
          }} />
        <SelectButton label={`View of the new section of the ${pageId} page`} value={newChoice} widthClass="w-44" prompt="No view yet"
          disabled={locked || view.addWhy !== null || views.length === 0} options={viewOptions}
          onChange={(v) => setPick((p) => ({ ...p, "": v }))} />
        <Button size="sm" icon="Plus" aria-label={`Add a section to the ${pageId} page`}
          disabled={locked || view.addWhy !== null || !newChoice} onClick={() => {
            if (act((m) => addPageSection(m, pageId, newTitle, newChoice)) !== false) setNewTitle("");
          }}>Add section</Button>
      </div>
      {refusal("")}
      <p className={noteClass}>{view.addWhy ?? SECTION_HINT}</p>
      <ConfirmDialog open={asked !== undefined} title="Remove this section?" subject={asked?.title ?? null}
        body={`The section and its ${asked?.cells.length ?? 0} ${asked?.cells.length === 1 ? "cell" : "cells"} leave this draft. The views stay.`}
        confirmLabel="Remove" cancelLabel="Keep it" icon="Trash2"
        onConfirm={() => {
          if (asked) act((m) => removePageSection(m, pageId, asked.id));
          setAsk(null);
        }} onCancel={() => setAsk(null)} />
    </div>
  );
}
