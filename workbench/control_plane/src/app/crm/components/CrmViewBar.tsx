"use client";

/**
 * Row 1 of the CRM toolbar: which view (WS-53 CRM-U8).
 *
 * The view chips come from the shared `ViewChips`. This file adds the CRM's
 * own controls at the right end: the pipeline picker, the List and Board
 * switch, "Board options" (a board), "Columns" (a list) and "Export" (both). They
 * used to sit in the app bar. The app bar keeps only Refresh and New.
 *
 * `Board options` holds the board choices in one panel: the stages that
 * hold no deal, and the order of the cards ("Sort cards"). Each choice is a pressed button.
 * CRM-X8b adds the lane for the won and the lost deals, and "Card fields",
 * which opens its own dialog. The Leads board has the panel too, for its cards.
 */

import { useRef, useState, type ReactNode } from "react";

import { ModeSwitch } from "@/components/ModeSwitch";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import ExportMenu from "@/components/ExportMenu";
import ViewChips from "@/components/ViewChips";
import { useViewMode } from "@/components/ViewModeProvider";
import { useDismiss } from "@/hooks/useDismiss";
import type { ExportFormat } from "@/lib/export";
import type { ChipCount } from "@/lib/savedViews/counts";

import type { FieldDef } from "../lib/fields";
import type { BoardShapeControl } from "../lib/useBoardShape";
import type { ViewActions } from "../lib/useViewActions";
import { CARD_SORT_CHOICES, type CardSort } from "../lib/nextActivity";
import type { CrmLayout } from "../lib/urlState";
import CardFieldsDialog from "./CardFieldsDialog";

export type BoardOptions = {
  showEmpty: boolean;
  onToggleEmpty: () => void;
  /** The order of the cards in a lane (CRM-U14). */
  cardSort: CardSort;
  onPickCardSort: (next: CardSort) => void;
};

export type CrmViewBarProps = {
  /** "All deals". */
  allLabel: string;
  actions: ViewActions;
  isAdmin: boolean;
  me?: string | null;
  /** The count of each view chip (CRM-UI-3). */
  counts?: ReadonlyMap<string | null, ChipCount>;
  /** The pipeline picker, when the org has two or more pipelines. */
  picker?: ReactNode;
  /** The List and Board switch, for a list that has a board. */
  layout?: { mode: CrmLayout; label: string; onPick: (next: CrmLayout) => void; map?: boolean; board?: boolean } | null;
  /** The Deals board toggles. */
  board?: BoardOptions | null;
  /** The member's choices for the board on screen (CRM-X8b). A board only. */
  shape?: BoardShapeControl | null;
  /** CRX 4e: offer the conversion strip. Only an org with the funnel gets the choice. */
  strip?: boolean;
  /** The custom fields that a card can show. */
  cardDefs?: FieldDef[] | null;
  /** Open the columns dialog. A list only. */
  onColumns?: (() => void) | null;
  /** Export what is on screen. A list only. */
  onExport?: ((format: ExportFormat) => Promise<void> | void) | null;
  exporting?: boolean;
  /** CRX 6a: open Settings → Import data. Only an admin of an org with the import gets it. */
  onImport?: (() => void) | null;
};

export default function CrmViewBar({
  allLabel,
  actions,
  isAdmin,
  me = null,
  counts,
  picker = null,
  layout = null,
  board = null,
  shape = null,
  strip = false,
  cardDefs = null,
  onColumns = null,
  onExport = null,
  exporting = false,
  onImport = null,
}: CrmViewBarProps) {
  const { isMobile } = useViewMode();
  const size = isMobile ? "icon-sm" : "sm";
  const [optionsOpen, setOptionsOpen] = useState(false);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const root = useRef<HTMLDivElement | null>(null);
  useDismiss(optionsOpen, () => setOptionsOpen(false), root);
  const [choosingCard, setChoosingCard] = useState(false);
  // The Card fields dialog opens from inside the panel, and the panel closes. The
  // dialog gives focus back to this button, which stays on the page.
  const optionsButton = useRef<HTMLElement | null>(null);

  const trailing = (
    <div ref={root} className="flex items-center gap-1">
      {picker}
      {layout ? (
        // The shared control that Projects and My Tasks draw (CRM-Q3).
        <span data-guide="crm.view-switch" className="inline-flex shrink-0">
        <ModeSwitch<CrmLayout>
          // CRX 11d: Map beside the others, for an org on `CRM_MAP_ORGS`. A tab with no
          // board draws List and Map only.
          modes={[
            { id: "list", icon: "List" },
            ...(layout.board === false ? [] : [{ id: "board" as const, icon: "Kanban" }]),
            ...(layout.map ? [{ id: "map" as const, icon: "Map" }] : []),
          ]}
          mode={layout.mode}
          onPick={layout.onPick}
          label={layout.label}
        />
        </span>
      ) : null}
      {board || shape ? (
        <>
          <Button
            variant="ghost"
            size={size}
            icon="SlidersHorizontal"
            aria-haspopup="dialog"
            aria-expanded={optionsOpen}
            selected={optionsOpen}
            aria-label="Board options"
            onClick={(e) => {
              setAnchor(e.currentTarget);
              optionsButton.current = e.currentTarget;
              setOptionsOpen((open) => !open);
            }}
          >
            {isMobile ? null : "Board options"}
          </Button>
          <AnchoredPanel
            anchor={anchor}
            open={optionsOpen}
            align="end"
            className="w-72"
            // Eight rows and a heading. The default of 256 px cut the sort
            // choices off (CRM-X8b). The panel still stops at the window edge.
            maxHeight={360}
            // The panel portals to the end of the page, so Tab skipped it
            // (task 4909). It now takes the focus, and gives it back here.
            containFocus
            panelProps={{ role: "dialog", "aria-label": "Board options" }}
          >
            <div className="flex flex-col p-1">
              {board ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full justify-start"
                  icon={board.showEmpty ? "Eye" : "EyeOff"}
                  selected={board.showEmpty}
                  title={
                    board.showEmpty
                      ? "Hide the stages that hold no deal"
                      : "Show the stages that hold no deal"
                  }
                  onClick={board.onToggleEmpty}
                >
                  Empty stages
                </Button>
              ) : null}
              {shape && strip ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full justify-start"
                  icon="Filter"
                  selected={shape.shape.conversionStrip}
                  aria-pressed={shape.shape.conversionStrip}
                  title="Draw the conversion between the stages above the board"
                  onClick={() => shape.change({ conversionStrip: !shape.shape.conversionStrip })}
                >
                  Conversion strip
                </Button>
              ) : null}
              {shape ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full justify-start"
                  icon="Archive"
                  selected={shape.shape.closedAtEnd}
                  aria-pressed={shape.shape.closedAtEnd}
                  title="Draw the Won and Lost stages apart, at the end of the board"
                  onClick={() => shape.change({ closedAtEnd: !shape.shape.closedAtEnd })}
                >
                  Won and Lost at the end
                </Button>
              ) : null}
              {shape ? (
                <Button
                  variant="ghost"
                  size="sm"
                  className="w-full justify-start"
                  icon="LayoutList"
                  title="Choose what each card shows"
                  onClick={() => {
                    setOptionsOpen(false);
                    setChoosingCard(true);
                  }}
                >
                  Card fields
                </Button>
              ) : null}
              {board ? (
                <div
                  role="group"
                  aria-label="Sort cards"
                  className="mt-1 flex flex-col border-t border-border pt-1"
                >
                  <span className="px-2 py-1 text-xs text-muted">Sort cards</span>
                  {CARD_SORT_CHOICES.map((choice) => (
                    <Button
                      key={choice.value}
                      variant="ghost"
                      size="sm"
                      className="w-full justify-start"
                      selected={board.cardSort === choice.value}
                      aria-pressed={board.cardSort === choice.value}
                      title={choice.hint}
                      onClick={() => board.onPickCardSort(choice.value)}
                    >
                      {choice.label}
                    </Button>
                  ))}
                </div>
              ) : null}
            </div>
          </AnchoredPanel>
        </>
      ) : null}
      {onColumns ? (
        <Button
          variant="ghost"
          size={size}
          icon="Columns3"
          aria-label="Columns"
          title="Choose the columns"
          onClick={onColumns}
        >
          {isMobile ? null : "Columns"}
        </Button>
      ) : null}
      {onImport ? (
        <Button
          variant="ghost"
          size={size}
          icon="Upload"
          data-guide="crm.import"
          aria-label="Import"
          title="Import a CSV or an Excel file"
          onClick={onImport}
        >
          {isMobile ? null : "Import"}
        </Button>
      ) : null}
      {onExport ? (
        // WS-26i-export, task 4139 — the records of the filter on screen, as
        // Excel or CSV. The server reads every matching record, not a page,
        // so the board offers it too: the file is the filter, not the lanes.
        <ExportMenu
          onExport={onExport}
          busy={exporting}
          size={size}
          showLabel={!isMobile}
          what="the records of these filters"
        />
      ) : null}
      {choosingCard && shape ? (
        <CardFieldsDialog
          control={shape}
          defs={cardDefs}
          returnFocusTo={optionsButton}
          onClose={() => setChoosingCard(false)}
        />
      ) : null}
    </div>
  );

  return (
    <ViewChips
      allLabel={allLabel}
      views={actions.views}
      activeId={actions.active?.id ?? null}
      dirty={actions.dirty}
      isAdmin={isAdmin}
      me={me}
      busy={actions.busy}
      onSelect={actions.select}
      onSave={actions.save}
      onUpdate={actions.update}
      onReset={actions.reset}
      onRename={actions.rename}
      onShare={actions.toggleShare}
      onDelete={actions.remove}
      guideSave
      deleteCopy={actions.deleteCopy}
      trailing={trailing}
      counts={counts}
    />
  );
}
