// The words of who asks on the one card (STU-L1d D3, task 4879).
//
// Every Studio request has the stamp `studio:door`, so the data cannot tell a screen from an
// agent. The host of the card says who asks. The default is the agent.
//
// Mutations, each one red here:
// - make `app` the default of `askLine` or `askerMark`: "keeps the agent words with no asker" fails;
// - drop the `app` branch of `askLine`: "gives the app's words for app" fails;
// - give `app` the Bot icon: "names the Studio app icon for app" fails.
import { describe, expect, it } from "vitest";

import { AGENT_TEXT_MARK, APP_TEXT_MARK, ASKER_ICON, askLine, askerMark, type AppRequest } from "@/lib/appRequest";

const studio: Pick<AppRequest, "card" | "client_via" | "app"> = {
  app: "studio",
  client_via: "studio:door",
  card: { app_name: "Visits", client: "Studio" },
};

describe("who asks, by the host of the card", () => {
  it("keeps the agent words with no asker", () => {
    expect(askLine(studio)).toBe("Studio asks to change Visits.");
    expect(askerMark()).toBe(AGENT_TEXT_MARK);
    expect(askLine({ app: "knowledge", client_via: "mcp:claude.ai:claude-code", card: { client: "Claude Code", app_name: "Knowledge" } }))
      .toBe("Claude Code · claude.ai asks to change Knowledge.");
  });

  it("gives the app's words for app", () => {
    expect(askLine(studio, "app")).toBe("This app asks to change Visits.");
    expect(askLine({ ...studio, card: {} }, "app")).toBe("This app asks to change studio.");
    expect(askerMark("app")).toBe(APP_TEXT_MARK);
    expect(APP_TEXT_MARK).toBe("Text from the app. Check it.");
  });

  it("names the Studio app icon for app, and the Bot for an agent", () => {
    expect(ASKER_ICON).toEqual({ agent: "Bot", app: "Hammer" });
  });

  it("a value that is neither asker keeps the agent words", () => {
    expect(askerMark("other" as never)).toBe(AGENT_TEXT_MARK);
    expect(askLine(studio, "other" as never)).toBe("Studio asks to change Visits.");
  });
});
