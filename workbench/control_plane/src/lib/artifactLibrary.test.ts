/**
 * WS-60 AM-2a (task 6146): the Artifacts library. The rules of the list, and
 * source fences for the three things that jsdom cannot draw: the flag-off page,
 * the shell seam and the BFF reads.
 *
 * Mutation: drop the `libraryOn ?` guard of the tab in `page.tsx`, or the `by`
 * name from the BFF list route -> red.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { artifactsTab } from "@/app/artifacts/lib/chatFiles";

import {
  EMPTY_FILTERS,
  artifactHref,
  contentUrl,
  filtersFromParams,
  fromChatLabel,
  listQuery,
  madeByLabel,
  probeKey,
  registryIsOn,
  viewerEntry,
} from "./artifactLibrary";

const SRC = fileURLToPath(new URL("..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");

describe("the read of the list", () => {
  it("sends no filter for the empty state", () => {
    expect(listQuery(EMPTY_FILTERS)).toBe("limit=30");
  });

  it("sends each filter by the name that the gateway reads", () => {
    const q = new URLSearchParams(
      listQuery({ q: " pelican ", kind: "pdf", who: "agent", session: "chat 1" }, 30, 31),
    );
    expect(q.get("q")).toBe("pelican");
    expect(q.get("kind")).toBe("pdf");
    expect(q.get("by")).toBe("agent");
    expect(q.get("session_id")).toBe("chat 1");
    expect(q.get("limit")).toBe("31");
    expect(q.get("offset")).toBe("30");
  });

  it("reads a link, and drops a kind or a maker it does not know", () => {
    const get = (m: Record<string, string>) => (n: string) => m[n] ?? null;
    expect(filtersFromParams(get({ q: "a", kind: "image", by: "member", session: "s" }))).toEqual({
      q: "a", kind: "image", who: "member", session: "s",
    });
    expect(filtersFromParams(get({ kind: "nope", by: "root" }))).toEqual(EMPTY_FILTERS);
  });
});

describe("the words of a row", () => {
  it("says who made it", () => {
    expect(madeByLabel({ made_by: "writer", via: "chat" })).toBe("Made by Mira");
    expect(madeByLabel({ made_by: "member", via: "upload" })).toBe("Uploaded by me");
    expect(madeByLabel({ made_by: "member", via: "chat" })).toBe("Saved by me");
  });

  it("names the chat, also when it is gone", () => {
    expect(fromChatLabel({ session_id: "s", source_title: "Q3 plan", source_deleted: false })).toBe("From chat: Q3 plan");
    expect(fromChatLabel({ session_id: "s", source_title: "Q3 plan", source_deleted: true })).toBe("From chat: Q3 plan (deleted)");
    expect(fromChatLabel({ session_id: "s", source_title: null, source_deleted: true })).toBe("From a deleted chat");
    expect(fromChatLabel({ session_id: null, source_title: null, source_deleted: false })).toBeNull();
  });
});

describe("the address and the viewer", () => {
  it("opens a file at /artifacts/<id> and reads the content route", () => {
    expect(artifactHref("abc")).toBe("/artifacts/abc");
    expect(contentUrl("abc")).toBe("/api/artifacts/abc/content");
  });

  it("gives the viewer the name of the file, not its folder", () => {
    const e = viewerEntry({ path: "outputs/.kept/a/report.pdf", title: "Report", size: 3, mime_type: "application/pdf", last_activity_at: "" });
    expect(e.name).toBe("report.pdf");
    expect(e.path).toBe("outputs/.kept/a/report.pdf");
  });

  it("reads a 404 as registry off", () => {
    expect(registryIsOn(200)).toBe(true);
    expect(registryIsOn(404)).toBe(false);
    expect(registryIsOn(503)).toBe(false);
  });
});

describe("with the registry off, the page is the page it was", () => {
  const page = read("app/artifacts/page.tsx");

  it("falls back from the library tab to the chats", () => {
    expect(page).toContain('picked === "library" ? "chats" : picked');
    expect(page).toContain("const libraryOn = useLibraryOn() === true;");
  });

  it("adds the Library tab only while the registry is on", () => {
    expect(page).toContain('...(libraryOn ? ([["library", "Library", "FolderOpen"]] as const) : [])');
    expect(page).toContain("isMobile ? (libraryOn ? phoneLibrary : undefined) : tabs");
  });

  it("opens on the chats, as before, when the link asks for them", () => {
    expect(artifactsTab(null)).toBe("chats");
    expect(artifactsTab("library")).toBe("library");
  });

  it("the Files panel shows its link to the library only while the registry is on", () => {
    expect(read("components/ArtifactSidebar.tsx")).toContain("{libraryOn && sessionId ? (");
  });
});

describe("the shell seam", () => {
  it.each(["app/artifacts/Library.tsx", "app/artifacts/[id]/page.tsx", "lib/artifactLibrary.ts"])(
    "%s builds no palette, no bell and no assistant rail",
    (file) => {
      const src = read(file);
      expect(src).not.toMatch(/NotificationBell|AgentChat|CommandPalette|metaKey|ctrlKey/);
      expect(src).not.toMatch(/lucide-react|#[0-9a-fA-F]{6}\b|bg-(sky|blue|red|green)-\d/);
    },
  );
});

describe("the BFF reads", () => {
  it("the list route takes the filters, and the two reads by id exist", () => {
    const list = read("app/api/artifacts/route.ts");
    for (const name of ['"q"', '"kind"', '"by"', '"offset"', '"session_id"']) expect(list).toContain(name);
    expect(read("app/api/artifacts/[id]/route.ts")).toContain("/artifacts/${encodeURIComponent(id)}`");
    const content = read("app/api/artifacts/[id]/content/route.ts");
    expect(content).toContain("/content`");
    expect(content).toContain("requireIdentity");
  });
});

describe("the page of one file shows no storage path", () => {
  const page = read("app/artifacts/[id]/page.tsx");
  const viewer = read("components/ArtifactViewerModal.tsx");

  it("gives the viewer a caption, so the header holds the name and the chat, never the path", () => {
    expect(page).toContain("caption={fromChatLabel(row) ?? \"\"}");
    expect(viewer).toContain("caption === undefined ?");
    // The path shows only when no caption is set.
    expect(viewer.match(/\{entry\.path\}<\/span>/g)?.length).toBe(1);
  });

  it("draws the chat line as visible text, not for a screen reader only", () => {
    expect(page).not.toContain("sr-only");
  });

  it("the file name is the base name, not the folder path", () => {
    const e = viewerEntry({ path: "outputs/.kept/abc/inputs/Q3 notes.md", title: "Q3 notes", size: 1, mime_type: "text/markdown", last_activity_at: "" });
    expect(e.name).toBe("Q3 notes.md");
    expect(e.name).not.toContain("/");
  });

  it("draws the list behind the viewer, so a phone shows no blank page", () => {
    expect(page).toContain("<Library />");
  });
});

describe("the id reads refuse an unsafe id", () => {
  it.each(["app/api/artifacts/[id]/route.ts", "app/api/artifacts/[id]/content/route.ts"])(
    "%s calls refuseUnsafePath on the id before the gateway read",
    (file) => {
      const src = read(file);
      const guard = src.indexOf("refuseUnsafePath([id])");
      expect(guard).toBeGreaterThan(-1);
      expect(guard).toBeLessThan(src.indexOf("gatewayFetch("));
    },
  );
});

describe("AM-2a repairs", () => {
  it("the content relay forwards the format and nothing else of the query", () => {
    const src = read("app/api/artifacts/[id]/content/route.ts");
    expect(src).toContain('req.nextUrl.searchParams.get("format")');
    expect(src).toContain('upstream.searchParams.set("format", format)');
    // No other query name is read or forwarded.
    expect(src.match(/searchParams\.(get|set)\(/g)?.length).toBe(2);
    expect(src).not.toContain("req.nextUrl.search)");
  });

  it("with no cached answer, the first render holds the Chats tab and no skeleton", () => {
    const page = read("app/artifacts/page.tsx");
    expect(page).not.toContain("SkeletonRows");
    expect(page).not.toContain("probe === null");
    // The tab is the picked one, and Library needs a positive answer.
    expect(page).toContain("const libraryOn = useLibraryOn() === true;");
    expect(page).toContain('picked === "library" ? "chats" : picked');
    const hook = read("lib/artifactLibrary.ts");
    expect(hook).toContain("useState<boolean | null>(answer)");
    expect(hook).toContain("sessionStorage");
    expect(hook).toContain("if (answer === null && remembered()) setOn(true);");
  });

  it("keeps a positive answer for each member and organization", () => {
    expect(probeKey("a@x|org1")).not.toBe(probeKey("a@x|org2"));
    expect(probeKey(null)).toBe("cc-artifact-library:");
  });

  it("the chat chip reads plainly, with no title logic", () => {
    const lib = read("app/artifacts/Library.tsx");
    expect(lib).not.toContain("seen.current");
    expect(lib).not.toContain("One chat\"");
    expect(lib).toContain("From one chat");
  });

  it("the content relay passes the body of a gateway 422 through", () => {
    const src = read("app/api/artifacts/[id]/content/route.ts");
    expect(src).toContain("res.status === 422");
    expect(src).toContain("new NextResponse(await res.text(), {");
    expect(src.indexOf("res.status === 422")).toBeLessThan(src.indexOf("if (!res.ok)"));
  });
});
