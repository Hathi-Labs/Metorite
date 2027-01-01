/**
 * WS-39 LOG-7: the section "Deleted work", run over a fake server.
 *
 * - The focus after "Show more" goes to the button of the first older row, as in
 *   the History dialog. Mutation: drop `ref={list}` or `ref={bar}`.
 * - "Show more" keeps the filters, and a new filter drops the older pages.
 *   Mutations: send `before` alone, and keep the pages of another query.
 * - A 403 draws one sentence. Mutation: drop the 403 branch.
 * - The settings show the section only with the key of the tree.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, expect, it, vi } from "vitest";

import { clearAll } from "@/lib/dataCache";

import type { DeletedRow } from "../lib/deletedWork";
import { DELETED_ADMIN_ONLY } from "../lib/deletedWork";
import DeletedWork, { DeletedListView } from "./DeletedWork";
import ProjectsSettings from "./ProjectsSettings";

const server = vi.hoisted(() => ({ asked: [] as string[], deny: false }));
vi.mock("../lib/api", async (load) => {
  const actual = await load<typeof import("../lib/api")>();
  return {
    ...actual,
    projectsApi: {
      ...actual.projectsApi,
      deleted: async (query: string) => {
        server.asked.push(query);
        if (server.deny) throw new actual.ProjectsApiError("no", 403);
        const older = query.includes("before=");
        return { rows: [row(older ? "old" : "new")], next: older ? null : "abc" };
      },
    },
  };
});

const row = (id: string): DeletedRow => ({
  kind: "task", id, name: `Task ${id}`, ref: null, project_name: null, deleted_at: "2026-12-30T09:05:00+00:00",
  deleted_by: null, on_behalf_of: null, channel: "app", deleted_with: null,
});
type View = Parameters<typeof DeletedListView>[0];

it("goes to the first older row, or back to the button after a failure", async () => {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  const root = createRoot(box as unknown as Element);
  const draw = (props: Partial<View>) =>
    act(async () =>
      root.render(createElement(DeletedListView, {
        rows: [row("a")], filtered: false, error: null, onRetry: () => {}, onOpen: () => {}, ...props,
      })),
    );
  const more = () => box.querySelectorAll("button").find((b) => /Show more|Try again/.test(b.textContent))!;

  await draw({ onMore: () => {} });
  act(() => more().press());
  await draw({ onMore: () => {}, loadingMore: true });
  miniDocument.activeElement.blur(); // a browser drops the focus of a disabled button
  await draw({ onMore: () => {}, moreFailed: true });
  expect(miniDocument.activeElement).toBe(more());

  await draw({ onMore: () => {}, loadingMore: true });
  await draw({ rows: [row("a"), row("b")] });
  expect(more()).toBeUndefined();
  expect(miniDocument.activeElement).toBe(box.querySelectorAll("li")[1].querySelectorAll("button")[0]);
  act(() => root.unmount());
});

beforeEach(() => {
  clearAll();
  server.asked = [];
  server.deny = false;
});

async function mount(what: Parameters<ReturnType<typeof createRoot>["render"]>[0]) {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  const root = createRoot(box as unknown as Element);
  await act(async () => root.render(what));
  return { box, done: () => act(() => root.unmount()) };
}

it("keeps the filters in the older pages, and drops those pages with a new filter", async () => {
  const { box, done } = await mount(createElement(DeletedWork));
  const search = box.querySelector('input[aria-label="Search deleted work"]')!;
  const type = async (words: string) => {
    act(() => search.enter(words));
    await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
  };
  await type("steel");
  expect(server.asked.at(-1)).toBe("?q=steel");
  await act(async () => box.querySelectorAll("button").find((b) => b.textContent === "Show more")!.press());
  expect(server.asked.at(-1)).toContain("q=steel");
  expect(server.asked.at(-1)).toContain("before=abc");
  expect(box.querySelectorAll("li")).toHaveLength(2);
  await type("crane");
  expect(box.querySelectorAll("li")).toHaveLength(1);
  done();
});

it("says in words that the member is no admin, and hides the controls", async () => {
  server.deny = true;
  const { box, done } = await mount(createElement(DeletedWork));
  expect(box.textContent).toContain(DELETED_ADMIN_ONLY);
  expect(box.querySelectorAll("input")).toHaveLength(0);
  done();
});

it.each([true, false])("shows in the settings only with the key of the tree (%s)", async (on) => {
  const nothing = () => {};
  const { box, done } = await mount(createElement(ProjectsSettings, {
    spaces: [], initialSpaceId: null, initialSection: null, mayImport: false, deletedOn: on,
    onStartImport: nothing, onOpenImportRun: nothing, onTreeChanged: nothing, onSaveSpace: nothing,
  } as unknown as Parameters<typeof ProjectsSettings>[0]));
  expect(box.textContent.includes("Deleted work")).toBe(on);
  done();
});

it("reads the key from the tree answer", () => {
  const page = readFileSync(join(__dirname, "..", "page.tsx"), "utf-8");
  expect(page).toContain("deletedOn={tree.data?.deleted_lookup === true}");
});
