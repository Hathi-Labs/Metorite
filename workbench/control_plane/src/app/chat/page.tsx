"use client";

import Button from "@/components/ui/Button";
import OverflowTip from "@/components/ui/OverflowTip";
import Icon from "@/components/Icon";
import { useState, useEffect, useCallback, useMemo, useRef, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";
import BreathingCharacter, { characterForAgent } from "@/components/BreathingCharacter";
import {
  getSessions,
  upsertSession,
  deleteSession,
  createSession,
  enrichSession,
  fetchAndMergeSessionsFromDb,
  isUnresolvedAgent,
  type ChatSession,
} from "@/lib/sessions";
import {
  buildEmailAssistantPersona,
  type PersonaAccountSettings,
} from "@/app/email/lib/emailAssistantPersona";
import { askDeleteChat } from "@/lib/chatDelete";
import { getAssistantSettings } from "@/app/email/lib/api";
import { EMAIL_CHAT_TIER } from "@/app/email/lib/assistantSettings";
import AgentChat from "@/components/AgentChat";
import { AppTopBar } from "@/components/AppTopBar";
import { useChatScope, useRestoredSessionGuard } from "@/hooks/useChatSessions";
import { carriedText, findSession, recoverRefused, recoveredNotice, type RailPick } from "@/lib/railSessions";
import { CHAT_GONE_NOTICE, OPEN_CHAT_JOB } from "@/lib/runActivity";
import { AgentAvatar, useAgentAvatars } from "@/components/AgentAvatar";
import type { ArtifactEntry } from "@/hooks/useAgentChat";
import ArtifactSidebar, { type FileEntry } from "@/components/ArtifactSidebar";
import ArtifactViewerModal from "@/components/ArtifactViewerModal";
import SidePanelEditor from "@/components/SidePanelEditor";
import { openDoc } from "@/lib/sidePanelStore";
import { autoOpenArtifact, syncPanelToSession } from "@/lib/autoOpenArtifact";
import { isQuietItemChat, mergeFileEntry } from "@/lib/shell/chatHistory";
import FileUploadButton from "@/components/FileUploadButton";
import { useViewMode } from "@/components/ViewModeProvider";
import { useMobileDrawer } from "@/components/AppShell";
import { usePhoneBar, useSheetTab } from "@/lib/shell/phoneBarEvent";
import { useActiveSessions, useNeedsInputIds, useUnreadIds } from "@/hooks/useActiveSessions";
import SessionRunDot from "@/components/SessionRunDot";
import { useChatMemories } from "@/hooks/useChatMemories";
import { useTierRouted } from "@/hooks/useTierRouted";
import {
  CHAT_AGENT,
  agentPickerShows,
  chatAgentChoice,
  governedModelProps,
  initialChatOpen,
  newChatAction,
  tierRoutingUiOn,
} from "@/lib/tierRouting";
import type { AgentEntry } from "@/app/api/agent/list/route";
import { offeredAgents } from "@/lib/offeredAgents";
import type { IntegrationStatus } from "@/app/api/integrations/status/route";
import { filterWord, shellBarOn } from "@/lib/shell/registry";
import { ShellJob, jobFields } from "@/lib/shell/doJob";
import { openAssistant, useAssistant } from "@/lib/shell/assistant";
import { reminderParam } from "@/lib/shell/reminderOpen";
import { shellChatOn } from "@/lib/shell/chatFlag";
import { productName } from "@/lib/brand";
import { companyName } from "@/lib/brandText";
import { DESIGN_REFRESH } from "@/lib/designRefresh";

// Agent names that receive the Metorite persona (general-purpose brain).
// All agents get persistent Mem0 memory — conversations are saved to Mem0
// regardless of agent type; memories are managed at /memory.
const PERSONA_AGENTS = new Set(["orchestrator", "default"]);

// Metorite persona injected as system context for the default agent.
// AROH-3: the self-name is this build's product name (`lib/brand.ts`).
const METORITE_PERSONA =
  `You are ${productName()}, the AI operations brain for ${companyName()}. You help the team ` +
  "with tasks, project tracking, the sales pipeline, and company intelligence. You have " +
  "access to memories from past conversations — use them for continuity. When you take " +
  "actions that modify company data, confirm before proceeding. Be concise and direct.";

// ---------------------------------------------------------------------------
// Agent picker modal — shown on "+ New session"
// ---------------------------------------------------------------------------

/**
 * One agent card in the picker: two columns — the agent's CHARACTER on the
 * left at full card height (breathing, so the persona reads as alive), and
 * everything about the agent on the right with the description clamped to a
 * couple of lines so long personas never blow the card up.
 */
function AgentPickerCard({
  name,
  displayName,
  description,
  avatarId,
  badge,
  needsSetup,
  tags,
  onClick,
}: {
  name: string;
  displayName: string;
  description?: string;
  avatarId?: string | null;
  badge?: { label: string; className: string };
  needsSetup?: boolean;
  tags?: string[];
  onClick: () => void;
}) {
  const char = characterForAgent(name, avatarId);
  return (
    <button
      onClick={onClick}
      className="group flex w-full items-stretch overflow-hidden rounded-lg border border-border bg-secondary/40 text-left hover:border-primary/40 hover:bg-secondary tech-transition"
    >
      {/* Character column — full height of the card */}
      <div className="flex w-16 shrink-0 items-center justify-center self-stretch border-r border-border/60 bg-background/40 group-hover:bg-primary/5 tech-transition">
        <BreathingCharacter
          char={char}
          box={60}
          fallback={
            <AgentAvatar
              libraryId={avatarId}
              size={34}
              fallback={<Icon name="Bot" size={22} className="text-muted-foreground/70" />}
            />
          }
        />
      </div>
      {/* Info column */}
      <div className="min-w-0 flex-1 px-3.5 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="text-sm font-medium text-foreground truncate">{displayName}</div>
          <div className="flex items-center gap-1.5 shrink-0">
            {badge && (
              <span className={`text-[10px] px-1.5 py-0.5 rounded-full whitespace-nowrap ${badge.className}`}>
                {badge.label}
              </span>
            )}
            {needsSetup && (
              <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-destructive/10 text-destructive border border-destructive/30 whitespace-nowrap">
                ⚙ Setup needed
              </span>
            )}
          </div>
        </div>
        {(tags?.length ?? 0) > 0 && (
          <div className="mt-1 flex items-center gap-1.5 flex-wrap">
            {tags!.slice(0, 3).map((t) => (
              <span key={t} className="text-[10px] px-1.5 py-0.5 rounded bg-muted text-muted-foreground whitespace-nowrap">
                {t}
              </span>
            ))}
          </div>
        )}
        {description && (
          <div className="text-xs text-muted-foreground mt-1 line-clamp-2 leading-relaxed">
            {description}
          </div>
        )}
      </div>
    </button>
  );
}

function AgentPickerModal({
  repairing,
  onSelect,
  onClose,
}: {
  /** The picker names the agent of a conversation that exists. */
  repairing: boolean;
  onSelect: (agentName: string, description?: string, agentEntry?: AgentEntry) => void;
  onClose: () => void;
}) {
  const [agents, setAgents] = useState<AgentEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const agentAvatars = useAgentAvatars();
  // Integration statuses fetched in background to show "needs setup" badges
  const [allStatuses, setAllStatuses] = useState<IntegrationStatus[]>([]);

  useEffect(() => {
    fetch("/api/agent/list")
      .then((r) => r.json())
      .then((data: AgentEntry[]) => setAgents(data))
      .catch(() => {})
      .finally(() => setLoading(false));
    // Fetch integration statuses in background for badges
    fetch("/api/integrations/status")
      .then((r) => r.json())
      .then((data: IntegrationStatus[]) => setAllStatuses(data))
      .catch(() => {});
  }, []);

  // RSA-3 row M: a new chat offers no retired agent. A repair draws each one,
  // because the old conversation may belong to a retired agent.
  const shown = repairing ? agents : offeredAgents(agents);

  /** True when all mandatory integrations for this agent are already configured. */
  function isReady(agent: AgentEntry): boolean {
    if (!agent.integrations?.length) return true;
    if (!allStatuses.length) return true; // not loaded yet — optimistic
    return agent.integrations.every((svc) => {
      const s = allStatuses.find((st) => st.service === svc);
      return !s || s.configured;
    });
  }

  const handleAgentClick = (agent: AgentEntry) => {
    // Always allow — missing integrations are surfaced as a banner inside the
    // chat window so users can configure them conversationally.
    onSelect(agent.name, agent.description, agent);
  };

  const needsSetupBadge = (agent: AgentEntry) =>
    allStatuses.length > 0 && !isReady(agent);

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-xl glass:rounded-[16px] border border-border bg-card p-5 shadow-2xl tech-glass-subtle flex flex-col max-h-[85vh]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between shrink-0">
          <div>
            <div className="text-base font-semibold text-foreground">New session</div>
            <div className="text-xs text-muted-foreground mt-0.5">Choose an agent to chat with</div>
          </div>
          <Button variant="text" size="none" layout="" onClick={onClose} className="text-sm">
            ✕
          </Button>
        </div>

        <div className="overflow-y-auto flex-1 min-h-0 -mr-2 pr-2">
        {/* Default — Metorite */}
        <div className="mb-2">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground/70 mb-1.5 glass:normal-case glass:tracking-normal glass:text-footnote glass:text-muted-foreground">
            Default
          </div>
          <AgentPickerCard
            name="orchestrator"
            displayName={productName()}
            description="General-purpose AI company brain — tasks, projects, sales pipeline, and company intelligence."
            avatarId={agentAvatars["orchestrator"]}
            onClick={() => onSelect("orchestrator", `${productName()} — AI company brain`)}
          />
        </div>

        {/* Copilot SDK Agents — talk directly to GitHub Copilot SDK */} 
        <div className="mt-4">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground/70 mb-1.5 glass:normal-case glass:tracking-normal glass:text-footnote glass:text-muted-foreground">
            Copilot SDK agents
          </div>
          {loading ? (
            <div className="text-xs text-muted-foreground py-2 text-center">Loading agents…</div>
          ) : (
            <div className="flex flex-col gap-1.5">
              {shown.filter(a => a.agent_runtime === "github-copilot").map((a) => (
                <AgentPickerCard
                  key={a.name}
                  name={a.name}
                  displayName={a.display_name || a.name}
                  description={a.description}
                  avatarId={agentAvatars[a.name]}
                  badge={{
                    label: "Copilot SDK",
                    className: "border border-primary/40 bg-primary/10 text-primary",
                  }}
                  needsSetup={needsSetupBadge(a)}
                  tags={a.tags}
                  onClick={() => handleAgentClick(a)}
                />
              ))}
              {shown.filter(a => a.agent_runtime === "github-copilot").length === 0 && (
                <div className="text-xs text-muted-foreground py-1">No Copilot SDK agents registered</div>
              )}
            </div>
          )}
        </div>

        {/* MAF Agents — run through Microsoft Agent Framework */}
        <div className="mt-4">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground/70 mb-1.5 glass:normal-case glass:tracking-normal glass:text-footnote glass:text-muted-foreground">
            MAF agents
          </div>
          {loading ? (
            <div className="text-xs text-muted-foreground py-2 text-center">Loading agents…</div>
          ) : (
            <div className="flex flex-col gap-1.5">
              {shown.filter(a => a.agent_runtime !== "github-copilot").map((a) => (
                <AgentPickerCard
                  key={a.name}
                  name={a.name}
                  displayName={a.display_name || a.name}
                  description={a.description}
                  avatarId={agentAvatars[a.name]}
                  badge={{
                    label: "MAF",
                    className: "border border-accent/40 bg-accent/10 text-accent",
                  }}
                  needsSetup={needsSetupBadge(a)}
                  tags={a.tags}
                  onClick={() => handleAgentClick(a)}
                />
              ))}
            </div>
          )}
        </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Session list — grouped by agent with accordion sections
// ---------------------------------------------------------------------------

/** Compact "2h" / "3d" relative timestamp for the conversation list. */
function relTime(iso?: string): string {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  if (s < 7 * 86400) return `${Math.floor(s / 86400)}d`;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function SessionList({
  sessions,
  activeId,
  activeRunIds,
  unreadIds,
  needsInputIds,
  onSelect,
  onNew,
  onDelete,
  agentAliases,
}: {
  sessions: ChatSession[];
  activeId: string;
  activeRunIds: Set<string>;
  /** Chats with a reply the member has not read (WS-51 S5). */
  unreadIds: ReadonlySet<string>;
  needsInputIds: ReadonlySet<string>;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  /** canonical agent name → friendly display name, for group headers. */
  agentAliases?: Record<string, string>;
}) {
  const agentAvatars = useAgentAvatars();
  // Client-side filter over title/preview/agent — no backend involved.
  const [query, setQuery] = useState("");
  const visibleSessions = useMemo(() => {
    const q = query.trim().toLowerCase();
    // NDG-3: an item chat that nobody wrote in stays out of the list.
    const listed = sessions.filter((s) => s.id === activeId || !isQuietItemChat(s));
    if (!q) return listed;
    return listed.filter((s) =>
      [s.title ?? s.name, s.lastPreview ?? "", s.agentName]
        .join(" ").toLowerCase().includes(q),
    );
  }, [sessions, query, activeId]);
  // Group sessions by agentName
  const groups = useMemo(() => {
    const map = new Map<string, ChatSession[]>();
    for (const s of visibleSessions) {
      const list = map.get(s.agentName) ?? [];
      list.push(s);
      map.set(s.agentName, list);
    }
    // Sort groups: active agent first, then alphabetically
    const entries = Array.from(map.entries());
    const activeAgent = sessions.find((s) => s.id === activeId)?.agentName;
    entries.sort(([a], [b]) => {
      if (a === activeAgent) return -1;
      if (b === activeAgent) return 1;
      return a.localeCompare(b);
    });
    return entries;
  }, [visibleSessions, sessions, activeId]);

  // Track which accordion sections are expanded (empty = all collapsed by default).
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  // Auto-expand the active agent's group when activeId changes.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    const activeAgent = sessions.find((s) => s.id === activeId)?.agentName;
    if (activeAgent) {
      setExpanded((prev) => {
        if (prev.has(activeAgent)) return prev;
        const next = new Set(prev);
        next.add(activeAgent);
        return next;
      });
    }
  }, [activeId, sessions]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const toggleAgent = (agent: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(agent)) next.delete(agent);
      else next.add(agent);
      return next;
    });
  };

  if (sessions.length === 0) {
    return (
      <div className="flex flex-col gap-1" {...(DESIGN_REFRESH ? { "data-chat-sessions": "" } : {})}>
        <button
          onClick={onNew}
          className="mb-2 w-full rounded-md bg-primary/10 border border-primary/30 px-3 py-2 text-left text-sm font-medium text-primary hover:bg-primary/15 tech-transition"
        >
          + New conversation
        </button>
        <p className="px-1 text-xs text-muted-foreground">No conversations yet.</p>
      </div>
    );
  }

  const searching = query.trim().length > 0;

  return (
    <div className="flex flex-col gap-1" {...(DESIGN_REFRESH ? { "data-chat-sessions": "" } : {})}>
      <button
        onClick={onNew}
        className="mb-1.5 w-full rounded-md bg-primary/10 border border-primary/30 px-3 py-2 text-left text-sm font-medium text-primary hover:bg-primary/15 tech-transition"
      >
        + New conversation
      </button>

      {/* Search — client-side filter over titles, previews, and agent names. */}
      <div className="relative mb-1.5">
        <Icon name="Search" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground/60" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={`${filterWord()} conversations…`}
          aria-label={shellBarOn() ? "Filter conversations" : undefined}
          data-page-filter={shellBarOn() ? "conversations" : undefined}
          className="w-full rounded-md border border-border bg-background/60 py-1.5 pl-8 pr-2 text-xs text-foreground placeholder:text-muted-foreground/60 focus:border-primary/50 focus:outline-none tech-transition"
        />
      </div>
      {searching && groups.length === 0 && (
        <p className="px-1 py-2 text-xs text-muted-foreground">No matches.</p>
      )}

      {groups.map(([agentName, agentSessions]) => {
        const isExpanded = searching || expanded.has(agentName);
        const isActiveAgent = agentSessions.some((s) => s.id === activeId);
        const count = agentSessions.length;
        const groupRunning = agentSessions.some((s) => activeRunIds.has(s.id));

        return (
          <div key={agentName} className="mb-1">
            {/* Accordion header — the agent's character fronts its group */}
            <button
              onClick={() => toggleAgent(agentName)}
              {...(DESIGN_REFRESH ? { "data-chat-agent-group": "" } : {})}
              className={`w-full flex items-center gap-2 rounded-md px-2 py-1.5 text-left transition-colors ${
                isActiveAgent
                  ? "bg-secondary/60 text-foreground"
                  : "text-muted-foreground hover:bg-secondary/40 hover:text-foreground"
              }`}
            >
              <span className="text-[10px] transition-transform duration-150 shrink-0" style={{ transform: isExpanded ? "rotate(0deg)" : "rotate(-90deg)" }}>
                ▼
              </span>
              <span className={`shrink-0 rounded-full ${groupRunning ? "ring-2 ring-success/60" : ""}`}>
                <AgentAvatar
                  libraryId={agentAvatars[agentName] ?? agentName}
                  size={18}
                  fallback={<Icon name="Bot" size={14} className="text-muted-foreground/60" />}
                />
              </span>
              <span className="flex-1 text-xs font-medium truncate">
                {agentAliases?.[agentName] || agentName}
              </span>
              {/* Active run count badge */}
              {groupRunning && (
                <span className="flex items-center gap-1 text-[10px] text-success shrink-0" title="Agent is running">
                  <span className="inline-block w-1.5 h-1.5 rounded-full bg-success motion-safe:animate-pulse" />
                  {agentSessions.filter((s) => activeRunIds.has(s.id)).length}
                </span>
              )}
              {/* WS-51 S5: a folded group still says that a reply waits. */}
              {!groupRunning && agentSessions.some((s) => unreadIds.has(s.id)) && (
                <SessionRunDot running={false} unread />
              )}
              <span className="text-[10px] text-muted-foreground tabular-nums shrink-0">
                {count}
              </span>
            </button>

            {/* Sessions for this agent */}
            {isExpanded && (
              <div className="mt-1 ml-2.5 flex flex-col gap-0.5 border-l border-border/60 pl-1.5" {...(DESIGN_REFRESH ? { "data-chat-session-rows": "" } : {})}>
                {agentSessions.map((s) => {
                  const isActive = s.id === activeId;
                  // Muted text on the tint of the open row is under 4.5:1.
                  const meta = isActive ? "text-foreground/80" : "text-muted-foreground";
                  return (
                    <div
                      key={s.id}
                      {...(DESIGN_REFRESH ? { "data-chat-session": isActive ? "active" : "" } : {})}
                      className={`group relative flex items-start justify-between rounded-md py-2 pl-3 pr-1.5 cursor-pointer tech-transition ${
                        isActive
                          ? "bg-primary/10 text-sidebar-foreground"
                          : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground"
                      }`}
                      onClick={() => onSelect(s.id)}
                    >
                      {/* Active accent bar */}
                      {isActive && (
                        <span className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-primary" />
                      )}
                      {/* A real button, so Tab reaches the row and Enter opens it (QA-1).
                          Its press goes up to the row, which holds the one handler. */}
                      <button
                        type="button"
                        data-open-conversation=""
                        aria-current={isActive || undefined}
                        className="block min-w-0 flex-1 cursor-pointer space-y-0.5 text-left"
                      >
                        <span className="flex items-center gap-1.5 text-xs leading-snug">
                          <SessionRunDot running={activeRunIds.has(s.id)} unread={unreadIds.has(s.id)} needsInput={needsInputIds.has(s.id)} />
                          {/* A cut title shows whole in a tip (owner, 2026-10-10). The
                              row stays a two-line card, so only this line gets it. */}
                          <OverflowTip
                            text={s.title ?? s.name}
                            className={`flex-1 ${isActive ? "font-semibold text-foreground" : "font-medium"}`}
                          />
                          {/* Shared rooms look different at a glance. A count
                              rather than a generic icon, because "who else is
                              in here" is the question the badge answers. */}
                          {(s.participantCount ?? 0) > 1 && (
                            <span
                              className="inline-flex shrink-0 items-center gap-0.5 text-[10px] text-primary/80"
                              title={
                                s.isOwner === false
                                  ? "Shared with you"
                                  : `Shared · ${s.participantCount} in the room`
                              }
                            >
                              <Icon name="Users" className="h-2.5 w-2.5" />
                              {s.participantCount}
                            </span>
                          )}
                          <span className={`shrink-0 text-[10px] ${meta} tabular-nums`}>
                            {relTime(s.updatedAt)}
                          </span>
                        </span>
                        {s.lastPreview ? (
                          <span className={`block truncate text-[10px] leading-snug ${meta}`}>
                            {s.lastPreview}
                          </span>
                        ) : (
                          <span className={`block text-[10px] leading-snug ${meta}`}>
                            {s.messageCount > 0 ? `${s.messageCount} msgs` : "New"}
                          </span>
                        )}
                      </button>
                      {/* Delete — hover-revealed on pointer devices to keep rows
                          clean, but ALWAYS visible on touch (no hover exists, so
                          the button was unreachable on mobile). */}
                      <button
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          onDelete(s.id);
                        }}
                        className="ml-1 shrink-0 rounded-md p-1.5 text-muted-foreground/60 reveal-on-hover hover:text-destructive hover:bg-destructive/10 transition-all"
                        title="Delete conversation"
                        aria-label="Delete conversation"
                      >
                        <Icon name="Trash2" className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page root
// ---------------------------------------------------------------------------

function ChatPageInner() {
  const searchParams = useSearchParams();
  const { data: nextAuthSession } = useSession();
  const userId: string = nextAuthSession?.user?.email ?? "dev@fracktal.in";

  const { isMobile } = useViewMode();
  const {
    open: openDrawer, close: closeDrawer, isOpen: drawerIsOpen, shows: drawerShows,
  } = useMobileDrawer();
  // The place tab whose sheet shows is selected in the bar (MOB-12).
  const [sheetTab, markSheetTab] = useSheetTab(drawerIsOpen, drawerShows);
  usePhoneBar({ active: sheetTab });
  // The bar's "New chat" tab starts a chat as the page's own button does.
  const newChatRef = useRef<() => void>(() => {});
  const activeRunIds = useActiveSessions();
  // WS-51 S5: a chat whose run ended while the member looked away.
  const unreadIds = useUnreadIds();
  const needsInputIds = useNeedsInputIds();

  // Refs to hold drawer content (defined later in render).
  const conversationsRef = useRef<React.ReactNode>(null);
  const filesRef = useRef<React.ReactNode>(null);
  // Which tab's content the mobile drawer is currently showing — so we can
  // re-push fresh content into it when state changes (the drawer holds a frozen
  // snapshot, so e.g. deleting a session wouldn't otherwise update it).
  const drawerTabRef = useRef<"chats" | "files" | null>(null);

  // Listen for bottom-nav tab events from AppShell MobileBottomNav.
  useEffect(() => {
    const handler = (e: Event) => {
      const tab = (e as CustomEvent<string>).detail;
      if (tab === "chats" && conversationsRef.current) {
        drawerTabRef.current = "chats";
        markSheetTab("chats");
        openDrawer(conversationsRef.current);
      } else if (tab === "files" && filesRef.current) {
        drawerTabRef.current = "files";
        markSheetTab("files");
        openDrawer(filesRef.current);
      } else if (tab === "chat-new") {
        newChatRef.current();
      }
    };
    window.addEventListener("cc-mobile-nav", handler);
    return () => window.removeEventListener("cc-mobile-nav", handler);
  }, [openDrawer, markSheetTab]);

  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");
  // The member and org the list belongs to (null until known), and the id the
  // page restored from that list. Only a restored id recovers from a refusal
  // (production bug, 2026-10-05, `lib/railSessions.ts`).
  const chatScopeId = useChatScope();
  const [restoredId, setRestoredId] = useState<string | null>(null);
  const [recoveredInput, setRecoveredInput] = useState<string | undefined>();
  // NS-1: the command bar's "Ask the assistant" arrives as `?q=`. The words
  // land in the message box for the member to check and send. Nothing sends
  // by itself (§6.4 rule 2). WS-63 D-PZ-37: a link carries no typed mark,
  // because anybody can write one, so `askInput` waits in the box unmarked.
  // `q` then leaves the address, so a reload does not type it again.
  //
  // ⚠️ Its own state, never `recoveredInput`. The session effect below clears
  // `recoveredInput` on mount, in the same flush, and the question vanished
  // (review, 2026-10-08). It reads `q` with the bar off too (BETA-1): the Studio
  // fallback link `/chat?q=` is the only way in when the shell chat is off.
  const askParam = searchParams?.get("q") ?? null;
  const [askInput, setAskInput] = useState<string | undefined>();
  useEffect(() => {
    if (!askParam?.trim()) return;
    setAskInput(askParam.trim().slice(0, 2000));
    const url = new URL(window.location.href);
    url.searchParams.delete("q");
    window.history.replaceState(null, "", `${url.pathname}${url.search}`);
  }, [askParam]);
  const [recoveryNotice, setRecoveryNotice] = useState<string | null>(null);
  // Cross-conversation memory (load + 30s poll) — injected into AgentChat for
  // continuity; managed in the full memory manager at /memory, not here.
  const { memories } = useChatMemories(userId);

  // ── Email-assistant parity ────────────────────────────────────────────────
  // Give the email-assistant the SAME account-aware context in the chat app
  // that the email app provides (the open-email context is inherently
  // email-app-only).  Fetch the user's accounts when the active session is the
  // email-assistant and build the SHARED persona the email app also uses.
  const [emailAccounts, setEmailAccounts] = useState<
    Array<{ id: string; label?: string | null; email_address?: string | null }>
  >([]);
  const activeAgentName = sessions.find((s) => s.id === activeSessionId)?.agentName;
  useEffect(() => {
    if (activeAgentName !== "email-assistant") return;
    let cancelled = false;
    fetch("/api/email/accounts")
      .then((r) => (r.ok ? r.json() : []))
      .then((d) => { if (!cancelled && Array.isArray(d)) setEmailAccounts(d); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [activeAgentName]);
  // Which mailbox the email assistant is working on. The chat app has no inbox
  // sidebar, so this used to resolve only when the user had exactly ONE account
  // — with several, the assistant ran unconfigured and had to ask. The
  // composer's mailbox picker supplies the choice instead; we default to the
  // first account so a multi-account user still starts somewhere concrete.
  const [emailMailboxId, setEmailMailboxId] = useState<string | null>(null);
  const emailChatAccountId = emailMailboxId ?? emailAccounts[0]?.id ?? null;
  const emailMailboxOptions = useMemo(
    () =>
      emailAccounts.map((a) => ({
        id: a.id,
        label: a.email_address || a.label || a.id,
      })),
    [emailAccounts],
  );
  // No setting picks the email chat's tier (D-EM-61). A covered
  // email-assistant runs on the platform's tier, so the chat passes no model
  // (WS-45 S4, D90). Every other case runs on EMAIL_CHAT_TIER, which our code
  // chooses, as in the email app.
  const emailTier = useTierRouted("email-assistant");
  // The account's standing configuration, fed into the persona below — same
  // fetch, so the assistant behaves the same here as in the email app.
  const [emailAcctSettings, setEmailAcctSettings] =
    useState<PersonaAccountSettings | null>(null);
  useEffect(() => {
    if (activeAgentName !== "email-assistant" || !emailChatAccountId) return;
    let cancelled = false;
    getAssistantSettings(emailChatAccountId)
      .then((s) => {
        if (cancelled) return;
        setEmailAcctSettings({
          about: s.about,
          personal_instructions: s.personal_instructions,
          writing_style: s.writing_style,
          learned_writing_style: s.learned_writing_style,
        });
      })
      .catch(() => { /* no standing orders on lookup failure */ });
    return () => { cancelled = true; };
  }, [activeAgentName, emailChatAccountId]);
  // Declared after the settings it reads (the persona carries the active
  // account's standing configuration, not just the account list).
  const emailAssistantPersona = useMemo(
    () =>
      activeAgentName === "email-assistant"
        ? buildEmailAssistantPersona({
            accounts: emailAccounts,
            selectedAccountId: emailChatAccountId,
            settings: emailAcctSettings,
          })
        : undefined,
    [activeAgentName, emailAccounts, emailChatAccountId, emailAcctSettings],
  );
  const [showPicker, setShowPicker] = useState(false);
  // Desktop: collapsible side panel.  Mobile: drawer-based (never a sidebar).
  const [sessionPanelOpen, setSessionPanelOpen] = useState(true);
  const [artifactPanelOpen, setArtifactPanelOpen] = useState(false);
  const [viewerEntry, setViewerEntry] = useState<FileEntry | null>(null);
  const [artifactUpdates, setArtifactUpdates] = useState<FileEntry[]>([]);

  // On mobile the side panels start collapsed so the chat fills the screen;
  // they open as overlay drawers on demand.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (isMobile) {
      setSessionPanelOpen(false);
      setArtifactPanelOpen(false);
    } else {
      setSessionPanelOpen(true);
    }
  }, [isMobile]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // H-332 (task 757): the panes do not all fit on a narrow desktop. When the
  // Files pane opens below 1400 px, the conversations list folds (its header
  // toggle brings it back), so the message column keeps its room.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!isMobile && artifactPanelOpen && window.innerWidth < 1400) setSessionPanelOpen(false);
  }, [artifactPanelOpen, isMobile]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // Auto-reveal the artifact sidebar the first time an agent writes a file
  // (desktop only — on mobile it's a drawer the user opens explicitly).
  const artifactsRevealedRef = useRef(false);
  useEffect(() => {
    if (artifactUpdates.length > 0 && !artifactsRevealedRef.current && !isMobile) {
      artifactsRevealedRef.current = true;
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setArtifactPanelOpen(true);
    }
  }, [artifactUpdates.length, isMobile]);

  // Fetch agents once at page level so AgentChat knows agent_runtime before first render.
  const [agentList, setAgentList] = useState<AgentEntry[]>([]);
  // True once the list has answered. A fault counts, and reads as not covered.
  const [agentListKnown, setAgentListKnown] = useState(false);
  useEffect(() => {
    fetch("/api/agent/list")
      .then((r) => r.json())
      .then((data: AgentEntry[]) => { if (Array.isArray(data)) setAgentList(data); })
      .catch(() => {})
      .finally(() => setAgentListKnown(true));
  }, []);
  // Who picks the agent of a NEW conversation (owner, 2026-10-07). With the
  // UI flag on and the orchestrator covered, nobody: a new conversation talks
  // to the orchestrator, which routes to the right agent. UI flag off: the
  // member, with the picker, as today. An existing conversation always keeps
  // its own agent (`initialChatOpen`).
  const agentChoice = chatAgentChoice({
    uiOn: tierRoutingUiOn(),
    agentsKnown: agentListKnown,
    entries: agentList,
  });
  // canonical name → friendly display name, for the session-list group headers.
  const agentAliasMap = useMemo(
    () => Object.fromEntries(
      agentList
        .filter((a) => a.display_name)
        .map((a) => [a.name, a.display_name as string]),
    ),
    [agentList],
  );

  // The member and org whose sessions the effect below has loaded. The
  // command bar's "New chat" waits for it, because that load picks the
  // active conversation and would replace the new one.
  const [loadedScope, setLoadedScope] = useState<string | null>(null);

  // Load the member's sessions from localStorage once the member is known, and
  // again when the member or the org changes.
  // If ?agent=<name> is in the URL, immediately open a new session for that agent.
  // If no sessions exist, show the agent picker — never default to any agent.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    setRecoveryNotice(null);
    setRecoveredInput(undefined);
    if (!chatScopeId) {
      setSessions([]);
      setActiveSessionId("");
      setRestoredId(null);
      setLoadedScope(null);
      return;
    }
    const existing = getSessions();
    // `?agent=` stays: the /agents page links here for one agent. The latest
    // conversation opens with ITS agent, so no history moves (2026-10-07).
    const open = initialChatOpen({
      // NDG-3: an item chat that nobody wrote in never opens by itself.
      sessions: existing.filter((s) => !isQuietItemChat(s)),
      agentParam: searchParams?.get("agent"),
    });
    if (open.kind === "open") {
      setSessions(existing);
      setActiveSessionId(open.id);
      setRestoredId(open.id);
    } else if (open.kind === "create") {
      const fresh = createSession(open.agent);
      upsertSession(fresh);
      setSessions(getSessions());
      setActiveSessionId(fresh.id);
      setRestoredId(null);
    } else {
      // No sessions yet — ask for the agent picker so the user explicitly
      // chooses which agent to talk to instead of defaulting blindly. It
      // draws only when the member chooses (`agentPickerShows`).
      setSessions([]);
      setActiveSessionId("");
      setRestoredId(null);
      setShowPicker(true);
    }
    setLoadedScope(chatScopeId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per member
  }, [chatScopeId]);
  /* eslint-enable react-hooks/set-state-in-effect */

  // After initial localStorage render, fetch from Postgres and merge any sessions
  // that exist there but not in the browser (e.g. after cache clear or new device).
  // Also poll every 30s so sessions created on other devices appear in the sidebar
  // without requiring a page refresh.
  useEffect(() => {
    if (!chatScopeId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    const sync = async () => {
      if (cancelled) return;
      try {
        const merged = await fetchAndMergeSessionsFromDb();
        if (!cancelled) setSessions(merged);
      } catch { /* best-effort */ }
      if (!cancelled) timer = setTimeout(sync, 30000);
    };

    // Initial sync
    sync();

    return () => { cancelled = true; clearTimeout(timer); };
  }, [chatScopeId]);

  // A restored id the server refuses gives way to a new chat with the same
  // agent, and no error card. The latest pick is kept in a ref, because the
  // refusal arrives after an await.
  const pickRef = useRef<RailPick>({ activeId: "", restoredId: null });
  useEffect(() => {
    pickRef.current = { activeId: activeSessionId, restoredId };
  }, [activeSessionId, restoredId]);
  const recoverChat = useCallback((refusedId: string, pendingText?: string): boolean => {
    const agent = getSessions().find((s) => s.id === refusedId)?.agentName;
    if (!agent || isUnresolvedAgent(agent)) return false;
    const next = recoverRefused(pickRef.current, refusedId, agent);
    if (!next) return false;
    pickRef.current = next;
    // The refused message and the refused chat's queue go to the composer,
    // and the note explains the new chat on load and on send alike.
    const carried = carriedText(refusedId, pendingText);
    setSessions(getSessions());
    setActiveSessionId(next.activeId);
    setRestoredId(null);
    setRecoveredInput(carried);
    setRecoveryNotice(recoveredNotice(carried));
    return true;
  }, []);
  const onSessionRefused = useRestoredSessionGuard(activeSessionId, restoredId, recoverChat);

  // A new conversation on the orchestrator, with no picker. It never repairs
  // the active conversation, because the member named no agent for it.
  const startOrchestratorChat = useCallback(() => {
    setShowPicker(false);
    const s = createSession(CHAT_AGENT);
    upsertSession(s);
    setSessions(getSessions());
    setActiveSessionId(s.id);
    setRestoredId(null);
    setRecoveryNotice(null);
  }, []);

  // WS-51 S3: the activity panel's link opens one chat
  // (`?do=open-chat&fill.session=<id>`). Only the member's own chat opens: the
  // id is looked up in their list, from this browser or from the server. A
  // chat that is not in the list (deleted, or not the member's) opens nothing,
  // and the page's notice says so. A chat that opens, opens on purpose, so a
  // later refusal of it shows as an error.
  const openChatById = useCallback((id: string | undefined) => {
    if (!id) return;
    void findSession(id).then((found) => {
      if (!found) {
        setRecoveryNotice(CHAT_GONE_NOTICE);
        return;
      }
      setShowPicker(false);
      setSessions(getSessions());
      setActiveSessionId(found.id);
      setRestoredId(null);
      setRecoveryNotice(null);
    });
  }, []);

  // A press of "+ New conversation" before the agent list answered.
  const newChatWaitingRef = useRef(false);
  const handleNewSession = useCallback(() => {
    const action = newChatAction(agentChoice);
    if (action === "create") {
      startOrchestratorChat();
      return;
    }
    newChatWaitingRef.current = action === "wait";
    setShowPicker(true);
  }, [agentChoice, startOrchestratorChat]);
  newChatRef.current = handleNewSession;

  // The list answered: a waiting press starts the orchestrator chat, or the
  // picker that it asked for now draws (`agentPickerShows`).
  useEffect(() => {
    if (agentChoice === "pending" || !newChatWaitingRef.current) return;
    newChatWaitingRef.current = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one press, once
    if (agentChoice === "orchestrator") startOrchestratorChat();
  }, [agentChoice, startOrchestratorChat]);

  const handleSelectAgent = useCallback(
    (agentName: string) => {
      setShowPicker(false);
      // If the active session is unresolved ("unknown"), REPAIR it in place
      // rather than spawning a duplicate — the user picked the agent for THIS
      // conversation, so adopt it (updates localStorage + Postgres via upsert).
      const current = getSessions().find((s) => s.id === activeSessionId);
      if (current && isUnresolvedAgent(current.agentName)) {
        const repaired = { ...current, agentName, updatedAt: new Date().toISOString() };
        upsertSession(repaired);
        setSessions(getSessions());
        setActiveSessionId(repaired.id);
        setRestoredId(null);
        return;
      }
      const s = createSession(agentName);
      upsertSession(s);
      setSessions(getSessions());
      setActiveSessionId(s.id);
      setRestoredId(null);
      setRecoveryNotice(null);
    },
    [activeSessionId]
  );

  const handleSelectSession = useCallback((id: string) => {
    // A press of "+ New conversation" that waits for the agent list ends
    // here: the member chose a conversation instead (review P3). Only a
    // waiting press closes the request, so the UI flag off is as today.
    if (newChatWaitingRef.current) {
      newChatWaitingRef.current = false;
      setShowPicker(false);
    }
    setActiveSessionId(id);
    setRestoredId(null);
    setRecoveryNotice(null);
  }, []);

  const handleDeleteSession = useCallback(
    (id: string) => {
      const deleted = getSessions().find((s) => s.id === id);
      // The delete control is now always tappable on touch, and deletion is
      // irreversible (it wipes the conversation's history) — confirm first so a
      // stray tap can't destroy a thread.
      const label = deleted?.title ?? deleted?.name ?? "this conversation";
      askDeleteChat(id, `Delete "${label}"? This can't be undone.`, () => {
        deleteSession(id);
        const remaining = getSessions();
        setSessions(remaining);
        if (id === activeSessionId) {
          setRestoredId(null);
          // NDG-3: an item chat that nobody wrote in never opens by itself.
          const next = remaining.filter((s) => !isQuietItemChat(s));
          if (next.length > 0) {
            // Prefer a sibling of the SAME agent so deleting a session doesn't
            // bounce the user into an unrelated agent's conversation (sessions are
            // sorted across all agents by recency).
            const sameAgent = deleted
              ? next.find((s) => s.agentName === deleted.agentName)
              : undefined;
            setActiveSessionId((sameAgent ?? next[0]).id);
          } else {
            // All sessions gone — show the agent picker instead of
            // silently defaulting to the orchestrator.
            setActiveSessionId("");
            setShowPicker(true);
          }
        }
      });
    },
    [activeSessionId]
  );

  // Enrich the active session (auto-title + last-turn preview) as the chat runs.
  const handleActivity = useCallback(
    (
      id: string,
      info: { firstUserMessage?: string; lastPreview?: string; messageCount: number },
    ) => {
      enrichSession(id, info);
      setSessions(getSessions());
    },
    [],
  );

  const activeSession = sessions.find((s) => s.id === activeSessionId);
  // The picker still names the agent of a conversation whose agent is not
  // known, with any choice, so that conversation keeps the right history.
  const repairingAgent = !!activeSession && isUnresolvedAgent(activeSession.agentName);
  const pickerShows = agentPickerShows({
    requested: showPicker,
    choice: agentChoice,
    repairing: repairingAgent,
  });

  // Side panel shows the ACTIVE session's documents only — drop other sessions'
  // tabs when switching so we never render a file from the wrong workspace.
  useEffect(() => {
    syncPanelToSession(activeSessionId);
  }, [activeSessionId]);

  // Open a workspace file as a tab in the side-panel editor (right-click action
  // and the auto-open-on-write path both funnel through here).
  const handleOpenInSidePanel = useCallback(
    (entry: FileEntry, opts?: { live?: boolean }) => {
      if (!activeSessionId) return;
      openDoc({
        path: entry.path,
        name: entry.name,
        sessionId: activeSessionId,
        live: opts?.live,
      });
    },
    [activeSessionId],
  );

  // ── Unresolved-agent guard ("infer, else prompt") ──────────────────────
  // A session persisted with agentName="unknown" (the /chat/active-sessions
  // placeholder that leaked into chat_session rows) must NOT be dispatched — it
  // 422s "Unknown agent 'unknown'". The gateway now infers the real agent from
  // the run trace on dispatch, and the data migration repairs stored rows; this
  // is the client "else prompt" fallback for a still-unresolved active session:
  // open the picker so the user resolves it, which repairs the row in place
  // (handleSelectAgent). Only fires when a session is actually selected.
  useEffect(() => {
    if (activeSession && isUnresolvedAgent(activeSession.agentName)) {
      setShowPicker(true);
    }
  }, [activeSession]);

  // ── Mobile: drawer content builders ────────────────────────────────────
  const conversationsContent = (
    <>
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div className="text-sm font-semibold text-foreground">Conversations</div>
        <Button variant="ghost" size="icon-sm" layout="" onClick={closeDrawer} aria-label="Close">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M4 4l8 8M12 4l-8 8" />
          </svg>
        </Button>
      </div>
      <div className="flex flex-col flex-1 overflow-y-auto p-3">
        <SessionList
          sessions={sessions}
          activeId={activeSessionId}
          activeRunIds={activeRunIds}
          unreadIds={unreadIds}
          needsInputIds={needsInputIds}
          onSelect={(id) => { handleSelectSession(id); closeDrawer(); }}
          onNew={() => { handleNewSession(); closeDrawer(); }}
          onDelete={handleDeleteSession}
          agentAliases={agentAliasMap}
        />
      </div>
    </>
  );

  const filesContent = (
    <>
      <div className="flex items-center justify-between border-b border-border px-4 py-3">
        <div className="text-sm font-semibold text-foreground">Files</div>
        <Button variant="ghost" size="icon-sm" layout="" onClick={closeDrawer} aria-label="Close">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
            <path d="M4 4l8 8M12 4l-8 8" />
          </svg>
        </Button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {/* Upload drop zone at top of files drawer */}
        <div className="px-3 pt-3 pb-2">
          <FileUploadButton
            sessionId={activeSessionId}
            dropZone
            onUploadComplete={(files) => {
              setArtifactUpdates((prev) => [
                ...prev,
                ...files.map((f) => ({ ...f, is_dir: false })),
              ]);
            }}
          />
        </div>
        <ArtifactSidebar
          sessionId={activeSessionId}
          open
          fullWidth
          onToggle={closeDrawer}
          onFileOpen={(entry) => {
            setViewerEntry(entry);
            closeDrawer();
          }}
          artifactUpdates={artifactUpdates}
        />
      </div>
    </>
  );

  // Sync refs after render (avoid refs-during-render lint error).
  useEffect(() => {
    conversationsRef.current = conversationsContent;
    filesRef.current = filesContent;
  });

  // The mobile drawer holds a one-time snapshot of its content, so state changes
  // after it opens (e.g. deleting a session) don't show until it's reopened.
  // Re-push the live content into the open drawer when the underlying data
  // changes. Runs after the ref-sync effect above, so the refs are current.
  useEffect(() => {
    if (!drawerIsOpen) {
      drawerTabRef.current = null;
      return;
    }
    if (drawerTabRef.current === "chats" && conversationsRef.current) {
      openDrawer(conversationsRef.current);
    } else if (drawerTabRef.current === "files" && filesRef.current) {
      openDrawer(filesRef.current);
    }
    // Keyed on the data that rebuilds the drawer content; openDrawer only
    // updates AppShell state (won't loop — our own deps don't change from it).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessions, artifactUpdates, activeSessionId, drawerIsOpen]);

  // ── Render ─────────────────────────────────────────────────────────────
  return (
    <div className="relative flex h-full flex-col overflow-hidden" {...(DESIGN_REFRESH ? { "data-design-refresh": "chat" } : {})}>
      {/* NS-2: the command bar's "New chat" is the "+ New conversation"
          press. `handleNewSession` waits by itself while the agent list is
          still out. The job waits for the session load, which sets the
          active conversation and would replace the new one. */}
      <ShellJob
        id="new-chat"
        ready={!!chatScopeId && loadedScope === chatScopeId}
        onOpen={() => handleNewSession()}
      />
      {/* WS-51 S3: a row of the activity panel. It waits for the same load,
          which would otherwise replace the chat it opens. */}
      <ShellJob
        id={OPEN_CHAT_JOB}
        ungated
        ready={!!chatScopeId && loadedScope === chatScopeId}
        onOpen={(f) => openChatById(f.session)}
      />
      {/* Agent picker modal */}
      {pickerShows && (
        <AgentPickerModal
          repairing={repairingAgent}
          onSelect={handleSelectAgent}
          onClose={() => setShowPicker(false)}
        />
      )}

      {/* ── Desktop: the app's title bar (owner, 2026-10-10) ───────────── */}
      {/* The conversations toggle, the app's name and the open
          conversation. It replaced the rail's own collapse button and its
          folded strip: one toggle, in the bar, as in every app. */}
      {!isMobile && (
        <AppTopBar
          rail={{
            open: sessionPanelOpen,
            onToggle: () => setSessionPanelOpen((o) => !o),
            noun: "conversations",
          }}
          title="Chat"
          // Folded, the rail no longer shows how many conversations there
          // are, so the scope line says it.
          subtitle={
            sessionPanelOpen
              ? activeSession?.name
              : [
                  activeSession?.name,
                  `${sessions.length} conversation${sessions.length === 1 ? "" : "s"}`,
                ].filter(Boolean).join(" · ")
          }
          // WS-51 S5: with the rail folded, the bar still says that a run
          // goes on or that a reply waits. The folded strip used to say it.
          actions={
            sessionPanelOpen ? undefined : (
              <SessionRunDot
                running={sessions.some((s) => activeRunIds.has(s.id))}
                unread={sessions.some((s) => unreadIds.has(s.id))}
                needsInput={sessions.some((s) => needsInputIds.has(s.id))}
              />
            )
          }
        />
      )}

      <div className="flex min-h-0 flex-1 overflow-x-auto overflow-y-hidden" data-chat-row="">
      {/* ── Desktop: conversations sidebar ────────────────────────────── */}
      {!isMobile && sessionPanelOpen && (
        <aside aria-label="Conversations" className="w-72 min-w-44 shrink border-r border-border bg-sidebar flex flex-col overflow-hidden">
          <div className="flex items-center gap-2 border-b border-border px-4 py-3">
            <div className="text-sm font-semibold text-sidebar-foreground">Conversations</div>
          </div>

          <div className="flex flex-col flex-1 p-4 overflow-y-auto">
            <SessionList
              sessions={sessions}
              activeId={activeSessionId}
              activeRunIds={activeRunIds}
              unreadIds={unreadIds}
              needsInputIds={needsInputIds}
              onSelect={handleSelectSession}
              onNew={handleNewSession}
              onDelete={handleDeleteSession}
              agentAliases={agentAliasMap}
            />

            <div className="mt-auto pt-6 text-[10px] text-muted-foreground">
              Memory persists to Mem0 · Sessions in localStorage
            </div>
          </div>
        </aside>
      )}

      {/* ── Desktop: files column (left of documents) ──────────────────── */}
      {!isMobile && (
        <ArtifactSidebar
          side="left"
          sessionId={activeSessionId}
          open={artifactPanelOpen}
          onToggle={() => setArtifactPanelOpen((o) => !o)}
          onFileOpen={(entry) => {
            setViewerEntry(entry);
            setArtifactPanelOpen(true);
          }}
          onOpenInSidePanel={(entry) => handleOpenInSidePanel(entry)}
          artifactUpdates={artifactUpdates}
        />
      )}

      {/* ── Desktop: VS Code-style document side panel ─────────────────── */}
      {!isMobile && <SidePanelEditor />}

      {/* ── Chat area ──────────────────────────────────────────────────── */}
      {/* H-332 (task 757): the message column keeps a floor. With the panes open
          the row scrolls sideways before the column is crushed under a card. */}
      <div data-chat-column="" className="flex flex-1 overflow-hidden min-w-[min(100%,26rem)]">
        <div className="flex flex-1 flex-col overflow-hidden min-w-0">

          {activeSession ? (
              <AgentChat
                key={activeSession.id}
                agentName={activeSession.agentName}
                sessionId={activeSession.id}
                agentDescription={
                  PERSONA_AGENTS.has(activeSession.agentName)
                    ? "General-purpose AI company brain"
                    : undefined
                }
                persona={
                  PERSONA_AGENTS.has(activeSession.agentName)
                    ? METORITE_PERSONA
                    : activeSession.agentName === "email-assistant"
                      ? emailAssistantPersona
                      : undefined
                }
                emailContext={
                  activeSession.agentName === "email-assistant"
                    ? { accountId: emailChatAccountId }
                    : undefined
                }
                mailboxes={
                  activeSession.agentName === "email-assistant"
                    ? emailMailboxOptions
                    : undefined
                }
                activeMailboxId={emailChatAccountId}
                onMailboxChange={setEmailMailboxId}
                // Email-assistant locks to EMAIL_CHAT_TIER (parity with the
                // email app, D-EM-61); all other agents keep the generic
                // picker. WS-45 S4: a covered email-assistant gets neither prop.
                {...(activeSession.agentName === "email-assistant"
                  ? governedModelProps(emailTier.covered, EMAIL_CHAT_TIER)
                  : { model: undefined, lockModel: false })}
                memories={memories.map((m) => m.memory)}
                memoryUserId={userId}
                availableAgents={agentList.length > 0 ? agentList : undefined}
                expectedMessageCount={activeSession.messageCount}
                onActivity={(info) => handleActivity(activeSession.id, info)}
                onSessionRefused={onSessionRefused}
                notice={
                  recoveryNotice
                    ? { text: recoveryNotice, onDismiss: () => setRecoveryNotice(null) }
                    : null
                }
                pendingInput={recoveredInput ?? askInput}
                onPendingInputConsumed={() => {
                  setRecoveredInput(undefined);
                  setAskInput(undefined);
                }}
                onArtifact={(entry: ArtifactEntry) => {
                  // Merge by path (artifact_created -> artifact_updated for the
                  // same file is one entry, not two) and keep a prior size /
                  // mime. The ONE merge rule (`mergeFileEntry`). A QUIET file
                  // (a report's PDF and file, §14.10) is listed too.
                  setArtifactUpdates((prev) =>
                    mergeFileEntry(prev, entry, new Date().toISOString()),
                  );

                  // Auto-open documents the agent writes so the user watches
                  // them build in real time. ONE rule, shared with the
                  // Projects rail (`lib/autoOpenArtifact.ts`).
                  autoOpenArtifact(entry.path, {
                    sessionId: activeSession?.id,
                    isMobile,
                    quiet: entry.quiet,
                  });
                }}
              />
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-4 text-muted-foreground" {...(DESIGN_REFRESH ? { "data-chat-empty": "" } : {})}>
              <div className="text-sm" {...(DESIGN_REFRESH ? { "data-chat-greeting": "" } : {})}>
                {agentChoice === "member" ? "Choose an agent to start chatting" : "Start a new conversation"}
              </div>
              <Button size="none" layout="" onClick={handleNewSession} className="px-5 py-2.5 text-sm">
                {agentChoice === "member" ? "+ New session" : "+ New conversation"}
              </Button>
            </div>
          )}
        </div>
      </div>

      </div>

      {/* File viewer modal (shared) */}
      {viewerEntry && (
        <ArtifactViewerModal
          origin="workspace"
          sessionId={activeSessionId}
          entry={viewerEntry}
          onClose={() => setViewerEntry(null)}
          onDelete={(entry) => {
            setViewerEntry(null);
            setArtifactUpdates((prev) => prev.filter((f) => f.path !== entry.path));
          }}
        />
      )}
    </div>
  );
}

/**
 * D99: with the chat bar on, `/chat` is the address of the one assistant's
 * full view (`navigation_shell.md` §7.1). The page opens it and takes the
 * job out of the address. It reads four doors: `?do=open-chat` (an activity
 * row or a toast), `?do=new-chat` (the command bar's job), `?q=` (words
 * for the member to check and send) and `?reminder=` (a tap on a reminder,
 * WS-66 RM-4, `calendar_events_reminders.md` §5.7). A reminder always opens
 * a fresh chat, with or without `do=new-chat`, and the dock asks the server
 * for its first message. Closing the full view here goes home, because the
 * page under it is empty.
 */
function ChatFullView() {
  const params = useSearchParams();
  const router = useRouter();
  const { open } = useAssistant();
  const seenOpen = useRef(false);
  useEffect(() => {
    const job = params.get("do");
    const fields = jobFields(params);
    const reminder = reminderParam(params);
    openAssistant({
      mode: "full",
      sessionId: job === OPEN_CHAT_JOB && fields.session && !reminder ? fields.session : undefined,
      // WS-63 D-PZ-37: `q` comes from a link, and anybody can write a link,
      // a reply of Mira included. So its words wait in the box with no typed
      // mark, and a send of them counts for nothing (`lib/typedMark.ts`).
      draft: params.get("q") ?? undefined,
      fresh: job === "new-chat" || Boolean(reminder),
      reminder,
    });
    router.replace("/chat");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on arrival
  }, []);
  useEffect(() => {
    if (open) seenOpen.current = true;
    else if (seenOpen.current) router.replace("/");
  }, [open, router]);
  return null;
}

export default function ChatPage() {
  const [oneAssistant] = useState(() => shellChatOn());
  return (
    <Suspense fallback={null}>
      {oneAssistant ? <ChatFullView /> : <ChatPageInner />}
    </Suspense>
  );
}
