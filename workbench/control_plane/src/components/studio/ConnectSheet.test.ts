// WS-STU I8a, Connect in place: the source fences of the Studio half, and the lines as markup.
//
// Studio copies no connect flow (`ai_studio.md` §8.1 rule 1). It calls the server-given setup_href
// of each row, and it imports no part of the console: not `_SETUP_HREF`, not `APP_OWNED_TILES` and
// not `McpFormFields`. The runner has no DOM, so the lines render to a string.
//
// R7: M1, import `McpFormFields` into ConnectSheet.tsx. "imports no part of the console" goes red.
// M2, write `href="/crm"` in ConnectSheet.tsx. "the link comes from the row" goes red. M3, swap the
// shared Modal for a hand-rolled overlay. "the sheet is the AF-6 pattern" goes red.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { askAdmin, connectLines, parseConnections, withdrawAsk, type ConnectionRow } from "@/lib/studio/connect";

import { ConnectLines } from "./ConnectSheet";

const SRC = resolve(__dirname, "../..");
const read = (p: string) => readFileSync(resolve(SRC, p), "utf-8").replace(/\r\n/g, "\n");

const STUDIO_FILES = [
  "components/studio/ConnectSheet.tsx",
  "lib/studio/connect.ts",
  "lib/studio/returnPath.ts",
  "app/studio/build/components/ProblemsPanel.tsx",
  "app/studio/build/page.tsx",
];

const PKG = "0f8e2a4c-1b3d-4e5f-8a9b-0c1d2e3f4a5b";
const row = (over: Partial<ConnectionRow> = {}): ConnectionRow => ({
  name: "zoho", label: "Zoho CRM", met: false, checkable: true, setupHref: "/crm", canConnect: true, ...over,
});

describe("Studio copies no connect flow", () => {
  it("imports no part of the console", () => {
    for (const file of STUDIO_FILES) {
      const src = read(file);
      expect(src, file).not.toMatch(/_SETUP_HREF|APP_OWNED_TILES|McpFormFields|AddMcpModal/);
      expect(src, file).not.toMatch(/from "@\/app\/integrations/);
      expect(src, file).not.toMatch(/from "@\/app\/(email|crm|calendar|knowledge|whatsapp)\//);
    }
  });

  it("the link comes from the row: setup_href of the gateway, and no path of an app", () => {
    const model = read("lib/studio/connect.ts");
    expect(model).toMatch(/safeLocalPath\(item\.setup_href\)/);
    expect(model).toMatch(/new URL\(href, BASE\)/);
    for (const file of STUDIO_FILES.slice(0, 3)) {
      const src = read(file);
      expect(src, file).not.toMatch(/["'`]\/(crm|email|whatsapp|calendar|knowledge|integrations)\b/);
    }
    const sheet = read("components/studio/ConnectSheet.tsx");
    expect(sheet).toMatch(/href=\{line\.href \?\? undefined\}/);
    expect(sheet).not.toMatch(/window\.location|router\.push/);
  });

  it("the sheet is the AF-6 pattern: the shared Modal, a sheet on a phone, and no raw control", () => {
    const sheet = read("components/studio/ConnectSheet.tsx");
    expect(sheet).toMatch(/import Modal from "@\/components\/ui\/Modal"/);
    expect(sheet).toMatch(/placement=\{phone \? "sheet" : "center"\}/);
    expect(sheet).toMatch(/useBelowSm/);
    expect(sheet).not.toMatch(/<(button|a|input|dialog)[\s>]/);
    expect(sheet).not.toMatch(/fixed inset-0|lucide-react|#[0-9a-fA-F]{3,6}\b/);
  });

  it("the IDE reads the one route and passes the lines, the failure and Retry to the Problems panel", () => {
    const page = read("app/studio/build/page.tsx");
    expect(page).toMatch(/getConnections\(pkg\)/);
    // Review P1 #1: the error of the read reaches the panel, on the desktop and on the phone.
    expect(page).toContain("connectPanel(conns.data, conns.error, pkg)");
    const passes = /connections=\{panel\.lines\} missing=\{panel\.missing\} failure=\{panel\.failure\} onRetry=\{refreshConns\}/g;
    expect(page.match(passes)).toHaveLength(2);
    expect(page).toMatch(/phoneProblemsCount\(problems\.length, conns\.data\)/);
    const panel = read("app/studio/build/components/ProblemsPanel.tsx");
    expect(panel).toContain("<ConnectLines lines={connections} failure={failure} onRetry={onRetry} retrying={retrying} />");
  });
});

describe("the lines", () => {
  const html = (rows: ConnectionRow[]) =>
    renderToStaticMarkup(createElement(ConnectLines, { lines: connectLines(rows, PKG) }));

  it("an unmet line has Connect, named for the provider", () => {
    const out = html([row()]);
    expect(out).toContain("This app needs Zoho CRM.");
    expect(out).toContain('aria-label="Connect Zoho CRM"');
    expect(out).toContain(">Connect<");
  });

  it("a broken own connection reads Reconnect on the button and its label (I10a-3)", () => {
    const cal = { name: "google_calendar", label: "Google Calendar", setupHref: "/calendar?settings=1" };
    const out = html([row({ ...cal, as: "member", reason: "broken" })]);
    expect(out).toContain("Reconnect Google Calendar: your connection stopped working.");
    expect(out).toContain('aria-label="Reconnect Google Calendar"');
    expect(out).toContain(">Reconnect<");
    expect(out).not.toContain(">Connect<");
    // The member `reconnect` row keeps Connect in this slice.
    const scopes = html([row({ ...cal, as: "member", reason: "reconnect" })]);
    expect(scopes).toContain(">Connect<");
    expect(scopes).not.toContain(">Reconnect<");
  });

  it("a member who may not connect sees the one sentence and Ask an admin, never Connect (I8b-2)", () => {
    const out = html([row({ canConnect: false })]);
    expect(out).toContain("An admin must connect Zoho CRM. Ask one, then come back.");
    expect(out).not.toContain(">Connect<");
  });

  it("a met line reads connected, with no button", () => {
    const out = html([row({ met: true })]);
    expect(out).toContain("Zoho CRM is connected.");
    expect(out).not.toContain("<button");
  });

  it("no connection draws nothing", () => {
    expect(html([])).toBe("");
  });

  it("a read that failed draws its line with Retry, never nothing (review P1 #1)", () => {
    const out = renderToStaticMarkup(createElement(ConnectLines, {
      lines: [], failure: "Metorite could not check the connections of this app. Try again in a moment.", onRetry: () => undefined,
    }));
    expect(out).toContain("Metorite could not check the connections of this app. Try again in a moment.");
    expect(out).toContain(">Retry<");
    // WCAG 2.5.3: the accessible name holds the visible word.
    expect(out).toContain('aria-label="Retry the check of the connections"');
    expect(out).not.toMatch(/disabled=""/);
  });

  it("Retry shows its busy state while the next read runs (round 2 P2)", () => {
    const out = renderToStaticMarkup(createElement(ConnectLines, {
      lines: [], failure: "Metorite could not check the connections of this app. Try again in a moment.",
      onRetry: () => undefined, retrying: true,
    }));
    expect(out).toMatch(/<button[^>]*disabled=""[^>]*aria-label="Retry the check of the connections"|<button[^>]*aria-label="Retry the check of the connections"[^>]*disabled=""/);
    expect(out).toContain("animate-spin");
    const page = read("app/studio/build/page.tsx");
    expect(page).toContain("const retrying = conns.loading || conns.refreshing;");
    expect(page.match(/onRetry=\{refreshConns\} retrying=\{retrying\}/g)).toHaveLength(2);
    expect(read("app/studio/build/components/ProblemsPanel.tsx")).toContain("retrying={retrying}");
  });

  it("a name the gateway cannot check draws the blocked line and no button (round 2 P1 #2)", () => {
    const out = html([row({ name: "apollo", label: "Apollo.io", checkable: false, canConnect: false })]);
    expect(out).toContain("Apollo.io cannot be connected from Studio yet. This app will not run while the draft names it.");
    expect(out).toContain("Remove the name until Metorite can check it.");
    expect(out).not.toContain("<button");
  });
});

// WS-STU I8b-2: Ask an admin and Withdraw. The runner has no DOM, so the press is the call that the
// button makes (`askAdmin`, `withdrawAsk`) and the line is its markup. The server decides who may ask.
// R7: M1, show Ask an admin for a row with canConnect true. "only where the server says" goes red.
// M2, drop the `asked` key of `parseConnections`. "the line reads Asked" goes red.
describe("Ask an admin", () => {
  const html = (rows: ConnectionRow[]) =>
    renderToStaticMarkup(createElement(ConnectLines, { lines: connectLines(rows, PKG) }));

  it("shows Ask an admin only where the server says the member may not connect", () => {
    const may = html([row({ canConnect: true })]);
    expect(may).not.toContain("Ask an admin");
    const may_not = html([row({ canConnect: false })]);
    expect(may_not).toContain(">Ask an admin<");
    expect(may_not).toContain('aria-label="Ask an admin to connect Zoho CRM"');
    expect(may_not).toContain("Admins see your name and the name of this app.");
  });

  it("after the ask the line reads 'You asked an admin to connect X' with Withdraw", () => {
    const out = html([row({ canConnect: false, asked: true })]);
    expect(out).toContain("You asked an admin to connect Zoho CRM.");
    expect(out).toContain(">Withdraw<");
    expect(out).not.toContain(">Ask an admin<");
    expect(out).not.toContain("Admins see your name");
  });

  it("reads `asked` from the gateway, and an older gateway reads as not asked", () => {
    const rows = parseConnections({ connections: [
      { name: "zoho", label: "Zoho CRM", met: false, can_connect: false, asked: true },
      { name: "slack", label: "Slack", met: false, can_connect: false },
    ] });
    expect(rows.map((r) => r.asked)).toEqual([true, false]);
  });

  it("the press posts the name to the ask route, and Withdraw deletes it", async () => {
    const calls: Array<[string, RequestInit | undefined]> = [];
    const ok = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push([url, init]);
      return new Response(JSON.stringify({ asked: true }), { status: 200 });
    }) as unknown as typeof fetch;
    expect(await askAdmin(PKG, "zoho", ok)).toEqual({ ok: true });
    expect(calls[0][0]).toBe(`/api/studio/packages/${PKG}/connections/ask`);
    expect(calls[0][1]?.method).toBe("POST");
    expect(JSON.parse(String(calls[0][1]?.body))).toEqual({ name: "zoho" });
    expect(await withdrawAsk(PKG, "zoho", ok)).toEqual({ ok: true });
    expect(calls[1][0]).toBe(`/api/studio/packages/${PKG}/connections/ask?name=zoho`);
    expect(calls[1][1]?.method).toBe("DELETE");
  });

  it("a refusal gives the words of the gateway, and a dead network gives the plain failure", async () => {
    const refused = (async () =>
      new Response(JSON.stringify({ detail: { code: "can_connect", message: "You can connect it yourself." } }),
        { status: 409 })) as unknown as typeof fetch;
    expect(await askAdmin(PKG, "zoho", refused)).toEqual({ ok: false, message: "You can connect it yourself." });
    const dead = (async () => { throw new Error("down"); }) as unknown as typeof fetch;
    const out = await askAdmin(PKG, "zoho", dead);
    expect(out.ok).toBe(false);
  });

  it("the client never decides: no ask unless the line kind is `ask`, and the org comes from the session", () => {
    const sheet = read("components/studio/ConnectSheet.tsx");
    expect(sheet).toMatch(/line\.kind === "ask"/);
    const model = read("lib/studio/connect.ts");
    expect(model).not.toMatch(/organization|org_id|member_email/);
  });
});
