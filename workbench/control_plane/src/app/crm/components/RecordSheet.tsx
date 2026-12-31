"use client";

/**
 * The record sheet — opened OVER the list, never as its own route
 * (specs/crm_app.md §5 surface 3).
 *
 * The URL carries `?deal=<id>`, so Back closes the sheet instead of leaving
 * the app and a link to a record carries the list the sender was looking at.
 * That decision lives in ../lib/urlState.ts; this is its surface.
 *
 * Record page v2 (WS-53 CRM-X4, `crm_platform.md` section 19.8):
 *
 * - A summary header under the title: the stage or the status as the one
 *   `StatusPill`, and the facts of `summaryFacts`.
 * - Four tabs, kept in `?rtab=`: Overview, Timeline, Related and Fields. A
 *   lead has no Related tab.
 * - `j` and `k` step to the next and the previous record of the list the
 *   member came from. `page.tsx` passes that order, or null when no list is
 *   behind the record, and then the keys do nothing and the arrows hide.
 *
 * `RecordSheet` holds the hooks, the reads and the keys. `RecordPage` draws
 * the body from props only, so a test renders it without a DOM.
 */

import Button from "@/components/ui/Button";
import { useCachedResource } from "@/lib/useCachedResource";
import { useEffect, useRef, useState, type ReactNode } from "react";
import * as api from "../lib/api";
import { importedLine, isLocked, zohoLink } from "../lib/connect";
import { summaryFacts, type FieldDef } from "../lib/fields";
import { NO_RELATED, type RelatedLists } from "../lib/related";
import { navLabel, navStep, neighbour, RECORD_PAGE_ATTR } from "../lib/recordNav";
import { nextOpenActivities } from "../lib/timeline";
import { hasJourney } from "../lib/journey";
import { hasPlaceKey, placeLine, placeOf } from "../lib/places";
import type { FieldLayout } from "../lib/fieldLayout";
import { recordKey, useCrmStore, type CrmRefusal } from "../lib/store";
import { recordTabsFor, shownRecordTab, type CrmView, type RecordTab } from "../lib/urlState";
import { useCrmModeValue } from "../lib/modeContext";
import { quoteCurrency } from "../lib/quotes";
import { useFieldDefs, useFieldLayout } from "../lib/useCrmMode";
import { useDealQuotes } from "../lib/useDealQuotes";
import { ENTITY_NOUN, sourceSingular, type SourceLabels } from "../lib/views";
import { callAskNumber, offerFor, type PendingCall } from "../lib/callOffer";
import CallOffer, { CallTap } from "./CallOffer";
import FieldsPanel from "./FieldsPanel";
import JourneyStrip from "./JourneyStrip";
import { RecordCard, RecordFacts, RecordLoadFailed, RecordTabBar } from "./RecordShell";
import OwnRecordMenu from "./OwnRecordMenu";
import QuoteEditor from "./QuoteEditor";
import RecordQuotes from "./RecordQuotes";
import RecordTasks from "./RecordTasks";
import RecordTouch from "./RecordTouch";
import RecordPlace from "./RecordPlace";
import StatusPill from "./StatusPill";
import Timeline, { TimelineItem } from "./Timeline";
import type { DealContact, EntitySlug, Status, TimelineEntry } from "../lib/types";

type Row = Record<string, unknown>;

const TITLE_KEY: Record<EntitySlug, string[]> = {
  deals: ["name"],
  leads: ["lead_name"],
  contacts: ["first_name", "last_name"],
  organizations: ["name"],
};

type LogBody = {
  type: "note" | "call" | "meeting" | "task";
  subject?: string;
  body?: string;
  due_at?: string;
};

/** The verbs of the record page. The sheet and the body share them. */
type RecordActions = {
  /**
   * Save an edit. `store.patchRecord` gives `false` for a refusal, and the
   * Fields tab then keeps its edit open (CRM-C4b, the 422 rule).
   */
  onPatch: (body: Record<string, unknown>) => void | Promise<boolean>;
  onMoveStatus: (statusId: string) => void;
  onLog: (body: LogBody) => void;
  onToggleTask: (activityId: string, completed: boolean) => void;
  onConvert: () => void;
  onSetPrimary: (contactId: string) => void;
  onDetach: (contactId: string) => void;
  onOpenContact: (contactId: string) => void;
  /** The related lists of a company or a contact (CRM-Q3). */
  related?: RelatedLists;
  /** "Customers nearby" was pressed (CRX 11e): the page draws its map again. */
  onNearby?: () => void;
  /** A related row opens that record. */
  onOpenRelated?: (entity: EntitySlug, id: string) => void;
  onRetryRelated?: () => void;
  /** "View all" of a related list (CRM-UI-4): show that CRM list. */
  onViewAll?: (view: CrmView) => void;
  /** The `log-call` job (CRM-X2): not 0 sets the Timeline composer to Call. */
  callRequest?: number;
};

/** The place of the record in the list behind it (CRM-X4 item 5). */
type RecordOrder = {
  /** The ids of the list the member came from, in its order. Null: no list. */
  order: string[] | null;
  /** Open the record with this id in place of this one. */
  onStep: (id: string) => void;
};

export default function RecordSheet({
  entity,
  id,
  record,
  statuses,
  places,
  timeline,
  dealContacts,
  saving,
  onClose,
  tab,
  onTab,
  order = null,
  onStep,
  related = NO_RELATED,
  labels = null,
  journey = false,
  tags = null,
  tasks = false,
  quotes = false,
  map = false,
  pipelineName = null,
  onDelete,
  ...actions
}: {
  /** Task 6102: the lead pipeline of a lead. Null draws no line. */
  pipelineName?: string | null;
  entity: EntitySlug;
  /** The id in the URL. It is known while the record loads, so the steps stay. */
  id: string;
  record: Row | null;
  statuses: Status[];
  /** The places of the pipeline the record sits in, for the stage menu order. */
  places?: ReadonlyMap<string, number>;
  timeline: TimelineEntry[];
  dealContacts: DealContact[];
  saving: boolean;
  onClose: () => void;
  /** The tab of `?rtab=`. */
  tab: RecordTab;
  onTab: (tab: RecordTab) => void;
  /**
   * The source's names of the core entities (CRM-Q17a-2 item 7). In Mirror
   * mode a contact can read "Existing Site". `null` keeps the CRM's noun.
   */
  labels?: SourceLabels | null;
  /** CRX 5a: show the journey strip on a lead or a deal (`useJourneyFlag`). */
  journey?: boolean;
  /** CRX 6e: the tags of the record (`RecordTags`). Null draws none. */
  tags?: ReactNode;
  /** CRX 8a: show the tasks of the record (`useTaskLinksFlag`). */
  tasks?: boolean;
  /** CRX 10g-2: a deal shows its quotes (`useQuotesFlag`). */
  quotes?: boolean;
  /** CRX 11e: the org has the Map layout, so a place draws its small map. */
  map?: boolean;
  /** CRX 6d: delete this record. Absent while the CRM has no Recycle bin. */
  onDelete?: (title: string) => void;
} & RecordActions &
  RecordOrder) {
  const { defs } = useFieldDefs(entity);
  // CRM-C4b: the layout draws the Fields tab when it says `studio`.
  const { layout } = useFieldLayout(entity);
  const refusal = useCrmStore((s) => s.refusal);
  // The words of a refused save of THIS record. Another record's words, and the
  // page's own errors, never show here.
  const recordRefusal = useCrmStore((s) => s.recordRefusal);
  const dismissRefusal = useCrmStore((s) => s.dismissRecordRefusal);
  const saveError =
    recordRefusal && recordRefusal.key === recordKey(entity, id) && !(tab === "fields" && refusal)
      ? recordRefusal.text
      : null;
  const loadFailed = useCrmStore((s) => s.recordFailed);
  const loadRecord = useCrmStore((s) => s.loadRecord);
  const attachContact = useCrmStore((s) => s.attachContact);

  // A contact row names its company by id only. The name is one read of the
  // company record, through the one read cache.
  // CRM-U16: a deal row carries `organization_name` only in a list, so the
  // deal page reads its company the same way.
  const companyId =
    (entity === "contacts" || entity === "deals") && typeof record?.company_id === "string"
      ? record.company_id
      : null;
  const company = useCachedResource<Row>(
    companyId ? `crm:organizations:${companyId}` : null,
    () => api.getRecord<Row>("organizations", companyId!),
  );
  const companyName =
    typeof company.data?.name === "string" && company.data.id === companyId ? company.data.name : null;

  // `j` and `k` (CRM-X4 item 5). `navStep` refuses a key with a modifier down,
  // so Cmd-K stays the shell's, and a key typed into a field.
  useEffect(() => {
    if (!order) return;
    const onKey = (event: KeyboardEvent) => {
      const step = navStep(event);
      if (step === null) return;
      const next = neighbour(order, id, step);
      if (!next) return;
      event.preventDefault();
      onStep(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [order, id, onStep]);

  const title = record
    ? TITLE_KEY[entity]
        .map((key) => record[key])
        .filter(Boolean)
        .join(" ") || "Untitled"
    : loadFailed
      ? "Did not load"
      : "Loading…";

  // CRX 10g-2: held here, so a look at another tab of the deal keeps the unsaved lines.
  const dealQuotes = useDealQuotes(id, quotes && entity === "deals");
  const openQuote = dealQuotes?.state.openId ?? null;

  const zoho = zohoLink(record);
  const steps = order ? <RecordSteps order={order} id={id} onStep={onStep} /> : null;

  return (
    // The page mounts it from `?deal=` and the rest, and every way out runs
    // `onClose`, which is `closeRecord`. Back closes it too, because Back
    // drops the parameter. The card is the shared shell (`RecordShell`).
    <RecordCard
      title={title}
      // The read holds `place` on `CRM_PLACES_ORGS` alone, so no flag is read here.
      line={placeLine(placeOf(record))}
      noun={sourceSingular(entity, labels) ?? ENTITY_NOUN[entity]}
      zoho={zoho}
      actions={
        <>
          {steps}
          {record ? <OwnRecordMenu onDelete={onDelete && (() => onDelete(title))} /> : null}
        </>
      }
      onClose={onClose}
    >
      {record === null && loadFailed ? (
        <RecordLoadFailed onRetry={() => void loadRecord(entity, id)} />
      ) : record === null ? (
        <p className="p-8 text-center text-xs text-muted-foreground">Loading…</p>
      ) : (
        <>
        {saveError ? (
          // The page banner does not say these words, and at a phone width it sits behind the card.
          <div
            role="alert"
            data-record-error=""
            className="flex shrink-0 items-start gap-2 border-b border-destructive/30 bg-destructive/10 px-4 py-2"
          >
            <p className="min-w-0 flex-1 text-xs text-destructive">{saveError}</p>
            <Button variant="ghost" size="icon-xs" icon="X" aria-label="Dismiss" title="Dismiss" onClick={dismissRefusal} />
          </div>
        ) : null}
        <RecordPage
          entity={entity}
          record={record}
          statuses={statuses}
          places={places}
          timeline={timeline}
          dealContacts={dealContacts}
          saving={saving}
          fieldDefs={defs}
          layout={layout}
          refusal={refusal}
          tab={tab}
          onTab={onTab}
          companyName={companyName}
          pipelineName={pipelineName}
          labels={labels}
          onAttach={
            entity === "deals" && typeof record.id === "string"
              ? (contactId) => void attachContact(record.id as string, contactId)
              : undefined
          }
          related={related}
          tags={tags}
          // ⚠️ `RecordPage` draws these parts side by side, so each key starts with the name of its
          // part. Two parts with one key leave old copies on the screen (fence: `recordQuotes.live.test.tsx`).
          journey={
            journey && hasJourney(entity) ? (
              <JourneyStrip
                // A key, so the next record of the list starts folded.
                key={`journey:${id}`}
                entity={entity}
                id={id}
                stageId={typeof record.status_id === "string" ? record.status_id : null}
                onOpen={actions.onOpenRelated}
              />
            ) : null
          }
          tasks={tasks ? <RecordTasks key={`tasks:${id}`} entity={entity} id={id} /> : null}
          quotes={
            dealQuotes ? (
              <RecordQuotes key={`quotes:${id}`} quotes={dealQuotes} currency={quoteCurrency(record)} />
            ) : null
          }
          quoteOpen={dealQuotes && openQuote !== null ? <QuoteEditor key={`quote:${openQuote}`} quotes={dealQuotes} /> : null}
          map={map}
          {...actions}
        />
        </>
      )}
    </RecordCard>
  );
}

/**
 * The place in the list, and the two steps for a mouse or a touch. `j` and `k`
 * do the same from the keyboard. It sits in the header row, in the slot of the
 * app's own controls, as a task's do (ORC-1, D181).
 */
export function RecordSteps({
  order,
  id,
  onStep,
}: {
  order: string[];
  id: string;
  onStep: (id: string) => void;
}) {
  const place = navLabel(order, id);
  const previous = neighbour(order, id, -1);
  const next = neighbour(order, id, 1);
  // A step to the end of the list disables the button that took it, and a
  // disabled button drops the focus. So the other button takes it after the
  // step, when the new record has enabled it.
  const box = useRef<HTMLDivElement>(null);
  const handOver = useRef<string | null>(null);
  useEffect(() => {
    if (handOver.current) box.current?.querySelector<HTMLElement>(`[aria-label="${handOver.current}"]`)?.focus();
    handOver.current = null;
  }, [id]);
  const step = (to: string, direction: 1 | -1, other: string) => {
    handOver.current = neighbour(order, to, direction) === null ? other : null;
    onStep(to);
  };
  return (
    <div ref={box} className="flex shrink-0 items-center gap-0.5">
      {place && <span className="px-1 text-[11px] tabular-nums text-muted-foreground">{place}</span>}
      <Button
        variant="ghost"
        size="icon-xs"
        icon="ChevronUp"
        aria-label="Previous record"
        title="Previous record (k)"
        disabled={!previous}
        onClick={() => previous && step(previous, -1, "Next record")}
      />
      <Button
        variant="ghost"
        size="icon-xs"
        icon="ChevronDown"
        aria-label="Next record"
        title="Next record (j)"
        disabled={!next}
        onClick={() => next && step(next, 1, "Previous record")}
      />
    </div>
  );
}

/**
 * The body of the record page: the summary header, the tabs and the tab on
 * screen. Props only, no read and no listener.
 */
export function RecordPage({
  entity,
  record,
  statuses,
  places,
  timeline,
  dealContacts,
  saving,
  fieldDefs,
  layout = null,
  refusal = null,
  tab,
  onTab,
  companyName,
  pipelineName = null,
  labels = null,
  onAttach,
  now,
  onPatch,
  onMoveStatus,
  onLog,
  onToggleTask,
  onConvert,
  onSetPrimary,
  onDetach,
  onOpenContact,
  related = NO_RELATED,
  onOpenRelated,
  onRetryRelated,
  onViewAll,
  callRequest = 0,
  journey = null,
  tags = null,
  tasks = null,
  quotes = null,
  quoteOpen = null,
  map = false,
  onNearby,
}: {
  entity: EntitySlug;
  record: Row;
  statuses: Status[];
  /** The places of the record's pipeline, for the stage menu order (task #838). */
  places?: ReadonlyMap<string, number>;
  timeline: TimelineEntry[];
  dealContacts: DealContact[];
  saving: boolean;
  fieldDefs: FieldDef[] | null;
  /** The layout of the entity (CRM-C4b). `null` draws the Fields tab of today. */
  layout?: FieldLayout | null;
  /** The refusal of the last edit (the 422 rule). */
  refusal?: CrmRefusal | null;
  tab: RecordTab;
  onTab: (tab: RecordTab) => void;
  /** The name of a contact's company, which the contact row does not carry. */
  companyName: string | null;
  /** Task 6102: the lead pipeline of a lead. Null draws no line. */
  pipelineName?: string | null;
  /** The CRM's names of the entities, for the picker labels (CRM-U16). */
  labels?: SourceLabels | null;
  /** "+ Add contact" on a deal (CRM-U16). Absent on any other record. */
  onAttach?: (contactId: string) => void;
  /** The journey strip (CRX 5a), at the top of the Overview tab. */
  journey?: ReactNode;
  /** The tags (CRX 6e), under the summary header. */
  tags?: ReactNode;
  /** The tasks that name the record (CRX 8a), at the end of the Overview tab. */
  tasks?: ReactNode;
  /** The quotes of a deal (CRX 10g-2), over the tasks. */
  quotes?: ReactNode;
  /** The open quote. It stands in the place of the Overview, with its own scroller and save bar. */
  quoteOpen?: ReactNode;
  /** The small map of the place (CRX 11e), on `CRM_MAP_ORGS`. */
  map?: boolean;
  /** Today, for the due dates and the next activities. A test passes a fixed one. */
  now?: Date;
} & RecordActions) {
  const mode = useCrmModeValue();
  const mirrored = isLocked(record, mode);
  const imported = importedLine(record, mode);
  const shown = shownRecordTab(entity, tab);
  const status = statuses.find((s) => s.id === record.status_id) ?? null;
  const facts = summaryFacts(entity, record, companyName);
  if (pipelineName) {
    facts.push({ key: "pipeline_id", label: "Pipeline", value: { kind: "text", text: pipelineName } });
  }
  const upcoming = shown === "overview" ? nextOpenActivities(timeline, now) : [];

  // A tap on a phone number (CRM-X10a). The offer is a button: the member taps
  // it to open the Call composer. State of this page only, with no store.
  const [pendingCall, setPendingCall] = useState<PendingCall | null>(null);
  const [offerAsk, setOfferAsk] = useState(0);
  const offer = offerFor(pendingCall, String(record.id));

  const panel = {
    entity,
    record,
    statuses,
    dealContacts,
    saving,
    onPatch,
    onConvert,
    onSetPrimary,
    onDetach,
    onOpenContact,
    related,
    onOpenRelated,
    onRetryRelated,
    onViewAll,
    fieldDefs,
    layout,
    refusal,
    companyName,
    labels,
    onAttach,
  };

  // In a window of a small laptop, the last touch and the tags leave their room to an open quote.
  const beside = shown === "overview" && quoteOpen ? "contents [@media(max-height:740px)]:hidden" : "contents";

  // The mark of the record page (`RECORD_PAGE_ATTR`): `navStep` reads it to
  // tell the sheet's own dialog from a dialog over it.
  return (
    <CallTap.Provider value={(phone) => setPendingCall({ id: String(record.id), phone })}>
    {/* In a low window an open quote gets one scroller, from the stage row down, so its fields have room. */}
    <div
      className={`flex min-h-0 flex-1 flex-col ${shown === "overview" && quoteOpen ? "short:overflow-y-auto short:[&>*]:shrink-0" : ""}`}
      {...{ [RECORD_PAGE_ATTR]: "" }}
    >
      <div className={beside}>
        <RecordTouch key={`touch:${String(record.id)}`} record={record} />
      </div>
      {/* The summary header (CRM-X4 item 1). It wraps in a narrow card. */}
      <div className="@container flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-3">
        {statuses.length > 0 && (
          // The one stage control. In Mirror mode Zoho owns the stage, so the
          // pill is a badge (spec section 3.3).
          <StatusPill
            status={status}
            statuses={statuses}
            entity={entity}
            places={places}
            onChange={onMoveStatus}
            disabled={saving || mirrored}
          />
        )}
        <RecordFacts facts={facts} />
        {imported && <span className="text-[11px] text-muted-foreground">{imported}</span>}
      </div>

      <div className={beside}>{tags}</div>

      {offer && (
        <CallOffer
          phone={offer.phone}
          onDismiss={() => setPendingCall(null)}
          onLog={() => {
            setPendingCall(null);
            setOfferAsk((n) => n + 1);
            onTab("timeline");
          }}
        />
      )}

      <RecordTabBar tabs={recordTabsFor(entity)} active={shown} onTab={onTab} />

      {shown === "overview" && quoteOpen ? quoteOpen : (
      <div className="pb-askbar min-h-0 flex-1 overflow-y-auto">
        {shown === "timeline" ? (
          <Timeline
            entries={timeline}
            onLog={onLog}
            onToggleTask={onToggleTask}
            saving={saving}
            parentMirrored={mirrored}
            now={now}
            callRequest={callAskNumber(callRequest, offerAsk)}
          />
        ) : shown === "related" ? (
          <FieldsPanel part="related" {...panel} />
        ) : shown === "fields" ? (
          <FieldsPanel part="fields" {...panel} />
        ) : (
          <>
            {journey}
            {/* CRX 11a: the place. The gateway adds the key on the flag only. */}
            {hasPlaceKey(record) && (
              <RecordPlace
                key={`place:${String(record.id)}`}
                entity={entity}
                record={record}
                saving={saving}
                locked={mirrored}
                map={map}
                onNearby={onNearby}
                onPatch={onPatch}
              />
            )}
            <FieldsPanel part="overview" {...panel} />
            {/* The next three open activities (CRM-X4 item 2), by the rule
                of section 19.7. The Timeline tab holds the rest. */}
            <section className="border-t border-border px-4 py-3">
              <h3 className="mb-2 text-[10px] uppercase tracking-wide text-muted-foreground">
                Next up
              </h3>
              {upcoming.length === 0 ? (
                <p className="text-xs text-muted-foreground">No open activity with a date.</p>
              ) : (
                <ol className="space-y-3">
                  {upcoming.map((entry) => (
                    <li key={entry.activity!.id}>
                      <TimelineItem
                        entry={entry}
                        onToggleTask={onToggleTask}
                        parentMirrored={mirrored}
                        now={now}
                      />
                    </li>
                  ))}
                </ol>
              )}
            </section>
            {quotes}
            {tasks}
          </>
        )}
      </div>
      )}
    </div>
    </CallTap.Provider>
  );
}
