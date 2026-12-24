/**
 * EntityPill (WS-27bm S9, spec §15): its role and name, its href, and a plain
 * click that navigates in this tab.
 *
 * vitest here is node-env with no DOM, so a click cannot be dispatched.
 * `next/link` is a stub that keeps the `onClick` it was handed, and `click()`
 * plays one click on it (`lib/nextLinkMock.fixture.ts`). The pill reads no
 * router (task 4883). The tokens-only rule is `theme/conformance.test.ts`,
 * which scans this file with every other one.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { click, type RenderedLink } from "@/lib/nextLinkMock.fixture";

const push = vi.fn();
const links = vi.hoisted(() => [] as unknown[]) as RenderedLink[];

vi.mock("next/link", async () => (await import("@/lib/nextLinkMock.fixture")).nextLinkModule(links));

import EntityPill, {
  ENTITY_ICONS,
  LINKED_LABEL,
  LINKED_TONE,
  isInAppPath,
  PillNavigateContext,
  pillLinkName,
} from "./EntityPill";

const TASK = "/projects?task=0f8fad5b-d9cb-469f-a165-70867728950e";
const PROJECT = "/projects?project=5b0c7a52-3f4e-4d2a-9c1e-0a1b2c3d4e5f";

const render = (props: Parameters<typeof EntityPill>[0]) =>
  renderToStaticMarkup(createElement(EntityPill, props));

beforeEach(() => {
  push.mockClear();
  links.length = 0;
});

describe("a pill that links", () => {
  it("is an anchor with the task's href and an accessible name", () => {
    const html = render({ kind: "task", label: "Notification engine", number: "#5", href: TASK });
    expect(html).toMatch(/^<a /);
    expect(html).toContain(`href="${TASK}"`);
    expect(html).toContain('aria-label="Open task #5 Notification engine in Projects"');
    expect(html).not.toContain("target=");
  });

  it("carries the project's href", () => {
    const html = render({ kind: "project", label: "Projects/Tasks App", href: PROJECT });
    expect(html).toContain(`href="${PROJECT}"`);
    expect(html).toContain("lucide-folder-kanban");
  });

  it("draws its label in foreground ink, and its icon and #n in primary (S9 visual review)", () => {
    const html = render({ kind: "task", label: "Board", number: "#3", href: TASK });
    expect(html).toContain(LINKED_TONE);
    expect(LINKED_TONE).toContain("text-foreground");
    expect(LINKED_TONE).not.toMatch(/(?<!hover:)text-primary/);
    expect(html).toMatch(/lucide-list-checks shrink-0 text-primary/);
    expect(html).toContain('<span class="shrink-0 text-primary">#3</span>');
  });

  it("shows a clear hover: a stronger tint and an underlined label", () => {
    expect(LINKED_TONE).toContain("hover:bg-primary/20");
    const html = render({ kind: "project", label: "Apps", href: PROJECT });
    expect(html).toContain(`<span class="min-w-0 truncate ${LINKED_LABEL}">Apps</span>`);
    expect(LINKED_LABEL).toContain("group-hover:underline");
  });

  it("keeps an unlinked pill muted, with no underline on hover", () => {
    const html = render({ kind: "task", label: "Board", number: "#3" });
    expect(html).not.toContain("group-hover:underline");
    expect(html).toContain('<span class="shrink-0 text-muted-foreground">#3</span>');
  });

  it("navigates in this tab on a plain click", () => {
    render({ kind: "task", label: "x", number: "#5", href: TASK });
    expect(links).toHaveLength(1);
    expect(click(links[0], push)).toEqual({ stopped: true, leftToBrowser: false });
    expect(push).toHaveBeenCalledWith(TASK);
  });

  it("leaves a modified click to the browser, so it opens a tab", () => {
    const before = vi.fn();
    renderToStaticMarkup(createElement(
      PillNavigateContext.Provider,
      { value: before },
      createElement(EntityPill, { kind: "task", label: "x", href: TASK }),
    ));
    for (const modifiers of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }]) {
      // It stops there too: a row around the pill must not open as well.
      expect(click(links[0], push, modifiers)).toEqual({ stopped: true, leftToBrowser: true });
    }
    expect(push).not.toHaveBeenCalled();
    // The surface stays as it is: the phone sheet does not close for a new tab.
    expect(before).not.toHaveBeenCalled();
    click(links[0], push);
    expect(before).toHaveBeenCalledWith(TASK);
  });

  it("keeps the focus ring, takes no drag and prefetches nothing", () => {
    const html = render({ kind: "task", label: "x", href: TASK });
    expect(html).toMatch(/class="cc-link /);
    expect(html).toContain('draggable="false"');
    expect(links[0].prefetch).toBe(false);
  });

  it("says Projects by default, and the app when one is given", () => {
    expect(pillLinkName("unknown", "Guide")).toBe("Open Guide in Projects");
    expect(pillLinkName("unknown", "Guide", undefined, undefined, "Knowledge")).toBe("Open Guide in Knowledge");
  });

  it("draws the icon it is given in place of the kind's", () => {
    const html = render({ kind: "unknown", label: "Guide", href: TASK, icon: "BookOpen", app: "Knowledge" });
    expect(html).toContain('aria-label="Open Guide in Knowledge"');
    expect(html).toContain("lucide-book-open");
  });

  it("names the status for a screen reader", () => {
    expect(pillLinkName("task", "Fix it", "#2", "In progress")).toBe(
      "Open task #2 Fix it in Projects, status In progress",
    );
  });
});

describe("a pill that does not link", () => {
  it("is a span, with no router, when it has no href", () => {
    const html = render({ kind: "unknown", label: "Launch" });
    expect(html).toMatch(/^<span /);
    expect(links).toHaveLength(0);
    // No hover layer: that says a chip clicks when it does not.
    expect(html).not.toContain("cc-control");
  });

  it("refuses to link anything but an in-app path", () => {
    for (const href of ["https://x.io", "//x.io", "/api/x", "javascript:alert(1)", "mailto:a@b.io"]) {
      expect(isInAppPath(href)).toBe(false);
      expect(render({ kind: "task", label: "x", href })).toMatch(/^<span /);
    }
    expect(isInAppPath(TASK)).toBe(true);
  });

  it("refuses a path that a URL parser reads as another site", () => {
    // S9 fix round 1: each passed the prefix test, and each opens evil.com.
    for (const href of ["/\\evil.com", "/\t/evil.com", "/\n/evil.com", "/\\/evil.com", "/api"]) {
      expect(isInAppPath(href)).toBe(false);
    }
    expect(isInAppPath("/projects?project=abc")).toBe(true);
    expect(isInAppPath("/projects/api/x")).toBe(true);
  });

  it("truncates a long name, and the tooltip holds all of it", () => {
    const long = "A".repeat(120);
    const html = render({ kind: "project", label: long });
    expect(html).toContain("truncate");
    expect(html).toContain("max-w-64");
    expect(html).toContain(`title="${long}"`);
  });

  it("sizes its text from the prose around it, not from rem (visual re-check)", () => {
    for (const props of [
      { kind: "project" as const, label: "A" },
      { kind: "project" as const, label: "A", href: PROJECT },
    ]) {
      const html = render(props);
      expect(html).toContain("text-[0.9em]");
      expect(html).not.toMatch(/\btext-xs\b/);
      expect(html).toContain("leading-snug");
    }
  });
});

describe("the kind is never only a hue", () => {
  it("every kind but a person, a status and a plain chip wears an icon", () => {
    for (const kind of ["task", "space", "folder", "project", "subproject", "agent", "tag"] as const) {
      expect(ENTITY_ICONS[kind]).toBeTruthy();
    }
  });

  it("a person wears their initials", () => {
    const html = render({ kind: "person", label: "Vijay Varada", email: "v@x.io" });
    expect(html).toContain(">VV<");
    expect(html).toContain('title="Vijay Varada · v@x.io"');
  });

  it("a space, a folder and a project each have their own icon", () => {
    expect(new Set([ENTITY_ICONS.space, ENTITY_ICONS.folder, ENTITY_ICONS.project]).size).toBe(3);
  });
});
