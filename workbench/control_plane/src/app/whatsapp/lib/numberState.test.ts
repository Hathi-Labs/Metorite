// WS-20 WA-C4b (spec `whatsapp_message_manager.md` §12.4.2, B5): what the
// Numbers page and the last step of the connect say about a number.

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { ReconnectNotice, SyncBadge } from "../numbers/NumberState";
import { RECONNECTED_COPY, connectHistoryCopy } from "./historySync";
import { NEEDS_RECONNECT_LABEL, NEEDS_RECONNECT_LINE, numberState } from "./numberState";
import type { WaAccount } from "./types";

const account = (over: Partial<WaAccount> = {}) =>
  ({ id: "a1", sync_status: "live", sync_error: null, needs_reconnect: false, ...over }) as WaAccount;
const draw = (a: WaAccount) =>
  renderToStaticMarkup(createElement(SyncBadge, { account: a })) +
  renderToStaticMarkup(createElement(ReconnectNotice, { account: a }));
const spec = readFileSync(
  join(__dirname, "../../../../../../project-docs/specs/whatsapp_message_manager.md"),
  { encoding: "utf-8" },
);

describe("the state of a number (wa-reauth-screen-words)", () => {
  const marked = account({ sync_status: "reauth_needed", sync_error: "token_refused", needs_reconnect: true });

  it("draws the badge, the line and the button of a refused number", () => {
    const html = draw(marked).replaceAll("&#x27;", "'");
    expect(html).toContain(NEEDS_RECONNECT_LABEL);
    expect(html).toContain(NEEDS_RECONNECT_LINE);
    expect(html).toMatch(/href="\/whatsapp\/connect"[^]*Connect again/);
    expect(html).not.toMatch(/reauth_needed|token_refused/);
  });

  it("draws no notice for a healthy or a retired number", () => {
    expect(draw(account())).toContain("Live");
    for (const a of [account(), account({ sync_status: "disconnected", provider: "whatsmeow" })]) {
      expect(draw(a)).not.toMatch(/Connect again|Needs reconnect/);
    }
  });

  it("never shows a stored word", () => {
    const words = ["live", "importing", "idle", "disconnected", "error", "", "reauth_needed", "other_word", "constructor"];
    expect(words.map((s) => numberState(account({ sync_status: s })).label)).toEqual([
      "Live", "Connected", "Connected", "Disconnected", "Last sync failed", "Connected",
      "State not known", "State not known", "State not known",
    ]);
  });

  it("uses the words of the spec", () => {
    for (const words of [NEEDS_RECONNECT_LABEL, NEEDS_RECONNECT_LINE, RECONNECTED_COPY]) {
      expect(spec).toContain(`"${words}"`);
    }
  });
});

describe("the last step of a connect that brought a number back", () => {
  it("never says that older chats are not imported", () => {
    for (const s of [null, undefined, "pending", "failed", "requested"] as const) {
      expect(connectHistoryCopy(s, true)).toBe(RECONNECTED_COPY);
    }
    expect(connectHistoryCopy(null)).toContain("Older chats are not imported");
  });

  it("reads the answer of both connect paths", () => {
    const page = readFileSync(join(__dirname, "../connect/page.tsx"), { encoding: "utf-8" });
    expect(page).toContain("noteReconnect(result?.reconnected === true)");
    expect(page).toContain("noteReconnect(again)");
    // The bell row goes at once.
    expect(page).toContain("if (again) invalidate(needsKey())");
    expect(page).toContain("onConnected(res.data?.reconnected === true)");
    expect(page).toContain("connectHistoryCopy(historySync, reconnected)");
  });
});
