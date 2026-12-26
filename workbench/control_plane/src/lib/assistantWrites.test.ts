/**
 * Task #124 — the assistant's tool writes reach every live app through the one
 * path: `useAgentChat` -> `assistantWrites` -> `wireLiveRefresh` ->
 * `useLiveRefresh(run, app)`. Pure, no DOM.
 */
import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { APP_REQUESTS_KEY, requestKey } from "@/app/integrations/lib/appRequests";
import { LIVE_PANES } from "@/lib/nav";
import { PLACEMENT } from "@/lib/chatPlacement";
import { clearAll, peek, put } from "@/lib/dataCache";
import { sourceKey } from "@/lib/studio/dataDoor";
import { APP_PAGE_KEY_PREFIX } from "@/lib/studio/liveKey";
import { createRealDoor, isLiveDoorKey } from "@/lib/studio/realDoor";
import { STUDIO_CARD_TOOLS } from "@/lib/studio/studioCardState";

import {
  APPS_WITHOUT_WRITE_TOOLS,
  APPS_WITH_WRITE_TOOLS,
  CONNECTIONS_KEY_PREFIX,
  ASSISTANT_WROTE_EVENT,
  STUDIO_RECORD_WRITES,
  appsForWrite,
  eventNamesApp,
  noteToolEnd,
  noteToolStart,
} from "./assistantWrites";
import { wireLiveRefresh } from "./liveRefresh";

const SRC = path.join(__dirname, "..");
const read = (p: string) => fs.readFileSync(path.join(SRC, p), "utf-8");

/** Where each app calls `useLiveRefresh(..., "<app>")`. */
const WIRING: Record<string, string> = {
  projects: "app/projects/page.tsx",
  tasks: "app/tasks/page.tsx",
  calendar: "app/calendar/page.tsx",
  email: "app/email/page.tsx",
  crm: "app/crm/page.tsx",
  knowledge: "app/knowledge/layout.tsx",
  artifacts: "components/ArtifactSidebar.tsx",
  studio: "app/studio/page.tsx",
};

describe("which tool changes which app", () => {
  it("every write tool of the chat map names an app, but the profile tools", () => {
    for (const [name, place] of Object.entries(PLACEMENT)) {
      if (place !== "write") continue;
      if (name.startsWith("profile_")) {
        expect(appsForWrite(name), name).toEqual([]);
      } else {
        expect(appsForWrite(name).length, name).toBeGreaterThan(0);
      }
    }
  });

  it("each crm_ write of the chat map reads the CRM again, never the task store", () => {
    // Task 5352: a CRM write missing from CRM_WRITES fell through to the
    // task store, so the CRM list did not read again after a chat write.
    for (const [name, place] of Object.entries(PLACEMENT)) {
      if (place === "write" && name.startsWith("crm_")) {
        expect(appsForWrite(name), name).toEqual(["crm"]);
      }
    }
  });

  it("a read changes no app", () => {
    for (const [name, place] of Object.entries(PLACEMENT)) {
      if (place === "evidence") expect(appsForWrite(name), name).toEqual([]);
    }
    expect(appsForWrite("unknown_tool")).toEqual([]);
  });

  it("each app has its own tools", () => {
    expect(appsForWrite("create_task")).toEqual(["projects", "tasks", "calendar"]);
    expect(appsForWrite("my_tasks_schedule")).toEqual(["projects", "tasks", "calendar"]);
    expect(appsForWrite("update_deal_status")).toEqual(["crm"]);
    expect(appsForWrite("crm_create_form")).toEqual(["crm"]);
    expect(appsForWrite("crm_delete_form")).toEqual(["crm"]);
    expect(appsForWrite("draft_reply")).toEqual(["email"]);
    expect(appsForWrite("propose_page")).toEqual(["knowledge"]);
    expect(appsForWrite("write_artifact")).toEqual(["artifacts"]);
    expect(appsForWrite("compute_run")).toEqual(["artifacts"]); // task 3983
    expect(appsForWrite("mcp__x__compute_run")).toEqual(["artifacts"]);
    expect(appsForWrite("skill__create_task")).toEqual(["projects", "tasks", "calendar"]);
  });
});

describe("the announcement", () => {
  it("names the apps, and only for a write that succeeded", () => {
    const got: unknown[] = [];
    const g = globalThis as unknown as Record<string, unknown>;
    const had = { window: g.window, CustomEvent: g.CustomEvent };
    g.CustomEvent = class { type: string; detail: unknown; constructor(t: string, i: { detail: unknown }) { this.type = t; this.detail = i.detail; } };
    g.window = { dispatchEvent: (e: { type: string; detail: unknown }) => got.push([e.type, e.detail]) };
    try {
      noteToolStart("a", "update_deal_status");
      expect(noteToolEnd("a", undefined, false)).toEqual([]);
      noteToolStart("b", "update_deal_status");
      expect(noteToolEnd("b", undefined, true)).toEqual(["crm"]);
      expect(noteToolEnd("c", "search_crm", true)).toEqual([]);
      expect(got).toEqual([[ASSISTANT_WROTE_EVENT, { apps: ["crm"], tool: "update_deal_status" }]]);
    } finally {
      g.window = had.window;
      g.CustomEvent = had.CustomEvent;
    }
  });

  it("eventNamesApp reads the detail", () => {
    expect(eventNamesApp({ apps: ["crm"] }, "crm")).toBe(true);
    expect(eventNamesApp({ apps: ["crm"] }, "email")).toBe(false);
    expect(eventNamesApp(undefined, "email")).toBe(false);
  });
});

describe("wireLiveRefresh and the assistant event", () => {
  function rig() {
    const handlers: Record<string, Array<(e?: unknown) => void>> = {};
    const add = (t: string, f: (e?: unknown) => void) => (handlers[t] ??= []).push(f);
    const remove = (t: string, f: (e?: unknown) => void) => {
      handlers[t] = (handlers[t] ?? []).filter((x) => x !== f);
    };
    const doc = { visibilityState: "visible", addEventListener: add, removeEventListener: remove };
    const win = { addEventListener: add, removeEventListener: remove };
    const fire = (t: string, detail?: unknown) => (handlers[t] ?? []).slice().forEach((f) => f({ detail }));
    return { doc, win, fire, handlers };
  }

  /** Timers a test runs by hand. */
  function hand() {
    const queue = new Map<number, () => void>();
    let next = 0;
    return {
      timers: {
        set: (fn: () => void) => { next += 1; queue.set(next, fn); return next; },
        clear: (h: unknown) => { queue.delete(h as number); },
      },
      flush: () => { const fns = [...queue.values()]; queue.clear(); fns.forEach((f) => f()); },
      size: () => queue.size,
    };
  }

  it("reads once the writes settle, when the event names this app", () => {
    const r = rig();
    const t = hand();
    let n = 0;
    wireLiveRefresh(() => n++, { doc: r.doc, win: r.win, app: "crm", timers: t.timers });
    r.fire(ASSISTANT_WROTE_EVENT, { apps: ["crm"] });
    expect(n).toBe(0);
    t.flush();
    expect(n).toBe(1);
    r.fire(ASSISTANT_WROTE_EVENT, { apps: ["email"] });
    t.flush();
    expect(n).toBe(1);
  });

  it("a burst of twenty writes folds into ONE read", () => {
    const r = rig();
    const t = hand();
    let n = 0;
    wireLiveRefresh(() => n++, { doc: r.doc, win: r.win, app: "projects", timers: t.timers });
    for (let i = 0; i < 20; i += 1) r.fire(ASSISTANT_WROTE_EVENT, { apps: ["projects"] });
    expect(t.size()).toBe(1);
    t.flush();
    expect(n).toBe(1);
  });

  it("a surface with no app ignores the event, and cleanup removes it", () => {
    const r = rig();
    let n = 0;
    const off = wireLiveRefresh(() => n++, { doc: r.doc, win: r.win });
    r.fire(ASSISTANT_WROTE_EVENT, { apps: ["crm"] });
    expect(n).toBe(0);
    off();
    expect(Object.values(r.handlers).every((h) => h.length === 0)).toBe(true);
  });
});

describe("the Studio pack (D179)", () => {
  it("a studio write tool names the studio app, and a studio read tool names none", () => {
    for (const w of ["studio_save", "studio_publish", "studio_skill_save", "studio_skill_state",
      // STU-A5c-2: a chat delete takes an app out of the library, so the library re-reads.
      "studio_delete_package",
      // STU-K1d: a chat create from a template adds an app to the library, so the library re-reads.
      "studio_create_from_template",
      // STU-B2c-2b: a resend after the approval writes a record, so an open app re-reads.
      "studio_record_create", "studio_record_update", "studio_record_delete",
      // STU-J2b-3a: the ask, the approve and the reject move the review state of a version.
      "studio_request_approval", "studio_approve", "studio_reject",
      // STB-6b: a publish, a roll back, a pause or a turn on changes a workflow of the library.
      "studio_workflow_publish", "studio_workflow_live",
      // PAR-8a: the four other workflow writes.
      "studio_workflow_run", "studio_workflow_save", "studio_workflow_build",
      "studio_workflow_module",
      // PAR-9: the five Custom Apps writes.
      "custom_app_save", "custom_app_files", "custom_app_publish", "custom_app_share",
      "custom_app_data",
      // STU-AF10b-3: a view save, share, change or delete changes a saved view of an app.
      "studio_view_manage",
      // BRAIN-F1: an approved restore changes the draft of an app.
      "studio_revisions",
      // STU-MCP S5: an approved restore changes the live app and its draft.
      "studio_backups"]) {
      expect(appsForWrite(w), w).toEqual(["studio"]);
    }
    for (const rd of ["studio_draft", "studio_validate", "studio_patch", "studio_outline", "studio_plan",
      "studio_describe", "studio_list_actions", "studio_package_get", "studio_record_list",
      "studio_skill_list", "studio_interview", "studio_list_approvals", "studio_workflow_read",
      "studio_workflow_runs", "studio_workflow_check", "studio_workflow_catalog",
      "custom_app_read"]) {
      expect(appsForWrite(rd), rd).toEqual([]);
    }
  });

  // Mutation: drop the `invalidate(APP_PAGE_KEY_PREFIX)` line -> red.
  it("a finished studio_publish drops the package read of the app pages, and a studio_save does not", () => {
    put(`${APP_PAGE_KEY_PREFIX}p1`, { id: "p1" });
    noteToolStart("p0", "studio_save");
    noteToolEnd("p0", undefined, true);
    expect(peek(`${APP_PAGE_KEY_PREFIX}p1`)).toBeDefined();
    noteToolStart("p1", "studio_publish");
    noteToolEnd("p1", undefined, true);
    expect(peek(`${APP_PAGE_KEY_PREFIX}p1`)).toBeUndefined();
  });

  // STU-MCP S5. Mutation: drop either `invalidate` of `studio_backups` -> red.
  it("a restore of Mira drops the reads of the open app page and of its records", () => {
    const [page, live] = [`${APP_PAGE_KEY_PREFIX}p1`, "studio:5b1e3c2a-7d4f-4a6b-9c8d-0e1f2a3b4c5d:live:visit"];
    expect(isLiveDoorKey(live)).toBe(true);
    for (const ok of [false, true]) {
      put(page, { id: "p1" });
      put(live, { rows: [] });
      noteToolStart(`b-${ok}`, "studio_backups");
      noteToolEnd(`b-${ok}`, undefined, ok);
      expect(peek(page) === undefined).toBe(ok);
      expect(peek(live) === undefined).toBe(ok);
    }
  });

  // BRAIN-F1. The build page reads its draft again by itself (`draftWatch.ts`), as after a studio_save.
  // Mutation: take studio_revisions out of STUDIO_WRITES or of CONNECT_WRITES -> red.
  it("an approved restore refreshes the open Studio, and a failed call does not", () => {
    put(`${CONNECTIONS_KEY_PREFIX}p1`, { id: "p1" });
    noteToolStart("r0", "studio_revisions");
    expect(noteToolEnd("r0", undefined, false)).toEqual([]);
    expect(peek(`${CONNECTIONS_KEY_PREFIX}p1`)).toBeDefined();
    noteToolStart("r1", "studio_revisions");
    expect(noteToolEnd("r1", undefined, true)).toEqual(["studio"]);
    expect(peek(`${CONNECTIONS_KEY_PREFIX}p1`)).toBeUndefined();
  });

  it("a finished studio_save fires the refresh for studio, and a read does not", () => {
    const seen: unknown[] = [];
    const prev = (globalThis as { window?: unknown }).window;
    (globalThis as { window?: unknown }).window = {
      dispatchEvent: (e: { detail: unknown }) => { seen.push(e.detail); return true; },
    };
    try {
      noteToolStart("a1", "studio_save");
      expect(noteToolEnd("a1", undefined, true)).toEqual(["studio"]);
      noteToolStart("a2", "studio_describe");
      expect(noteToolEnd("a2", undefined, true)).toEqual([]);
      noteToolStart("a3", "studio_save");
      expect(noteToolEnd("a3", undefined, false)).toEqual([]);
    } finally {
      (globalThis as { window?: unknown }).window = prev;
    }
    expect(seen).toEqual([{ apps: ["studio"], tool: "studio_save" }]);
  });
});

describe("every live app with write tools is wired (the fence for #124)", () => {
  it("each app in the table calls useLiveRefresh with its own name", () => {
    for (const app of APPS_WITH_WRITE_TOOLS) {
      const file = WIRING[app];
      expect(file, `${app} has no wiring row`).toBeTruthy();
      expect(read(file), `${app}: ${file}`).toMatch(new RegExp(`useLiveRefresh\\([\\s\\S]*?"${app}"\\)`));
    }
  });

  it("every live pane is either wired or named as having no write tools", () => {
    for (const p of LIVE_PANES) {
      const slug = p.href.split("/")[1];
      const known = APPS_WITH_WRITE_TOOLS.some((a) => a === slug) || slug in APPS_WITHOUT_WRITE_TOOLS;
      // These panes have no assistant write tool at all (not a data app, or the
      // write goes through a surface that owns its own refresh).
      const OTHER = new Set(["", "dashboard", "whatsapp", "chat", "approvals", "integrations", "settings", "people"]);
      expect(known || OTHER.has(slug) || slug === "", `${p.href} is live and in no table`).toBe(true);
    }
  });

  it("the chat stream's live loop calls the one notifier", () => {
    const hook = read("hooks/useAgentChat.ts");
    expect(hook).toContain("noteToolEnd(");
    expect(hook).toContain("noteToolStart(");
    // The reconnect loop replays old events and must not announce.
    const replay = hook.slice(hook.indexOf("Mirror the live loop"));
    expect(replay.slice(0, 6000)).not.toContain("noteToolEnd(");
  });

  it("the old path stays: Projects still hears a receipt card", () => {
    expect(read("lib/liveRefresh.ts")).toContain("PROJECTS_CHANGED_EVENT");
  });
});

describe("a record write of Mira reads the approval cards again (STU-B2c-2c)", () => {
  // The re-review's P3: after a saved resend, the card still showed
  // "Approved" and "Tell the assistant" until the window took focus. The
  // write seam now drops the cached request reads, so each card reads its
  // request again. Mutation: drop the invalidate in announceAssistantWrite ->
  // the first case goes red.
  const RID = "5b1e3c2a-7d4f-4a6b-9c8d-0e1f2a3b4c5d";
  const seed = () => {
    clearAll();
    put(requestKey(RID), { request_id: RID, state: "approved" });
    put(APP_REQUESTS_KEY, { rows: [], more: 0 });
  };

  it("names the three record writes that the card draws", () => {
    expect([...STUDIO_RECORD_WRITES].sort()).toEqual([...STUDIO_CARD_TOOLS].sort());
    expect(requestKey(RID).startsWith(APP_REQUESTS_KEY)).toBe(true);
  });

  it("a saved resend drops the read of each request and of the list", () => {
    for (const tool of STUDIO_CARD_TOOLS) {
      seed();
      noteToolStart(`w-${tool}`, tool);
      expect(noteToolEnd(`w-${tool}`, undefined, true)).toEqual(["studio"]);
      expect(peek(requestKey(RID)), tool).toBeUndefined();
      expect(peek(APP_REQUESTS_KEY), tool).toBeUndefined();
    }
    clearAll();
  });

  it("a read, another studio write and a failed call keep the reads", () => {
    for (const [tool, ok] of [["studio_record_list", true], ["studio_save", true],
      ["studio_record_create", false]] as const) {
      seed();
      noteToolStart(`r-${tool}`, tool);
      noteToolEnd(`r-${tool}`, undefined, ok);
      expect(peek(requestKey(RID)), tool).toBeDefined();
    }
    clearAll();
  });
});

describe("a record write of Mira reads the records again (STU-F5a)", () => {
  // The review's P1: a records card in the chat kept its old rows after Mira
  // wrote a record in the same chat. The write seam now drops the reads of
  // every live door. Mutation: drop `invalidate(isLiveDoorKey)` in
  // announceAssistantWrite -> "a saved record write drops ..." goes red.
  const PKG = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";
  const door = createRealDoor({ packageId: PKG, actions: [{ id: "find", uses: "object:visit.list" }] });
  const LIVE = sourceKey(door, { action: "object:visit.list", args: { limit: 25 } });
  const OTHER = "studio:records-card:pkg:" + PKG;
  const seed = () => {
    clearAll();
    put(LIVE, [{ id: "a", title: "Old" }]);
    put(OTHER, { id: PKG });
  };

  it("names the key of a live door, and no other key", () => {
    expect(isLiveDoorKey(LIVE)).toBe(true);
    expect(isLiveDoorKey(OTHER)).toBe(false);
    expect(isLiveDoorKey("studio:sample:draft:object:visit.list:{}")).toBe(false);
  });

  it("a saved record write drops the reads of each live door, and keeps the package read", () => {
    for (const tool of STUDIO_CARD_TOOLS) {
      seed();
      noteToolStart(`l-${tool}`, tool);
      noteToolEnd(`l-${tool}`, undefined, true);
      expect(peek(LIVE), tool).toBeUndefined();
      expect(peek(OTHER), tool).toBeDefined();
    }
    clearAll();
  });

  it("a read, another studio write and a failed call keep the rows", () => {
    for (const [tool, ok] of [["studio_record_list", true], ["studio_save", true],
      ["studio_record_update", false]] as const) {
      seed();
      noteToolStart(`k-${tool}`, tool);
      noteToolEnd(`k-${tool}`, undefined, ok);
      expect(peek(LIVE), tool).toBeDefined();
    }
    clearAll();
  });
});
