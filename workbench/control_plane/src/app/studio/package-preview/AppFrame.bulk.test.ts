/**
 * STU task 5156 fence: the app frame hands the page id of a `bulk` page to its main table, so each
 * page and view keeps its own selection (`specs/studio_layouts.md` §6).
 *
 * Mutation: stop passing `page` in the `bulk` memo of `AppFrame.tsx`. "names the page and the view" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  usePathname: () => "/studio/package-preview",
  useSearchParams: () => new URLSearchParams("pkg=p1"),
}));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null }) }));
/** The spec of each genUI node that the frame drew. */
const nodes = vi.hoisted(() => [] as Array<{ props: { data?: { bulkScope?: string } } }>);
vi.mock("@/components/GenerativeUINode", () => ({
  default: ({ spec }: { spec: (typeof nodes)[number] }) => { nodes.push(spec); return null; },
}));
const none = vi.hoisted(() => () => ({ default: () => null }));
vi.mock("@/components/studio/PackageLifetimeBar", none);
vi.mock("@/components/studio/StudioFilterBar", none);
vi.mock("@/components/studio/DeletePackageButton", none);

import AppFrame from "./AppFrame";
import { put as putCache } from "@/lib/dataCache";
import { VIEW_LIMIT } from "@/lib/studio/viewBlocks";
import { sourceKey } from "@/lib/studio/dataDoor";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import type { PackageDetail } from "@/lib/studio/realDoor";

const ACTIONS = [
  { id: "find", uses: "object:job.list" },
  { id: "drop", uses: "object:job.delete" },
];

const DETAIL: PackageDetail = {
  id: "p1",
  name: "Shop jobs",
  access: "owner",
  actions: ACTIONS,
  objects: [{
    id: "o1", name: "job", label: "Job", rules: [],
    fields: [{ key: "title", type: "text", label: "Title", required: true, many: false, options: null, to: null, hot: false }],
  }],
  views: [{ id: "jobs", block: "table", object: "job", title: "Jobs" }],
  pages: [{ id: "all", title: "All jobs", layout: "table_workspace", regions: { main: ["jobs"] }, bulk: ["drop"] }],
  nav: [],
};

const DOOR = { scope: "p1:live", read: async () => [], run: async () => ({ ok: true }) } as unknown as StudioDataDoor;

describe("the bulk bar in the frame", () => {
  it("names the page and the view of the main table", () => {
    // The table draws after its rows arrive, so the read is in the cache first.
    putCache(sourceKey(DOOR, { action: "object:job.list", args: { limit: VIEW_LIMIT } }), [{ id: "r1", title: "One" }]);
    renderToStaticMarkup(createElement(AppFrame, {
      pkg: "p1", detail: DETAIL, door: DOOR, controls: { owner: true, actions: ACTIONS }, onDeleted: () => {}, above: null,
    }));
    expect(nodes.map((n) => n.props.data?.bulkScope)).toContain("all:jobs");
  });
});
