"use client";

/**
 * Browse: one catalog of every tool that a company can connect (INT-UX and
 * INT-SHAPE, `integrations_console.md` §3.10 and §3.12). How a tool connects
 * is a filter (`?kind=`). It is not a page of its own.
 *
 * Rights (§3.10.2): the org rows and each state chip need
 * `admin:members:read`. Each connect control needs `integrations:manage` and a
 * connections list that answered. Words and rules: `lib/catalog.ts`.
 */

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import FilterPills from "@/components/FilterPills";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import { Skeleton, SkeletonRows } from "@/components/ui/Skeleton";
import type { McpCatalogEntry } from "@/lib/connectors";
import { useCachedResource } from "@/lib/useCachedResource";

import * as api from "../lib/api";
import { chatLaterLine, type BooksStatus, type SalesforceStatus } from "../lib/apiConnect";
import { ASK_ADMIN_LINE, connectionAct } from "../lib/connectionActs";
import {
  ADDED_LABEL,
  API_BUTTON,
  MCP_BESIDE_API_BUTTON,
  MCP_BESIDE_API_LINE,
  MCP_BUTTON,
  ON_PREM_BUTTON,
  WAY_OFF_LINE,
  WAY_UNKNOWN_LINE,
  apiProviders,
  apiWay,
  appLink,
  buildCards,
  cardApiKeys,
  cardState,
  entryRows,
  filterKind,
  keyLink,
  kindPills,
  mcpRowState,
  narrowCard,
  searchCards,
  serverHref,
  serverState,
  serviceLink,
  serviceOf,
  usesOwnApp,
  waitsForSignin,
  withKeyServices,
  withTest,
  type ApiWay,
  type CardLink,
  type CardState,
  type CatalogCard,
} from "../lib/catalog";
import type { GuideEntry, GuideKind } from "../lib/connectGuide";
import { actsAsLine, mcpName, rowLabel, type Connection } from "../lib/connections";
import { NO_KEY_NEEDED, SAVED_NOT_IN_CHAT } from "../lib/honest";
import { KEY_SERVICES_KEY, getKeyServices, type KeyService } from "../lib/keyServices";
import { kindHref, viewHref, type KindFilter } from "../lib/views";
import { ConnectApiModal } from "./ApiConnect";
import { BOOKS_STATUS_KEY } from "./ApiKeysView";
import { ActChip, ConnectionState } from "./ConnectionList";
import { CONNECTIONS_KEY, invalidateConnections } from "./ConnectionsView";
import McpConnectPanel from "./McpConnectPanel";
import ServiceLogo from "./ServiceLogo";

export const SALESFORCE_STATUS_KEY = "integrations:api-salesforce";

export const SEARCH_LABEL = "Search tools";

/** The word before the two cards for a tool that the catalog does not hold. */
export const NOT_LISTED = "Not on the list?";

export const ONLY_A_MANAGER_CONNECTS = "Only an admin who manages integrations can connect a tool.";

function StateChip({ state }: { state: CardState | null }) {
  if (state === null) return null;
  if (state === "added") return <Badge size="md">{ADDED_LABEL}</Badge>;
  if (state === "no_key") return <Badge size="md">{NO_KEY_NEEDED}</Badge>;
  if (state === "saved") return <Badge size="md">{SAVED_NOT_IN_CHAT}</Badge>;
  if (state === "untested" || state === "failed") return <ConnectionState status="connected" test={state} />;
  if (state === "finishing" || state === "more_access") {
    return <ActChip chip={connectionAct({ attention: state }, "")!.chip!} />;
  }
  return <ConnectionState status={state} />;
}

export interface CardActions {
  /** Each connect control. False hides them all. */
  canConnect: boolean;
  salesforce: ApiWay;
  books: ApiWay;
  /** The status answers of the two APIs, when they are here. */
  apiStatus?: { salesforce?: SalesforceStatus | null; zoho_books?: BooksStatus | null };
  onMcp: (entry: McpCatalogEntry) => void;
  onApi: (provider: "salesforce" | "zoho_books") => void;
  onGo: (href: string) => void;
  /** Open the key panel of a service. Absent: go to its address. */
  onService?: (service: string) => void;
  /** The services of the key list, or null until it answers. */
  services?: ReadonlyMap<string, KeyService> | null;
  /** CONN-10c: Connect on an on-prem card opens the guide of its kind. */
  onGuide?: (kind: GuideKind) => void;
}

function McpWay({
  card,
  rows,
  tested,
  actions,
}: {
  card: CatalogCard;
  rows: readonly Connection[] | null;
  tested: ReadonlySet<string>;
  actions: CardActions;
}) {
  const entry = card.mcp!;
  const mine = rows === null ? [] : entryRows(entry, rows);
  const beside = card.api !== null || card.app !== null;
  const first = mine[0] ?? null;
  const name = first ? (mcpName(first) ?? entry.id) : entry.id;
  const state = first ? mcpRowState(entry, first, tested) : null;
  const signin = first !== null && entry.signin !== "key" && waitsForSignin(first);
  return (
    <div className="flex flex-col gap-1" data-way="mcp">
      <div className="flex flex-wrap items-center gap-2">
        {first ? (
          <>
            <Button
              variant={signin ? "primary" : "secondary"}
              size="sm"
              icon={signin ? "LogIn" : "Settings2"}
              onClick={() => actions.onGo(serverHref(name, signin, signin && entry.signin === "oauth_own_app"))}
            >
              {signin ? (state === "needs_reconnect" ? "Reconnect" : "Finish sign-in") : beside ? "Manage MCP" : "Manage"}
            </Button>
            <Button variant="ghost" size="sm" icon="Plus" onClick={() => actions.onMcp(entry)}>
              Add another
            </Button>
          </>
        ) : (
          <Button variant="secondary" size="sm" icon="Plug" onClick={() => actions.onMcp(entry)}>
            {beside ? MCP_BESIDE_API_BUTTON : MCP_BUTTON}
          </Button>
        )}
      </div>
      {card.api !== null ? <p className="text-[11px] text-muted-foreground">{MCP_BESIDE_API_LINE}</p> : null}
    </div>
  );
}

function ApiWayBlock({ card, rows, actions }: { card: CatalogCard; rows: readonly Connection[] | null; actions: CardActions }) {
  const row = card.api!;
  const provider = apiProviders(card);
  const way: ApiWay = provider === "salesforce" ? actions.salesforce : provider === "zoho_books" ? actions.books : "off";
  // FLOW-3: the state and the act come from the one table. A row that asks for
  // an act opens the connect dialog, which shows the same act (task 5232).
  const keys = apiKeysOf(card, rows, actions);
  const act = keys ? connectionAct(keys, row.label) : null;
  const later = chatLaterLine(row);
  return (
    <div className="flex flex-col gap-1" data-way="api">
      {way === "off" || way === "unknown" ? (
        <p className="text-[11px] text-muted-foreground" data-way-off="">
          {way === "off" ? WAY_OFF_LINE : WAY_UNKNOWN_LINE}
        </p>
      ) : (
        <div>
          {act?.kind === "manage" ? (
            <Button variant="secondary" size="sm" icon="Settings2" onClick={() => actions.onGo(viewHref("connections", {}, true))}>
              Manage API
            </Button>
          ) : (
            <Button
              variant="secondary"
              size="sm"
              icon="Link"
              loading={way === "waiting"}
              disabled={way === "waiting" || provider === null}
              onClick={() => provider && actions.onApi(provider)}
            >
              {act?.label ?? API_BUTTON}
            </Button>
          )}
        </div>
      )}
      {act?.line ? (
        <p className="break-words text-[11px] text-muted-foreground" data-act-line="">
          {act.line}
        </p>
      ) : null}
      {later && (way === "open" || way === "waiting") ? <p className="text-[11px] text-muted-foreground">{later}</p> : null}
    </div>
  );
}

/** What the gateway says of the API way of a card (`cardApiKeys`). */
function apiKeysOf(card: CatalogCard, rows: readonly Connection[] | null, actions: CardActions) {
  const provider = apiProviders(card);
  return cardApiKeys(card, rows, provider ? actions.apiStatus?.[provider] : null);
}

/** FLOW-3: the state of an API for a member who cannot connect it. Words only. */
function ApiAsk({ card, rows, actions }: { card: CatalogCard; rows: readonly Connection[] | null; actions: CardActions }) {
  const keys = apiKeysOf(card, rows, actions);
  const act = keys ? connectionAct(keys, card.api!.label) : null;
  if (!act?.asks) return null;
  return (
    <p className="mt-auto break-words text-[11px] text-muted-foreground" data-api-reconnect="ask">
      {act.line ? `${act.line} ` : ""}
      {ASK_ADMIN_LINE}
    </p>
  );
}

export function ProviderCard({
  card,
  rows,
  tested,
  actions,
  waiting = false,
}: {
  card: CatalogCard;
  rows: readonly Connection[] | null;
  tested: ReadonlySet<string>;
  actions: CardActions;
  /** The connections list still loads: the card holds the place of its buttons. */
  waiting?: boolean;
}) {
  const state = cardState(card, rows, tested, apiKeysOf(card, rows, actions));
  const connected = state === "connected" || state === "configured";
  // WhatsApp stays for each owner of a number, also with no right to manage (D241.18).
  // With no number there is nothing to manage, so its panel has no button.
  const numbers = card.app?.id === "whatsapp";
  const appWay = card.app && (!numbers || actions.services?.has("whatsapp")) ? appLink(card.app, connected) : null;
  const open = (link: CardLink) => (link.service && actions.onService ? actions.onService(link.service) : actions.onGo(link.href));
  const links = actions.canConnect
    ? [appWay, card.key_row ? keyLink(card.key_row, state !== null, actions.services?.get(serviceOf(card.key_row) ?? "") ?? null) : null, card.service ? serviceLink(card.service) : null]
    : [numbers ? appWay : null];
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4" data-card={card.key}>
      <div className="flex items-start gap-3">
        <ServiceLogo service={card.service?.service} label={card.label} domain={card.domain} fallbackIcon={card.app?.id === "mailbox" ? "Mail" : "Plug"} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 className="break-words text-sm font-medium text-foreground">{card.label}</h3>
            <StateChip state={state} />
          </div>
          <p className="mt-1 break-words text-xs text-muted-foreground">{card.line}</p>
        </div>
      </div>
      {waiting ? (
        <div className="mt-auto" data-waiting="">
          <Skeleton className="h-7 w-24 rounded-full" />
        </div>
      ) : null}
      {!waiting && !actions.canConnect && card.api ? <ApiAsk card={card} rows={rows} actions={actions} /> : null}
      {actions.canConnect || links.some(Boolean) ? (
        <div className="mt-auto flex flex-col gap-2">
          {actions.canConnect && card.mcp ? <McpWay card={card} rows={rows} tested={tested} actions={actions} /> : null}
          {actions.canConnect && card.api ? <ApiWayBlock card={card} rows={rows} actions={actions} /> : null}
          {links.map((link) =>
            link ? (
              <div key={link.href}>
                <Button variant="secondary" size="sm" icon={link.service ? "KeyRound" : "ArrowRight"} onClick={() => open(link)}>
                  {link.label}
                </Button>
              </div>
            ) : null,
          )}
          {actions.canConnect && card.guide && actions.onGuide ? (
            <div data-way="onprem">
              <Button variant="secondary" size="sm" icon="Plug" onClick={() => actions.onGuide?.(card.guide!)}>
                {ON_PREM_BUTTON}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

const GRID = "grid grid-cols-1 gap-3 @xl:grid-cols-2 @4xl:grid-cols-3 @7xl:grid-cols-4";

/** A card under "Not on the list?": a server or an API that the catalog does not hold. */
function OtherCard({ title, line, label, onClick }: { title: string; line: string; label: string; onClick: (() => void) | null }) {
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-dashed border-border p-4" data-card="other">
      <div className="min-w-0">
        <h3 className="text-sm font-medium text-foreground">{title}</h3>
        <p className="mt-1 break-words text-xs text-muted-foreground">{line}</p>
      </div>
      {onClick ? (
        <div className="mt-auto">
          <Button variant="secondary" size="sm" icon="Plus" onClick={onClick}>
            {label}
          </Button>
        </div>
      ) : null}
    </li>
  );
}

/** The org's MCP servers, above the cards of the MCP servers filter. */
export function YourServers({
  rows,
  canManage,
  onGo,
  tested = new Set<string>(),
}: {
  rows: readonly Connection[];
  canManage: boolean;
  onGo: (href: string) => void;
  tested?: ReadonlySet<string>;
}) {
  const mine = rows.filter((r) => r.kind === "mcp" && mcpName(r) !== null);
  if (mine.length === 0) return null;
  return (
    <section aria-label="Your servers" className="flex flex-col gap-2">
      <h2 className="text-xs font-medium text-muted-foreground">Your servers</h2>
      <ul className="divide-y divide-border rounded-lg border border-border bg-card">
        {mine.map((row) => {
          const actsAs = actsAsLine(row);
          const state = serverState(row, tested);
          const signin = canManage && waitsForSignin(row, tested);
          return (
            <li key={row.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-foreground">{rowLabel(row)}</div>
                <div className="truncate text-xs text-muted-foreground">
                  {actsAs ?? row.detail?.host ?? mcpName(row)}
                </div>
              </div>
              <StateChip state={state} />
              <Button
                variant={signin ? "primary" : "secondary"}
                size="sm"
                onClick={() => onGo(serverHref(mcpName(row)!, signin, signin && usesOwnApp(mcpName(row)!)))}
              >
                {signin ? (state === "needs_reconnect" ? "Reconnect" : "Finish sign-in") : canManage ? "Manage" : "View"}
              </Button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function CatalogView({
  kind,
  canRead,
  canManage,
  onAddCustom,
  onAddApi,
  onService,
  guideReads = "done",
  guides = [],
  onGuide,
}: {
  /** The filter, from the address. */
  kind: KindFilter;
  canRead: boolean;
  canManage: boolean;
  /** Open the "Custom MCP server" form. */
  onAddCustom: () => void;
  /** Open the form of an API that the catalog does not hold. */
  onAddApi: () => void;
  /** Open the key panel of a service, over this view. */
  onService: (service: string) => void;
  /** The reads that decide the on-prem cards. */
  guideReads?: "waiting" | "failed" | "done";
  /** CONN-10c: the guide entries that the page offers. Each gives an on-prem card in Browse. */
  guides?: readonly GuideEntry[];
  onGuide?: (kind: GuideKind) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [mcpEntry, setMcpEntry] = useState<McpCatalogEntry | null>(null);
  const [apiOpen, setApiOpen] = useState<"salesforce" | "zoho_books" | null>(null);
  const [tested, setTested] = useState<ReadonlySet<string>>(new Set());

  const list = useCachedResource(canRead ? CONNECTIONS_KEY : null, api.getConnections);
  const rows = canRead && list.data !== undefined ? list.data : null;
  const canConnect = canRead && canManage && Boolean(list.data);
  const listWaits = canRead && list.loading && list.data === undefined;
  const books = useCachedResource<BooksStatus | null>(canConnect ? BOOKS_STATUS_KEY : null, api.getBooksStatus);
  const salesforce = useCachedResource(canConnect ? SALESFORCE_STATUS_KEY : null, api.getSalesforceStatus);

  const services = useCachedResource(KEY_SERVICES_KEY, getKeyServices);
  const cards = useMemo(() => {
    const built = buildCards(undefined, undefined, guides);
    // Only a manager sets up a key, so a member gets no card for it.
    return canManage && services.data ? withKeyServices(built, services.data) : built;
  }, [guides, canManage, services.data]);
  const found = useMemo(() => searchCards(cards, query), [cards, query]);
  const shown = useMemo(() => filterKind(found, kind).map((c) => narrowCard(c, kind)), [found, kind]);
  const customServer = kind === "all" || kind === "mcp";
  const otherApi = kind === "all" || kind === "apis";

  const go = (href: string) => router.push(href, { scroll: false });
  const actions: CardActions = {
    canConnect,
    salesforce: apiWay(salesforce.data, Boolean(salesforce.error)),
    books: apiWay(books.data, Boolean(books.error)),
    apiStatus: { salesforce: salesforce.data, zoho_books: books.data },
    onMcp: setMcpEntry,
    onApi: setApiOpen,
    onGo: go,
    onService,
    services: services.data ? new Map(services.data.map((s) => [s.service, s])) : null,
    onGuide,
  };
  const names = list.data
    ? list.data.flatMap((row) => (row.kind === "mcp" ? (mcpName(row) ?? []) : []))
    : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="shrink-0 border-b border-border px-4 py-2">
        <Input
          icon="Search"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={SEARCH_LABEL}
          aria-label={SEARCH_LABEL}
          className="max-w-md"
        />
      </div>
      <FilterPills
        items={kindPills(found, kind).map((p) =>
          // A 0 while the gate still reads would say "none".
          p.id === "onprem" && guideReads === "waiting" ? { id: p.id, label: p.label } : p,
        )}
        activeId={kind}
        onChange={(id) => router.replace(kindHref(id as KindFilter), { scroll: false })}
      />
      <div className="@container min-h-0 flex-1 overflow-y-auto">
        <div className="flex flex-col gap-4 p-4">
          {canRead && list.error && list.data === undefined ? (
            <p role="alert" className="rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {list.error} Your connections are not shown. Reload the page to try again.
            </p>
          ) : null}
          {!canManage ? <p className="text-xs text-muted-foreground">{ONLY_A_MANAGER_CONNECTS}</p> : null}
          {/* M9: a search changes the cards with no click on them. */}
          <p role="status" className="sr-only">
            {query ? `${shown.length} result${shown.length === 1 ? "" : "s"}` : ""}
          </p>
          {kind === "mcp" && !query && rows ? (
            <YourServers rows={rows} canManage={canManage} onGo={go} tested={tested} />
          ) : null}
          {/* Only the MCP filter holds a place for its list. The cards hold their own. */}
          {kind === "mcp" && !query && listWaits ? (
            <div role="status" aria-label="Loading your servers">
              <SkeletonRows count={2} />
            </div>
          ) : null}
          {/* The on-prem cards come from reads of the gateway. "Nothing" waits for their answer. */}
          {shown.length === 0 && kind === "onprem" && guideReads === "waiting" ? (
            <div role="status" aria-label="Loading the on-prem tools">
              <SkeletonRows count={2} />
            </div>
          ) : shown.length === 0 ? (
            <EmptyState
              icon="Search"
              message={
                kind === "onprem" && guideReads === "failed"
                  ? "The on-prem tools did not load. Reload the page to try again."
                  : query
                    ? `Nothing matches "${query}".`
                    : "Nothing to connect here yet."
              }
              action={
                query
                  ? { label: "Clear the search", onClick: () => setQuery("") }
                  : { label: "Show every tool", onClick: () => router.replace(kindHref("all"), { scroll: false }) }
              }
            />
          ) : (
            <section aria-label="Tools">
              <ul className={GRID}>
                {shown.map((card) => (
                  <ProviderCard
                    key={card.key}
                    card={card}
                    rows={rows}
                    tested={tested}
                    actions={actions}
                    waiting={listWaits && canManage}
                  />
                ))}
              </ul>
            </section>
          )}
          {canManage && (customServer || otherApi) ? (
            <section aria-label={NOT_LISTED} className="flex flex-col gap-2">
              <h2 className="text-xs font-medium text-muted-foreground">{NOT_LISTED}</h2>
              <ul className={GRID}>
                {customServer ? (
                  <OtherCard
                    title="Custom MCP server"
                    line="Any other MCP server. You give its address and its key."
                    label="Add a custom server"
                    onClick={canConnect ? onAddCustom : null}
                  />
                ) : null}
                {otherApi ? (
                  <OtherCard
                    title="Another API"
                    line="Any other system with an API. You give its name, then its key."
                    label="Add another API"
                    onClick={canConnect ? onAddApi : null}
                  />
                ) : null}
              </ul>
            </section>
          ) : null}
        </div>
      </div>

      {mcpEntry ? (
        <McpConnectPanel
          key={mcpEntry.id}
          entry={mcpEntry}
          existingNames={names}
          onClose={() => setMcpEntry(null)}
          onSignin={(name) => {
            const own = mcpEntry.signin === "oauth_own_app";
            setMcpEntry(null);
            go(serverHref(name, true, own));
          }}
          onChanged={invalidateConnections}
          onTested={(name, passed) => setTested((prev) => withTest(prev, name, passed))}
        />
      ) : null}
      {apiOpen ? (
        <ConnectApiModal
          focus={apiOpen === "salesforce" ? "api:salesforce" : null}
          status={books.data ?? null}
          onClose={() => {
            setApiOpen(null);
            invalidateConnections();
          }}
          onCustom={() => {
            setApiOpen(null);
            onAddApi();
          }}
        />
      ) : null}
    </div>
  );
}
