/**
 * Task 5284 ("Send to me"). The line of a question that names nobody, on the
 * Everyone tab, and the rule that shows it.
 *
 * Mutations caught, by test:
 * - the line shows on For me, on a named question, on a question that asks
 *   the reader, or on a typed archive request (`sendToMeShown`);
 * - the busy state takes a second click, or draws no busy mark (busy test);
 * - the sent state still offers the button (sent test);
 * - a refusal shows no line, or a made-up line over the server's (failure);
 * - the list draws its own button, not this component (source test);
 * - the client sends a body with a person in it (api source test).
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  NO_ONE_NAMED,
  SEND_TO_ME,
  SEND_TO_ME_FAILED,
  SENT_TO_ME,
  sendToMeFailure,
  sendToMeShown,
} from "../lib/agentQuestions";
import { SendToMeLine } from "./SendToMeLine";

const open = { why: null, addressee: null, question: { kind: "question" as const } };

function draw(props: { sent?: boolean; busy?: boolean; disabled?: boolean }): string {
  return renderToStaticMarkup(
    createElement(SendToMeLine, {
      sent: props.sent ?? false,
      busy: props.busy ?? false,
      disabled: props.disabled,
      onSend: () => undefined,
    }),
  );
}

describe("sendToMeShown", () => {
  it("shows on the Everyone tab for a question that names nobody", () => {
    expect(sendToMeShown("everyone", open)).toBe(true);
  });

  it("does not show on For me", () => {
    expect(sendToMeShown("mine", open)).toBe(false);
  });

  it("does not show for a question that has a decider", () => {
    expect(sendToMeShown("everyone", { ...open, addressee: { name: "Asha", is_you: false } })).toBe(false);
    expect(sendToMeShown("everyone", { ...open, why: "asked_you" })).toBe(false);
  });

  it("does not show for a typed archive request", () => {
    expect(sendToMeShown("everyone", { ...open, question: { kind: "archive_request" } })).toBe(false);
  });
});

describe("SendToMeLine", () => {
  it("says no one is named and offers the button at rest", () => {
    const html = draw({});
    expect(html).toContain(NO_ONE_NAMED);
    expect(html).toContain(SEND_TO_ME);
    expect(html).toContain("data-question-send-to-me");
    expect(html).not.toMatch(/disabled=""/);
  });

  it("shows the busy state and takes no second click", () => {
    const html = draw({ busy: true });
    expect(html).toMatch(/disabled=""/);
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain("animate-spin");
  });

  it("takes no click while another write of the list works", () => {
    expect(draw({ disabled: true })).toMatch(/disabled=""/);
  });

  it("says To you after the send, with no button", () => {
    const html = draw({ sent: true });
    expect(html).toContain(SENT_TO_ME);
    expect(html).not.toContain(SEND_TO_ME);
    expect(html).not.toContain(NO_ONE_NAMED);
  });
});

describe("a refused send", () => {
  it("shows the server's one line, or ours when it sent none", () => {
    expect(sendToMeFailure("This question is already for Asha.")).toBe("This question is already for Asha.");
    expect(sendToMeFailure("  ")).toBe(SEND_TO_ME_FAILED);
    expect(sendToMeFailure(null)).toBe(SEND_TO_ME_FAILED);
  });
});

describe("the wiring", () => {
  const read = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf8");

  it("the list draws this component and no button of its own", () => {
    const view = read("./QuestionsView.tsx");
    expect(view).toContain("<SendToMeLine");
    expect(view).toContain("sendToMeShown(scope, row)");
    expect(view).not.toContain("{SEND_TO_ME}");
  });

  it("the client sends no body, so the server reads the person from the session", () => {
    const api = read("../lib/api.ts");
    const at = api.indexOf("takeQuestion:");
    expect(at).toBeGreaterThan(-1);
    const call = api.slice(at, api.indexOf("),", at));
    expect(call).toContain('{ method: "POST" }');
    expect(call).not.toContain("body:");
  });
});
