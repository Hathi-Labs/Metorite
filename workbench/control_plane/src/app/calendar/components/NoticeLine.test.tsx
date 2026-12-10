// CAL-UX-3 (task 6016): the line of notices has a fixed height, one button, and "N more".
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("react", async (orig) => ({
  ...(await orig<typeof import("react")>()),
  useState: (v: unknown) => [v, () => undefined],
}));

import type { Notice } from "../lib/notices";
import { NOTICE_LINE_HEIGHT, NoticeLine } from "./NoticeLine";

const act = (label: string) => ({ label, onClick: () => {} });
const list: Notice[] = [
  { id: "start", text: "Start your day", action: act("Begin"), secondary: act("Skip") },
  { id: "invite", text: "New invite: ", strong: "Design review", rest: ", tomorrow at 3 PM", action: act("Answer") },
  { id: "overdue", text: "2 unfinished tasks", action: act("Move to my list") },
  { id: "connect", text: "Bring your events", action: act("Connect a calendar") },
];

describe("the line of notices", () => {
  const html = renderToStaticMarkup(<NoticeLine notices={list} />);

  it("shows the most important notice with its one button, and the count of the others", () => {
    expect(html).toContain("Design review");
    expect(html).toContain(">Answer<");
    expect(html).toContain(">3 more<");
    // The others wait in the panel, which is shut.
    expect(html).not.toContain("Move to my list");
    expect(html).not.toContain("Connect a calendar");
  });

  it("is one line of a fixed height", () => {
    expect(html.match(/role="region"/g)).toHaveLength(1);
    expect(html).toContain(NOTICE_LINE_HEIGHT);
  });

  it("draws nothing when no notice waits", () => {
    expect(renderToStaticMarkup(<NoticeLine notices={[]} />)).toBe("");
  });

  it("shows no 'more' button for a single notice", () => {
    const one = renderToStaticMarkup(<NoticeLine notices={[list[1]]} />);
    expect(one).not.toContain("more<");
  });
});
