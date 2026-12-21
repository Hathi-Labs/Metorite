"use client";

/**
 * Browse, the MCP servers page and the API connections page (INT-UX,
 * `integrations_console.md` §3.10). One component, because each page is the
 * same cards over one search, with another set of cards.
 *
 * Rights (§3.10.2): the org rows and each state chip need
 * `admin:members:read`. Each connect control needs `integrations:manage` and a
 * connections list that answered. Words and rules: `lib/catalog.ts`.
 */

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import FilterPills from "@/components/FilterPills";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import { Skeleton, SkeletonRows } from "@/components/ui/Skeleton";
import type { McpCatalogEntry } from "@/lib/connectors";
import { useCachedResource } from "@/lib/useCachedResource";
import { productName } from "@/lib/brand";

import * as api from "../lib/api";
import { chatLaterLine, type BooksStatus } from "../lib/apiConnect";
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
  usesOwnApp,
  waitsForSignin,
  withTest,
  type ApiWay,
  type CardState,
  type CatalogCard,
  type KindFilter,
  type PluginRow,
} from "../lib/catalog";
import type { GuideEntry, GuideKind } from "../lib/connectGuide";
import { actsAsLine, mcpName, rowLabel, type Connection } from "../lib/connections";
import { viewHref } from "../lib/views";
import { ConnectApiModal } from "./ApiConnect";
import { BOOKS_STATUS_KEY } from "./ApiKeysView";
import { ConnectionState } from "./ConnectionList";
import { CONNECTIONS_KEY, invalidateConnections } from "./ConnectionsView";
import McpConnectPanel from "./McpConnectPanel";
import ServiceLogo from "./ServiceLogo";

export type CatalogMode = "browse" | "mcp" | "apis";

const SALESFORCE_STATUS_KEY = "integrations:api-salesforce";
const PLUGINS_KEY = "integrations:plugins";

const SEARCH_LABEL: Record<CatalogMode, string> = {
  browse: "Search apps, MCP servers, APIs and plugins",
  mcp: "Search MCP servers",
  apis: "Search API connections",
};

/** Task 5232: the button of an API row that needs a reconnect. */
export const API_AGAIN_BUTTON = "Connect again";

export const ONLY_A_MANAGER_CONNECTS = "Only an admin who manages integrations can connect a tool.";

async function getPlugins(): Promise<PluginRow[]> {
  const res = await fetch("/api/integrations/plugins");
  if (!res.ok) return [];
  const body: unknown = await res.json().catch(() => []);
  return Array.isArray(body) ? (body as PluginRow[]) : [];
}

function StateChip({ state }: { state: CardState | "disconnected" | null }) {
  if (state === null) return null;
  if (state === "added") return <Badge size="md">{ADDED_LABEL}</Badge>;
  return <ConnectionState status={state} />;
}

export interface CardActions {
  /** Each connect control. False hides them all. */
  canConnect: boolean;
  salesforce: ApiWay;
  books: ApiWay;
  onMcp: (entry: McpCatalogEntry) => void;
  onApi: (provider: "salesforce" | "zoho_books") => void;
  onGo: (href: string) => void;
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
  // Task 5232 (owner 2026-12-05): a row that is disconnected or needs a
  // reconnect is no live connection. "Manage API" led to a side panel with no
  // connect act, so an admin who disconnected by mistake could not connect
  // again. Such a row now offers the connect dialog, as no row does.
  const mine = (rows ?? []).filter((r) => r.kind !== "mcp" && r.provider === row.id);
  const connected = mine.some((r) => r.status !== "disconnected" && r.status !== "needs_reconnect");
  const again = !connected && mine.some((r) => r.status === "needs_reconnect");
  const later = chatLaterLine(row);
  return (
    <div className="flex flex-col gap-1" data-way="api">
      {way === "off" || way === "unknown" ? (
        <p className="text-[11px] text-muted-foreground" data-way-off="">
          {way === "off" ? WAY_OFF_LINE : WAY_UNKNOWN_LINE}
        </p>
      ) : (
        <div>
          {connected ? (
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
              {again ? API_AGAIN_BUTTON : API_BUTTON}
            </Button>
          )}
        </div>
      )}
      {later && (way === "open" || way === "waiting") ? <p className="text-[11px] text-muted-foreground">{later}</p> : null}
    </div>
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
  const state = cardState(card, rows, tested);
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4" data-card={card.key}>
      <div className="flex items-start gap-3">
        <ServiceLogo label={card.label} domain={card.domain} fallbackIcon={card.plugin ? "Puzzle" : "Plug"} />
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
      {actions.canConnect ? (
        <div className="mt-auto flex flex-col gap-2">
          {card.mcp ? <McpWay card={card} rows={rows} tested={tested} actions={actions} /> : null}
          {card.api ? <ApiWayBlock card={card} rows={rows} actions={actions} /> : null}
          {[card.app ? appLink(card.app) : null, card.key_row ? keyLink(card.key_row) : null].map((link) =>
            link ? (
              <div key={link.href}>
                <Button variant="secondary" size="sm" icon="ArrowRight" onClick={() => actions.onGo(link.href)}>
                  {link.label}
                </Button>
              </div>
            ) : null,
          )}
          {card.guide && actions.onGuide ? (
            <div data-way="onprem">
              <Button variant="secondary" size="sm" icon="Plug" onClick={() => actions.onGuide?.(card.guide!)}>
                {ON_PREM_BUTTON}
              </Button>
            </div>
          ) : null}
          {card.plugin ? (
            <div>
              <Button variant="secondary" size="sm" icon="ArrowRight" onClick={() => actions.onGo(viewHref("plugins", {}, true))}>
                Open in Plugins
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/** The last card of a grid: a server or an API that the catalog does not hold. */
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

/** The org's MCP servers, above the cards of the MCP servers page. */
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
  mode,
  canRead,
  canManage,
  onAddCustom,
  guides = [],
  onGuide,
}: {
  mode: CatalogMode;
  canRead: boolean;
  canManage: boolean;
  /** Open the "Custom MCP server" form. */
  onAddCustom: () => void;
  /** CONN-10c: the guide entries that the page offers. Each gives an on-prem card in Browse. */
  guides?: readonly GuideEntry[];
  onGuide?: (kind: GuideKind) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<KindFilter>("all");
  const [mcpEntry, setMcpEntry] = useState<McpCatalogEntry | null>(null);
  const [apiOpen, setApiOpen] = useState<"salesforce" | "zoho_books" | null>(null);
  const [tested, setTested] = useState<ReadonlySet<string>>(new Set());

  const list = useCachedResource(canRead ? CONNECTIONS_KEY : null, api.getConnections);
  const rows = canRead && list.data !== undefined ? list.data : null;
  const canConnect = canRead && canManage && Boolean(list.data);
  const listWaits = canRead && list.loading && list.data === undefined;
  const books = useCachedResource<BooksStatus | null>(canConnect ? BOOKS_STATUS_KEY : null, api.getBooksStatus);
  const salesforce = useCachedResource(canConnect ? SALESFORCE_STATUS_KEY : null, api.getSalesforceStatus);
  const plugins = useCachedResource(mode === "browse" ? PLUGINS_KEY : null, getPlugins);

  // A new page starts with its own search.
  useEffect(() => {
    setQuery("");
    setKind("all");
  }, [mode]);

  const cards = useMemo(() => {
    const all = buildCards(plugins.data ?? [], undefined, undefined, mode === "browse" ? guides : []);
    const held = mode === "browse" ? all : all.filter((c) => (mode === "mcp" ? c.mcp : c.api) !== null);
    return held.map((c) => narrowCard(c, mode));
  }, [plugins.data, mode, guides]);
  const found = useMemo(() => searchCards(cards, query), [cards, query]);
  const shown = mode === "browse" ? filterKind(found, kind) : found;

  const go = (href: string) => router.push(href, { scroll: false });
  const actions: CardActions = {
    canConnect,
    salesforce: apiWay(salesforce.data, Boolean(salesforce.error)),
    books: apiWay(books.data, Boolean(books.error)),
    onMcp: setMcpEntry,
    onApi: setApiOpen,
    onGo: go,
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
          placeholder={SEARCH_LABEL[mode]}
          aria-label={SEARCH_LABEL[mode]}
          className="max-w-md"
        />
      </div>
      {mode === "browse" ? (
        <FilterPills items={kindPills(found)} activeId={kind} onChange={(id) => setKind(id as KindFilter)} />
      ) : null}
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
          {mode === "mcp" && !query && rows ? (
            <YourServers rows={rows} canManage={canManage} onGo={go} tested={tested} />
          ) : null}
          {/* Only the MCP page holds a place for its list. The cards hold their own. */}
          {mode === "mcp" && !query && listWaits ? (
            <div role="status" aria-label="Loading your servers">
              <SkeletonRows count={2} />
            </div>
          ) : null}
          {shown.length === 0 && mode !== "mcp" ? (
            <EmptyState
              icon="Search"
              message={`Nothing matches "${query}".`}
              hint={`${productName()} connects an MCP server or an API that is not on this list too.`}
              action={{ label: "Clear the search", onClick: () => setQuery("") }}
            />
          ) : (
            <section aria-label={mode === "mcp" ? "Add a server" : "Providers"} className="flex flex-col gap-2">
              {mode === "mcp" ? <h2 className="text-xs font-medium text-muted-foreground">Add a server</h2> : null}
              {shown.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No listed server matches &quot;{query}&quot;. Add it as a custom server.
                </p>
              ) : null}
              <ul className="grid grid-cols-1 gap-3 @xl:grid-cols-2 @4xl:grid-cols-3 @7xl:grid-cols-4">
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
                {mode === "mcp" ? (
                  <OtherCard
                    title="Custom MCP server"
                    line="Add a server that is not on this list. You give its address and its key."
                    label="Add a custom server"
                    onClick={canConnect ? onAddCustom : null}
                  />
                ) : null}
                {mode === "apis" ? (
                  <OtherCard
                    title="Another API"
                    line="Add an API that is not on this list, from the Keys view."
                    label="Add another API"
                    onClick={canConnect ? () => go(viewHref("keys", {}, true)) : null}
                  />
                ) : null}
              </ul>
            </section>
          )}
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
            go(viewHref("keys", {}, true));
          }}
        />
      ) : null}
    </div>
  );
}
