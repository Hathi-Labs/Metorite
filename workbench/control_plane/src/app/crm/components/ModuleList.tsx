"use client";

/**
 * The list of one generic Zoho module (WS-53 CRM-Q6b, `crm_platform.md`
 * section 18.7). Products, Quotes and each custom module that the mirror
 * holds.
 *
 * It is the shared list, not a second one: `RecordList` draws the rows, with
 * the columns of `MODULE_COLUMNS`, the Columns control of `fields.ts` and the
 * "Load more" of CRM-X1. The CRM-X1 search box sits above it and writes
 * `?q=`. Read only, in every mode: the sync is the only writer.
 *
 * The rows of a module are not in the CRM store, so the paging state lives
 * here. It keeps the rules of the store's `loadList` and `loadMore` (CRM-X1):
 * page 1 on a new view, `appendPage` for the next page, a short page ends the
 * list, and an answer for an older view is dropped.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { recountAfterListRead, type ChipCount } from "@/lib/savedViews/counts";
import * as api from "../lib/api";
import { CrmError } from "../lib/api";
import { pickable } from "../lib/fields";
import { appendPage } from "../lib/filters";
import {
  MODULE_COLUMNS,
  MODULE_PAGE_SIZE,
  MODULE_SORTS,
  listRow,
  moduleListQuery,
  type ModuleFieldDef,
  type ModuleRecord,
} from "../lib/modules";
import {
  OWN_COLUMNS,
  OWN_SORTS,
  emptyWords,
  ownListQuery,
  ownListRow,
  stageDef,
  stageOptions,
} from "../lib/ownModules";
import type { CrmLayout } from "../lib/urlState";
import OwnModuleBoard from "./OwnModuleBoard";
import { useOwners } from "../lib/useCrmMode";
import { VIEW_COUNT_PREFIX } from "../lib/viewCountPrefix";
import { applySort, type CrmView } from "../lib/urlState";
import type { ViewActions } from "../lib/useViewActions";
import CrmViewBar from "./CrmViewBar";
import ModuleHelpLine, { HelpLink } from "./ModuleHelpLine";
import { useKnownEmpty } from "../lib/useKnownEmpty";
import type { ModuleHelp } from "../lib/moduleHelp";
import FilterBar from "./FilterBar";
import { EmptyState } from "@/components/EmptyState";
import RecordList from "./RecordList";

type Row = Record<string, unknown>;

type ListState = {
  rows: Row[];
  /** The records as the server sent them. The board of a module of the company draws these. */
  records: ModuleRecord[];
  total: number;
  defs: ModuleFieldDef[] | null;
  page: number;
  hasMore: boolean;
  loading: boolean;
  loadingMore: boolean;
  error: string | null;
};

const START: ListState = {
  rows: [],
  records: [],
  total: 0,
  defs: null,
  page: 1,
  hasMore: false,
  loading: true,
  loadingMore: false,
  error: null,
};

/** The cards of a board read at once (the most that the server gives a page). */
const BOARD_CARDS = 100;

function message(err: unknown): string {
  return err instanceof CrmError ? err.message : "The list did not load. Try again.";
}

/** Page 1 of the view, then "Load more". An answer for an older view is dropped. */
function useModuleList(module: string, view: CrmView, reloadToken: number, own: boolean, board: boolean) {
  const [state, setState] = useState<ListState>(START);
  const latest = useRef(0);
  const filters = JSON.stringify([view.owner, view.ranges, view.custom]);
  const key = `${module}|${own ? "own" : "zoho"}|${view.q}|${view.sort ?? ""}|${view.dir}|${filters}|${reloadToken}|${board ? "board" : "list"}`;
  // A module of the company takes a smaller set of sorts and filters (CRX-1b). A board reads 100 cards at once.
  const query = (page: number) =>
    own ? ownListQuery(view, page, board ? BOARD_CARDS : MODULE_PAGE_SIZE) : moduleListQuery(view, page);
  const rowOf = own ? ownListRow : listRow;
  const pageSize = own && board ? BOARD_CARDS : MODULE_PAGE_SIZE;

  useEffect(() => {
    const asked = ++latest.current;
    // A new view starts again at page 1, with the rows of the old one gone.
    setState((s) => ({ ...s, loading: true, loadingMore: false, error: null }));
    api
      .listModuleRecords(module, query(1))
      .then((res) => {
        if (asked !== latest.current) return;
        setState({
          ...START,
          rows: res.rows.map(rowOf),
          records: res.rows,
          total: res.total,
          defs: res.field_defs ?? null,
          hasMore: !(own && board) && res.rows.length >= pageSize,
          loading: false,
        });
      })
      .catch((err) => {
        if (asked !== latest.current) return;
        setState({ ...START, loading: false, error: message(err) });
      })
      .finally(() => {
        if (asked === latest.current) recountAfterListRead(VIEW_COUNT_PREFIX);
      });
    // `key` holds every input of the request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  async function loadMore() {
    if (state.loadingMore || !state.hasMore) return;
    const asked = latest.current;
    const next = state.page + 1;
    setState((s) => ({ ...s, loadingMore: true }));
    try {
      const res = await api.listModuleRecords(module, query(next));
      if (asked !== latest.current) return;
      setState((s) => ({
        ...s,
        rows: appendPage(s.rows, res.rows.map(rowOf)),
        records: [...s.records, ...res.rows],
        total: res.total,
        page: next,
        // A short page, or an empty one, is the end of the list.
        hasMore: res.rows.length >= pageSize,
        loadingMore: false,
      }));
    } catch (err) {
      if (asked !== latest.current) return;
      setState((s) => ({ ...s, loadingMore: false, error: message(err) }));
    } finally {
      // CRM-UI-3: Load more shows the total of its own read, so the chips follow it.
      if (asked === latest.current) recountAfterListRead(VIEW_COUNT_PREFIX);
    }
  }

  return { ...state, loadMore };
}

export default function ModuleList({
  module,
  label,
  view,
  onChange,
  selectedId = null,
  otherCardOpen = false,
  onOpen,
  reloadToken = 0,
  actions,
  isAdmin,
  me = null,
  onColumnsPicked,
  counts,
  own = false,
  onNew,
  help,
}: {
  /** The module's API name (`Products`). */
  module: string;
  /** Its plural label, for the search box. */
  label: string;
  view: CrmView;
  onChange: (next: CrmView) => void;
  /** The record that the card shows. Its row is marked (ORC-1, D181). */
  selectedId?: string | null;
  /** A core record card is open beside this list. */
  otherCardOpen?: boolean;
  onOpen: (id: string) => void;
  /** The Refresh button counts it up, and the list reads page 1 again. */
  reloadToken?: number;
  /**
   * The saved views of this list, under the scope `module:<api_name>`
   * (CRM-U8). The page holds the controller, so the views, the URL and the
   * columns agree.
   */
  actions: ViewActions;
  isAdmin: boolean;
  me?: string | null;
  /** The member picked columns. The page tells the view bar. */
  onColumnsPicked: (keys: string[]) => void;
  /** The count of each view chip (CRM-UI-3). The page reads them. */
  counts?: ReadonlyMap<string | null, ChipCount>;
  /**
   * CRX-1b: a module that the company made. It has a board, a smaller set of
   * sorts and filters, and its own words for an empty list.
   */
  own?: boolean;
  /** CRX-1b: opens the "New" record dialog. Absent in Mirror mode, and for an imported module. */
  onNew?: () => void;
  /** CRX-HELP: what this module is for, from `moduleHelp`. A custom module passes it. */
  help?: ModuleHelp;
}) {
  const [layout, setLayout] = useState<CrmLayout>("list");
  const board = own && layout === "board";
  // A card moved: read the cards again, so the lanes agree with the server.
  const [moved, setMoved] = useState(0);
  const onMoved = useCallback(() => setMoved((n) => n + 1), []);
  const list = useModuleList(module, view, reloadToken + moved, own, board);
  const owners = useOwners(true);
  const [choosing, setChoosing] = useState(false);
  // The stage is the lane of the board and a filter, so it is no extra column. The
  // other types would give 422 as a filter, so the bar offers the stage only.
  const columnDefs = useMemo(
    () => (own ? (list.defs ?? []).filter((d) => d.key !== "stage") : list.defs),
    [own, list.defs],
  );
  const filterDefs = useMemo(
    () => (own ? (list.defs ?? []).filter((d) => d.key === "stage") : list.defs),
    [own, list.defs],
  );
  const stages = useMemo(() => stageOptions(stageDef(list.defs)), [list.defs]);
  const canChoose = pickable(columnDefs).length > 0;
  const searching = Boolean(view.q.trim() || view.owner || Object.keys(view.custom ?? {}).length > 0);
  // The help line waits while the empty state explains the list. A load keeps the last answer.
  const listEmpty = useKnownEmpty(
    `module:${module}`,
    list.loading,
    !searching && (board ? list.records.length : list.rows.length) === 0,
  );
  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      {/* Two rows, as every list has them (CRM-U8). The filter bar reads the
          field definitions of the list (CRM-U9). Export is left out, because
          the export routes name the four lists. */}
      <CrmViewBar
        allLabel={`All ${label.toLowerCase()}`}
        actions={actions}
        isAdmin={isAdmin}
        me={me}
        counts={counts}
        onColumns={canChoose && !board ? () => setChoosing(true) : null}
        layout={
          own
            ? { mode: layout, label: `${label} layout`, onPick: (next) => setLayout(next) }
            : null
        }
      />
      {help && !listEmpty ? <ModuleHelpLine help={help} /> : null}
      <FilterBar
        entity={null}
        noun={label}
        view={view}
        onChange={onChange}
        search
        owners={owners}
        mirror
        dates={!own}
        fieldDefs={filterDefs}
        count={list.loading ? null : list.total}
      />
      {list.error && (
        <p className="shrink-0 border-b border-destructive/30 bg-destructive/10 px-4 py-2 text-xs text-destructive">
          {list.error}
        </p>
      )}
      {board ? (
        list.loading && list.records.length === 0 ? (
          <p className="p-8 text-center text-xs text-muted-foreground">Loading…</p>
        ) : list.records.length === 0 ? (
          <EmptyState
            icon="Search"
            message={`${emptyWords(label, searching).title} ${emptyWords(label, searching).hint}`}
            action={
              !searching && onNew
                ? { label: help ? `New ${help.noun}` : "New", icon: "Plus", onClick: onNew }
                : undefined
            }
          >
            {!searching && help ? <HelpLink help={help} /> : null}
          </EmptyState>
        ) : (
          <OwnModuleBoard
            module={module}
            records={list.records}
            total={list.total}
            stages={stages}
            onMoved={onMoved}
            onOpen={onOpen}
          />
        )
      ) : (
        <RecordList
          entity={`module:${module}`}
          columns={own ? OWN_COLUMNS : MODULE_COLUMNS}
          sortKeys={own ? OWN_SORTS : MODULE_SORTS}
          fieldDefs={columnDefs}
          columnKeys={actions.active ? actions.columns : undefined}
          onColumnsChange={onColumnsPicked}
          chooserOpen={choosing}
          onChooserClose={() => setChoosing(false)}
          rows={list.rows}
          total={list.total}
          loading={list.loading}
          sort={view.sort}
          direction={view.dir}
          onSort={(key) => onChange(applySort(view, key))}
          selectedId={selectedId}
          otherCardOpen={otherCardOpen}
          recordKeys={false}
          onOpen={onOpen}
          onLoadMore={() => void list.loadMore()}
          loadingMore={list.loadingMore}
          hasMore={list.hasMore}
          {...(own
            ? {
                emptyNote: `${emptyWords(label, searching).title} ${emptyWords(label, searching).hint}`,
                filtered: searching,
                onClearFilters: () => onChange({ ...view, q: "", owner: null, custom: {} }),
                onNew,
                help,
              }
            : {})}
        />
      )}
    </div>
  );
}
