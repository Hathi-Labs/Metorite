"use client";

/**
 * The CRM filter row — row 2 of the two-row toolbar (WS-53 CRM-U8).
 *
 * Row 1 says WHICH view (`ViewChips`). This row says WHAT is filtered:
 *
 *   Search · Stage · Owner · one chip for each filter in force · + Filter ·
 *   Clear · "23 deals"
 *
 * The search box is for a list and the deals board (CRM-X1). The Stage control is a list only,
 * because the lanes of a board are the stages. A chip reopens the editor of
 * its field and has a remove button. "+ Filter" opens one panel that lists
 * every field the member can filter by, in groups, with a search box.
 * Picking a field opens its editor in the same panel. The editors are the
 * controls of the old second row: a checkbox list for a picklist, two days
 * and four presets for a range, a text box for one number or one day
 * (`EqualsFilter`).
 *
 * CRM-UI-1: when the layout says `words_on`, the editor of a custom field
 * starts with a "Match" control: contains, starts with, is not, is empty,
 * at least, at most, between, and the choices of before. `WordFilter` draws
 * it, and `lib/filterWords.ts` holds its rules. With no `words_on`, each
 * editor is the editor of before.
 *
 * On a phone the row is Search and one "Filters (n)" button. The button
 * opens a sheet with the same Stage, Owner, chips and field list.
 *
 * The choices live in `lib/filterBar.ts` and `lib/filterFields.ts`. This file
 * is markup and local state only. It adds no second look: the house `Button`,
 * `SelectButton` and `Input`, and the `AnchoredPanel` surface.
 */

import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import AnchoredPanel from "@/components/ui/AnchoredPanel";
import Button from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import SelectButton, { OFF_DEFAULT } from "@/components/ui/SelectButton";
import { useViewMode } from "@/components/ViewModeProvider";
import { useDismiss } from "@/hooks/useDismiss";
import { filterWord } from "@/lib/shell/registry";

import type { FieldDef } from "../lib/fields";
import {
  ANY,
  DATE_PRESETS,
  SOURCE_OPTIONS,
  applyDatePreset,
  booleanFilterOptions,
  customFilters,
  datePresetRange,
  dateFilterValue,
  numberFilterValue,
  optionsOf,
  ownerOptions,
  pickInOptionOrder,
  picklistDefs,
  searchBoxStart,
  searchBoxSync,
  searchBoxWrote,
  searchChanges,
  searchCommitter,
  setCustom,
  setRange,
  wordInputValue,
  type CrmOwner,
  type CustomFilter,
  type WordInputKind,
} from "../lib/filterBar";
import {
  MAX_CUSTOM_WORDS,
  MAX_WORD_VALUE,
  clearField,
  fieldWords,
  opOf,
  putWord,
  withoutWords,
  wordHint,
  wordOps,
  wordRoom,
  type CoreWord,
  type WordKind,
  type WordOp,
} from "../lib/filterWords";
import {
  activeFilterChips,
  anyFilter,
  fieldFillText,
  filterFields,
  filtersButtonLabel,
  filtersInForce,
  groupFields,
  removeFilter,
  removedNote,
  stageOptions,
  type FilterField,
} from "../lib/filterFields";
import type { Chip } from "../lib/filters";
import { clearFilters } from "../lib/savedViews";
import type { EntitySlug } from "../lib/types";
import type { CrmView } from "../lib/urlState";
import { useFieldLayout } from "../lib/useCrmMode";
import { viewLabel, type SourceLabels } from "../lib/views";

export type FilterBarProps = {
  /** The list's entity. `null` for a generic module list (its `fieldDefs` give the filters). */
  entity: EntitySlug | null;
  /**
   * The source's names of the core entities (CRM-Q17a-2 item 7). The search
   * box names the list as the rail does, so "Existing Sites" searches as
   * "Filter existing sites", never as "contacts".
   */
  labels?: SourceLabels | null;
  /** The name of the list for the search box and the count, when `entity` is null. */
  noun?: string;
  view: CrmView;
  onChange: (next: CrmView) => void;
  /**
   * The owners of `GET /crm/owners` (CRM-X1): each active member, and each
   * record owner who is not a member. `null` while unread or on a failure.
   */
  owners?: ReadonlyArray<CrmOwner> | null;
  /** Draw the Owner control. */
  showOwner?: boolean;
  /**
   * Draw the search box (CRM-X1). A list and the deals board take `?q=`. The
   * leads board reads by status and takes none, so it draws no box.
   */
  search?: boolean;
  /** The stage chips of the list (`chipsFor`). With none, no Stage control. */
  stages?: ReadonlyArray<Chip>;
  fieldDefs: FieldDef[] | null;
  /** Mirror mode: a synced record keeps no created date, so the range is hidden. */
  mirror?: boolean;
  /** Filters dropped before the request, by name. */
  removed?: string[];
  /** The custom filters could not be checked, so the list was not read. */
  unchecked?: boolean;
  /**
   * Why "Update view" is off for the saved view in effect, or null
   * (CRM-UI-1, verify round 1 P2-2). It shows beside the other notes.
   */
  viewNote?: string | null;
  /** The records the list holds under the filters. Omit it on a board. */
  count?: number | null;
};

export default function FilterBar({
  entity,
  labels = null,
  noun,
  view,
  onChange,
  owners = null,
  showOwner = true,
  search = false,
  stages = [],
  fieldDefs,
  mirror = false,
  removed = [],
  unchecked = false,
  viewNote = null,
  count = null,
}: FilterBarProps) {
  const { isMobile } = useViewMode();
  // CRM-C4b: with the studio on, the bar reads the layout and offers more
  // types. With it off, it offers the picklists of today.
  const { layout } = useFieldLayout(entity);
  // CRM-UI-1: the layout says whether the core list takes the filter words.
  // A module list has no layout, so it never offers a word.
  const words = entity !== null && layout?.words_on === true;
  // A module list (CRM-U9) has no layout. Its field definitions come with the
  // list, and its filters are the studio ones: picklist, checkbox, number, date.
  const custom: CustomFilter[] = !entity
    ? customFilters(fieldDefs, true)
    : layout?.studio === true
      ? customFilters(layout.fields, true, words)
      : picklistDefs(fieldDefs).map((def) => ({ def, kind: "options" }));
  const fields = filterFields(entity, custom, entity === null ? true : mirror);
  // The page gives the view that the list sends (`pruneFilters`), so a chip
  // shows only a filter that the rows obey. A word or a pick that the page
  // dropped makes no chip, and the note names it (verify round 1, P1-2). A
  // word that the page could not check stays as a chip while the list is
  // not read (`unchecked`), so the member can remove it.
  const chips = activeFilterChips(view, fields);
  const listNoun = entity ? viewLabel(entity, labels) : (noun ?? "records");
  const stageName = entity === "leads" ? "Status" : "Stage";
  const stageChoices = stageOptions(stages, stageName);
  const showStage = stageChoices.length > 0;

  // The panel: where it hangs, and what it shows. `list` is the field list.
  const [panel, setPanel] = useState<{
    anchor: HTMLElement;
    step: string;
  } | null>(null);
  const [sheet, setSheet] = useState(false);
  const [sheetStep, setSheetStep] = useState("list");
  const root = useRef<HTMLDivElement | null>(null);
  useDismiss(panel !== null, () => setPanel(null), root);

  const stage = showStage ? (
    <SelectButton
      label={stageName}
      widthClass="w-36"
      className={view.statusId ? OFF_DEFAULT : ""}
      value={view.statusId ?? ANY}
      defaultValue={ANY}
      onChange={(next) => onChange({ ...view, statusId: next || null })}
      options={stageChoices}
    />
  ) : null;

  const owner = showOwner ? (
    <SelectButton
      label="Owner"
      widthClass="w-40"
      className={view.owner ? OFF_DEFAULT : ""}
      value={view.owner ?? ANY}
      defaultValue={ANY}
      onChange={(next) => onChange({ ...view, owner: next || null })}
      options={ownerOptions(owners, view.owner)}
    />
  ) : null;

  const searchBox = search ? (
    <SearchBox
      label={listNoun.toLowerCase()}
      value={view.q}
      onCommit={(q) => {
        if (searchChanges(q, view.q)) onChange({ ...view, q });
      }}
    />
  ) : null;

  const notes = (
    <>
      {removed.length > 0 ? (
        <p role="status" className="mt-1 text-[11px] text-muted-foreground">
          {removedNote(removed, words)}
        </p>
      ) : null}
      {viewNote ? (
        <p role="status" className="mt-1 text-[11px] text-muted-foreground">
          {viewNote}
        </p>
      ) : null}
      {unchecked ? (
        <p role="status" className="mt-1 text-[11px] text-destructive">
          Could not check the custom filters. Reload to try again.
        </p>
      ) : null}
    </>
  );

  const countText =
    count !== null && count !== undefined ? (
      <span
        className="ml-auto shrink-0 text-xs text-muted-foreground"
        data-testid="crm-count"
      >
        {count.toLocaleString("en-US")} {listNoun.toLowerCase()}
      </span>
    ) : null;

  // ── The phone: Search and one "Filters (n)" button ────────────────────────
  if (isMobile) {
    return (
      <div
        className="shrink-0 border-b border-border px-3 py-2"
        data-testid="crm-filter-bar"
      >
        <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1 [&_input]:w-full">{searchBox}</div>
          {fields.length > 0 || showStage ? (
            <Button
              variant="ghost"
              size="sm"
              icon="SlidersHorizontal"
              selected={filtersInForce(view, chips) > 0}
              onClick={() => {
                setSheetStep("list");
                setSheet(true);
              }}
            >
              {filtersButtonLabel(filtersInForce(view, chips))}
            </Button>
          ) : null}
        </div>
        {notes}
        <Modal
          open={sheet}
          onClose={() => setSheet(false)}
          title="Filters"
          icon="SlidersHorizontal"
          placement="sheet"
        >
          <div className="flex flex-col gap-3 overflow-y-auto p-3">
            <div className="flex flex-wrap items-center gap-2">
              {stage}
              {owner}
            </div>
            <div className="flex flex-wrap items-center gap-1">
              <ChipRow
                chips={chips}
                onOpen={(id) => setSheetStep(id)}
                onRemove={(id) => onChange(removeFilter(view, id))}
              />
            </div>
            <FieldPanel
              fields={fields}
              step={sheetStep}
              setStep={setSheetStep}
              view={view}
              words={words}
              onChange={onChange}
              onDone={() => setSheetStep("list")}
            />
            {anyFilter(view) ? (
              <Button
                variant="ghost"
                size="sm"
                icon="X"
                onClick={() => onChange(clearFilters(view))}
              >
                Clear
              </Button>
            ) : null}
          </div>
        </Modal>
      </div>
    );
  }

  // ── The desktop row ───────────────────────────────────────────────────────
  return (
    <div
      className="shrink-0 border-b border-border px-3 py-2 sm:px-4"
      data-testid="crm-filter-bar"
    >
      <div ref={root} className="flex flex-wrap items-center gap-2">
        {searchBox}
        {stage}
        {owner}
        <ChipRow
          chips={chips}
          onOpen={(id, el) => setPanel({ anchor: el, step: id })}
          onRemove={(id) => {
            setPanel(null);
            onChange(removeFilter(view, id));
          }}
        />
        {fields.length > 0 ? (
          <Button
            variant="ghost"
            size="sm"
            icon="Plus"
            aria-haspopup="dialog"
            aria-expanded={panel?.step === "list"}
            onClick={(e) => {
              const el = e.currentTarget;
              setPanel((p) =>
                p?.step === "list" ? null : { anchor: el, step: "list" },
              );
            }}
          >
            Filter
          </Button>
        ) : null}
        {anyFilter(view) ? (
          <Button
            variant="ghost"
            size="sm"
            icon="X"
            onClick={() => onChange(clearFilters(view))}
          >
            Clear
          </Button>
        ) : null}
        {countText}
        <AnchoredPanel
          anchor={panel?.anchor ?? null}
          open={panel !== null}
          maxHeight={360}
          align="end"
          className="w-72"
          panelProps={{ role: "dialog", "aria-label": "Filter" }}
        >
          {panel ? (
            <FieldPanel
              fields={fields}
              step={panel.step}
              setStep={(step) => setPanel((p) => (p ? { ...p, step } : p))}
              view={view}
              words={words}
              onChange={onChange}
              onDone={() => setPanel(null)}
            />
          ) : null}
        </AnchoredPanel>
      </div>
      {notes}
    </div>
  );
}

/** The chips of the filters in force. A chip reopens its editor. The cross removes it. */
function ChipRow({
  chips,
  onOpen,
  onRemove,
}: {
  chips: ReadonlyArray<{ id: string; label: string; open?: string }>;
  onOpen: (id: string, el: HTMLElement) => void;
  onRemove: (id: string) => void;
}) {
  return (
    <>
      {chips.map((chip) => (
        <span
          key={chip.id}
          className="inline-flex items-center rounded-md bg-secondary"
          data-testid="crm-filter-chip"
        >
          <Button
            variant="ghost"
            size="sm"
            title="Change this filter"
            onClick={(e) => onOpen(chip.open ?? chip.id, e.currentTarget)}
          >
            {chip.label}
          </Button>
          <Button
            variant="ghost"
            size="icon-xs"
            icon="X"
            aria-label={`Remove ${chip.label}`}
            onClick={() => onRemove(chip.id)}
          />
        </span>
      ))}
    </>
  );
}

/**
 * What the "+ Filter" panel shows. Step `list` is the field list. Any other
 * step is the id of a field, and shows its editor.
 */
function FieldPanel({
  fields,
  step,
  setStep,
  view,
  words: wordsOn = false,
  onChange,
  onDone,
}: {
  fields: FilterField[];
  step: string;
  setStep: (step: string) => void;
  view: CrmView;
  /** CRM-UI-1: the layout says `words_on`. */
  words?: boolean;
  onChange: (next: CrmView) => void;
  onDone: () => void;
}) {
  const [words, setWords] = useState("");
  const field =
    step === "list" ? null : (fields.find((f) => f.id === step) ?? null);

  if (!field) {
    const groups = groupFields(fields, words);
    return (
      <div className="flex flex-col gap-1 p-2">
        <Input
          autoFocus
          icon="Search"
          inputSize="sm"
          value={words}
          onChange={(e) => setWords(e.target.value)}
          placeholder="Find a field…"
          aria-label="Find a field"
        />
        {groups.length === 0 ? (
          <p className="px-2 py-3 text-xs text-muted-foreground">
            No field matches.
          </p>
        ) : null}
        {groups.map(({ group, items }) => (
          <div
            key={group}
            role="group"
            aria-label={group}
            className="flex flex-col"
          >
            <p className="px-2 pb-0.5 pt-2 text-[11px] font-medium uppercase text-muted-foreground">
              {group}
            </p>
            {items.map((item) => {
              const fill = fieldFillText(item);
              return (
                <Button
                  key={item.id}
                  variant="ghost"
                  size="sm"
                  // `layout`, not `className`: `justify-center` and
                  // `justify-between` tie on specificity (DESIGN_SYSTEM §3).
                  layout="flex w-full items-center justify-between text-left"
                  onClick={() => {
                    if (item.kind === "converted") {
                      onChange({
                        ...view,
                        includeConverted: !view.includeConverted,
                      });
                      onDone();
                    } else {
                      setStep(item.id);
                    }
                  }}
                >
                  <span className="truncate">{item.label}</span>
                  {fill ? (
                    <span className="text-[11px] text-muted-foreground">
                      {fill}
                    </span>
                  ) : null}
                </Button>
              );
            })}
          </div>
        ))}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 p-2">
      <div className="flex items-center gap-1">
        <Button
          variant="ghost"
          size="icon-xs"
          icon="ArrowLeft"
          aria-label="Back to the field list"
          onClick={() => setStep("list")}
        />
        <p className="text-xs font-medium text-foreground">{field.label}</p>
      </div>
      <FieldEditor
        // A new field starts its editor again, with the operator of the view.
        key={field.id}
        field={field}
        view={view}
        words={wordsOn}
        onChange={onChange}
        onDone={onDone}
      />
    </div>
  );
}

/** One field's control. A choice closes the panel. A range and a number stay open. */
function FieldEditor({
  field,
  view,
  words = false,
  onChange,
  onDone,
}: {
  field: FilterField;
  view: CrmView;
  words?: boolean;
  onChange: (next: CrmView) => void;
  onDone: () => void;
}) {
  if (field.kind === "range" && field.range) {
    const { range } = field;
    return (
      <div
        className="flex flex-col gap-2"
        role="group"
        aria-label={`${range.label} dates`}
      >
        {/* A preset fills fixed days. A saved view keeps them (CRM-UI-1a). */}
        <div className="flex flex-wrap gap-1" role="group" aria-label={`${range.label} presets`}>
          {DATE_PRESETS.map((preset) => (
            <Button
              key={preset.id}
              variant="secondary"
              size="sm"
              onClick={() =>
                onChange(applyDatePreset(view, range.from, range.to, preset.id))
              }
            >
              {preset.label}
            </Button>
          ))}
        </div>
        <label className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          From
          <Input
            type="date"
            inputSize="sm"
            aria-label={`${range.label} from`}
            value={view.ranges[range.from] ?? ""}
            onChange={(e) =>
              onChange(setRange(view, range.from, e.target.value))
            }
          />
        </label>
        <label className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          To
          <Input
            type="date"
            inputSize="sm"
            aria-label={`${range.label} to`}
            value={view.ranges[range.to] ?? ""}
            onChange={(e) => onChange(setRange(view, range.to, e.target.value))}
          />
        </label>
        {/* The gateway reads a day in the CRM zone, not the member's (task 4638). */}
        <p className="text-xs text-muted-foreground">
          Days count in the CRM&apos;s time zone.
        </p>
        <Button size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    );
  }
  if (field.kind === "source") {
    return (
      <Choices
        label="Source"
        value={view.source ?? ANY}
        options={[{ value: ANY, label: "Any source" }, ...SOURCE_OPTIONS]}
        onPick={(next) => {
          onChange({ ...view, source: next || null });
          onDone();
        }}
      />
    );
  }
  const def = field.def;
  if (!def) return null;
  const chosen = view.custom[def.key] ?? [];
  // CRM-UI-1: a custom field with the words draws the word editor.
  if (words && field.kind === "boolean") {
    return <BooleanWords def={def} view={view} onChange={onChange} onDone={onDone} />;
  }
  if (words && field.kind !== "range" && field.kind !== "converted") {
    return (
      <WordFilter
        def={def}
        kind={field.kind as WordKind}
        view={view}
        onChange={onChange}
        onDone={onDone}
      />
    );
  }
  if (field.kind === "boolean") {
    return (
      <Choices
        label={def.label}
        value={chosen[0] ?? ANY}
        options={booleanFilterOptions(def)}
        onPick={(next) => {
          onChange(setCustom(view, def.key, next));
          onDone();
        }}
      />
    );
  }
  if (field.kind === "number" || field.kind === "date") {
    return (
      <>
        <EqualsFilter
          def={def}
          kind={field.kind}
          value={chosen[0] ?? ANY}
          onCommit={(next) => onChange(setCustom(view, def.key, next))}
        />
        <Button size="sm" onClick={onDone}>
          Done
        </Button>
      </>
    );
  }
  const options = optionsOf(def);
  return (
    <>
      <PickMany
        label={def.label}
        chosen={chosen}
        options={[
          ...options,
          // A saved view can name an option that the field no longer lists.
          ...chosen
            .filter((c) => !options.some((o) => o.value === c))
            .map((c) => ({ value: c, label: c })),
        ]}
        onToggle={(next) =>
          onChange(
            pickInOptionOrder(view, def.key, next, options.map((o) => o.value)),
          )
        }
      />
      <div className="flex items-center justify-between gap-2">
        {chosen.length > 0 ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onChange(setCustom(view, def.key, ANY))}
          >
            Clear
          </Button>
        ) : (
          <span />
        )}
        <Button size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </>
  );
}

/**
 * The options of a picklist filter, one house `Checkbox` each (CRM-UI-1a).
 * A record that holds any ticked option is found.
 *
 * ⚠️ The values travel joined by commas, so an option with a comma cannot
 * be one of several. Its box is off, and the row says why in muted text. A
 * ticked comma value (an old saved view) keeps its box on, so the member can
 * untick it (task 4638).
 */
function PickMany({
  label,
  chosen,
  options,
  onToggle,
}: {
  label: string;
  chosen: readonly string[];
  options: ReadonlyArray<{ value: string; label: string }>;
  onToggle: (value: string) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex max-h-60 flex-col overflow-y-auto"
    >
      {options.map((option) => {
        const comma = option.value.includes(",");
        const ticked = chosen.includes(option.value);
        const off = comma && !ticked;
        return (
          <label
            key={option.value}
            className={`flex items-start gap-2 rounded-md px-2.5 py-1.5 text-xs text-foreground ${
              off ? "" : "cursor-pointer hover:bg-muted"
            }`}
          >
            <Checkbox
              size="sm"
              checked={ticked}
              disabled={comma && !ticked}
              onChange={() => onToggle(option.value)}
            />
            <span className="flex min-w-0 flex-col">
              <span className={`truncate ${off ? "text-muted-foreground" : ""}`}>
                {option.label}
              </span>
              {comma ? (
                <span className="text-muted-foreground">
                  A value with a comma cannot be a filter.
                </span>
              ) : null}
            </span>
          </label>
        );
      })}
    </div>
  );
}

/** A short list of choices, one `Button` each. The chosen one wears the selected look. */
function Choices({
  label,
  value,
  options,
  onPick,
}: {
  label: string;
  value: string;
  options: ReadonlyArray<{
    value: string;
    label: string;
    description?: string;
  }>;
  onPick: (value: string) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex max-h-60 flex-col overflow-y-auto"
    >
      {options.map((option) => (
        <Button
          key={option.value || "__any"}
          variant="ghost"
          size="sm"
          className="w-full justify-start"
          selected={option.value === value}
          title={option.description}
          onClick={() => onPick(option.value)}
        >
          <span className="truncate">{option.label}</span>
          {option.value === value ? <Icon name="Check" size={12} /> : null}
        </Button>
      ))}
    </div>
  );
}

/** The values of the boolean choices that write a word, not a pick. */
const EMPTY_CHOICE = "__empty";
const FILLED_CHOICE = "__filled";

/**
 * A checkbox field with the words (CRM-UI-1): Yes and No as before, and
 * "Is empty" and "Is not empty", which send `.empty`.
 */
function BooleanWords({
  def,
  view,
  onChange,
  onDone,
}: {
  def: FieldDef;
  view: CrmView;
  onChange: (next: CrmView) => void;
  onDone: () => void;
}) {
  const empty = fieldWords(view, def.key)[".empty"];
  const value =
    empty === "true" ? EMPTY_CHOICE : empty === "false" ? FILLED_CHOICE : (view.custom[def.key]?.[0] ?? ANY);
  // At 20 words, "Is empty" has no room. It is not offered, and a note says why.
  const room = wordRoom(view, def.key, ".empty");
  return (
    <>
      <Choices
        label={def.label}
        value={value}
        options={[
          ...booleanFilterOptions(def),
          ...(room
            ? [
                { value: EMPTY_CHOICE, label: "Is empty" },
                { value: FILLED_CHOICE, label: "Is not empty" },
              ]
            : []),
        ]}
        onPick={(next) => {
          if (next === EMPTY_CHOICE || next === FILLED_CHOICE) {
            onChange(putWord(view, def.key, ".empty", next === EMPTY_CHOICE ? "true" : "false"));
          } else {
            onChange(setCustom(withoutWords(view, def.key), def.key, next));
          }
          onDone();
        }}
      />
      {room ? null : <WordsFullNote />}
    </>
  );
}

/** The note of a view that holds the most words (verify round 1, P3). */
function WordsFullNote() {
  return (
    <p role="status" className="text-xs text-muted-foreground">
      A view holds at most {MAX_CUSTOM_WORDS} filter words. Remove one to add another.
    </p>
  );
}

/** The word of each operator that writes one word. */
const OP_WORD: Partial<Record<WordOp, CoreWord>> = {
  has: ".has",
  starts: ".starts",
  not: ".not",
  from: ".from",
  to: ".to",
};

/** What a member types for a kind: a day, a number, or a text. */
function inputKindOf(kind: WordKind): WordInputKind {
  if (kind === "date" || kind === "datetime") return "date";
  return kind === "number" ? "number" : "text";
}

/**
 * The editor of a custom field with the words (CRM-UI-1). A "Match" control
 * picks the operator, and the controls under it take the value. "is one of"
 * and "equals" write the picks of before. Each other operator writes one or
 * two words. A change of operator clears the filter of the field first, so
 * two operators never hold one field.
 */
function WordFilter({
  def,
  kind,
  view,
  onChange,
  onDone,
}: {
  def: FieldDef;
  kind: WordKind;
  view: CrmView;
  onChange: (next: CrmView) => void;
  onDone: () => void;
}) {
  const ops = wordOps(kind);
  const [op, setOp] = useState<WordOp>(() => {
    const held = opOf(view, def.key, kind);
    return ops.some((o) => o.value === held) ? held : ops[0].value;
  });
  const words = fieldWords(view, def.key);
  const chosen = view.custom[def.key] ?? [];
  const any = chosen.length > 0 || Object.keys(words).length > 0;
  const input = inputKindOf(kind);
  const dated = kind === "date" || kind === "datetime";
  // At 20 words a box that would add a word is off, so it keeps no text that
  // the view did not take, and a note says why (verify round 1, P3).
  const [refused, setRefused] = useState(false);
  const roomFor = (word: CoreWord, keep: readonly CoreWord[] = []) =>
    wordRoom(view, def.key, word, keep);

  const pick = (next: string) => {
    const chosenOp = next as WordOp;
    if (chosenOp === op) return;
    const bare = clearField(view, def.key);
    if (chosenOp === "empty" || chosenOp === "filled") {
      const put = putWord(bare, def.key, ".empty", chosenOp === "empty" ? "true" : "false");
      if (put === bare) {
        // No room: the control keeps the operator that the view holds.
        setRefused(true);
        return;
      }
      setRefused(false);
      setOp(chosenOp);
      onChange(put);
      return;
    }
    setRefused(false);
    setOp(chosenOp);
    if (bare !== view) onChange(bare);
  };

  const opWords: CoreWord[] =
    op === "between" ? [".from", ".to"] : OP_WORD[op] ? [OP_WORD[op] as CoreWord] : [];
  const noRoom =
    refused ||
    opWords.some((w) => !roomFor(w, op === "between" ? (w === ".from" ? [".to"] : [".from"]) : []));

  const options = optionsOf(def);
  let body: React.ReactNode = null;
  if (op === "in") {
    body = (
      <PickMany
        label={def.label}
        chosen={chosen}
        options={[
          ...options,
          ...chosen
            .filter((c) => !options.some((o) => o.value === c))
            .map((c) => ({ value: c, label: c })),
        ]}
        onToggle={(next) =>
          onChange(
            pickInOptionOrder(
              withoutWords(view, def.key),
              def.key,
              next,
              options.map((o) => o.value),
            ),
          )
        }
      />
    );
  } else if (op === "eq") {
    body = (
      <EqualsFilter
        def={def}
        kind={kind === "number" ? "number" : "date"}
        value={chosen[0] ?? ANY}
        onCommit={(next) => onChange(setCustom(withoutWords(view, def.key), def.key, next))}
      />
    );
  } else if (op === "not" && kind === "options" && !roomFor(".not")) {
    body = null;
  } else if (op === "not" && kind === "options") {
    body = (
      <Choices
        label={`${def.label} is not`}
        value={words[".not"] ?? ANY}
        options={[{ value: ANY, label: "Choose a value" }, ...options]}
        onPick={(next) => onChange(putWord(view, def.key, ".not", next))}
      />
    );
  } else if (op === "between") {
    body = (
      <div className="flex flex-col gap-2" role="group" aria-label={`${def.label} between`}>
        {dated ? (
          <div className="flex flex-wrap gap-1" role="group" aria-label={`${def.label} presets`}>
            {DATE_PRESETS.map((preset) => (
              <Button
                key={preset.id}
                variant="secondary"
                size="sm"
                onClick={() => {
                  const range = datePresetRange(preset.id);
                  const from = putWord(view, def.key, ".from", range.from, [".to"]);
                  onChange(putWord(from, def.key, ".to", range.to, [".from"]));
                }}
              >
                {preset.label}
              </Button>
            ))}
          </div>
        ) : null}
        {([".from", ".to"] as const).map((word) => (
          <WordInput
            key={word}
            def={def}
            kind={input}
            label={word === ".from" ? (dated ? "From" : "At least") : dated ? "To" : "At most"}
            value={words[word] ?? ANY}
            disabled={!roomFor(word, word === ".from" ? [".to"] : [".from"])}
            onCommit={(next) =>
              onChange(putWord(view, def.key, word, next, word === ".from" ? [".to"] : [".from"]))
            }
          />
        ))}
        {dated ? null : (
          <p className="text-xs text-muted-foreground">Both ends count.</p>
        )}
      </div>
    );
  } else {
    const word = OP_WORD[op];
    body = word ? (
      <WordInput
        def={def}
        kind={op === "has" || op === "starts" ? "text" : input}
        label={ops.find((o) => o.value === op)?.label ?? op}
        value={words[word] ?? ANY}
        disabled={!roomFor(word)}
        onCommit={(next) => onChange(putWord(view, def.key, word, next))}
      />
    ) : null;
  }

  return (
    <div className="flex flex-col gap-2">
      <SelectButton
        label={`${def.label} match`}
        prefix="Match"
        widthClass="w-full"
        value={op}
        defaultValue={ops[0].value}
        options={ops}
        onChange={pick}
      />
      {body}
      {dated && op !== "empty" && op !== "filled" ? (
        <p className="text-xs text-muted-foreground">
          Days count in the CRM&apos;s time zone.
        </p>
      ) : null}
      {noRoom ? <WordsFullNote /> : null}
      <div className="flex items-center justify-between gap-2">
        {any ? (
          <Button variant="ghost" size="sm" onClick={() => onChange(clearField(view, def.key))}>
            Clear
          </Button>
        ) : (
          <span />
        )}
        <Button size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

/**
 * The value box of one word (CRM-UI-1). The text is local while the member
 * types. It writes the view on Enter and when the box loses the focus, and
 * only a good value. A day writes at once. A text that does not fit marks
 * the box invalid, and the view stays. An empty box removes the word.
 */
function WordInput({
  def,
  kind,
  label,
  value,
  disabled = false,
  onCommit,
}: {
  def: FieldDef;
  kind: WordInputKind;
  label: string;
  value: string;
  /** The view has no room for the word: the box is off and keeps no text. */
  disabled?: boolean;
  onCommit: (next: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    setDraft(value);
  }
  const parsed = wordInputValue(def, kind, draft);
  const commit = (next: string | null) => {
    if (next !== null && next !== value) onCommit(next);
  };
  const hintId = `word-hint-${def.key}-${label.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className="flex flex-col gap-1">
      <label className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="shrink-0">{label}</span>
        <Input
          inputSize="sm"
          className="w-full"
          disabled={disabled}
          aria-label={`${def.label} ${label.toLowerCase()}`}
          aria-invalid={parsed === null || undefined}
          aria-describedby={parsed === null ? hintId : undefined}
          {...(kind === "date"
            ? { type: "date" }
            : { inputMode: "text" as const, maxLength: MAX_WORD_VALUE })}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            if (kind === "date") commit(wordInputValue(def, kind, e.target.value));
          }}
          onBlur={() => commit(parsed)}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit(parsed);
          }}
        />
      </label>
      {parsed === null ? (
        // A bad value says what to type (verify round 1, P3).
        <p id={hintId} role="status" className="text-xs text-destructive">
          {wordHint(kind)}
        </p>
      ) : null}
    </div>
  );
}

/**
 * The filter "equal to one number" or "on one day" of a custom field
 * (CRM-C4b). The text is local while the member types. It writes the view on
 * Enter and when the input loses the focus, and only a good value. A text
 * that is not a number or a day marks the input invalid, and the view stays.
 */
function EqualsFilter({
  def,
  kind,
  value,
  onCommit,
}: {
  def: FieldDef;
  kind: "number" | "date";
  value: string;
  onCommit: (next: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    setDraft(value);
  }
  const parsed =
    kind === "number" ? numberFilterValue(def, draft) : dateFilterValue(draft);
  const commit = (next: string | null) => {
    if (next !== null && next !== value) onCommit(next);
  };
  return (
    <div
      className="flex items-center gap-1"
      role="group"
      aria-label={`${def.label} filter`}
    >
      <Input
        inputSize="sm"
        className="w-full"
        aria-label={
          kind === "number" ? `${def.label} equals` : `${def.label} on`
        }
        aria-invalid={parsed === null || undefined}
        {...(kind === "number"
          ? { inputMode: "text" as const, placeholder: "=" }
          : { type: "date" })}
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
          // A date input gives a whole day or nothing, so it writes at once.
          if (kind === "date") commit(dateFilterValue(e.target.value));
        }}
        onBlur={() => commit(parsed)}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit(parsed);
        }}
      />
    </div>
  );
}

/**
 * The list's search box (CRM-X1). It writes `?q=` once, 300 ms after the last
 * key, through the page's `go`, so each search is one history entry and Back
 * gives the last query back.
 *
 * The text is local while the member types. The rules of when a `?q=` from
 * the URL replaces it are pure, in `lib/filterBar.ts` (`searchBoxSync`), so
 * the vitest setup tests them.
 *
 * `data-page-filter` lets the shell reach it: `/` focuses it, and "Show all in
 * …" fills it (`src/lib/shell/pageFilter.ts`).
 *
 * The list of a generic Zoho module uses it too (CRM-Q6b, `ModuleList.tsx`),
 * so the CRM has one search box.
 */
export function SearchBox({
  label,
  value,
  onCommit,
}: {
  label: string;
  value: string;
  onCommit: (q: string) => void;
}) {
  const [state, setState] = useState(() => searchBoxStart(value));
  const synced = searchBoxSync(state, value);
  if (synced !== state) setState(synced);
  const commit = useRef(onCommit);
  useEffect(() => {
    commit.current = onCommit;
  });
  // Made on the first key, in the handler, so no render reads a ref.
  const box = useRef<ReturnType<typeof searchCommitter> | null>(null);
  useEffect(() => {
    const timer = box;
    return () => timer.current?.cancel();
  }, []);
  return (
    <Input
      icon="Search"
      inputSize="sm"
      className="w-56"
      value={synced.draft}
      onChange={(e) => {
        const text = e.target.value;
        setState((s) => ({ ...s, draft: text }));
        box.current ??= searchCommitter((q) => {
          setState((s) => searchBoxWrote(s, q));
          commit.current(q);
        });
        box.current.type(e.target.value);
      }}
      placeholder={`${filterWord()} ${label}…`}
      aria-label={`${filterWord()} ${label}`}
      data-page-filter={label}
      data-guide="crm.search"
    />
  );
}
