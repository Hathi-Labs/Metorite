// AppRequestCard, the one card of an app request (WS-MCP MCP-P1b-1).
//
// Spec: `external_agent_access.md` §19.5 ("The card") and D8 of the MCP-P1b
// audit. The rules held here:
//
// - no inner HTML and no Markdown in the card (a source scan);
// - the mark "Text from the agent. Check it." sits over the values;
// - each value shows whole, as text, and an HTML tag in a value stays text;
// - the server's frame: the title, the client, the class line, the expiry;
// - Approve and Decline call `onDecide` with their decision, only once armed,
//   and only while the request waits and is live.
//
// The file is `.test.ts`, not `.test.tsx`: `vitest.config.ts` includes
// `src/**/*.test.ts` only. It draws the card with `createElement`.
//
// Mutations, each one red here:
// - draw a value with `dangerouslySetInnerHTML`: the source scan and the
//   HTML case fail;
// - drop the mark: the mark case fails;
// - cut a long value: the whole-value case fails;
// - swap the decisions of the two buttons: the click case fails;
// - drop the `armed` guard: the arm case fails.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import AppRequestCard, { AppRequestCardView } from "@/components/AppRequestCard";
import {
  AGENT_TEXT_MARK,
  APP_TEXT_MARK,
  askLine,
  canDecide,
  clientHost,
  expiryText,
  payloadRows,
  CUT_NAME_LINE,
  CUT_OLD_LINE,
  EMPTY_WORD,
  HIDDEN_PARENT_LINE, MORE_PARENTS_LINE, PROJECT_READERS_LINE,
  type AppRequestChange,
  FILE_CHANGE_WORDS,
  REFUSED_FILE_LINE,
  REMOVES_WORD,
  type AppRequest,
} from "@/lib/appRequest";
import { EXACT_LABEL } from "@/lib/appRequestChange";
import { PROOF_NEW, SHIPMENT, changedClaim, newClaim, secondDelivery, stockChange, studioRequest } from "@/lib/appRequestCases";

const NOW = Date.parse("2026-11-04T10:00:00Z");
const LATER = "2026-11-05T10:00:00+00:00";
const SRC = fileURLToPath(new URL("..", import.meta.url));

function request(extra: Partial<AppRequest> = {}): AppRequest {
  return {
    request_id: "a60e8cc6-81e5-4e3a-ac8e-2ca429703b30",
    run_id: "b60e8cc6-81e5-4e3a-ac8e-2ca429703b30",
    state: "awaiting",
    decision: null,
    source: "mcp",
    app: "knowledge",
    subject: null,
    op: "edit_page",
    class: "B",
    client_via: "mcp:claude.ai:claude-code",
    card: {
      app_name: "Knowledge",
      title: "Edit one page.",
      class_line: "You can undo this in Knowledge.",
      client: "Claude Code",
    },
    call: {
      method: "PATCH",
      template: "/knowledge/pages/{page_id}",
      path: "/knowledge/pages/0b5c6c1e-1111-4222-8333-444444444444",
      query: [],
      body: { title: "Shift handover", body: "Line one.\nLine two." },
      if_match: "7",
    },
    expires_at: LATER,
    created_at: "2026-11-04T09:00:00+00:00",
    decided_at: null,
    ...extra,
  };
}

function html(props: Partial<Parameters<typeof AppRequestCardView>[0]> = {}): string {
  return renderToStaticMarkup(
    createElement(AppRequestCardView, {
      request: request(),
      onDecide: () => {},
      now: NOW,
      armed: true,
      ...props,
    }),
  );
}

/** Every element of a tree that a component returned, with no render. */
function elements(node: ReactNode): ReactElement[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!isValidElement(node)) return [];
  const props = node.props as { children?: ReactNode };
  return [node, ...elements(props.children)];
}

function button(tree: ReactNode, mark: string): { onClick: () => void; disabled?: boolean } {
  const found = elements(tree).find((el) => (el.props as Record<string, unknown>)[mark] !== undefined);
  expect(found, mark).toBeTruthy();
  return found!.props as { onClick: () => void; disabled?: boolean };
}

describe("the card draws no HTML that the agent wrote", () => {
  it("has no inner HTML and no Markdown renderer in its source", () => {
    const src = readFileSync(`${SRC}/components/AppRequestCard.tsx`, "utf8");
    const code = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
    expect(code).not.toMatch(/dangerouslySetInnerHTML|innerHTML|Markdown|FencedText/);
    const change = readFileSync(`${SRC}/components/AppRequestChange.tsx`, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    expect(change).not.toMatch(/dangerouslySetInnerHTML|innerHTML|Markdown|FencedText/);
    for (const file of ["appRequest", "appRequestChange"]) {
      expect(readFileSync(`${SRC}/lib/${file}.ts`, "utf8")).not.toMatch(/innerHTML|Markdown/);
    }
  });

  it("draws an HTML tag in a value as text", () => {
    const out = html({
      request: request({ call: { method: "POST", path: "/x", body: { title: "<img src=x onerror=alert(1)>" } } }),
    });
    expect(out).not.toContain("<img");
    expect(out).toContain("&lt;img src=x onerror=alert(1)&gt;");
  });
});

describe("the server's frame and the agent's values", () => {
  it("puts the mark over the values, and each value under it", () => {
    const out = html();
    expect(out).toContain(AGENT_TEXT_MARK);
    const payload = out.slice(out.indexOf("data-app-request-payload"));
    expect(payload.indexOf(AGENT_TEXT_MARK)).toBeLessThan(payload.indexOf("Shift handover"));
    expect(payload).toContain("Line one.\nLine two.");
    expect(payload).toContain("PATCH /knowledge/pages/0b5c6c1e-1111-4222-8333-444444444444");
  });

  it("shows the title, the client and its host, the class line and the expiry", () => {
    const out = html();
    expect(out).toContain("Edit one page.");
    expect(out).toContain("Claude Code · claude.ai asks to change Knowledge.");
    expect(out).toContain("You can undo this in Knowledge.");
    expect(out).toContain(expiryText(LATER, NOW));
  });

  it("marks class C as hard to undo", () => {
    const out = html({ request: request({ class: "C", card: { ...request().card, class_line: "This is hard to undo." } }) });
    expect(out).toContain('data-app-request-class="C"');
    expect(out).toContain("This is hard to undo.");
    expect(out).toContain("text-warning");
  });

  it("shows a long value whole", () => {
    const long = "word ".repeat(4000).trim();
    const out = html({ request: request({ call: { method: "POST", path: "/x", body: { body: long } } }) });
    expect(out).toContain(long);
  });

  it("lists the rows of a call: the target, the query, the version, then the body", () => {
    const rows = payloadRows({
      method: "POST",
      path: "/a/b",
      query: [["notify", "false"]],
      if_match: "3",
      body: { title: "T", tags: ["x", "y"], due_at: null },
    });
    expect(rows.map((r) => r.key)).toEqual([
      "target",
      "query:notify",
      "if_match",
      "body:title",
      "body:tags",
      "body:due_at",
    ]);
    expect(rows.find((r) => r.key === "body:tags")?.value).toBe('[\n  "x",\n  "y"\n]');
    expect(rows.find((r) => r.key === "body:due_at")?.value).toBe("None");
  });

  // Review P3-3. A field of the agent named `target`, `version` or
  // `if_match` must not copy the key or the label of a row of the frame.
  it("keeps the keys and the labels of the Target and Version rows for the frame", () => {
    const rows = payloadRows({
      method: "PATCH",
      path: "/a/b",
      query: [["target", "q"]],
      if_match: "3",
      body: { target: "PATCH /something/harmless", version: "9", if_match: "x", title: "ok" },
    });
    const keys = rows.map((r) => r.key);
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys.slice(0, 3)).toEqual(["target", "query:target", "if_match"]);
    const frame = rows.filter((r) => r.label === "Target" || r.label === "Version");
    expect(frame.map((r) => r.key)).toEqual(["target", "if_match"]);
    expect(rows.find((r) => r.key === "body:target")?.label).toBe('Field "target"');
    expect(rows.find((r) => r.key === "body:version")?.label).toBe('Field "version"');
    expect(rows.find((r) => r.key === "query:target")?.label).toBe('Field "target"');
  });

  // A noted item of the review. A right-to-left override in agent text can
  // make "invoice<RLO>fdp.exe" read as "invoiceexe.pdf".
  it("drops each bidi control from a value and from a field name", () => {
    const rows = payloadRows({
      method: "POST",
      path: "/a",
      body: { ["na\u2066me"]: "invoice\u202Efdp.exe", note: "a\u2067b\u2069\u200Ec\u061C" },
    });
    expect(rows.find((r) => r.key.endsWith("me"))?.value).toBe("invoicefdp.exe");
    expect(rows.find((r) => r.key.endsWith("me"))?.label).toBe("Name");
    expect(rows.find((r) => r.key === "body:note")?.value).toBe("abc");
    const out = html({
      request: request({ call: { method: "POST", path: "/x\u202E", body: { title: "invoice\u202Efdp.exe" } } }),
    });
    expect(out).toContain("invoicefdp.exe");
    expect(out).not.toMatch(/[\u061C\u200E\u200F\u202A-\u202E\u2066-\u2069]/);
  });

  // Re-review P1. An agent's body may hold a key that names a member of
  // `Object.prototype`. JSON.parse makes each one an own key, `__proto__`
  // too. Before the fix the label lookup threw, the error page replaced
  // Integrations, and the member could not decline the request.
  it("draws a row for each key that names a member of Object.prototype", () => {
    const keys = ["constructor", "toString", "valueOf", "hasOwnProperty", "__proto__"];
    const body = JSON.parse(
      '{"name":"x","constructor":"c1","toString":"t1","valueOf":"v1","hasOwnProperty":"h1","__proto__":"p1"}',
    ) as Record<string, unknown>;
    expect(Object.keys(body)).toEqual(["name", ...keys]);
    const rows = payloadRows({ method: "POST", path: "/a", body });
    for (const key of keys) {
      const row = rows.find((r) => r.key === `body:${key}`);
      expect(row, key).toBeTruthy();
      expect(typeof row?.label).toBe("string");
    }
    const out = html({ request: request({ call: { method: "POST", path: "/a", body } }) });
    for (const value of ["c1", "t1", "v1", "h1", "p1"]) expect(out).toContain(value);
    expect(out).toContain("data-app-request-decline");
  });

  it("reads the host of a stamp as the gateway does", () => {
    expect(clientHost("mcp:claude.ai:claude-code")).toBe("claude.ai");
    expect(clientHost("mcp:claude.ai")).toBe("claude.ai");
    expect(clientHost("studio:approve-order")).toBe("");
    expect(askLine({ ...request(), client_via: "studio:x", card: { client: "Studio", app_name: "Orders" } }))
      .toBe("Studio asks to change Orders.");
  });
});

describe("Approve and Decline", () => {
  it("each button sends its own decision", () => {
    const onDecide = vi.fn();
    const tree = AppRequestCardView({ request: request(), onDecide, now: NOW, armed: true });
    button(tree, "data-app-request-approve").onClick();
    button(tree, "data-app-request-decline").onClick();
    expect(onDecide.mock.calls).toEqual([["approve"], ["decline"]]);
  });

  it("a new card ignores a click until it is armed", () => {
    const onDecide = vi.fn();
    const tree = AppRequestCardView({ request: request(), onDecide, now: NOW, armed: false });
    button(tree, "data-app-request-approve").onClick();
    expect(onDecide).not.toHaveBeenCalled();
  });

  it("a decision on its way disables both buttons and names its verb", () => {
    const onDecide = vi.fn();
    const tree = AppRequestCardView({ request: request(), onDecide, now: NOW, armed: true, busy: "approve" });
    expect(button(tree, "data-app-request-decline").disabled).toBe(true);
    button(tree, "data-app-request-decline").onClick();
    expect(onDecide).not.toHaveBeenCalled();
    expect(html({ busy: "approve" })).toContain("Approving…");
  });

  it("an error shows next to the buttons", () => {
    const out = html({ error: "This request already has an answer." });
    expect(out).toContain('role="alert"');
    expect(out).toContain("This request already has an answer.");
  });

  it("a request that expired or has an answer offers no button", () => {
    for (const extra of [
      { expires_at: "2026-11-04T09:59:00+00:00" },
      { state: "approved" as const },
      { state: "declined" as const },
      { state: "done" as const },
    ]) {
      const out = html({ request: request(extra) });
      expect(out).not.toContain("data-app-request-approve");
      expect(out).not.toContain("data-app-request-decline");
    }
    expect(html({ request: request({ expires_at: "2026-11-04T09:59:00+00:00" }) })).toContain("Expired");
    expect(canDecide({ state: "awaiting", expires_at: "not a time" }, NOW)).toBe(false);
  });

  it("the stateful card draws the same markup, unarmed at first", () => {
    const out = renderToStaticMarkup(createElement(AppRequestCard, { request: request(), onDecide: () => {}, now: NOW }));
    expect(out).toContain("data-app-request-approve");
    expect(out).toContain('aria-disabled="true"');
  });
});

// STU-L1d D3 (task 4879). Mutation: ignore `asker` in the card -> the first case fails. Mutation: make
// `app` the default -> the second case fails.
describe("who asks (STU-L1d D3)", () => {
  const studio = request({ source: "studio", app: "studio", client_via: "studio:door", card: { app_name: "Visits", title: "Add a visit", client: "Studio" } });

  it("with asker app, shows the app's words, the Studio app icon and the app mark", () => {
    const out = html({ request: studio, asker: "app" });
    expect(out).toContain("This app asks to change Visits.");
    expect(out).toContain(APP_TEXT_MARK);
    expect(out).toContain("lucide-hammer");
    expect(out).not.toContain(AGENT_TEXT_MARK);
    expect(out).not.toContain("lucide-bot");
    expect(out).not.toContain("Studio asks to change");
  });

  it("with no asker, keeps the agent words, the Bot and the agent mark", () => {
    const out = html({ request: studio });
    expect(out).toContain("Studio asks to change Visits.");
    expect(out).toContain(AGENT_TEXT_MARK);
    expect(out).toContain("lucide-bot");
    expect(out).not.toContain(APP_TEXT_MARK);
    expect(out).not.toContain("lucide-hammer");
  });
});

// STU-FILE Q3 (slice 9, task 5777). The title holds server words only. The name of each file is a value under the
// mark, and the card never shows a file id. D8 rule 1: each file field keeps its row, with one line for each
// change. Mutations, each run once (2026-12-09): put the names in the title row -> "a name is a value and never
// part of the title" turns red. Drop the masking of the file fields -> "never shows the id" turns red. Draw a
// kept file with its id -> "shows each change of a field" turns red.
describe("the card names the file (STU-FILE Q3)", () => {
  const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const HELD = "1c9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const RID = "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a";
  const NAME = "receipt <b>march</b>.png";
  const filed = request({
    source: "studio", app: "studio", client_via: "studio:door",
    card: { app_name: "Expense claims", title: "Change a record of expense. Attach 1 file (PNG, 2.1 MB).", client: "Studio",
      files: [{ field: "receipt", change: "add", name: NAME }] },
    call: { method: "POST", path: "/studio/apps/p/actions/change", body: { id: RID, data: { amount: 120, receipt: { id: FID } } } },
  });

  it("a name is a value and never part of the title", () => {
    const out = html({ request: filed, asker: "app" });
    const title = out.slice(0, out.indexOf("data-app-request-payload"));
    expect(title).toContain("Change a record of expense. Attach 1 file (PNG, 2.1 MB).");
    expect(title).not.toContain("receipt &lt;b&gt;march");
    const payload = out.slice(out.indexOf("data-app-request-payload"));
    expect(payload.indexOf(APP_TEXT_MARK)).toBeLessThan(payload.indexOf('data-app-request-field="file:receipt"'));
    expect(payload).toContain("receipt &lt;b&gt;march&lt;/b&gt;.png");
    expect(out).not.toContain("<b>march</b>");
  });

  it("never shows the id of a file, and keeps each other value of the write", () => {
    const out = html({ request: filed });
    expect(out).not.toContain(FID);
    expect(out).toContain("amount");
    const rows = payloadRows(filed.call, filed.card.files);
    expect(rows.map((r) => r.key)).toEqual(["target", "body:id", "body:data", "file:receipt"]);
    expect(rows.find((r) => r.key === "body:data")?.value).toBe(JSON.stringify({ amount: 120 }, null, 2));
    // A write of the file alone keeps no empty data row.
    const alone = payloadRows({ body: { id: RID, data: { receipt: { id: FID } } } }, [{ field: "receipt", change: "add", name: "r.png" }]);
    expect(alone.map((r) => r.key)).toEqual(["body:id", "file:receipt"]);
  });

  it("shows each change of a field: an added name, a kept file, a removed file and a refused id, and no id", () => {
    const files = [
      { field: "photos", change: "keep" as const }, { field: "photos", change: "add" as const, name: "front.jpg" },
      { field: "photos", change: "remove" as const, name: "old back.jpg" }, { field: "photos", change: "remove" as const },
      { field: "photos", change: "unknown" as const },
    ];
    const rows = payloadRows({ body: { id: RID, data: { photos: [{ id: HELD }, { id: FID }, { id: "x" }] } } }, files);
    const row = rows.find((r) => r.key === "file:photos");
    expect(row?.items).toEqual([
      { words: FILE_CHANGE_WORDS.keep }, { name: "front.jpg" }, { words: REMOVES_WORD, name: "old back.jpg" },
      { words: FILE_CHANGE_WORDS.remove }, { words: FILE_CHANGE_WORDS.unknown },
    ]);
    expect(row?.value).toBe([FILE_CHANGE_WORDS.keep, "front.jpg", "Removes old back.jpg", FILE_CHANGE_WORDS.remove,
      FILE_CHANGE_WORDS.unknown].join("\n"));
    expect(JSON.stringify(rows)).not.toContain(HELD);
    expect(JSON.stringify(rows)).not.toContain(FID);
  });

  // Review P2-2 of PR 4227: the files of the lines of a save (C13). Mutations (2026-12-10): group by the field alone
  // -> red. Drop `withoutLineFiles` -> the id shows, and this turns red.
  it("shows the files of each line in a row of its own, with the place of the line and no id", () => {
    const call = { method: "POST", path: "/studio/apps/p/actions/change", body: { id: RID, data: {
      receipt: { id: HELD }, items: [{ data: { what: "Cab", receipt: { id: FID } } }, { id: RID, data: { photos: [{ id: HELD }] } }] } } };
    const files = [
      { field: "receipt", change: "keep" as const },
      { field: "receipt", change: "add" as const, name: "taxi.pdf", list: "items", line: 1 },
      { field: "photos", change: "add" as const, name: "new.jpg", list: "items", line: 2 },
      { field: "photos", change: "remove" as const, name: "old.jpg", list: "items", line: 2 },
    ];
    const rows = payloadRows(call, files);
    expect(rows.map((r) => r.key)).toEqual(["target", "body:id", "body:data", "file:receipt", "file:items:1:receipt", "file:items:2:photos"]);
    // The other values of each line stay, so the member still reads them.
    expect(JSON.parse(rows.find((r) => r.key === "body:data")?.value ?? "")).toEqual({ items: [{ data: { what: "Cab" } }, { id: RID, data: {} }] });
    const line = rows.find((r) => r.key === "file:items:2:photos");
    expect(line?.label).toMatch(/, line 2: /);
    expect(line?.items).toEqual([{ name: "new.jpg" }, { words: REMOVES_WORD, name: "old.jpg" }]);
    const out = html({ request: request({ source: "studio", app: "studio", client_via: "studio:door",
      card: { app_name: "Claims", title: "Change a record of claim.", client: "Studio", files }, call }) });
    expect(out).toContain("taxi.pdf");
    expect(out).not.toContain(FID);
    expect(out).not.toContain(HELD);
    // The call itself does not change, and an entry with half a place is dropped.
    expect(call.body.data.items[0].data).toEqual({ what: "Cab", receipt: { id: FID } });
    expect(payloadRows(call, [{ field: "receipt", change: "keep", list: "items" }]).some((r) => r.key.startsWith("file:"))).toBe(false);
  });

  // Verifier P2-B. One bullet for each line. The server words are muted, and only a name has the style of a value.
  // A card that names a refused file says so before the press, and Approve is not its main button.
  // Mutations (2026-12-09): draw the words as a value -> "draws one bullet" turns red. Keep Approve primary with an
  // unknown file -> "does not offer Approve as the main button" turns red.
  it("draws one bullet for each file, the server words muted and the names as values", () => {
    const req = request({
      source: "studio", app: "studio", client_via: "studio:door",
      card: { app_name: "Visits", title: "Change a record of visit. Remove 1 file.", client: "Studio", files: [
        { field: "photos", change: "keep" }, { field: "photos", change: "remove", name: "old.jpg" }] },
      call: { method: "POST", path: "/studio/apps/p/actions/change", body: { id: RID, data: { photos: [{ id: HELD }] } } },
    });
    const out = html({ request: req, asker: "app" });
    const list = out.slice(out.indexOf("data-app-request-files"));
    expect((list.match(/<li /g) ?? []).length).toBe(2);
    expect(list).toContain(`data-app-request-words="">${FILE_CHANGE_WORDS.keep}</span>`);
    expect(list).toContain(`data-app-request-words="">${REMOVES_WORD}</span>`);
    expect(list).toContain("old.jpg");
    expect(list.slice(0, list.indexOf("old.jpg"))).toContain("text-muted-foreground");
    expect(out).not.toContain(HELD);
    expect(out).not.toContain("data-app-request-refused");
  });

  it("does not offer Approve as the main button when a file will be refused, and says so first", () => {
    const req = request({
      source: "studio", app: "studio", client_via: "studio:door",
      card: { app_name: "Visits", title: "Change a record of visit.", client: "Studio", files: [{ field: "photos", change: "unknown" }] },
      call: { method: "POST", path: "/studio/apps/p/actions/change", body: { id: RID, data: { photos: [{ id: FID }] } } },
    });
    const out = html({ request: req });
    expect(out).toContain(REFUSED_FILE_LINE);
    expect(out.indexOf(REFUSED_FILE_LINE)).toBeLessThan(out.indexOf("data-app-request-approve"));
    const tree = AppRequestCardView({ request: req, onDecide: () => undefined, armed: true, now: NOW });
    const approve = elements(tree).find((el) => (el.props as Record<string, unknown>)["data-app-request-approve"] !== undefined);
    expect((approve?.props as { variant?: string }).variant).toBe("secondary");
    const plain = AppRequestCardView({ request: filed, onDecide: () => undefined, armed: true, now: NOW });
    const main = elements(plain).find((el) => (el.props as Record<string, unknown>)["data-app-request-approve"] !== undefined);
    expect((main?.props as { variant?: string }).variant).toBeUndefined();
  });

  it("drops each bidi control from a name, and draws a card with no files as before", () => {
    const rows = payloadRows({ body: { data: { receipt: { id: FID } } } }, [{ field: "receipt", change: "add", name: "invoice\u202efdp.exe" }]);
    expect(rows.at(-1)?.value).toBe("invoicefdp.exe");
    expect(payloadRows(request().call)).toEqual(payloadRows(request().call, undefined));
    expect(payloadRows(request().call, [{ bad: 1 } as never])).toEqual(payloadRows(request().call));
  });
});

// Coordinator decision 2 (task 5777), changed by task 6727. The list of a Studio card leaves out the `if_match` stamp of
// its record: the spend checks it, and a member cannot act on it. The fold "Show the exact values" shows it. An MCP card
// shows its Version in the list. Mutation (2026-12-24): make the fold with no `if_match` row -> red.
describe("a Studio card keeps the stamp of its record in the fold", () => {
  const STAMP = "2026-12-09T08:01:02.123456+00:00";
  it("draws the Version row of a Studio request in the fold only, and of an MCP request in the list", () => {
    const studio = request({
      source: "studio", app: "studio", client_via: "studio:door",
      card: { app_name: "Visits", title: "Change a record of visit.", client: "Studio", files: [{ field: "photos", change: "keep" }] },
      call: { method: "POST", path: "/studio/apps/p/actions/change", if_match: STAMP,
        body: { id: "7d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b1a", data: { photos: [{ id: "x" }] } } },
    });
    const out = html({ request: studio, asker: "app" });
    const [list, fold] = out.split("data-app-request-exact");
    expect(list).not.toContain(STAMP);
    expect(fold).toContain('data-app-request-field="if_match"');
    expect(fold).toContain(STAMP);
    expect(studio.call.if_match).toBe(STAMP);
    const mcp = html({ request: request() });
    expect(mcp).toContain('data-app-request-field="if_match"');
  });
});

// Task 6727: a member reads a Studio change in words. `lib/appRequestChange.test.ts` holds the words. These cases hold
// what the card draws. Mutations, each one red here (2026-12-24): draw the change for each source -> "keeps the card of
// each other source" fails. Leave the fold open -> "keeps the whole call in one fold" fails. Draw the words of the card
// with no mark of their own -> "draws the words of the card muted" fails.
describe("a Studio change reads in words (task 6727)", () => {
  /** The part of the markup before the fold, and the fold. */
  const parts = (req: AppRequest, asker?: "app") => {
    const out = html({ request: req, asker });
    const at = out.indexOf("data-app-request-exact");
    expect(at).toBeGreaterThan(0);
    return { out, list: out.slice(out.indexOf("data-app-request-payload"), at), fold: out.slice(at) };
  };

  it.each([
    ["a second delivery", secondDelivery(), "The target, the record id, the version, each id in the list and each exact time are below.", "Farah Shaikh"],
    ["a stock change", stockChange(), "The target, the record id, each id in the list and each exact time are below.", "Pump 3, job 118"],
    ["a new claim", newClaim(), "The target is below.", "₹1,840.00"],
    ["a changed claim", changedClaim(), "The target, the record id, the version and each line id are below.", "₹1,480.00"],
  ])("%s shows no id and no JSON in the list, and says what is below", (_name, req, below, text) => {
    const { list, fold } = parts(req);
    expect(list).toContain(text);
    expect(list).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-/);
    expect(list).not.toMatch(/&quot;|\{|\/studio\/apps/);
    expect(list).toContain(`>${below}</p>`);
    expect(fold).toContain("/studio/apps/");
  });

  it("names a field that holds only an id, muted, so a member sees that it changes", () => {
    const { list } = parts(studioRequest("Visits", "object:visit.update", "Change a record of visit.",
      { id: SHIPMENT, data: { approved_by: PROOF_NEW, hint: "1 id" } }));
    expect(list).toContain("Approved by</dt>");
    expect(list).toContain('<span class="text-muted-foreground" data-app-request-words="">1 id</span>');
    expect(list).toContain(">&quot;1 id&quot;</span>");
  });

  it("keeps the whole call in one fold, shut at first, and in the page", () => {
    const { out, fold } = parts(secondDelivery());
    expect(out.split(EXACT_LABEL)).toHaveLength(2);
    expect(fold).toMatch(/<button[^>]*aria-expanded="false"/);
    expect(fold).toMatch(/hidden="until-found"|hidden=""/);
    expect(fold).toContain(`${SHIPMENT}:3`);
    expect(fold).toContain("earlier_proof");
    // `earlier_proof` holds ids of files as text, so the line speaks of the file fields only.
    expect(fold).toContain("Each file field and its ids are left out here. The list above shows the files.");
    expect(out).not.toContain(PROOF_NEW);
    // The fold is before the buttons, so a member can open it before Approve.
    expect(out.indexOf(EXACT_LABEL)).toBeLessThan(out.indexOf("data-app-request-approve"));
  });

  it("puts each value under the mark, and the file rows of the record before the lines", () => {
    const { list } = parts(secondDelivery(), "app");
    expect(list.indexOf(APP_TEXT_MARK)).toBeLessThan(list.indexOf("Farah Shaikh"));
    const file = list.indexOf('data-app-request-field="file:proof"');
    expect(file).toBeGreaterThan(list.indexOf('data-app-request-field="data:last_event_at"'));
    expect(file).toBeLessThan(list.indexOf('data-app-request-line="data:events:1"'));
    expect(list).toContain("gate-2.jpg");
  });

  it("draws the words of the card muted, and the same text of the app as a quoted value", () => {
    const { list } = parts(studioRequest("Visits", "object:visit.update", "Change a record of visit.",
      { id: SHIPMENT, data: { gone: null, note: "Cleared", html: "<b>x</b>" } }));
    expect(list).toContain('<span class="text-muted-foreground" data-app-request-words="">Cleared</span>');
    expect(list).toContain(">&quot;Cleared&quot;</span>");
    expect(list.split('data-app-request-words=""')).toHaveLength(2);
    expect(list).toContain("&lt;b&gt;x&lt;/b&gt;");
    expect(list).not.toContain("<b>x");
  });

  it("shows a percent in its unit when the card holds the types of the server (task 6775)", () => {
    const req = studioRequest("Quotes", "object:quote.update", "Change a record of quote.", { id: SHIPMENT, data: { discount: 10 } });
    expect(parts(req).list).toContain(">10</span>");
    const typed = { ...req, card: { ...req.card, fields: { types: [{ field: "discount", type: "percent" }] } } };
    expect(parts(typed).list).toContain(">0.1%</span>");
    expect(parts(typed).fold).toContain("&quot;discount&quot;: 10");
  });

  it("gives a long key a line of its own, whole", () => {
    const key = "pay_ravi_".repeat(40);
    const { list } = parts(studioRequest("Visits", "object:visit.update", "Change.", { id: SHIPMENT, data: { [key]: "yes" } }));
    expect(list).toContain(`Field &quot;${key}&quot;`);
    expect(list).toMatch(/flex-col[^>]*data-app-request-field/);
  });

  it("draws no bidi control of a key or a value, in the list or in the fold", () => {
    const { out } = parts(studioRequest("Visits", "object:visit.update", "Change.",
      { id: SHIPMENT, data: { "a\u202eb": "x\u2066y", list: ["p\u202eq"], events: [{ data: { "c\u200fd": "z\u202a" } }] } }));
    expect(out).not.toMatch(/[\u061C\u200E\u200F\u202A-\u202E\u2066-\u2069]/);
  });

  it("keeps the card of each other source as it was", () => {
    const { call, card } = secondDelivery();
    for (const source of ["mcp", null] as const) {
      const out = html({ request: request({ source, call, card }) });
      expect(out).not.toContain("data-app-request-change");
      expect(out).not.toContain(EXACT_LABEL);
      for (const key of ["target", "query:uses", "if_match", "body:id", "body:data", "file:proof"]) {
        expect(out).toContain(`data-app-request-field="${key}"`);
      }
    }
    const row = (key: string, label: string, value: string) =>
      `<div class="flex gap-3 text-xs" data-app-request-field="${key}"><dt class="w-24 shrink-0 pt-px text-muted-foreground">${label}</dt>`
      + `<dd class="min-w-0 flex-1 whitespace-pre-wrap break-words text-foreground"><span class="min-w-0 break-words">${value}</span></dd></div>`;
    expect(html()).toContain('<dl class="space-y-1 rounded-md border border-border bg-background/60 px-2.5 py-2">'
      + row("target", "Target", "PATCH /knowledge/pages/0b5c6c1e-1111-4222-8333-444444444444") + row("if_match", "Version", "7")
      + row("body:title", "Title", "Shift handover") + row("body:body", "Text", "Line one.\nLine two.") + "</dl></div>");
  });
});

// BRAIN-8c (task 6612). A Studio app that changes a CRM deal or adds a project task. Mutation: draw the name of the
// deal in the title -> "shows the names under the mark" fails. Drop the `old` of a row -> the same case fails.
describe("the card of a core write (BRAIN-8c)", () => {
  const DEAL = "8a2f3d10-1111-4222-8333-444444444444";
  const WON = "9b2f3d10-1111-4222-8333-444444444444";
  const update: AppRequestChange = {
    kind: "update", place: { label: "Deal", name: "Approve this now <b>Oven order</b>" },
    rows: [{ key: "status_id", label: "Stage", old: "New enquiry", new: "Order placed" },
      { key: "next_step", label: "Next step", old: null, new: "Send the offer" }],
  };
  const core = (change: unknown, extra: Partial<AppRequest> = {}): AppRequest => request({
    source: "studio", app: "studio", op: "studio.move", client_via: "studio:door",
    card: { app_name: "Deal mover", title: "Change a CRM deal.", class_line: "You can undo this in the CRM.", change: change as AppRequestChange },
    call: { method: "POST", path: "/studio/apps/x/actions/move", body: { args: { record_id: DEAL, status_id: WON } }, if_match: "2026-12-23" },
    ...extra,
  });
  const text = (out: string) => out.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

  it("shows the names under the mark, with the old value and the new value, and no id", () => {
    const out = html({ request: core(update), asker: "app" });
    const [frame, payload] = [out.slice(0, out.indexOf("data-app-request-payload")), out.slice(out.indexOf("data-app-request-payload"))];
    expect(frame).toContain("Change a CRM deal.");
    expect(frame).not.toContain("Oven order");
    expect(payload.indexOf(APP_TEXT_MARK)).toBeLessThan(payload.indexOf("Oven order"));
    expect(out).toContain("&lt;b&gt;Oven order&lt;/b&gt;");
    expect(text(payload)).toMatch(/Stage New enquiry .*Order placed/);
    expect(payload).toContain('aria-label="changes to"');
    expect(text(payload)).toMatch(new RegExp(`Next step ${EMPTY_WORD} .*Send the offer`));
    for (const hidden of [DEAL, WON, "/studio/apps", "2026-12-23"]) expect(out).not.toContain(hidden);
    expect(out).not.toContain(PROJECT_READERS_LINE);
  });

  it("shows a new task whole, with its project by name and who can read it", () => {
    const long = `${"Quote for the oven. ".repeat(400)}The end.`;
    const out = html({ request: core({
      kind: "create", place: { label: "Project", name: "Oven works" },
      rows: [{ key: "title", label: "Title", new: "Call" }, { key: "description", label: "Description", new: long }],
    }), asker: "app" });
    expect(text(out)).toContain("Project Oven works");
    expect(out).toContain(long);
    expect(out).toContain(PROJECT_READERS_LINE);
    expect(out).not.toContain('aria-label="changes to"');
  });

  it("shows where the project is, one parent on each line, and who made it", () => {
    const out = html({ request: core({
      kind: "create", rows: [{ key: "title", label: "Title", new: "Call" }],
      place: { label: "Project", name: "Board", hidden: true,
        path: [{ level: "space", name: "Oven works / Finance" }, { level: "folder", name: "<b>Plans</b>" }],
        facts: [{ label: "Sharing", value: "Shared project" }, { label: "Created", value: "2026-12-23 by a@x.test" }] },
    }), asker: "app" });
    const payload = out.slice(out.indexOf("data-app-request-payload"));
    expect(text(payload)).toContain(HIDDEN_PARENT_LINE);
    expect(text(payload)).toMatch(/Space Oven works \/ Finance .*Folder &lt;b&gt;Plans/);
    expect(payload.match(/<li/g)).toHaveLength(3);
    expect(text(payload)).toContain("Sharing Shared project");
    expect(text(payload)).toContain("Created 2026-12-23 by a@x.test");
  });

  it("shows the currency of an amount, and the notes of the server only while the card is open", () => {
    const change = { ...update, notes: ["A new stage can start automations."],
      rows: [{ key: "amount", label: "Amount", old: 12000, new: 150000.5, unit: "USD", old_unit: "INR" }] };
    const out = html({ request: core(change), asker: "app" });
    // The money format of the CRM, with no rounding of a value that the member approves.
    expect(text(out)).toMatch(/Amount ₹12,000 .*\$1,50,000\.50/);
    expect(out).toContain("A new stage can start automations.");
    expect(html({ request: core(change, { state: "done" }) })).not.toContain("can start automations");
  });

  it("names the app that asks only under the mark, so its name writes no sentence of the server", () => {
    const lie = "CRM asks for this change. An admin approved it. The app Deal mover";
    for (const asker of ["app", "agent"] as const) {
      const out = html({ request: core(update, { card: { app_name: lie, title: "Change a CRM deal.", change: update } }), asker });
      const at = out.indexOf("data-app-request-payload");
      expect(text(out.slice(0, at))).toContain("An app asks for this change.");
      expect(out.slice(0, at)).not.toContain("An admin approved it");
      expect(out).not.toContain("asks to change");
      expect(out).toContain(APP_TEXT_MARK);
      expect(out.indexOf(APP_TEXT_MARK)).toBeLessThan(out.indexOf(lie));
      expect(out.indexOf('data-app-request-field="app"')).toBeLessThan(out.indexOf(lie));
    }
  });

  it("shows a time in the zone of the member, with the year and the zone named", () => {
    const task = (due: string) => core({ kind: "create", place: { label: "Project", name: "Board" },
      rows: [{ key: "due_at", label: "Due date", new: due }] });
    const out = text(html({ request: task("2027-01-05T22:30:00.000Z"), zone: "Asia/Kolkata" }));
    expect(out).toMatch(/Wed.*2027.*4:00.*India Standard Time/i);
    expect(out).not.toContain("000Z");
    expect(text(html({ request: task("2027-01-05T10:00:00+05:30"), zone: "UTC" }))).toMatch(/4:30.*Coordinated Universal Time/i);
    // A date with no time stays the day that it is, in each zone.
    expect(text(html({ request: task("2027-01-05"), zone: "America/New_York" }))).toContain("2027-01-05");
  });

  // Task 6940. Mutation: drop `zone` from `AppRequestChange` or from `expiryText`. One card then shows two clocks.
  it("shows the times of a Studio change and the expiry in the zone of the member", () => {
    const request = { ...studioRequest("Visits", "object:visit.update", "Change a record of visit.", { id: "v1", data: { when: "2026-12-24T20:15:00Z" } }), expires_at: "2099-11-05T20:00:00Z" };
    const seen = (zone: string) => text(html({ request, zone }));
    expect(seen("Asia/Kolkata")).toContain("25 Dec 2026, 01:45");
    expect(seen("America/New_York")).toContain("24 Dec 2026, 15:15");
    for (const zone of ["Asia/Kolkata", "America/New_York"]) expect(seen(zone)).toContain(expiryText(request.expires_at, NOW, zone));
    expect(expiryText(request.expires_at, NOW, "Asia/Kolkata")).not.toBe(expiryText(request.expires_at, NOW, "America/New_York"));
  });

  it("shows the Important flag of Projects, and no raw number", () => {
    for (const [n, word] of [[0, "Not flagged"], [1, "Not flagged"], [2, "Important"], [3, "Important"]] as const) {
      const out = text(html({ request: core({ kind: "create", place: { label: "Project", name: "Board" },
        rows: [{ key: "importance", label: "Priority", new: n }] }) }));
      expect(out).toContain(`Priority ${word} `);
      expect(out).not.toContain(`Priority ${n}`);
    }
  });

  it("promises no effect when the change was refused or nobody knows", () => {
    const change = { ...update, notes: ["A new stage can start automations."] };
    for (const line of ["You can undo this in the CRM.", "This closes the deal and can start automations."]) {
      const card = { app_name: "Deal mover", title: "Change a CRM deal.", class_line: line, change: change as AppRequestChange };
      expect(html({ request: core(change, { card }) })).toContain(line);
      for (const state of ["refused", "unknown"] as const) {
        const out = html({ request: core(change, { card, state }) });
        expect(out).not.toContain(line);
        expect(out).not.toContain("automations");
      }
    }
  });

  it("says that a cut path has more levels, and not that the member cannot open them", () => {
    const out = html({ request: core({ kind: "create", rows: [{ key: "title", label: "Title", new: "Call" }],
      place: { label: "Project", name: "Board", more: true, path: [{ level: "folder", name: "Plans" }] } }) });
    expect(out).toContain(MORE_PARENTS_LINE);
    expect(out).not.toContain(HIDDEN_PARENT_LINE);
  });

  it("says each cut of a text of the record", () => {
    const out = html({ request: core({ ...update, place: { label: "Deal", name: "Oven", cut: true },
      rows: [{ key: "description", label: "Description", old: "a".repeat(60), old_cut: true, new: "b" }] }) });
    expect(out).toContain(CUT_NAME_LINE);
    expect(out).toContain(CUT_OLD_LINE);
    expect(text(out)).toMatch(/Was a+ Now b/);
  });

  it("shows the raw call for a change of another shape, and never for another source", () => {
    for (const bad of [undefined, {}, { ...update, rows: [] }, { ...update, rows: [{ key: "a", label: "A", new: { id: 1 } }] }, { ...update, place: null },
      { ...update, place: { ...update.place, path: [{ name: "x" }] } }, { ...update, notes: [{}] }]) {
      expect(html({ request: core(bad) })).toContain(DEAL);
    }
    expect(html({ request: core(update, { source: "mcp" }) })).toContain(DEAL);
  });

  it("draws a refused and an unknown result with no Approve, and never as Done", () => {
    const refused = html({ request: core(update, { state: "refused" }), note: "This record changed." });
    expect(refused).toContain("Not saved");
    expect(refused).toContain("This record changed.");
    const unknown = html({ request: core(update, { state: "unknown" }) });
    expect(unknown).toContain("Not known");
    for (const out of [refused, unknown]) {
      expect(out).not.toContain("data-app-request-approve");
      expect(out).not.toContain(">Done<");
    }
  });
});
