/**
 * Task 6442: an answer that brings a panel view opens it beside the chat, once,
 * and the chip carries the view's title.
 *
 * Mutation: give the chip `${message.id}:${i}` as its id again, and "one
 * element is one tab" turns red. Drop the once-set of `autoOpenGenUI`, and
 * "opens once" turns red. Open the view from `MessageBubble` on render, and
 * "a history load opens nothing" turns red.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it } from "vitest";

import MessageBubble from "@/components/MessageBubble";
import type { ChatMessage } from "@/lib/chatStore";
import {
  GenUiPanelHostContext,
  PANEL_VIEW_FALLBACK,
  genUiPanelId,
  genUiPanelTitle,
  isPanelView,
} from "@/lib/genUiPanel";
import { autoOpenGenUI, closeDoc, getState, hostDocs, hostSignature, openDoc, openGenUI } from "@/lib/sidePanelStore";

const INFOGRAPHIC = {
  surface: "panel",
  root: { type: "html", props: { code: "<div class='cc-report'><h2>Board <b>infographic</b></h2><p>Q4</p></div>" } },
};

beforeEach(() => {
  getState().docs.forEach((d) => closeDoc(d.path));
});

describe("the title of a panel view", () => {
  it("is the spec's own title first", () => {
    expect(genUiPanelTitle({ ...INFOGRAPHIC, title: "Q4 board view" })).toBe("Q4 board view");
  });

  it("falls back to a heading inside the view", () => {
    expect(genUiPanelTitle(INFOGRAPHIC)).toBe("Board infographic");
    expect(genUiPanelTitle({
      surface: "panel",
      root: { type: "react", props: { code: "export default function App(){return <main><h2>Pipeline {year}</h2></main>}" } },
    })).toBe("Pipeline");
    expect(genUiPanelTitle({
      surface: "panel",
      root: { type: "card", props: {}, children: [{ type: "card", props: { title: "Open deals" } }] },
    })).toBe("Open deals");
  });

  it("falls back to the plain name last", () => {
    expect(genUiPanelTitle({ surface: "panel", root: { type: "html", props: { code: "<p>x</p>" } } }))
      .toBe(PANEL_VIEW_FALLBACK);
    expect(genUiPanelTitle(null)).toBe(PANEL_VIEW_FALLBACK);
  });

  it("is cut to one line", () => {
    const t = genUiPanelTitle({ surface: "panel", title: "word ".repeat(40) });
    expect(t.length).toBeLessThanOrEqual(60);
    expect(t.endsWith("…")).toBe(true);
  });
});

describe("the id of a panel view", () => {
  it("is the same for the same element, and differs for another", () => {
    expect(genUiPanelId(INFOGRAPHIC)).toBe(genUiPanelId(JSON.parse(JSON.stringify(INFOGRAPHIC))));
    expect(genUiPanelId(INFOGRAPHIC)).not.toBe(genUiPanelId({ ...INFOGRAPHIC, title: "Other" }));
  });

  it("is the same after the server reorders the keys (jsonb)", () => {
    const reordered = { root: { props: { code: INFOGRAPHIC.root.props.code }, type: "html" }, surface: "panel" };
    expect(genUiPanelId(reordered)).toBe(genUiPanelId(INFOGRAPHIC));
  });

  it("keeps the request id of a blocking view", () => {
    expect(genUiPanelId({ surface: "panel", request_id: "r-1" })).toBe("r-1");
  });

  it("knows a panel view", () => {
    expect(isPanelView(INFOGRAPHIC)).toBe(true);
    expect(isPanelView({ root: {} })).toBe(false);
  });
});

describe("the live open", () => {
  it("opens the view once", () => {
    const entry = { id: genUiPanelId(INFOGRAPHIC), title: genUiPanelTitle(INFOGRAPHIC), sessionId: "s-once", spec: INFOGRAPHIC };
    expect(autoOpenGenUI(entry)).toBe(true);
    const path = `genui:s-once:${entry.id}`;
    expect(getState().open).toBe(true);
    expect(getState().activePath).toBe(path);
    expect(getState().docs.find((d) => d.path === path)?.name).toBe("Board infographic");
    // The member closes it, and the stream replays the event: it stays shut.
    closeDoc(path);
    expect(autoOpenGenUI(entry)).toBe(false);
    expect(getState().docs.some((d) => d.path === path)).toBe(false);
  });

  it("makes one tab with the chip of the same element", () => {
    const id = genUiPanelId(INFOGRAPHIC);
    autoOpenGenUI({ id, title: genUiPanelTitle(INFOGRAPHIC), sessionId: "s-one", spec: INFOGRAPHIC });
    // What the chip does on a click (`MessageBubble`).
    openGenUI({ id: genUiPanelId(INFOGRAPHIC), title: genUiPanelTitle(INFOGRAPHIC), sessionId: "s-one", spec: INFOGRAPHIC });
    expect(getState().docs.filter((d) => d.sessionId === "s-one")).toHaveLength(1);
  });

  it("gives the same element in two chats two tabs", () => {
    openGenUI({ id: "same", sessionId: "s-a", spec: INFOGRAPHIC });
    openGenUI({ id: "same", sessionId: "s-b", spec: INFOGRAPHIC });
    closeDoc("genui:s-a:same");
    expect(getState().docs.map((d) => d.path)).toContain("genui:s-b:same");
  });

  it("a revised view with the same title replaces its tab", () => {
    openGenUI({ id: "v1", title: "Board infographic", sessionId: "s-rev", spec: INFOGRAPHIC });
    openGenUI({ id: "v2", title: "Board infographic", sessionId: "s-rev", spec: { ...INFOGRAPHIC, n: 2 } });
    const tabs = getState().docs.filter((d) => d.sessionId === "s-rev");
    expect(tabs.map((d) => d.path)).toEqual(["genui:s-rev:v2"]);
    expect(getState().activePath).toBe("genui:s-rev:v2");
  });

  it("two views with no title keep two tabs", () => {
    openGenUI({ id: "u1", sessionId: "s-untitled", spec: INFOGRAPHIC });
    openGenUI({ id: "u2", sessionId: "s-untitled", spec: { ...INFOGRAPHIC, n: 2 } });
    expect(getState().docs.filter((d) => d.sessionId === "s-untitled")).toHaveLength(2);
  });

  it("the dock reads a signature that a file tab does not change", () => {
    openGenUI({ id: "x", sessionId: "s-sig", spec: INFOGRAPHIC });
    const before = hostSignature("s-sig");
    openDoc({ path: "outputs/b.md", sessionId: "s-sig" });
    expect(hostSignature("s-sig")).toBe(before);
    expect(before.startsWith("1|")).toBe(true);
  });

  it("the dock draws only the panel views of its own chat", () => {
    openDoc({ path: "outputs/a.md", sessionId: "s-dock" });
    openGenUI({ id: "x", sessionId: "s-dock", spec: INFOGRAPHIC });
    openGenUI({ id: "y", sessionId: "s-other", spec: INFOGRAPHIC });
    const docs = hostDocs(getState(), { sessionId: "s-dock", genUiOnly: true });
    expect(docs.map((d) => d.path)).toEqual(["genui:s-dock:x"]);
    expect(hostDocs(getState())).toHaveLength(3);
  });
});

describe("the chip in the transcript", () => {
  const turn = {
    id: "a1", role: "assistant", timestamp: 0, content: "Open Board infographic beside the chat.",
    customEvents: [{ name: "generative_ui", value: INFOGRAPHIC }],
  } as unknown as ChatMessage;

  it("carries the view's title, and a history load opens nothing", () => {
    const html = renderToStaticMarkup(createElement(MessageBubble, { message: turn, sessionId: "s-hist" } as never));
    expect(html).toContain("data-genui-panel-chip");
    expect(html).toContain("Board infographic");
    expect(html).toContain("Open beside the chat");
    expect(html).not.toContain("Open in the side panel");
    expect(getState().docs).toHaveLength(0);
  });

  it("draws the view inline where no side panel draws (the phone)", () => {
    const html = renderToStaticMarkup(createElement(
      GenUiPanelHostContext.Provider,
      { value: false },
      createElement(MessageBubble, { message: turn, sessionId: "s-phone" } as never),
    ));
    expect(html).not.toContain("data-genui-panel-chip");
  });
});

describe("the panel in the dock", () => {
  it("puts its handle on the left edge and widens to the left", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(new URL("../components/SidePanelEditor.tsx", import.meta.url), "utf-8");
    expect(src).toMatch(/anchoredRight \? "-left-\[3px\]" : "-right-\[3px\]"/);
    expect(src).toMatch(/d\.startWidth \+ dir \* \(e\.clientX - d\.startX\)/);
    const dock = readFileSync(new URL("./shell/AssistantDock.tsx", import.meta.url), "utf-8");
    expect(dock).toMatch(/anchoredRight=\{form !== "full"\} railLabel="Views" collapsed=\{panelTight\}/);
    // One handle on the outer edge: the dock's edge hides while a view is open.
    expect(dock).toMatch(/panelDrawn === 0 \? <ResizeEdge/);
  });
});
