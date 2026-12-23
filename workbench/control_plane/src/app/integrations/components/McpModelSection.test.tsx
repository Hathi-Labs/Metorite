// SEM-16a (task 3746, semantic_model.md §10.14): the data model part of the
// side panel of an MCP server.
//
// An admin opens an MCP row. Under the chat part, the panel shows the draft as
// a diff by section and part, Accept and Reject on each item, the two join
// lists of §10.12, Approve and "Read it again". The runner has no DOM, so each
// view renders to a string, and a press is the onClick of the element that the
// view returns. Each request runs over a stubbed fetch.
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { approveMcpModel, getMcpModel, readMcpModelAgain, setMcpModelPart } from "../lib/api";
import type { Connection } from "../lib/connections";
import {
  ACT_MESSAGES,
  LINKS_HEADING,
  MODEL_DRAFT_UNTRUSTED,
  MODEL_FAILED,
  MODEL_UNTRUSTED,
  NO_LINK,
  QUESTIONS_HEADING,
  YES_LINK,
  approveConfirmCopy,
  approvedMessage,
  parseMcpModel,
  readAgainConfirmCopy,
  apiModelTarget,
  modelBase,
  modelKey,
  type McpModel,
  type ModelTarget,
  type VerdictBody,
} from "../lib/mcpModel";
import { SheetBody } from "./ConnectionSheet";
import { ModelView, type ModelConfirm, type ModelViewProps } from "./McpModelSection";

type DialogProps = { open: boolean; icon?: string; title: string; body: string; note?: string | null; onConfirm: () => void; onCancel: () => void };

/** The ConfirmDialog elements of a view, in order: Approve, then "Read it again". */
const dialogs = (view: ReactNode) =>
  elements(view)
    .filter((el) => el.type === ConfirmDialog)
    .map((el) => el.props as unknown as DialogProps);

const ID = (n: number) => n.toString(16).padStart(16, "0");
const TALLY: ModelTarget = { kind: "mcp", name: "tally" };

const RAW = {
  server: "tally",
  state: "draft",
  draft: { version: 2, made_by: "code" },
  approved: { version: 1, approved_role: "executive", approved_at: null, untrusted_origin: false },
  sections: [
    {
      section: "code",
      parts: [
        {
          key: "entities",
          items: [
            { id: ID(1), item: { key: "Sales", label: "Sales vouchers" }, change: "same" },
            { id: ID(2), item: { key: "Items", label: "Items" }, change: "new" },
          ],
          removed: [],
        },
      ],
    },
    {
      section: "admin",
      parts: [
        {
          key: "instructions",
          items: [{ id: ID(3), item: { text: "Revenue is billed, not draft." }, change: "new" }],
          removed: [{ id: ID(4), item: { text: "Old rule of the org." } }],
        },
      ],
    },
  ],
  links: [{ id: ID(5), module: "invoices", field: "customer_id", target: "customers", target_field: "id" }],
  questions: [{ id: ID(6), module: "payments", field: "customer_id", target: "customers", target_field: "id" }],
};

const MODEL = parseMcpModel(RAW) as McpModel;

function elements(node: ReactNode): ReactElement<Record<string, unknown>>[] {
  if (Array.isArray(node)) return node.flatMap(elements);
  if (!isValidElement(node)) return [];
  const el = node as ReactElement<Record<string, unknown>>;
  return [el, ...elements(el.props.children as ReactNode)];
}

function find(view: ReactNode, mark: string, value?: string | number) {
  const found = elements(view).find((el) => mark in el.props && (value === undefined || el.props[mark] === value));
  if (!found) throw new Error(`no element with ${mark}`);
  return found.props as { onClick: () => void; disabled?: boolean };
}

function props(extra: Partial<ModelViewProps> = {}): ModelViewProps & { sent: VerdictBody[]; acts: string[] } {
  const sent: VerdictBody[] = [];
  const acts: string[] = [];
  return {
    model: MODEL,
    canManage: true,
    busy: null,
    message: null,
    onVerdict: (b) => sent.push(b),
    onApprove: (v) => acts.push(`approve:${v}`),
    onReadAgain: () => acts.push("again"),
    ...extra,
    sent,
    acts,
  };
}

const html = (p: ModelViewProps) => renderToStaticMarkup(createElement(ModelView, p));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the diff draws by section and part", () => {
  it("names each item, its change, and each removed item", () => {
    const out = html(props());
    expect(out).toContain("From the data");
    expect(out).toContain("From an admin");
    expect(out).toContain("Sales vouchers (Sales)");
    expect(out).toContain('data-model-change="same"');
    expect(out).toContain('data-model-change="new"');
    expect(out).toContain("Revenue is billed, not draft.");
    expect(out).toContain(`data-model-removed="${ID(4)}"`);
    expect(out).toContain("Draft version 2, compared with approved version 1.");
  });

  it("with no approved version, says that each item is new", () => {
    const model = parseMcpModel({ ...RAW, approved: null }) as McpModel;
    expect(html(props({ model }))).toContain("No version is approved yet, so each item is new.");
  });

  it("shows the warning line for an approved model of untrusted origin", () => {
    const model = parseMcpModel({ ...RAW, approved: { ...RAW.approved, untrusted_origin: true } }) as McpModel;
    expect(html(props({ model }))).toContain(MODEL_UNTRUSTED);
    expect(html(props())).not.toContain(MODEL_UNTRUSTED);
  });

  it("draws no figure: a figure in the read never reaches the words", () => {
    const raw = JSON.parse(JSON.stringify(RAW));
    raw.sections[0].parts[0].items[0].item = { key: "Sales", label: "Sales vouchers", sample: 4321 };
    const out = html(props({ model: parseMcpModel(raw) as McpModel }));
    expect(out).not.toContain("4321");
  });
});

describe("Accept and Reject send only the ids", () => {
  it("Accept sends the section, the part, the id and the verdict", () => {
    const p = props();
    const view = ModelView(p);
    find(view, "data-model-accept", ID(2)).onClick();
    find(view, "data-model-reject", ID(3)).onClick();
    expect(p.sent).toEqual([
      { section: "code", key: "entities", item_id: ID(2), verdict: "accept" },
      { section: "admin", key: "instructions", item_id: ID(3), verdict: "reject" },
    ]);
  });

  it("the request body holds the four keys and no words of the item", async () => {
    const calls: { url: string; body: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, body: String(init?.body ?? "") });
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }),
    );
    const out = await setMcpModelPart(TALLY, 2, {
      section: "admin",
      key: "instructions",
      item_id: ID(3),
      verdict: "reject",
      // A stray key never goes out.
      ...({ item: { text: "Revenue is cash." } } as object),
    } as VerdictBody);
    expect(out).toBe("rejected");
    expect(calls[0].url).toBe("/api/integrations/mcp/tally/model/2/part");
    expect(JSON.parse(calls[0].body)).toEqual({
      section: "admin",
      key: "instructions",
      item_id: ID(3),
      verdict: "reject",
    });
  });

  it("Accept shows only on a new item, and Reject on each item", () => {
    const out = html(props());
    expect(out).toContain(`data-model-accept="${ID(2)}"`);
    expect(out).toContain(`data-model-accept="${ID(3)}"`);
    expect(out).not.toContain(`data-model-accept="${ID(1)}"`);
    for (const n of [1, 2, 3]) expect(out).toContain(`data-model-reject="${ID(n)}"`);
  });

  it("each button is off while an act is on its way", () => {
    const view = ModelView(props({ busy: `${ID(2)}:accept` }));
    expect(find(view, "data-model-reject", ID(3)).disabled).toBe(true);
    expect(find(view, "data-model-approve").disabled).toBe(true);
  });
});

describe("the two join lists of §10.12", () => {
  it("draws both lists with their headings", () => {
    const out = html(props());
    expect(out).toContain(LINKS_HEADING);
    expect(out).toContain(QUESTIONS_HEADING);
    expect(out).toContain("invoices.customer_id to customers.id");
    expect(out).toContain(YES_LINK);
    expect(out).toContain(`>${NO_LINK}<`);
  });

  it('"Yes, they link" accepts the code join, so the gateway adds the admin join', () => {
    const p = props();
    find(ModelView(p), "data-model-yes", ID(6)).onClick();
    expect(p.sent).toEqual([{ section: "code", key: "joins", item_id: ID(6), verdict: "accept" }]);
  });

  it('"No" removes the code join', () => {
    const p = props();
    find(ModelView(p), "data-model-no", ID(5)).onClick();
    expect(p.sent).toEqual([{ section: "code", key: "joins", item_id: ID(5), verdict: "reject" }]);
  });

  it("draws no list when the draft holds no join", () => {
    const model = parseMcpModel({ ...RAW, links: [], questions: [] }) as McpModel;
    const out = html(props({ model }));
    expect(out).not.toContain(LINKS_HEADING);
    expect(out).not.toContain(QUESTIONS_HEADING);
  });
});

describe("Approve and Read it again", () => {
  it("with a draft, Approve and Read it again each open their confirm step and act on nothing", () => {
    const opened: ModelConfirm[] = [];
    const p = props({ onConfirming: (o) => opened.push(o) });
    const view = ModelView(p);
    find(view, "data-model-approve").onClick();
    find(view, "data-model-again").onClick();
    expect(opened).toEqual(["approve", "again"]);
    expect(p.acts).toEqual([]);
  });

  it("the approve confirm step approves the draft version, and Cancel closes it", () => {
    const opened: ModelConfirm[] = [];
    const p = props({ confirming: "approve", onConfirming: (o) => opened.push(o) });
    const [approve, again] = dialogs(ModelView(p));
    expect(approve.open).toBe(true);
    expect(again.open).toBe(false);
    approve.onCancel();
    expect(p.acts).toEqual([]);
    approve.onConfirm();
    expect(p.acts).toEqual(["approve:2"]);
    expect(opened).toEqual([null, null]);
  });

  it("the approve confirm step shows the Check icon, not the trash icon of a delete", () => {
    const [approve, again] = dialogs(ModelView(props({ confirming: "approve" })));
    expect(approve.icon).toBe("Check");
    expect(again.icon).toBe("RefreshCw");
  });

  it("the read-again confirm step names the system and the draft, then reads again", () => {
    const p = props({ label: "Tally", confirming: "again" });
    const [, again] = dialogs(ModelView(p));
    expect(again.open).toBe(true);
    expect(again.title).toBe("Read Tally again?");
    expect(again.body).toBe("A new draft can replace draft 2. Code items that you rejected on draft 2 come back.");
    expect(again.note).toBe("Items from an admin do not carry over to a new draft.");
    expect(readAgainConfirmCopy("Tally", 2).title).toBe(again.title);
    again.onConfirm();
    expect(p.acts).toEqual(["again"]);
  });

  it("with no draft, Read it again goes through at once", () => {
    const model = parseMcpModel({ ...RAW, state: "approved", draft: null, sections: [] }) as McpModel;
    const opened: ModelConfirm[] = [];
    const p = props({ model, onConfirming: (o) => opened.push(o) });
    const view = ModelView(p);
    find(view, "data-model-again").onClick();
    expect(p.acts).toEqual(["again"]);
    expect(opened).toEqual([]);
    expect(dialogs(view)).toEqual([]);
  });

  it("the confirm words name the new and removed counts and the archive", () => {
    const copy = approveConfirmCopy(MODEL);
    expect(copy.title).toBe("Approve draft version 2?");
    expect(copy.body).toBe("The draft has 2 new items and 1 removed item.");
    expect(copy.note).toBe("Approved version 1 moves to the archive.");
    const first = approveConfirmCopy(parseMcpModel({ ...RAW, approved: null }) as McpModel);
    expect(first.note).toBeNull();
  });

  it("with no draft there is no Approve and no Accept", () => {
    const model = parseMcpModel({ ...RAW, state: "approved", draft: null, sections: [] }) as McpModel;
    const out = html(props({ model }));
    expect(out).not.toContain("data-model-approve");
    expect(out).not.toContain("data-model-accept");
    expect(out).toContain("Version 1 is approved. No draft waits for you.");
  });

  it("the client sends approve and read-again with no body, and reads each answer", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    let status = 200;
    let body: unknown = { ok: true };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        return new Response(JSON.stringify(body), { status });
      }),
    );
    expect(await approveMcpModel(TALLY, 2)).toBe("approved");
    expect(calls[0].url).toBe("/api/integrations/mcp/tally/model/2/approve");
    expect(calls[0].init?.body).toBeUndefined();
    status = 409;
    body = { detail: "not_draft" };
    expect(await approveMcpModel(TALLY, 2)).toBe("refused");
    status = 200;
    body = { state: "queued" };
    expect(await readMcpModelAgain(TALLY)).toBe("queued");
    body = { state: "live" };
    expect(await readMcpModelAgain(TALLY)).toBe("live");
    status = 409;
    body = { detail: "off" };
    expect(await readMcpModelAgain(TALLY)).toBe("off");
    expect(calls.at(-1)?.url).toBe("/api/integrations/mcp/tally/model/read-again");
  });

  it("an untrusted draft warns before Approve, in the confirm words and in the message", () => {
    const model = parseMcpModel({ ...RAW, draft: { ...RAW.draft, untrusted_origin: true } }) as McpModel;
    expect(model.draft?.untrusted).toBe(true);
    expect(html(props({ model }))).toContain(MODEL_DRAFT_UNTRUSTED);
    expect(html(props())).not.toContain(MODEL_DRAFT_UNTRUSTED);
    expect(approveConfirmCopy(model).note).toContain("the chat does not read it");
    expect(approvedMessage(model, "approved")).toBe("approved_untrusted");
    expect(ACT_MESSAGES.approved_untrusted).toBe("Approved.");
    expect(approvedMessage(MODEL, "approved")).toBe("approved");
    expect(approvedMessage(model, "stale")).toBe("stale");
  });

  it("the read-again words promise no new draft", () => {
    for (const m of [ACT_MESSAGES.queued, ACT_MESSAGES.live]) {
      expect(m).toContain("When the read ends, any new draft shows here.");
      expect(m).not.toMatch(/the new draft/i);
    }
  });

  it("shows the message of the last act", () => {
    expect(html(props({ message: "stale" }))).toContain(ACT_MESSAGES.stale);
    expect(html(props({ message: "approved" }))).toContain('data-model-message="approved"');
  });
});

describe("the section draws nothing when it must not", () => {
  it("draws nothing with the flag off: the read answers off, and the model is null", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ server: "tally", state: "off" }))));
    const model = await getMcpModel(TALLY);
    expect(model).toBeNull();
    expect(html(props({ model }))).toBe("");
  });

  it("draws nothing without canManage, even with a model", () => {
    expect(html(props({ canManage: false }))).toBe("");
  });

  it("draws one failed line when the read failed", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 500 })));
    await expect(getMcpModel(TALLY)).rejects.toThrow(MODEL_FAILED);
    expect(html(props({ model: null, failed: true }))).toContain(MODEL_FAILED);
  });

  it("the sheet of a member mounts no model section", () => {
    const row: Connection = {
      id: "mcp:tally",
      kind: "mcp",
      provider: "mcp",
      label: "Tally",
      owning_app: "integrations",
      scope: "org",
      owner: null,
      status: "connected",
      last_sync_at: null,
      last_error: null,
      setup_href: "/integrations",
      can_disconnect: true,
      detail: { name: "tally", transport: "http-sse" },
    };
    const sheet = (canManage: boolean) =>
      SheetBody({
        row,
        canManage,
        onNavigate: () => {},
        onDisconnect: () => {},
        onTest: () => {},
        chat: { brief: { state: "loading" }, use: { state: "loading" } },
      });
    const names = (canManage: boolean) =>
      elements(sheet(canManage)).map((el) => (typeof el.type === "function" ? el.type.name : ""));
    expect(names(false)).not.toContain("McpModelSection");
    expect(names(true)).toContain("McpModelSection");
  });
});


// SEM-18b-2 (task 6385, semantic_model.md §10.15): the same section on an API
// connection. The target picks the proxy path, and the view stays the same.
describe("the section of an API connection", () => {
  const UUID = "3f2a91c4-0b1d-4e2a-9c3f-5a6b7c8d9e0f";
  const API: ModelTarget = { kind: "api", id: UUID };
  const apiRow: Connection = {
    id: `api:zoho_books:${UUID}`,
    kind: "oauth",
    provider: "api:zoho_books",
    label: "Zoho Books",
    owning_app: "integrations",
    scope: "org",
    owner: null,
    status: "connected",
    last_sync_at: null,
    last_error: null,
    setup_href: "/integrations",
    can_disconnect: true,
    detail: {},
  };

  it("the path of each kind: MCP by its name, API under api-model by its uuid", () => {
    expect(modelBase(TALLY)).toBe("/api/integrations/mcp/tally/model");
    expect(modelBase(API)).toBe(`/api/integrations/api-model/${UUID}/model`);
    expect(modelKey(API)).not.toBe(modelKey({ kind: "mcp", name: UUID }));
  });

  it("the target of a served api: org row is its uuid, and each other row has none", () => {
    expect(apiModelTarget(apiRow)).toEqual(API);
    expect(apiModelTarget({ ...apiRow, status: "needs_reconnect" })).toEqual(API);
    for (const change of [
      { status: "disconnected" as const },
      { scope: "member" as const },
      { kind: "mcp" as const },
      { provider: "zoho_crm", id: `zoho_crm:${UUID}` },
      { id: "api:zoho_books:not-a-uuid" },
      { id: `api:salesforce:${UUID}` },
    ]) {
      expect(apiModelTarget({ ...apiRow, ...change }), JSON.stringify(change)).toBeNull();
    }
  });

  it("each act of an API row goes to its own proxy path", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        return new Response(JSON.stringify(url.endsWith("/model") ? RAW : { state: "queued" }), { status: 200 });
      }),
    );
    const model = await getMcpModel(API);
    expect(model?.draft?.version).toBe(2);
    await setMcpModelPart(API, 2, { section: "code", key: "entities", item_id: ID(2), verdict: "reject" });
    await approveMcpModel(API, 2);
    expect(await readMcpModelAgain(API)).toBe("queued");
    const base = `/api/integrations/api-model/${UUID}/model`;
    expect(calls.map((c) => c.url)).toEqual([base, `${base}/2/part`, `${base}/2/approve`, `${base}/read-again`]);
  });

  it("with the flag off the API read answers off, and the section draws nothing", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ connection_id: UUID, state: "off" }))));
    const model = await getMcpModel(API);
    expect(model).toBeNull();
    expect(html(props({ model }))).toBe("");
  });

  it("an API draft renders the same view: the diff, Approve and Read it again", () => {
    const out = html(props({ label: "Zoho Books" }));
    expect(out).toContain('data-mcp-model="draft"');
    expect(out).toContain('data-model-approve="2"');
    expect(out).toContain("data-model-again");
    const [, again] = dialogs(ModelView(props({ label: "Zoho Books", confirming: "again" })));
    expect(again.title).toBe(readAgainConfirmCopy("Zoho Books", 2).title);
  });

  it("the sheet of an admin mounts the section for a served API row, and a member's sheet does not", () => {
    const sheet = (row: Connection, canManage: boolean) =>
      SheetBody({ row, canManage, onNavigate: () => {}, onDisconnect: () => {}, onTest: () => {} });
    const sections = (row: Connection, canManage: boolean) =>
      elements(sheet(row, canManage)).filter(
        (el) => typeof el.type === "function" && el.type.name === "McpModelSection",
      );
    const [one] = sections(apiRow, true);
    expect(one.props.target).toEqual(API);
    expect(one.props.label).toBe("Zoho Books");
    expect(sections(apiRow, false)).toEqual([]);
    expect(sections({ ...apiRow, status: "disconnected" }, true)).toEqual([]);
    expect(sections({ ...apiRow, scope: "member" }, true)).toEqual([]);
  });
});
