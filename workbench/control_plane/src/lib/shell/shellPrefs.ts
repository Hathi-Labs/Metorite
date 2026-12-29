"use client";

/**
 * The member's shell layout, on the client (NS-7, `navigation_shell.md` §8.2).
 *
 * One read, `GET /api/auth/me/shell`, through the one read cache
 * (`dataCache`). The sidebar, All apps, My Day, the command bar and the first
 * sign-in question all read this key, so a pin toggled in one shows in all of
 * them at once.
 *
 * ⚠️ **`pins` holds the STARRED apps** (owner, 2026-10-11). The field keeps
 * its NS-7 name, so no stored row changes (R6). `known` beside it holds the
 * apps the member could see at their last save. `starredHrefs` in
 * `presets.ts` reads the two, and `routes/admin/me.py` stores them.
 *
 * The rules:
 *
 * - **The first frame draws the last known layout** (round 2). The browser
 *   keeps the layout the server last confirmed, per account
 *   (`shellCache.ts`). The read then confirms it or replaces it. With no
 *   such copy, as on a first visit, the sidebar shows every held app until
 *   the read answers.
 * - **The read starts with the access read, not after it.** The route needs
 *   only the session. So `AppShell` calls this hook before access resolves,
 *   and the answer is often in memory by the first frame of the sidebar.
 * - **A read that fails never blanks the sidebar.** The layout falls back to
 *   the role's preset and every held app (`shellLayout`), and the first
 *   sign-in question does
 *   not open, because "never asked" is a fact only the server knows.
 * - **A write shows at once.** A star that the server refuses goes back. An
 *   answer to the question that the server refuses STAYS for this page
 *   (`keep`), so a fault never traps the member in the question. The browser
 *   copy keeps only what the server confirmed.
 * - **The org default does not flash** (PKG-17b). It has its own browser
 *   copy per account (`orgLayout.ts`), and that copy draws the first frame.
 *   With no copy yet, `loading` stays true for a member with null pins until
 *   the org default answers, for `ORG_LAYOUT_WAIT_MS` at most
 *   (`orgLayoutSettled`). A member with their own pins never waits.
 */
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { useSession } from "next-auth/react";

import { useAccess } from "@/components/AccessProvider";
import { shouldPollWorkspace } from "@/lib/access";
import { invalidate, onClear, peek, put } from "@/lib/dataCache";
import { chatScope, type ChatSession } from "@/lib/sessions";
import { useCachedResource } from "@/lib/useCachedResource";

import { setGuideAllowed, setGuideHold } from "./guide";
import { ORG_LAYOUT_WAIT_MS, orgDefaultFor, orgLayoutSettled, useOrgLayout } from "./orgLayout";
import type { OpenOnChoice } from "@/lib/nav";

import { EMPTY_SHELL, STARRABLE, shellLayout, type ShellLayout, type StoredShell } from "./presets";
import { asLayout, readCachedLayout, writeCachedLayout, writeNudgeRetired } from "./shellCache";
import { shellNavOn } from "./shellNav";

export { asLayout } from "./shellCache";

export const SHELL_PREFS_PATH = "/api/auth/me/shell";

/** Ask the first sign-in question again ("Change my layout", rule 3). */
export const CHANGE_LAYOUT = "shell:change-layout";

// ── Page memory ─────────────────────────────────────────────────────────────
// Module state, so it lives as long as the page. `bindIdentity` empties the
// read cache when the member changes, and these go with it.

/** The last layout the SERVER confirmed in this page. Only it is persisted. */
let confirmed: StoredShell | undefined;
/** A layout the member chose that the server refused. It holds for this page. */
let unsaved: StoredShell | undefined;
/** The question was asked in this page. It is never asked twice in one. */
let askedHere = false;
/** Each save takes the next number. Only the newest writes the cache. */
let saveSeq = 0;
/** The number of the newest save that the server confirmed. */
let confirmedSeq = 0;
/** The number of the newest save when it settled, success or failure. */
let settledSeq = 0;
/** This page already sent the tour mark, or holds a layout that has it (GD-5a). */
let tourSeenHere = false;

onClear(() => {
  confirmed = undefined;
  unsaved = undefined;
  askedHere = false;
  confirmedSeq = saveSeq;
  tourSeenHere = false;
  helloPendingHere = false;
  // A new member: the guide waits for their own read (GD-5a).
  setGuideAllowed(null);
  // A new member: Module Studio is off until their own read says so (STU-Q15a).
  setModuleRuns(false);
  // A new member: the skill offer is off until their own read says so (TOF-1d).
  setSkillOffer(false);
  // A new member: the chat pin is off until their own read says so (CO-11).
  setChatPin(false);
  // A new member: the chat move is off until their own read says so (CO-19a).
  setChatMove(false);
  // A new member: the offer line is off until their own read says so (CO-19b).
  setChatMoveOffer(false);
  // A new member: the chat topics are off until their own read says so (CO-2b).
  setChatTopics(false);
  // A new member: a chat's files go with it until their own read says so (AM-10).
  chatFilesStayHere = false;
  // A new member: the Agents lenses are off until their own read says so (AMR-1).
  setAgentLenses(false);
  // A new member: the catalog console is off until their own read says so (INT-UX).
  setIntegrationsCatalog(false);
  // A new member: App Home is off until their own read says so (AH-1).
  setAppHome(false);
  // A new member: Studio code first is off until their own read says so (STU-LAND).
  setStudioCodeFirst(false);
  // A new member: the Studio logo menu is off until their own read says so (STU-LOGO).
  setStudioLogo(false);
  // A new member: the file upload of a Studio screen is off until their own read says so (STU-FILE).
  setStudioFileUpload(false);
  // A new member: the click write of a Studio screen is off until their own read says so (STU-L1e).
  setStudioScreenClickWrites(false);
  // A new member: the map of a Studio screen is off until their own read says so (STU-MAPS MAPS-1a).
  setStudioMaps(false);
  // A new member: the road route of a Studio screen is off until their own read says so (STU-MAPS MAPS-2).
  setStudioMapsRoute(false);
  // A new member: the place search of a Studio screen is off until their own read says so (STU-MAPS MAPS-3b).
  setStudioMapsPlace(false);
  // A new member: the graphics of a Studio app are off until their own read says so (STU-ART).
  setStudioArt(false);
});

/** Tests only: start a new page. */
export function __newShellPageForTests(): void {
  confirmed = undefined;
  unsaved = undefined;
  askedHere = false;
  confirmedSeq = saveSeq;
  tourSeenHere = false;
  markTries = 0;
  markNextAt = 0;
}

export function markAsked(): void {
  askedHere = true;
}

export function askedInThisPage(): boolean {
  return askedHere;
}

/** The layout to keep in the browser: the server's last word, never a guess. */
export function confirmedLayout(): StoredShell | undefined {
  return confirmed;
}

/**
 * The layout as the read cache holds it NOW, with every optimistic write in
 * it. A toggle builds on this and not on its render's copy. Two quick
 * clicks on two stars then save both, where the render's copy lost the
 * first (measured in `e2e/shell-presets.spec.ts`, 2026-10-11).
 */
export function latestShell(): StoredShell | undefined {
  return peek<StoredShell>(SHELL_PREFS_PATH)?.data;
}

/**
 * The guide's switch in an answer (GD-5a): `guide` is true only when the
 * gateway says so. A missing field, as from an older gateway, reads as off.
 */
export function guideOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { guide?: unknown }).guide === true;
}

// ── Module runs (WS-STU STU-Q15a, `ai_studio.md` §14) ──────────────────────
//
// `module_runs` is a fact of the server, as `guide` is: `MODULE_RUN_ORGS` on
// the gateway holds the member's org. A code module of Module Studio runs on
// the box, and the box is not a sandbox, so the switch ships off. `/studio`
// shows the Module Studio tab only when it is true (`studioLibraryView`). The
// shell read is the one writer. Before the read answers, after a failed read
// and after a member change, it reads as off.

let moduleRunsHere = false;
const moduleRunsListeners = new Set<() => void>();

function setModuleRuns(on: boolean): void {
  if (moduleRunsHere === on) return;
  moduleRunsHere = on;
  moduleRunsListeners.forEach((l) => l());
}

/**
 * The module runs switch in an answer: true only when the gateway says
 * `module_runs: true`. A missing field, as from an older gateway, is off.
 */
export function moduleRunsOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { module_runs?: unknown }).module_runs === true;
}

/** What the last shell read of this page said about module runs. */
export function moduleRunsAllowed(): boolean {
  return moduleRunsHere;
}

/** Live: whether the member's org may run code modules (STU-Q15a). */
export function useModuleRunsOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      moduleRunsListeners.add(l);
      return () => {
        moduleRunsListeners.delete(l);
      };
    },
    moduleRunsAllowed,
    () => false,
  );
}

// ── The skill offer (WS-TOF TOF-1d, `ai_studio.md` §14) ────────────────────
//
// `skill_offer` is a fact of the server, as `module_runs` is:
// `STUDIO_SKILL_OFFER_ORGS` on the gateway holds the member's org, and so does
// `STUDIO_ORGS`. It replaces the build-time `NEXT_PUBLIC_SKILL_OFFER`, so a
// flip needs no rebuild and holds for the listed orgs only. The chat draws the
// card "Save this as a skill?" only when it is true, and it reads no catalog
// for the offer before. The shell read is the one writer. Before the read
// answers, after a failed read and after a member change, it reads as off.

let skillOfferHere = false;
const skillOfferListeners = new Set<() => void>();

function setSkillOffer(on: boolean): void {
  if (skillOfferHere === on) return;
  skillOfferHere = on;
  skillOfferListeners.forEach((l) => l());
}

/**
 * The skill offer switch in an answer: true only when the gateway says
 * `skill_offer: true`. A missing field, as from an older gateway, is off.
 */
export function skillOfferOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { skill_offer?: unknown }).skill_offer === true;
}

/** What the last shell read of this page said about the skill offer. */
export function skillOfferAllowed(): boolean {
  return skillOfferHere;
}

/**
 * Live: whether the chat may offer to save a finished turn as a skill. The
 * server snapshot is the live value too: no shell read runs on the server, so
 * it is false there, and a test that sets it draws the card in static markup.
 */
export function useSkillOfferOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      skillOfferListeners.add(l);
      return () => {
        skillOfferListeners.delete(l);
      };
    },
    skillOfferAllowed,
    skillOfferAllowed,
  );
}

/** Tests only: set what the shell read said about the skill offer. */
export function __setSkillOfferForTests(on: boolean): void {
  setSkillOffer(on);
}

// ── The chat pin (WS-CO CO-11, `chat_organization.md` §18) ─────────────────
//
// `chat_pin` is a fact of the server, as `module_runs` is: `CHAT_PIN_ORGS` on
// the gateway holds the member's org. The chat list shows Pin, Unpin and the
// Pinned group only when it is true. The shell read is the one writer. Before
// the read answers, after a failed read and after a member change, it reads
// as off.

let chatPinHere = false;
const chatPinListeners = new Set<() => void>();

function setChatPin(on: boolean): void {
  if (chatPinHere === on) return;
  chatPinHere = on;
  chatPinListeners.forEach((l) => l());
}

/**
 * The chat pin switch in an answer: true only when the gateway says
 * `chat_pin: true`. A missing field, as from an older gateway, is off.
 */
export function chatPinOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { chat_pin?: unknown }).chat_pin === true;
}

/** What the last shell read of this page said about the chat pin. */
export function chatPinAllowed(): boolean {
  return chatPinHere;
}

/** Live: whether the member may pin a chat (CO-11). */
export function useChatPinOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      chatPinListeners.add(l);
      return () => {
        chatPinListeners.delete(l);
      };
    },
    chatPinAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the chat pin. */
export function __setChatPinForTests(on: boolean): void {
  setChatPin(on);
}

// ── The chat move (WS-CO CO-19a, `chat_organization.md` §7.4) ──────────────
//
// `chat_move` is a fact of the server, as `chat_pin` is: `CHAT_MOVE_ORGS` on
// the gateway holds the member's org. The dock passes the move to the chat
// (Ctrl+Shift+Enter and "Move to a new chat") only when it is true. The shell
// read is the one writer. Before the read answers, after a failed read and
// after a member change, it reads as off.

let chatMoveHere = false;
const chatMoveListeners = new Set<() => void>();

function setChatMove(on: boolean): void {
  if (chatMoveHere === on) return;
  chatMoveHere = on;
  chatMoveListeners.forEach((l) => l());
}

/**
 * The chat move switch in an answer: true only when the gateway says
 * `chat_move: true`. A missing field, as from an older gateway, is off.
 */
export function chatMoveOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { chat_move?: unknown }).chat_move === true;
}

/** What the last shell read of this page said about the chat move. */
export function chatMoveAllowed(): boolean {
  return chatMoveHere;
}

/** Live: whether the member may move a message to a new chat (CO-19a). */
export function useChatMoveOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      chatMoveListeners.add(l);
      return () => {
        chatMoveListeners.delete(l);
      };
    },
    chatMoveAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the chat move. */
export function __setChatMoveForTests(on: boolean): void {
  setChatMove(on);
}

// ── The offer line of a new request (WS-CO CO-19b, `chat_organization.md` §7.4) ─
//
// `chat_move_offer` is a fact of the server: `CHAT_MOVE_OFFER_ORGS` and
// `CHAT_MOVE_ORGS` both hold the member's org. The chat shows the line
// "Looks like a new request" only when it is true. The shell read is the one
// writer. Before the read answers, after a failed read and after a member
// change, it reads as off.

let chatMoveOfferHere = false;
const chatMoveOfferListeners = new Set<() => void>();

function setChatMoveOffer(on: boolean): void {
  if (chatMoveOfferHere === on) return;
  chatMoveOfferHere = on;
  chatMoveOfferListeners.forEach((l) => l());
}

/**
 * The offer switch in an answer: true only when the gateway says
 * `chat_move_offer: true`. A missing field, as from an older gateway, is off.
 */
export function chatMoveOfferOn(body: unknown): boolean {
  return !!body && typeof body === "object"
    && (body as { chat_move_offer?: unknown }).chat_move_offer === true;
}

/** What the last shell read of this page said about the offer line. */
export function chatMoveOfferAllowed(): boolean {
  return chatMoveOfferHere;
}

/** Live: whether the chat may show the offer line of a new request (CO-19b). */
export function useChatMoveOfferOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      chatMoveOfferListeners.add(l);
      return () => {
        chatMoveOfferListeners.delete(l);
      };
    },
    chatMoveOfferAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the offer line. */
export function __setChatMoveOfferForTests(on: boolean): void {
  setChatMoveOffer(on);
}

// ── Open items in a new chat (NDG-1, `proactive_reach.md` §19.2) ───────────
//
// `new_chat_items` is a fact of the server: `NEW_CHAT_ITEMS_ORGS` on the
// gateway holds the member's org. The empty state of a new chat lists the open
// items of My Day only when it is true. The shell read is the one writer.
// Before the read answers and after a failed read, it reads as off.

let newChatItemsHere = false;
const newChatItemsListeners = new Set<() => void>();
// A new member: off until their own read says on.
onClear(() => setNewChatItems(false));

function setNewChatItems(on: boolean): void {
  if (newChatItemsHere === on) return;
  newChatItemsHere = on;
  newChatItemsListeners.forEach((l) => l());
}

/** True only when the gateway says `new_chat_items: true`. */
export function newChatItemsOn(body: unknown): boolean {
  return !!body && typeof body === "object"
    && (body as { new_chat_items?: unknown }).new_chat_items === true;
}

/** Whether the shell read said that a new chat may list the open items. */
export const newChatItemsAllowed = (): boolean => newChatItemsHere;

/** Live: whether a new chat may list the open items (NDG-1). */
export function useNewChatItemsOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      newChatItemsListeners.add(l);
      return () => {
        newChatItemsListeners.delete(l);
      };
    },
    () => newChatItemsHere,
    () => false,
  );
}

// ── The files of a deleted chat (WS-60 AM-10, `artifact_management.md`) ────
//
// `chat_files_stay` is a fact of the server: the artifact registry is on, so a
// chat delete keeps the chat's files. The delete question reads it
// (`lib/chatDelete.ts`). Before the read answers, after a failed read and
// after a member change, it reads as off, and the question warns of a loss.

let chatFilesStayHere = false;

/** True only when the gateway says `chat_files_stay: true`. */
export function chatFilesStayOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { chat_files_stay?: unknown }).chat_files_stay === true;
}

/** What the last shell read of this page said about the files of a chat. */
export function chatFilesStay(): boolean {
  return chatFilesStayHere;
}

/** Tests only: set what the shell read said about the files of a chat. */
export function __setChatFilesStayForTests(on: boolean): void {
  chatFilesStayHere = on;
}

// ── The chat topics (WS-CO CO-2b, `chat_organization.md` §6) ───────────────
//
// `chat_topics` is a fact of the server, as `chat_pin` is: `CHAT_TOPICS_ORGS`
// on the gateway holds the member's org. The chat list shows the topic
// groups, and the chat shows the topic chip, only when it is true. The shell
// read is the one writer. Before the read answers, after a failed read and
// after a member change, it reads as off.

let chatTopicsHere = false;
const chatTopicsListeners = new Set<() => void>();

function setChatTopics(on: boolean): void {
  if (chatTopicsHere === on) return;
  chatTopicsHere = on;
  chatTopicsListeners.forEach((l) => l());
}

/**
 * The chat topics switch in an answer: true only when the gateway says
 * `chat_topics: true`. A missing field, as from an older gateway, is off.
 */
export function chatTopicsOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { chat_topics?: unknown }).chat_topics === true;
}

/** What the last shell read of this page said about the chat topics. */
export function chatTopicsAllowed(): boolean {
  return chatTopicsHere;
}

/** Live: whether the member's chats sort into topics (CO-2b). */
export function useChatTopicsOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      chatTopicsListeners.add(l);
      return () => {
        chatTopicsListeners.delete(l);
      };
    },
    chatTopicsAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the chat topics. */
export function __setChatTopicsForTests(on: boolean): void {
  setChatTopics(on);
}

// ── The Agents lenses (WS-MCP AMR-1, `agent_coordination.md` §5.12) ────────
//
// `agent_lenses` is a fact of the server, as `chat_topics` is:
// `AGENT_LENSES_ORGS` on the gateway holds the member's org. The Agents view
// of Projects draws its Board, Graph and List lenses only when it is true. The
// shell read is the one writer. Before the read answers, after a failed read
// and after a member change, it reads as off.

let agentLensesHere = false;
const agentLensesListeners = new Set<() => void>();

function setAgentLenses(on: boolean): void {
  if (agentLensesHere === on) return;
  agentLensesHere = on;
  agentLensesListeners.forEach((l) => l());
}

/**
 * The lenses switch in an answer: true only when the gateway says
 * `agent_lenses: true`. A missing field, as from an older gateway, is off.
 */
export function agentLensesOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { agent_lenses?: unknown }).agent_lenses === true;
}

/** What the last shell read of this page said about the Agents lenses. */
export function agentLensesAllowed(): boolean {
  return agentLensesHere;
}

/** Live: whether the Agents view draws its new lenses (AMR-1). */
export function useAgentLensesOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      agentLensesListeners.add(l);
      return () => {
        agentLensesListeners.delete(l);
      };
    },
    agentLensesAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the Agents lenses. */
export function __setAgentLensesForTests(on: boolean): void {
  setAgentLenses(on);
}

// ── The catalog console (INT-UX, `integrations_console.md` §3.10) ──────────
//
// `integrations_catalog` is a fact of the server, as `agent_lenses` is:
// `INTEGRATIONS_CATALOG_ORGS` on the gateway holds the member's org.
// Integrations draws Browse, the MCP servers page and the connect cards only
// when it is true. The shell read is the one writer. Before the read answers,
// after a failed read and after a member change, it reads as off.

let integrationsCatalogHere = false;
const integrationsCatalogListeners = new Set<() => void>();

function setIntegrationsCatalog(on: boolean): void {
  if (integrationsCatalogHere === on) return;
  integrationsCatalogHere = on;
  integrationsCatalogListeners.forEach((l) => l());
}

/**
 * The catalog switch in an answer: true only when the gateway says
 * `integrations_catalog: true`. A missing field, as from an older gateway, is off.
 */
export function integrationsCatalogOn(body: unknown): boolean {
  return (
    !!body && typeof body === "object" && (body as { integrations_catalog?: unknown }).integrations_catalog === true
  );
}

/** What the last shell read of this page said about the catalog console. */
export function integrationsCatalogAllowed(): boolean {
  return integrationsCatalogHere;
}

/** Live: whether Integrations draws the catalog console (INT-UX). */
export function useIntegrationsCatalogOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      integrationsCatalogListeners.add(l);
      return () => {
        integrationsCatalogListeners.delete(l);
      };
    },
    integrationsCatalogAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the catalog console. */
export function __setIntegrationsCatalogForTests(on: boolean): void {
  setIntegrationsCatalog(on);
}

// ── App Home (AH-1, `navigation_shell.md` §4.6) ────────────────────────────
//
// `app_home` is a fact of the server, as `integrations_catalog` is:
// `APP_HOME_ORGS` on the gateway holds the member's org. The sidebar opens an
// app with a `home` on its Home only when it is true (`paneOpenHref`). The
// shell read is the one writer. Before the read answers, after a member
// change, and after a FAILED read, it reads as off: a failed read never
// sends a member to a Home.

let appHomeHere = false;
const appHomeListeners = new Set<() => void>();

function setAppHome(on: boolean): void {
  if (appHomeHere === on) return;
  appHomeHere = on;
  appHomeListeners.forEach((l) => l());
}

/**
 * The App Home switch in an answer: true only when the gateway says
 * `app_home: true`. A missing field, as from an older gateway, is off.
 */
export function appHomeOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { app_home?: unknown }).app_home === true;
}

/** What the last shell read of this page said about App Home. */
export function appHomeAllowed(): boolean {
  return appHomeHere;
}

/** Live: whether the sidebar opens an app on its Home (AH-1). */
export function useAppHomeOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      appHomeListeners.add(l);
      return () => {
        appHomeListeners.delete(l);
      };
    },
    appHomeAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about App Home. */
export function __setAppHomeForTests(on: boolean): void {
  setAppHome(on);
}

// ── Studio code first (STU-LAND, task 5554, `ai_studio_rows/G16.md`) ───────
//
// `studio_code_first` is a fact of the server, as `app_home` is:
// `STUDIO_CODE_FIRST_ORGS` on the gateway holds the member's org. The Studio
// screens, the frame of a screen and the Studio cards take their code-first
// shape only when it is true. Off, each is main's. The shell read is the one
// writer. Before the read answers, after a member change, and after a FAILED
// read, it reads as off: a failed read never turns on a code-first shape.

let studioCodeFirstHere = false;
const studioCodeFirstListeners = new Set<() => void>();

function setStudioCodeFirst(on: boolean): void {
  if (studioCodeFirstHere === on) return;
  studioCodeFirstHere = on;
  studioCodeFirstListeners.forEach((l) => l());
}

/**
 * The Studio code-first switch in an answer: true only when the gateway says
 * `studio_code_first: true`. A missing field, as from an older gateway, is off.
 */
export function studioCodeFirstOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_code_first?: unknown }).studio_code_first === true;
}

/** What the last shell read of this page said about Studio code first. */
export function studioCodeFirstAllowed(): boolean {
  return studioCodeFirstHere;
}

/** Live: whether the Studio surfaces take their code-first shape (STU-LAND). */
export function useStudioCodeFirstOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioCodeFirstListeners.add(l);
      return () => {
        studioCodeFirstListeners.delete(l);
      };
    },
    studioCodeFirstAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about Studio code first. */
export function __setStudioCodeFirstForTests(on: boolean): void {
  setStudioCodeFirst(on);
}

// ── Studio logo (STU-LOGO, task 5588, dark by STU-LAND, task 5554) ─────────
//
// `studio_logo` is a fact of the server, as `studio_code_first` is:
// `STUDIO_LOGO_ORGS` and `STUDIO_ORGS` on the gateway both hold the member's
// org. The bar of the Studio IDE shows the logo menu (Generate, Upload) only
// when it is true. Off, the bar is main's. The shell read is the one writer.
// Before the read answers, after a member change, and after a FAILED read,
// it reads as off: a failed read never offers a logo that buys a picture.

let studioLogoHere = false;
const studioLogoListeners = new Set<() => void>();

function setStudioLogo(on: boolean): void {
  if (studioLogoHere === on) return;
  studioLogoHere = on;
  studioLogoListeners.forEach((l) => l());
}

/**
 * The Studio logo switch in an answer: true only when the gateway says
 * `studio_logo: true`. A missing field, as from an older gateway, is off.
 */
export function studioLogoOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_logo?: unknown }).studio_logo === true;
}

/** What the last shell read of this page said about the Studio logo. */
export function studioLogoAllowed(): boolean {
  return studioLogoHere;
}

/** Live: whether the bar of the Studio IDE shows the logo menu (STU-LOGO). */
export function useStudioLogoOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioLogoListeners.add(l);
      return () => {
        studioLogoListeners.delete(l);
      };
    },
    studioLogoAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the Studio logo. */
export function __setStudioLogoForTests(on: boolean): void {
  setStudioLogo(on);
}

// ── The file upload of a Studio screen (STU-FILE, `ai_studio_rows/STU-FILE.md` Q10) ──
//
// `studio_file_upload` is a fact of the server, as `studio_code_first` is:
// `STUDIO_FILE_UPLOAD_ORGS` on the gateway holds the member's org. Off, the
// frame of a screen has no file method. Before the read answers, after a
// member change and after a FAILED read, it reads as off.

let studioFileUploadHere = false;
const studioFileUploadListeners = new Set<() => void>();

function setStudioFileUpload(on: boolean): void {
  if (studioFileUploadHere === on) return;
  studioFileUploadHere = on;
  studioFileUploadListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_file_upload: true`. A missing field is off. */
export function studioFileUploadOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_file_upload?: unknown }).studio_file_upload === true;
}

/** What the last shell read of this page said about the file upload. */
export function studioFileUploadAllowed(): boolean {
  return studioFileUploadHere;
}

/** Live: whether a screen of a Studio app may take a file (STU-FILE). */
export function useStudioFileUploadOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioFileUploadListeners.add(l);
      return () => {
        studioFileUploadListeners.delete(l);
      };
    },
    studioFileUploadAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the file upload. */
export function __setStudioFileUploadForTests(on: boolean): void {
  setStudioFileUpload(on);
}

// ── The graphics of a Studio app (STU-ART, task 6545, `ai_studio.md` §14 Group ART) ──
//
// `studio_art` is a fact of the server, as `studio_file_upload` is: `STUDIO_ART_ORGS`
// and `STUDIO_ORGS` on the gateway hold the member's org. Off, the frame of a screen
// has no `cc.door.asset`, and each `AppImage` draws its fallback.

let studioArtHere = false;
const studioArtListeners = new Set<() => void>();

function setStudioArt(on: boolean): void {
  if (studioArtHere === on) return;
  studioArtHere = on;
  studioArtListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_art: true`. A missing field is off. */
export function studioArtOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_art?: unknown }).studio_art === true;
}

/** Live: whether a screen of a Studio app may read its graphics (STU-ART). */
export function useStudioArtOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioArtListeners.add(l);
      return () => {
        studioArtListeners.delete(l);
      };
    },
    () => studioArtHere,
    () => false,
  );
}

/** Tests only: set what the shell read said about the graphics. */
export function __setStudioArtForTests(on: boolean): void {
  setStudioArt(on);
}

// ── The click write of a Studio screen (STU-L1e, task 6191, `ai_studio_rows/L1.md`) ──
//
// `studio_screen_click_writes` is a fact of the server, as `studio_file_upload` is:
// `STUDIO_SCREEN_CLICK_WRITES_ORGS` and `STUDIO_ORGS` on the gateway hold the
// member's org. On, a real click on Save in a custom screen stores a create or
// an update at once. Off, each screen write draws the card of L1c. Before the
// read answers, after a member change and after a FAILED read, it reads as off.

let studioScreenClickWritesHere = false;
const studioScreenClickWritesListeners = new Set<() => void>();

function setStudioScreenClickWrites(on: boolean): void {
  if (studioScreenClickWritesHere === on) return;
  studioScreenClickWritesHere = on;
  studioScreenClickWritesListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_screen_click_writes: true`. A missing field is off. */
export function studioScreenClickWritesOn(body: unknown): boolean {
  return !!body && typeof body === "object"
    && (body as { studio_screen_click_writes?: unknown }).studio_screen_click_writes === true;
}

/** What the last shell read of this page said about the click write of a screen. */
export function studioScreenClickWritesAllowed(): boolean {
  return studioScreenClickWritesHere;
}

/** Live: whether a real click on Save in a Studio screen stores at once (STU-L1e). */
export function useStudioScreenClickWritesOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioScreenClickWritesListeners.add(l);
      return () => {
        studioScreenClickWritesListeners.delete(l);
      };
    },
    studioScreenClickWritesAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the click write of a screen. */
export function __setStudioScreenClickWritesForTests(on: boolean): void {
  setStudioScreenClickWrites(on);
}

// ── The map of a Studio screen (STU-MAPS MAPS-1a D1, task 6249, `ai_studio_rows/STU-MAPS.md`) ──
//
// `studio_maps` is a fact of the server, as `studio_file_upload` is:
// `MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS` on the gateway hold the member's
// org. On, the frame of a screen may draw a map (MAPS-1a D2 to D4). Before the
// read answers, after a member change and after a FAILED read, it reads as off.

let studioMapsHere = false;
const studioMapsListeners = new Set<() => void>();

function setStudioMaps(on: boolean): void {
  if (studioMapsHere === on) return;
  studioMapsHere = on;
  studioMapsListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_maps: true`. A missing field is off. */
export function studioMapsOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_maps?: unknown }).studio_maps === true;
}

/** What the last shell read of this page said about the map of a screen. */
export function studioMapsAllowed(): boolean {
  return studioMapsHere;
}

/** Live: whether the frame of a Studio screen may draw a map (STU-MAPS MAPS-1a). */
export function useStudioMapsOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioMapsListeners.add(l);
      return () => {
        studioMapsListeners.delete(l);
      };
    },
    studioMapsAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the map of a screen. */
export function __setStudioMapsForTests(on: boolean): void {
  setStudioMaps(on);
}

// ── The road route of a Studio screen (STU-MAPS MAPS-2 D1, task 6250) ──
//
// `studio_maps_route` is a fact of the server: `MAPS_ROUTE_ORGS` (with the tiles on), `MAPS_ORGS` and
// `STUDIO_CODE_FIRST_ORGS` hold the member's org. On, the SDK of a screen frame has `cc.maps.route`. Before the read
// answers, after a member change and after a FAILED read, it reads as off.

let studioMapsRouteHere = false;
const studioMapsRouteListeners = new Set<() => void>();

function setStudioMapsRoute(on: boolean): void {
  if (studioMapsRouteHere === on) return;
  studioMapsRouteHere = on;
  studioMapsRouteListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_maps_route: true`. A missing field is off. */
export function studioMapsRouteOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_maps_route?: unknown }).studio_maps_route === true;
}

/** What the last shell read of this page said about the road route of a screen. */
export function studioMapsRouteAllowed(): boolean {
  return studioMapsRouteHere;
}

/** Live: whether the frame of a Studio screen may ask for a road route (STU-MAPS MAPS-2). */
export function useStudioMapsRouteOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioMapsRouteListeners.add(l);
      return () => {
        studioMapsRouteListeners.delete(l);
      };
    },
    studioMapsRouteAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the road route of a screen. */
export function __setStudioMapsRouteForTests(on: boolean): void {
  setStudioMapsRoute(on);
}

// ── The place search of a Studio screen (STU-MAPS MAPS-3b D1, task 6452) ──
//
// `studio_maps_place` is a fact of the server: `MAPS_PLACE_ORGS` (with the tiles on), `MAPS_ORGS` and
// `STUDIO_CODE_FIRST_ORGS` hold the member's org. It does not need `MAPS_ROUTE_ORGS`. On, the SDK of a screen frame has
// `cc.maps.place`. Before the read answers, after a member change and after a FAILED read, it reads as off.

let studioMapsPlaceHere = false;
const studioMapsPlaceListeners = new Set<() => void>();

function setStudioMapsPlace(on: boolean): void {
  if (studioMapsPlaceHere === on) return;
  studioMapsPlaceHere = on;
  studioMapsPlaceListeners.forEach((l) => l());
}

/** True only when the gateway says `studio_maps_place: true`. A missing field is off. */
export function studioMapsPlaceOn(body: unknown): boolean {
  return !!body && typeof body === "object" && (body as { studio_maps_place?: unknown }).studio_maps_place === true;
}

/** What the last shell read of this page said about the place search of a screen. */
export function studioMapsPlaceAllowed(): boolean {
  return studioMapsPlaceHere;
}

/** Live: whether the frame of a Studio screen may look up a place (STU-MAPS MAPS-3b). */
export function useStudioMapsPlaceOn(): boolean {
  return useSyncExternalStore(
    (l) => {
      studioMapsPlaceListeners.add(l);
      return () => {
        studioMapsPlaceListeners.delete(l);
      };
    },
    studioMapsPlaceAllowed,
    () => false,
  );
}

/** Tests only: set what the shell read said about the place search of a screen. */
export function __setStudioMapsPlaceForTests(on: boolean): void {
  setStudioMapsPlace(on);
}

/**
 * "Open on" of one app in a layout (§4.6.5). Home is the default, so a
 * missing layout, a missing map and a missing app all read as Home.
 */
export function openOnOf(layout: Pick<StoredShell, "openOn"> | undefined, paneHref: string): OpenOnChoice {
  return layout?.openOn?.[paneHref] === "last" ? "last" : "home";
}

/**
 * Save "Open on" for one app. It shows at once. The body is `openOn` with
 * this one app ALONE. The server merges that entry into the stored map, so a
 * star or a choice for another app that another device saved stays. A refusal puts back what the
 * server last confirmed, and throws, so the caller can say so.
 */
export async function saveOpenOn(paneHref: string, choice: OpenOnChoice): Promise<StoredShell | undefined> {
  const latest = latestShell() ?? confirmed;
  if (latest) put(SHELL_PREFS_PATH, { ...latest, openOn: { ...(latest.openOn ?? {}), [paneHref]: choice } });
  try {
    // The body names this one app. The gateway merges the entry into the
    // stored map, so a choice that another tab saved for another app stays.
    const res = await fetch(SHELL_PREFS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ openOn: { [paneHref]: choice } }),
    });
    if (!res.ok) throw new Error(`shell layout ${res.status}`);
    const saved = asLayout(await res.json());
    if (!saved) throw new Error("shell layout: not a layout");
    confirmed = saved;
    // A layout save that is still out owns the screen. Its answer carries the
    // choice too, because the server keeps it.
    if (settledSeq === saveSeq) put(SHELL_PREFS_PATH, saved);
    return saved;
  } catch (err) {
    const back = confirmed ?? latest;
    if (back && settledSeq === saveSeq) put(SHELL_PREFS_PATH, back);
    throw err;
  }
}

export async function readShellPrefs(): Promise<StoredShell> {
  const res = await fetch(SHELL_PREFS_PATH, { cache: "no-store" });
  if (!res.ok) {
    // A failed read is the flag off (AH-1): never open a Home on a guess.
    setAppHome(false);
    setStudioCodeFirst(false);
    setStudioLogo(false);
    setStudioFileUpload(false);
    setStudioScreenClickWrites(false);
    setStudioMaps(false);
    setStudioMapsRoute(false);
    setStudioMapsPlace(false);
    setStudioArt(false);
    setNewChatItems(false);
    throw new Error(`shell layout ${res.status}`);
  }
  const body: unknown = await res.json();
  const layout = asLayout(body);
  if (!layout) {
    setAppHome(false);
    setStudioCodeFirst(false);
    setStudioLogo(false);
    setStudioFileUpload(false);
    setStudioScreenClickWrites(false);
    setStudioMaps(false);
    setStudioMapsRoute(false);
    setStudioMapsPlace(false);
    setStudioArt(false);
    setNewChatItems(false);
    throw new Error("shell layout: not a layout");
  }
  confirmed = layout;
  // A member the server never asked sees the welcome picker next. The guide
  // holds a start for it BEFORE the switch answers, or the tour would begin
  // under the dialog. The dialog's close lets it go (`welcomeSteps.ts`).
  if (layout.answered === null && shellNavOn() && !askedHere) setGuideHold(true);
  // The one read tells the guide whether its entries may show (GD-5a).
  setGuideAllowed(guideOn(body));
  // And it tells `/studio` whether the Module Studio tab shows (STU-Q15a).
  setModuleRuns(moduleRunsOn(body));
  // And it tells the chat whether it may offer to save a turn as a skill (TOF-1d).
  setSkillOffer(skillOfferOn(body));
  // And it tells the chat list whether it shows Pin and the Pinned group (CO-11).
  setChatPin(chatPinOn(body));
  // And it tells the dock whether the chat offers the move to a new chat (CO-19a).
  setChatMove(chatMoveOn(body));
  // And it tells the chat whether it shows the offer line of a new request (CO-19b).
  setChatMoveOffer(chatMoveOfferOn(body));
  // And it tells the chat whether a new chat lists the open items (NDG-1).
  setNewChatItems(newChatItemsOn(body));
  // And it tells the chat whether it shows the topic groups and chip (CO-2b).
  setChatTopics(chatTopicsOn(body));
  chatFilesStayHere = chatFilesStayOn(body);
  // And it tells the Agents view of Projects whether it draws the lenses (AMR-1).
  setAgentLenses(agentLensesOn(body));
  // And it tells Integrations whether it draws the catalog console (INT-UX).
  setIntegrationsCatalog(integrationsCatalogOn(body));
  // And it tells the sidebar whether an app opens on its Home (AH-1).
  setAppHome(appHomeOn(body));
  // And it tells the Studio surfaces whether they take their code-first shape (STU-LAND).
  setStudioCodeFirst(studioCodeFirstOn(body));
  // And it tells the bar of the Studio IDE whether it shows the logo menu (STU-LOGO).
  setStudioLogo(studioLogoOn(body));
  // And it tells the frame of a Studio screen whether it may take a file (STU-FILE).
  setStudioFileUpload(studioFileUploadOn(body));
  setStudioArt(studioArtOn(body));
  // And it tells a Studio screen whether a real click on Save stores at once (STU-L1e).
  setStudioScreenClickWrites(studioScreenClickWritesOn(body));
  // And it tells the frame of a Studio screen whether it may draw a map (STU-MAPS MAPS-1a).
  setStudioMaps(studioMapsOn(body));
  // And whether it may ask for a road route (STU-MAPS MAPS-2).
  setStudioMapsRoute(studioMapsRouteOn(body));
  // And whether it may look up a place (STU-MAPS MAPS-3b).
  setStudioMapsPlace(studioMapsPlaceOn(body));
  return layout;
}

/**
 * The body of a layout save. ⚠️ The nudge mark is never sent as null (CF-2):
 * the browser never clears it (one nudge, ever, §9.2 Q4), and the server
 * keeps the stored value for a key the body omits. A layout built from
 * `EMPTY_SHELL`, as the welcome dialog's is, would name it null otherwise,
 * and bring the nudge back on every device.
 *
 * The tour mark (`tour_seen_at`, GD-5a) is never sent: `markTourSeen` alone
 * writes it, and the server keeps it for a body that omits it. The body names
 * the layout's keys and no other, so a fact of the server such as `guide`
 * never goes back (the gateway refuses an unknown key with a 422).
 *
 * The hello mark (`buddy_hello_at`, BUD-1) is never sent either: the hello
 * route alone writes it, first write wins, and the server keeps it.
 *
 * "Open on" (`openOn`, AH-1) is never sent either: `saveOpenOn` alone writes
 * it, and the server keeps it for a body that omits it.
 */
/**
 * The most hrefs `pins` or `known` may hold in a save. The gateway refuses a
 * longer list with a 422 (`max_length=64`, `routes/admin/me.py`). System panes
 * come first and installs are cut, so a hide on a system pane always stays.
 */
export const KNOWN_MAX = 64;

function capSystemFirst<T extends readonly string[] | null>(list: T): T | string[] {
  if (!list || list.length <= KNOWN_MAX) return list;
  return [...list.filter((h) => STARRABLE.has(h)), ...list.filter((h) => !STARRABLE.has(h))].slice(0, KNOWN_MAX);
}

/**
 * After a save whose answer lacks `href`, the server dropped the star (a stale
 * or foreign install). It drops the href from `pins` and from `known`, so rule
 * 4 would show it as new. Put it in `known` and out of `pins` on the screen.
 */
export function keepDroppedHidden(saved: StoredShell, href: string): StoredShell {
  const patched: StoredShell = {
    ...saved,
    pins: (saved.pins ?? []).filter((h) => h !== href),
    known: [...new Set([...(saved.known ?? []), href])],
  };
  put(SHELL_PREFS_PATH, patched);
  return patched;
}

export function bodyFor(
  next: StoredShell | null,
): (Omit<StoredShell, "chat_first_message_at" | "tour_seen_at" | "buddy_hello_at" | "crm_start_closed_at" | "openOn"> & { chat_first_message_at?: string }) | null {
  if (!next) return null;
  const { preset, answered, pins, known, cardOrder, newOrder, chat_first_message_at } = next;
  const rest = { preset, answered, pins: capSystemFirst(pins), known: capSystemFirst(known), cardOrder, newOrder };
  return chat_first_message_at ? { ...rest, chat_first_message_at } : rest;
}

/**
 * Store `next`, or reset with `null`. It shows at once.
 *
 * On a refusal it throws, so the caller can say so. With `keep`, the chosen
 * layout stays for this page (an answer to the question). Without it, the
 * cache goes back to what it held (a star).
 *
 * ⚠️ **Saves can overlap** (two quick stars). Each save takes a number, and
 * only the NEWEST one writes the cache or reverts it. An older success must
 * not paint over the newer choice, and an older failure must not undo it.
 * A newer save carries the older change too, because a toggle builds on
 * `latestShell()`. Fence: `shellCache.test.ts`, "overlapping saves".
 */
export async function saveShellPrefs(
  next: StoredShell | null,
  opts: { keep?: boolean } = {},
): Promise<StoredShell> {
  const seq = ++saveSeq;
  const newest = () => seq === saveSeq;
  const before = peek<StoredShell>(SHELL_PREFS_PATH)?.data;
  const shown = next ?? EMPTY_SHELL;
  put(SHELL_PREFS_PATH, shown);
  try {
    const res = await fetch(SHELL_PREFS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bodyFor(next)),
    });
    if (!res.ok) throw new Error(`shell layout ${res.status}`);
    const saved = asLayout(await res.json()) ?? shown;
    // The server's word, unless a newer save already confirmed a later one.
    if (seq > confirmedSeq) {
      confirmedSeq = seq;
      confirmed = saved;
    }
    if (newest()) {
      settledSeq = seq;
      unsaved = undefined;
      put(SHELL_PREFS_PATH, saved);
    } else if (settledSeq === saveSeq && confirmedSeq === seq) {
      // The newer save already failed and reverted. This older one is now
      // the server's latest word, so the screen shows it.
      put(SHELL_PREFS_PATH, saved);
    }
    return saved;
  } catch (err) {
    const back = confirmed ?? before;
    if (!newest()) {
      // A newer save owns the cache now. It carries this change too.
    } else if (opts.keep) {
      settledSeq = seq;
      unsaved = shown;
      put(SHELL_PREFS_PATH, shown);
    } else if (back) {
      // Back to what the SERVER last confirmed, not to `before`: when two
      // saves overlap, `before` is the older save's guess, which the server
      // may never have stored.
      settledSeq = seq;
      put(SHELL_PREFS_PATH, back);
    } else {
      settledSeq = seq;
      // Nothing was known before: drop the guess, and read the truth again.
      invalidate(SHELL_PREFS_PATH);
    }
    throw err;
  }
}

// ── The nudge mark (WS-62 CF-2, `chat_first_surface.md` §4.7, D-CF-7) ──────
//
// `chat_first_message_at` is one field of the layout. The server holds it, so
// the nudge never returns on another device. The browser holds a copy under
// the account's scope, so the nudge never flashes before the read lands, and
// never after a layout save that has not answered yet.

// The browser copy's key and its read, write and clear live in
// `shellCache.ts`, beside the layout's copy, so `lib/sessions.ts` can clear
// them on sign-out without importing this hook.
export { NUDGE_PREFIX, nudgeKey, readNudgeRetired } from "./shellCache";

// The page's own memory of the mark, so a dismissal hides the bubble at once
// and a second call does nothing.
let nudgeRetiredHere = false;
const nudgeListeners = new Set<() => void>();

/**
 * The wait before each write of the mark, after the last one failed. Its
 * length is the most writes of one page (task 6025): each message wrote the
 * mark again while the server refused it, 276 times in 15 minutes.
 */
export const MARK_WAITS_MS: readonly number[] = [0, 30_000, 120_000];
let markTries = 0;
let markNextAt = 0;

/** A 401 or a 403 is final. Any other failure waits for its next turn. */
function markFailed(status: number | null): void {
  markTries = status === 401 || status === 403 ? MARK_WAITS_MS.length : markTries + 1;
  markNextAt = Date.now() + (MARK_WAITS_MS[markTries] ?? 0);
}

onClear(() => {
  markTries = 0;
  markNextAt = 0;
  nudgeRetiredHere = false;
  nudgeListeners.forEach((l) => l());
});
function subscribeNudge(listener: () => void): () => void {
  nudgeListeners.add(listener);
  return () => {
    nudgeListeners.delete(listener);
  };
}
const getNudgeRetired = () => nudgeRetiredHere;
const getServerNudgeRetired = () => false;

/** Whether this page already retired the nudge. */
export function useNudgeRetiredHere(): boolean {
  return useSyncExternalStore(subscribeNudge, getNudgeRetired, getServerNudgeRetired);
}

/**
 * Whether the member wrote in any chat of the list (CF-2, and CF-5's review
 * of #1216). A chat counts only with a MEMBER turn. The day's brief is an
 * agent turn that the server posts before the member types, so a chat with
 * the brief alone keeps the nudge. The server's list says `hasUserMessage`.
 * A chat the server has not listed yet has no such fact, so its message
 * count stands in, as before CF-5.
 */
export function memberWrote(
  list: ReadonlyArray<Pick<ChatSession, "messageCount" | "hasUserMessage">>,
): boolean {
  return list.some((s) => s.hasUserMessage ?? (s.messageCount ?? 0) > 0);
}

/**
 * Whether the nudge shows (CF-2). Only when the SERVER's layout for this
 * page says the member never wrote (`fresh`, never the browser copy of the
 * layout, which may be old), and neither this browser nor this page knows
 * better.
 */
export function nudgeShows(a: {
  chatFirst: boolean;
  fresh: StoredShell | undefined;
  retiredHere: boolean;
  retiredInBrowser: boolean;
  welcomeOpen: boolean;
  assistantOpen: boolean;
  /**
   * Whether the member already has a chat with a message. Null until the
   * session list has answered. A layout stored before the mark existed has
   * no key, so every existing member reads as null there (review of
   * #1206): their chats are the fact that they wrote (§4.7).
   */
  hasChats: boolean | null;
  /**
   * The hello (BUD-1) is on its way in this page, or the server holds its
   * stamp. The hello takes the nudge's place, so the bubble stays away.
   */
  helloPending?: boolean;
}): boolean {
  if (!a.chatFirst || a.welcomeOpen || a.assistantOpen) return false;
  if (a.helloPending || (a.fresh?.buddy_hello_at ?? null) !== null) return false;
  if (a.retiredHere || a.retiredInBrowser) return false;
  if (a.hasChats !== false) return false;
  return a.fresh !== undefined && a.fresh.chat_first_message_at === null;
}

/**
 * The member wrote to the assistant, or dismissed the nudge. The browser
 * copy and the page's memory take it at once. The server takes it once, as
 * a KEY-ONLY write: the body names `chat_first_message_at` and nothing else,
 * and the gateway merges it into the stored layout in one statement. So a
 * star another device saved later is never written over (review of #1206).
 * A layout the page already holds as stamped is left alone.
 *
 * A second call, and every call after the server said yes, does nothing. A
 * write that failed goes again with a later message, `MARK_WAITS_MS` times.
 */
export async function markChatFirstMessage(scope: string | null | undefined): Promise<void> {
  if (!nudgeRetiredHere) {
    nudgeRetiredHere = true;
    nudgeListeners.forEach((l) => l());
  }
  writeNudgeRetired(scope);
  const latest = latestShell() ?? confirmed;
  if (latest?.chat_first_message_at) return;
  if (markTries >= MARK_WAITS_MS.length || Date.now() < markNextAt) return;
  const now = new Date().toISOString();
  // The screen takes the mark at once, so the bubble never comes back
  // while the write is out. The server's merged answer replaces it.
  if (latest) put(SHELL_PREFS_PATH, { ...latest, chat_first_message_at: now });
  try {
    const res = await fetch(SHELL_PREFS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_first_message_at: now }),
    });
    if (!res.ok) {
      markFailed(res.status);
      return;
    }
    const saved = asLayout(await res.json());
    if (!saved) return;
    confirmed = saved;
    put(SHELL_PREFS_PATH, saved);
  } catch {
    markFailed(null);
    /* the browser copy holds for this device; another device shows it once */
  }
}

// ── The tour mark (WS-OB GD-5a, `assistant_guide.md` §5.3) ─────────────────
//
// `tour_seen_at` is one field of the layout, on the path of the nudge mark.
// It is a record for GD-14, never a gate: the account menu keeps "Take the
// tour", so a member may take it again. It hides nothing, so it needs no
// browser copy.

/**
 * The member started the tour. The server takes it once, as a KEY-ONLY
 * write, as `markChatFirstMessage` does, and stores its own time in place of
 * this device's. A layout that already holds the mark is left alone, so the
 * record keeps the FIRST start. A second call in one page does nothing.
 */
export async function markTourSeen(): Promise<void> {
  if (tourSeenHere) return;
  tourSeenHere = true;
  const latest = latestShell() ?? confirmed;
  if (latest?.tour_seen_at) return;
  try {
    const res = await fetch(SHELL_PREFS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tour_seen_at: new Date().toISOString() }),
    });
    if (!res.ok) return;
    const saved = asLayout(await res.json());
    if (!saved) return;
    confirmed = saved;
    // A layout save that is still out owns the screen. Its answer carries the
    // mark too, because the server keeps it.
    if (settledSeq === saveSeq) put(SHELL_PREFS_PATH, saved);
  } catch {
    /* a lost record: the tour itself is not affected */
  }
}

// ── The CRM start mark (CRM-SET SET-2, task 6265) ──────────────────────────
//
// `crm_start_closed_at` is one field of the layout, a first mark on the path of
// the tour mark. The empty CRM shows its start panel until it is set. The member
// owns it on the server, so it follows them to each device.

/**
 * The member chose "I'll set it up myself". The server takes the time once,
 * as a KEY-ONLY write, and keeps the first. It shows at once, and a refusal
 * puts the panel back and throws, so the caller can say so.
 */
export async function closeCrmStart(): Promise<void> {
  const latest = latestShell() ?? confirmed;
  if (latest?.crm_start_closed_at) return;
  const stamp = new Date().toISOString();
  if (latest) put(SHELL_PREFS_PATH, { ...latest, crm_start_closed_at: stamp });
  try {
    const res = await fetch(SHELL_PREFS_PATH, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ crm_start_closed_at: stamp }),
    });
    if (!res.ok) throw new Error(`shell layout ${res.status}`);
    const saved = asLayout(await res.json());
    if (!saved) throw new Error("shell layout: not a layout");
    confirmed = saved;
    if (settledSeq === saveSeq) put(SHELL_PREFS_PATH, saved);
  } catch (err) {
    const back = confirmed ?? latest;
    if (back && settledSeq === saveSeq) put(SHELL_PREFS_PATH, back);
    throw err;
  }
}

// ── The hello mark (WS-BUD BUD-1, D177) ────────────────────────────────────
//
// `buddy_hello_at` is one field of the layout. The HELLO ROUTE writes it, on
// the server, first write wins, and posts the row only when it won. So this
// file never PUTs it: `markBuddyHello` only tells the screen, so the nudge
// stays away while the answer is out. The next read carries the server's time.

let helloPendingHere = false;
const helloListeners = new Set<() => void>();

/** The hello is on its way in this page (set by the landing, see `useChatFirstLanding`). */
export function helloIsPending(): boolean {
  return helloPendingHere;
}

/** The hello is asked for, or answered. */
export function setHelloPending(on: boolean): void {
  if (helloPendingHere === on) return;
  helloPendingHere = on;
  helloListeners.forEach((l) => l());
}

/** Live: whether the hello is pending in this page. */
export function useHelloPending(): boolean {
  return useSyncExternalStore(
    (l) => {
      helloListeners.add(l);
      return () => {
        helloListeners.delete(l);
      };
    },
    () => helloPendingHere,
    () => false,
  );
}

/**
 * The hello was posted. The screen takes the mark at once with the time of
 * this device (it gates only the nudge), and the server's own time replaces
 * it at the next read. The write itself happened in the hello route.
 */
export function markBuddyHello(): void {
  const latest = latestShell() ?? confirmed;
  if (!latest || latest.buddy_hello_at) return;
  put(SHELL_PREFS_PATH, { ...latest, buddy_hello_at: new Date().toISOString() });
}

/**
 * How long the sidebar waits for the layout before it draws every app. Short
 * on purpose: Home and Add apps wait with it, and a late narrowing costs less
 * than a blank rail (review, 2026-10-11). The skeleton shows only with no
 * browser copy, so a page waits at most once.
 */
export const SHELL_WAIT_MS = 2_000;

/**
 * True while the sidebar should draw its skeleton: nothing is known yet (no
 * read answered, and no browser copy), and the wait has not run out. A
 * failed read ends it at once (`loading` goes false), and so does the wait
 * of `SHELL_WAIT_MS`. Then every held app shows.
 * Without it, every app painted and then the sidebar narrowed to the stars.
 */
export function useShellPending(loading: boolean): boolean {
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    if (!loading) return;
    const t = setTimeout(() => setWaited(true), SHELL_WAIT_MS);
    return () => clearTimeout(t);
  }, [loading]);
  return loading && !waited;
}

export interface ShellPrefsState {
  /** What the shell draws from: the page's choice, the server, or the copy. */
  stored: StoredShell | undefined;
  /**
   * What the SERVER said in this page, or the member's choice in it. Never
   * the browser copy. The first sign-in question opens on this alone.
   */
  fresh: StoredShell | undefined;
  /** What to draw. The role's preset when nothing is known. */
  layout: ShellLayout;
  /**
   * True while nothing is known: no read answered, and no copy. Also true
   * while the org default holds the shell (`orgLayoutSettled`): null pins,
   * no copy and no answer of the org default, for `ORG_LAYOUT_WAIT_MS` at most.
   */
  loading: boolean;
  /** True when the last read failed and nothing else is known. */
  failed: boolean;
  /** False with the shell nav off, or with no workspace. */
  enabled: boolean;
  /**
   * True once the read of THIS page has answered, with a layout or a fault,
   * and no read is out. False while it is out, and false after a clear of
   * the cache (an identity bind) until the read runs again. The chat-first
   * landing waits on this (CF-2, review of #1206).
   */
  answered: boolean;
}

/**
 * Whether to read the layout. With the shell nav on: once a session exists
 * while access resolves, so the read runs beside the access read, and then
 * only for a member with a workspace (`shouldPollWorkspace`).
 */
export function shellReadEnabled(a: {
  navOn: boolean;
  sessionStatus: string;
  accessLoading: boolean;
  hasWorkspace: boolean;
}): boolean {
  if (!a.navOn) return false;
  return a.accessLoading ? a.sessionStatus === "authenticated" : a.hasWorkspace;
}

/**
 * The layout for this member. With the shell nav off it reads nothing and
 * reports `enabled: false`, so every surface draws as before NS-7.
 */
export function useShellPrefs(): ShellPrefsState {
  const { access, loading: accessLoading } = useAccess();
  const { status } = useSession();
  const hasWorkspace = shouldPollWorkspace(access, accessLoading);
  const reading = shellReadEnabled({
    navOn: shellNavOn(),
    sessionStatus: status,
    accessLoading,
    hasWorkspace,
  });
  const res = useCachedResource<StoredShell>(reading ? SHELL_PREFS_PATH : null, readShellPrefs, {
    // A layout changes when the member changes it, and every write puts the
    // new value into the cache. So a short revisit never asks again.
    ttl: 60_000,
    revalidateOnFocus: false,
  });

  // The account, in the scope the chat caches use. Null until access resolves.
  const enabled = reading && hasWorkspace;
  const scope = enabled ? chatScope(access.email, access.organization?.id) : null;
  const cached = useMemo(() => readCachedLayout(scope), [scope]);
  // Keep what the server confirmed, under this account, after each answer.
  useEffect(() => {
    const layout = confirmedLayout();
    if (scope && layout) writeCachedLayout(scope, layout);
  }, [scope, res.data]);

  // The org default (PKG-17b): a fallback for a member with no stored choice.
  // Its browser copy draws the first frame. With no copy, the hold below
  // waits for the read, for `ORG_LAYOUT_WAIT_MS` at most.
  const org = useOrgLayout(enabled, scope);
  const [orgWaited, setOrgWaited] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setOrgWaited(true), ORG_LAYOUT_WAIT_MS);
    return () => clearTimeout(t);
  }, []);
  const fresh = enabled ? (unsaved ?? res.data) : undefined;
  const stored = enabled ? (fresh ?? cached) : undefined;
  const orgHold =
    stored !== undefined &&
    !orgLayoutSettled({
      storedPins: stored.pins,
      orgState: org.state,
      elapsedMs: orgWaited ? ORG_LAYOUT_WAIT_MS : 0,
    });
  return {
    stored,
    fresh,
    layout: shellLayout(stored, access.roles ?? [], orgDefaultFor(org.layout, access.roles ?? [])),
    loading: enabled && ((stored === undefined && res.loading) || orgHold),
    failed: enabled && stored === undefined && !res.loading && res.error !== null,
    enabled,
    answered: enabled && !res.loading && (res.data !== undefined || res.error !== null),
  };
}
