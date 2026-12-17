// MEET-2: a meeting on the grid says sending, then Join and Copy link, or one line with Try again.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { readExternal, type ExternalView } from "../lib/externalEntries";
import { MeetingActions, meetingFacts } from "./MeetingActions";

const noop = () => undefined;

function view(over: Record<string, unknown>): ExternalView {
  const v = readExternal({
    id: "e1",
    kind: "event",
    source: "metorite",
    is_mine: true,
    title: "Plan",
    all_day: false,
    starts_at: "2026-12-14T14:30:00Z",
    ends_at: "2026-12-14T15:30:00Z",
    status: "confirmed",
    busy: true,
    call: "meet",
    ...over,
  });
  if (!v) throw new Error("no view");
  return v;
}

describe("a send that takes long (review P2)", () => {
  it("says so after 2 minutes, and offers Try again", () => {
    const v = view({ invite_state: "pending" });
    expect(meetingFacts(v)?.canRetry).toBe(false);
    const stuck = { ...v, meeting: { ...v.meeting!, stuck: true } };
    const f = meetingFacts(stuck);
    expect(f?.line).toBe("The invites are taking long. The event is saved.");
    expect(f?.canRetry).toBe(true);
  });
});

const draw = (v: ExternalView, compact = false) =>
  renderToStaticMarkup(createElement(MeetingActions, { view: v, onCopy: noop, onRetry: noop, compact }));

describe("a meeting that Metorite sends", () => {
  it("says Sending invites… while the send runs, with no button", () => {
    const html = draw(view({ invite_state: "pending" }));
    expect(html).toContain("Sending invites…");
    expect(html).not.toContain("Join");
    expect(html).not.toContain("Try again");
  });

  it("offers Join and Copy link when it was sent with a call link", () => {
    const html = draw(view({ invite_state: "sent", conference_url: "https://meet.google.com/abc-defg-hij" }));
    expect(html).toContain("Join");
    expect(html).toContain("Copy link");
    expect(html).toContain('href="https://meet.google.com/abc-defg-hij"');
    expect(html).not.toContain("Sending invites");
  });

  it("says Invites sent when it was sent with no call", () => {
    const html = draw(view({ invite_state: "sent", call: null }));
    expect(html).toContain("Invites sent");
    expect(html).not.toContain("Join");
  });

  it("keeps the event on a failure and shows one line with Try again", () => {
    const html = draw(view({ invite_state: "failed", invite_error: "needs_reconnect" }));
    expect(html).toContain("Connect this account again, then try again.");
    expect(html).toContain("Try again");
    expect(html).toContain('role="status"');
  });

  it("never links a call that is not https", () => {
    const f = meetingFacts(view({ invite_state: "sent", conference_url: "javascript:alert(1)" }));
    expect(f?.joinUrl).toBeNull();
    expect(f?.canCopy).toBe(false);
  });

  it("draws nothing for an event that sends no invite", () => {
    expect(draw(view({}))).toBe("");
  });

  it("can leave out Join, for the sheet that draws its own", () => {
    const html = renderToStaticMarkup(
      createElement(MeetingActions, {
        view: view({ invite_state: "sent", conference_url: "https://meet.google.com/abc-defg-hij" }),
        onCopy: noop,
        onRetry: noop,
        showJoin: false,
      }),
    );
    expect(html).not.toContain(">Join<");
    expect(html).toContain("Copy link");
  });

  it("draws the compact form on one row", () => {
    expect(draw(view({ invite_state: "pending" }), true)).toContain("flex-nowrap");
  });
});
