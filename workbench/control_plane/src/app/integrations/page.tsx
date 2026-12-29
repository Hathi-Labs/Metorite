"use client";

/**
 * /integrations — the Integrations console (spec: integrations_console.md §7.2, IN-2).
 *
 * It opens with `AppTopBar`, and a rail of views sits beside the content, as
 * the CRM draws it. Connections is the console: one list of every connection,
 * from every app. API keys is an old tab, moved with no change in behaviour.
 * The Email tab is gone. A mailbox is a row in
 * Connections, and the Email app connects it.
 *
 * Every view is a component under `components/`. This file is composition and
 * the access rules: an admin reads (`admin:members:read`), and only a member
 * with `integrations:manage` sees Add, Test and Disconnect (spec §3.5).
 *
 * ⚠️ **The app is open to every member since 2026-10-14** (D-EA-9, WS-55
 * EA-4b). The pane has no feature, so each view gates itself here. The org
 * views need
 * `feature:integrations`. A member without it opens on `?view=agents` and
 * sees only the AI agents view. The org table of that view also needs
 * `integrations:manage`. The gateway refuses each org route anyway.
 *
 * INT-UX (§3.10, task 4698): while the shell read says `integrations_catalog`,
 * the rail holds Browse (the home), Connected and AI agents
 * (`CATALOG_VIEWS`). An address with an ask or a provider return opens
 * Connected. INT-SHAPE (§3.12): how a tool connects is a filter of Browse, so
 * `?view=mcp` and `?view=apis` open Browse on that filter. Rung 2: the key panel
 * of a service (`?service=`) opens over Browse and over Connected.
 *
 * WS-STU I8a (Connect in place): `?add=mcp&name=<server>&return=<path>` opens the Add form with the
 * server name filled in, for a member who may add a server. After the add, the browser goes to the
 * `return` path only when `safeStudioReturn` passes it: a path of this site under `/studio/`. Any
 * other value is dropped, and the page stays here.
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";

import { useCachedResource } from "@/lib/useCachedResource";

import { useAccess } from "@/components/AccessProvider";
import { useMobileDrawer } from "@/components/AppShell";
import { AppTopBar } from "@/components/AppTopBar";
import { ContextMenu } from "@/components/ContextMenu";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useViewMode } from "@/components/ViewModeProvider";
import { railClass, useRailFold } from "@/lib/railFold";
import { ShellJob } from "@/lib/shell/doJob";
import { usePhoneBar, useSheetTab } from "@/lib/shell/phoneBarEvent";
import { useIntegrationsCatalogOn, useShellPrefs } from "@/lib/shell/shellPrefs";

import { canUseFeature } from "@/lib/access";
import { safeStudioReturn } from "@/lib/studio/returnPath";

import AddMcpModal from "./components/AddMcpModal";
import ConnectorDownloadButton from "./components/ConnectorDownloadButton";
import ConnectorPairModal from "./components/ConnectorPairModal";
import ConnectGuideModal from "./components/ConnectGuideModal";
import AgentsView from "./components/AgentsView";
import ApiKeysView, { DiscoverModal } from "./components/ApiKeysView";
import CatalogView from "./components/CatalogView";
import ConnectFromLink from "./components/ConnectFromLink";
import * as api from "./lib/api";
import ConnectionsView, { CONNECTIONS_KEY, invalidateConnections, refreshConnectionsList } from "./components/ConnectionsView";
import IntegrationsRail from "./components/IntegrationsRail";
import KeyDrawer from "./components/KeyDrawer";
import OnPremView from "./components/OnPremView";
import AssistantView from "./components/AssistantView";
import {
  RECONNECT_PARAM,
  TALLY_JOB,
  guideEntries,
  guideKindOf,
  reconnectTarget,
  tallyJobOn,
  withoutReconnect,
  type GuideKind,
} from "./lib/connectGuide";
import { downloadUrl, programName } from "./lib/connectorPairing";
import { READ_DENIED, addMcpAsk, consoleAccess, mcpName, withoutAddMcp, type AddMcpAsk } from "./lib/connections";
import { SERVICE_PARAM, isReturnAddress, kindHref, parseKind, parseView, serviceHref, viewEntry, viewHref, viewLine, visibleViews, type ViewId } from "./lib/views";

/** The views that both rails hold, so an address that names one needs no wait. Keys is in the old rail only. */
const NAMED_VIEWS: readonly string[] = ["connections", "agents", "skills", "onprem"];

function IntegrationsPageInner() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { access, loading: accessLoading, stale: accessStale } = useAccess();
  // INT-SHAPE: the shell read says which rail to draw. Until it answers, the
  // rail holds its place, so its entries never move under a click.
  const shell = useShellPrefs();
  const railWaits = accessLoading || (shell.enabled && !shell.answered && !shell.failed);
  // EA-4b: the org views need the feature. Without it, AI agents only.
  const hasFeature = canUseFeature(access, "integrations");
  const catalog = useIntegrationsCatalogOn();
  const requested = searchParams.get("view");
  // INT-UX: an ask or a provider return lands on Connected, also after its own
  // query leaves the address.
  const returning = isReturnAddress(searchParams);
  const [cameBack, setCameBack] = useState(returning);
  if (returning && !cameBack) setCameBack(true);
  const asked = requested ?? (cameBack ? "connections" : null);
  const consoleGate = consoleAccess(access);
  const canRead = hasFeature && consoleGate.canRead;
  const canManage = hasFeature && consoleGate.canManage;
  const { isMobile } = useViewMode();
  const { open: openDrawer, close: closeDrawer, isOpen: drawerOpen, shows: drawerShows } = useMobileDrawer();
  const rail = useRailFold();
  // The same cached read the Connections view makes: one request. A 404 gives
  // `null`, and then a new MCP server would have no list to land in, so the
  // MCP entry points hide (defence only: the backend ships the list first).
  const list = useCachedResource(canRead ? CONNECTIONS_KEY : null, api.getConnections);
  const mcpOpen = canRead && canManage && list.data !== null;

  // A member without the feature opens on `?view=agents`, so the address
  // says what the page shows. Only after the access resolves.
  useEffect(() => {
    if (accessLoading || hasFeature || requested === "agents" || requested === "skills") return;
    router.replace(viewHref("agents"), { scroll: false });
  }, [accessLoading, hasFeature, requested, router]);
  const [addingMcp, setAddingMcp] = useState(false);
  // LNK-4: the pairing dialog of a local connector.
  const [pairing, setPairing] = useState(false);
  // LCJ-6: "Add another office" on a link row. The name of the row it adds to.
  const [anotherOf, setAnotherOf] = useState<string | null>(null);
  // The server says whether LINK_CONNECTOR_ORGS holds this org. A 404 is off.
  const linkFlag = useCachedResource(canRead && canManage ? "integrations:link-flag" : null, api.getLinkConnectorsFlag);
  const linkOn = mcpOpen && linkFlag.data === true;
  // CONN-10c (task 6331): a failed read is not "off". The Add menu says that the entry did not load.
  const linkFailed = mcpOpen && linkFlag.data === undefined && linkFlag.error !== null;
  // LNK-5: the Download button of the pairing dialog. Read here, so it is known before the dialog opens.
  const downloadFlag = useCachedResource(canRead && canManage ? "integrations:link-download-flag" : null, api.getLinkDownloadFlag);
  // CONN-11f: the macOS button needs its own flag, so it never leads to a 404.
  const downloadMacosFlag = useCachedResource(canRead && canManage ? "integrations:link-download-macos-flag" : null, api.getLinkDownloadMacosFlag);
  const macosOn = linkOn && downloadFlag.data === true && downloadMacosFlag.data === true;
  // CONN-10b (task 6330): the same signal and the same address put the button in the app bar too.
  const downloadHref = linkOn && downloadFlag.data === true ? downloadUrl() : null;
  // LCJ-1: "Connect Tally" and "Connect Business Central", while CONNECT_GUIDE_ORGS holds the org.
  const guideFlag = api.connectGuideOn(list.data);
  const guides = useMemo(() => guideEntries(linkOn, guideFlag), [linkOn, guideFlag]);
  // CONN-10c (task 6331): the On-prem rail entry and the on-prem cards of Browse ride the same gate.
  const onprem = guides.length > 0;
  // `?view=onprem` waits for the reads that decide the gate, so it does not flash the home view first.
  // It waits only while those reads can run: without `canRead` their keys are null, they never
  // settle, and the pane would stay blank. Such a member falls through to the lock state.
  const onpremReads =
    canRead && canManage && !onprem && ((list.data === undefined && !list.error) || (linkFlag.data === undefined && !linkFlag.error));
  const onpremFailed = canRead && canManage && !onprem && Boolean((list.data === undefined && list.error) || (linkFlag.data === undefined && linkFlag.error));
  const onpremWaits = asked === "onprem" && onpremReads;
  const view = parseView(asked, accessLoading || hasFeature, catalog, onprem);
  // No rail rows until the access resolves, so a member never sees the org
  // views flash and go.
  const views = railWaits ? [] : visibleViews(hasFeature, catalog, onprem);
  // Only the home view depends on the shell read. A view that the address names draws at once.
  const paneWaits = accessLoading || onpremWaits || (railWaits && !NAMED_VIEWS.includes(asked ?? ""));
  const [guide, setGuide] = useState<GuideKind | null>(null);
  // LCJ-5: the dialog opened from "Connect again" or from the bell: the name of the link row that
  // pairs again. Its code box takes the focus, and the approval keeps that name. Null: a new link.
  const [guideAgain, setGuideAgain] = useState<string | null>(null);
  const guideOn = guides.length > 0;
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);

  // LCJ-5: the bell's deep link (`?reconnect=<name>`) opens the guide of that link row once, on the
  // code step. Only a row that needs an admin opens it, and only while the guide is on.
  const target = guideOn ? reconnectTarget(searchParams, list.data) : null;
  const reconnectKey = target ? searchParams.toString() : null;
  const [seenReconnect, setSeenReconnect] = useState<string | null>(null);
  if (target && reconnectKey !== null && reconnectKey !== seenReconnect) {
    setSeenReconnect(reconnectKey);
    setGuide(guideKindOf(target));
    setGuideAgain(target.detail?.name ?? null);
  }
  // The address drops the link once the dialog holds it, or once the reads show that nothing opens.
  const asksReconnect = searchParams.get(RECONNECT_PARAM) !== null;
  const reconnectSettled =
    !accessLoading &&
    (!canManage || (list.data !== undefined && (linkFlag.data !== undefined || linkFlag.error !== null)));
  useEffect(() => {
    if (!asksReconnect || (reconnectKey === null && !reconnectSettled)) return;
    router.replace(withoutReconnect(pathname || "/integrations", searchParams), { scroll: false });
  }, [asksReconnect, reconnectKey, reconnectSettled, pathname, router, searchParams]);

  // I8a: Studio's ask opens the Add form once, with the name, when this member may add a server.
  const ask = useMemo(() => addMcpAsk(searchParams), [searchParams]);
  const [prefill, setPrefill] = useState<AddMcpAsk | null>(null);
  const [seenAsk, setSeenAsk] = useState<string | null>(null);
  const askKey = ask && mcpOpen ? searchParams.toString() : null;
  if (askKey !== null && askKey !== seenAsk) {
    setSeenAsk(askKey);
    setPrefill(ask);
    setAddingMcp(true);
  } else if (ask === null && seenAsk !== null) {
    setSeenAsk(null);
  }
  // The address drops the ask once the form holds it, so a reload does not open it again.
  useEffect(() => {
    if (askKey === null) return;
    router.replace(withoutAddMcp(pathname || "/integrations", searchParams), { scroll: false });
  }, [askKey, pathname, router, searchParams]);
  const addRef = useRef<HTMLDivElement | null>(null);

  // INT-SHAPE rung 2: the key panel is in the address, so Back closes it and a reload keeps it.
  const service = catalog && hasFeature && (view === "browse" || view === "connections") ? searchParams.get(SERVICE_PARAM) : null;
  const openService = (name: string) => router.push(serviceHref(searchParams, view, name), { scroll: false });
  const closeService = () => router.replace(serviceHref(searchParams, view, null), { scroll: false });
  const [addingApi, setAddingApi] = useState(false);

  function choose(next: ViewId): void {
    setCameBack(false);
    router.push(viewHref(next, {}, catalog), { scroll: false });
    if (isMobile) closeDrawer();
  }

  function openMenu(): void {
    const r = addRef.current?.getBoundingClientRect();
    // On a phone the bar's Add tab holds the button, so the menu rises from
    // the bottom right, above the bar (the menu clamps to the viewport).
    if (!r) setMenu({ x: window.innerWidth - 220, y: window.innerHeight - 240 });
    else setMenu({ x: r.left, y: r.bottom + 4 });
  }

  // The phone bar (MOB-12): Views opens the views rail, as the title button
  // does, and Add opens the menu. Add hides for a member who cannot manage.
  const [sheetTab, markSheetTab] = useSheetTab(drawerOpen, drawerShows);
  // Views hides when the member has one view or none: a sheet of one row is a
  // dead tap. It stays while access loads, so the bar does not reflow.
  const hide = [
    ...(canManage ? [] : ["integrations-add"]),
    ...(!railWaits && views.length <= 1 ? ["integrations-views"] : []),
  ];
  usePhoneBar({ active: sheetTab, hide });
  // The sheet holds a copy of the entries. So it draws again when they arrive, and it
  // shows a skeleton until then: a tap before the shell read never leaves it empty.
  const viewsKey = views.map((v) => v.id).join();
  const drawnKey = useRef(viewsKey);
  const openViews = () => {
    drawnKey.current = viewsKey;
    markSheetTab("integrations-views");
    openDrawer(
      <nav aria-label="Integrations views" className="p-2">
        {railWaits ? <SkeletonRows count={4} /> : <IntegrationsRail view={view} onSelect={choose} views={views} />}
      </nav>,
    );
  };
  const barRef = useRef({ openViews, openMenu });
  barRef.current = { openViews, openMenu };
  useEffect(() => {
    const h = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "integrations-views") barRef.current.openViews();
      else if (tab === "integrations-add") barRef.current.openMenu();
    };
    window.addEventListener("cc-mobile-nav", h);
    return () => window.removeEventListener("cc-mobile-nav", h);
  }, []);

  useEffect(() => {
    if (sheetTab === "integrations-views" && drawnKey.current !== viewsKey) barRef.current.openViews();
  }, [sheetTab, viewsKey]);

  const actions =
    canManage && !isMobile ? (
      <div className="flex items-center gap-2">
        <ConnectorDownloadButton href={downloadHref} macos={macosOn} />
        <div ref={addRef} data-guide="integrations.add">
          <Button variant="secondary" size="sm" icon="Plus" onClick={openMenu} aria-haspopup="menu">
            Add
          </Button>
        </div>
      </div>
    ) : null;

  const current = viewEntry(view, catalog);

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-background">
      <AppTopBar
        rail={{ open: rail.open, onToggle: rail.toggle, noun: "the views" }}
        // Plain text. On a phone the Views tab opens the rail, so a title that
        // opened it too would repeat a tab (navigation_shell.md §9.2 rule 5).
        title={view === "skills" || (isMobile && !railWaits) ? current.label : "Integrations"}
        subtitle={paneWaits ? undefined : viewLine(view, catalog)}
        actions={actions}
      />

      <div className="flex min-h-0 flex-1 overflow-hidden">
        {!isMobile && rail.open ? (
          <nav
            aria-label="Integrations views"
            className={`w-56 shrink-0 overflow-y-auto border-r border-border bg-card p-2 ${railClass(rail.settled)}`}
          >
            {railWaits ? (
              <SkeletonRows count={4} />
            ) : (
              <IntegrationsRail view={view} onSelect={choose} views={views} />
            )}
          </nav>
        ) : null}

        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {/* FLOW-5: `?connect=<provider>`, the link that the chat gives. */}
          <ConnectFromLink accessLoading={accessLoading || (accessStale && !canManage)} canManage={canManage} onAddApi={() => setAddingApi(true)} />
          {/* The read floor (`admin:members:read`) gates Connections only.
              The other org views need the
              `integrations` feature, which `parseView` checks here since
              the pane lost it (EA-4b). AI agents is every member's view. */}
          {paneWaits ? (
            <div role="status" aria-label="Loading Integrations" className="p-4">
              <SkeletonRows count={6} />
            </div>
          ) : view === "agents" ? (
            <AgentsView canManageOrg={canManage} />
          ) : view === "browse" ? (
            <CatalogView
              kind={parseKind(searchParams)}
              canRead={canRead}
              canManage={canManage}
              onAddCustom={() => setAddingMcp(true)}
              onAddApi={() => setAddingApi(true)}
              onService={openService}
              guides={guides}
              guideReads={onpremReads ? "waiting" : onpremFailed ? "failed" : "done"}
              onGuide={(kind) => {
                setGuide(kind);
                setGuideAgain(null);
              }}
            />
          ) : view === "onprem" ? (
            <OnPremView
              rows={list.data}
              loading={list.loading}
              error={list.error}
              guides={guides}
              onGuide={(kind) => {
                setGuide(kind);
                setGuideAgain(null);
              }}
              onReconnect={(row) => {
                setGuide(guideKindOf(row));
                setGuideAgain(row.detail?.name ?? null);
              }}
              onOpenRow={(name) => router.push(viewHref("connections", { server: name }, catalog), { scroll: false })}
            />
          ) : view === "connections" ? (
            canRead ? (
              <ConnectionsView
                shellWaits={railWaits}
                canManage={canManage}
                catalog={catalog}
                guideOn={guideOn}
                onLinkReconnect={(row) => {
                  setGuide(guideKindOf(row));
                  setGuideAgain(row.detail?.name ?? null);
                }}
                onAddOffice={linkOn ? setAnotherOf : undefined}
                onOpenKey={catalog ? openService : undefined}
                onAddApi={catalog ? () => setAddingApi(true) : undefined}
              />
            ) : (
              <EmptyState icon="Lock" message={READ_DENIED} />
            )
          ) : view === "keys" ? (
            <ApiKeysView canRead={canRead} canManage={canManage} />
          ) : (
            <AssistantView canOpenConnected={hasFeature} />
          )}
        </main>
      </div>

      {menu && (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          autoFocus
          onClose={() => setMenu(null)}
          items={[
            {
              kind: "item" as const,
              label: "Mailbox",
              // Email owns the connect flow (D-EM-1).
              onSelect: () => window.location.assign("/email?connect=1"),
            },
            ...(mcpOpen
              ? [{ kind: "item" as const, label: "MCP server", onSelect: () => setAddingMcp(true) }]
              : []),
            ...(linkOn
              ? [{ kind: "item" as const, label: "Connect a computer", onSelect: () => setPairing(true) }]
              : []),
            ...(linkFailed ? [{ kind: "label" as const, label: api.LINK_FLAG_FAILED }] : []),
            ...guides.map((g) => ({
              kind: "item" as const,
              label: g.label,
              onSelect: () => {
                setGuide(g.kind);
                setGuideAgain(null);
              },
            })),
            {
              kind: "item" as const,
              label: "API key",
              onSelect: () => router.push(catalog ? kindHref("apis") : viewHref("keys")),
            },
          ]}
        />
      )}

      {service ? (
        <KeyDrawer key={service} service={service} canRead={canRead} canManage={canManage} onClose={closeService} />
      ) : null}
      {addingApi && canManage ? (
        <DiscoverModal onClose={() => setAddingApi(false)} onSaved={invalidateConnections} />
      ) : null}

      {mcpOpen && (
        <ShellJob
          id="add-mcp"
          onOpen={() => setAddingMcp(true)}
        />
      )}

      {/* LCJ-1e: the guide `integrations.connect-tally` opens the dialog with
          `?do=connect-tally`. The job mounts only when the Add menu holds
          Connect Tally, so the same gate applies. The command bar has no row
          for it, so it does not wait for the shell bar flag (`ungated`). */}
      {tallyJobOn(guides) && (
        <ShellJob id={TALLY_JOB} ungated onOpen={() => setGuide("tally")} />
      )}

      {(pairing || anotherOf !== null) && (
        <ConnectorPairModal
          rows={list.data ?? null}
          anotherOf={anotherOf}
          {...(anotherOf !== null
            ? { title: "Add another office", description: `Approve the ${programName()} on the other computer. It gets a new name.` }
            : {})}
          download={linkOn && downloadFlag.data === true}
          downloadMacos={macosOn}
          onClose={() => {
            setPairing(false);
            setAnotherOf(null);
          }}
          onPaired={() => {
            invalidateConnections();
            if (view !== "connections") router.push(viewHref("connections", {}, catalog));
          }}
        />
      )}

      {guide && (
        <ConnectGuideModal
          kind={guide}
          rows={list.data ?? null}
          download={linkOn && downloadFlag.data === true}
          downloadMacos={macosOn}
          codeFocus={guideAgain !== null}
          reconnectName={guideAgain}
          onClose={() => setGuide(null)}
          onPoll={refreshConnectionsList}
          onPaired={() => {
            invalidateConnections();
            // CONN-10c: On-prem lists the new computer too, so the page stays there.
            if (view !== "connections" && view !== "onprem") router.push(viewHref("connections", {}, catalog));
          }}
        />
      )}

      {addingMcp && (
        <AddMcpModal
          existingNames={
            list.data
              ? list.data.flatMap((row) => (row.kind === "mcp" ? (mcpName(row) ?? []) : []))
              : null
          }
          initialName={prefill?.name}
          backToStudio={prefill?.returnTo != null}
          onClose={() => {
            setAddingMcp(false);
            setPrefill(null);
          }}
          onAdded={() => {
            setAddingMcp(false);
            invalidateConnections();
            // I8a: back to the step of Studio that asked, through the one guard. A full load, so
            // Studio reads the connection fresh and shows it met.
            const back = safeStudioReturn(prefill?.returnTo);
            setPrefill(null);
            if (back) {
              window.location.assign(back);
              return;
            }
            if (view !== "connections") router.push(viewHref("connections", {}, catalog));
          }}
        />
      )}
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <Suspense fallback={null}>
      <IntegrationsPageInner />
    </Suspense>
  );
}
