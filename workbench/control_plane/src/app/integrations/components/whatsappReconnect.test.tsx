// WS-20 WA-C4b (spec `whatsapp_message_manager.md` §12.4.2, B5 and B6): the
// company number that needs a new sign-in, in the Connections view.
//
// The runner has no DOM. A small hook store runs a component as a function, as
// `grantRefusal.test.ts` does. The fetch is a stub.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { NO_ACCESS, type Access } from "@/lib/access";
import { needsKey } from "@/lib/shell/needs";

import {
  EMPTY_TOKEN,
  companyNumberCopy,
  companyNumberToReconnect,
  numberAgainNote,
  tokenStep,
  type Connection,
} from "../lib/connections";
import { row } from "../lib/testRows";
import ConnectionList from "./ConnectionList";
import ConnectionSheet, { SheetBody } from "./ConnectionSheet";
import ConnectionsView from "./ConnectionsView";
import WhatsAppReconnectDialog from "./WhatsAppReconnectDialog";

const hooks = vi.hoisted(() => ({
  cells: [] as unknown[],
  at: 0,
  dirty: false,
  rows: [] as unknown,
  access: {} as unknown,
  toasts: [] as Array<{ variant?: string; title: string }>,
  invalidated: [] as string[],
}));

vi.mock("react", async (importOriginal) => {
  const real = await importOriginal<typeof import("react")>();
  function useState(initial: unknown) {
    const i = hooks.at++;
    if (!(i in hooks.cells)) hooks.cells[i] = typeof initial === "function" ? (initial as () => unknown)() : initial;
    const set = (next: unknown) => {
      hooks.cells[i] = typeof next === "function" ? (next as (v: unknown) => unknown)(hooks.cells[i]) : next;
      hooks.dirty = true;
    };
    return [hooks.cells[i], set];
  }
  const useReducer = (step: (s: unknown, e: unknown) => unknown, initial: unknown) => {
    const [value, set] = useState(initial) as [unknown, (f: (v: unknown) => unknown) => void];
    return [value, (event: unknown) => set((v) => step(v, event))];
  };
  const useRef = (initial: unknown) => useState(() => ({ current: initial }))[0];
  const fake = { useState, useReducer, useRef, useEffect: () => undefined, useMemo: (make: () => unknown) => make() };
  return { ...real, ...fake, default: { ...real, ...fake } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => undefined, replace: () => undefined }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/components/ui/Toast", () => ({
  useToast: () => ({ show: (t: { variant?: string; title: string }) => void hooks.toasts.push(t) }),
}));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({ access: hooks.access, refresh: async () => undefined }),
}));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: (key: string | null) => ({
    data: key === "integrations:connections" ? hooks.rows : null,
    loading: false,
    error: null,
    refresh: () => undefined,
  }),
}));
vi.mock("@/lib/dataCache", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/dataCache")>()),
  invalidate: (match: unknown) => void hooks.invalidated.push(String(match)),
}));

/** One draw of a component with the state it has now. */
function draw<P>(component: (props: P) => unknown, props: P): ReactElement {
  hooks.at = 0;
  return component(props) as ReactElement;
}
function find<P>(node: unknown, type: unknown): P | null {
  if (Array.isArray(node)) return node.reduce<P | null>((hit, child) => hit ?? find<P>(child, type), null);
  if (!node || typeof node !== "object" || !("props" in node)) return null;
  const el = node as ReactElement<{ children?: unknown }>;
  return el.type === type ? (el.props as P) : find<P>(el.props.children, type);
}
const on = <P,>(tree: unknown, type: unknown): P => {
  const props = find<P>(tree, type);
  if (!props) throw new Error("The element is not on screen.");
  return props;
};

const TOKEN = "EAAG-unit-token";
const who = (over: Partial<Access> = {}): Access => ({
  ...NO_ACCESS, email: "a@x.test", features: ["integrations", "whatsapp"],
  capabilities: ["integrations:manage", "admin:members:read"], ...over,
});
const COMPANY: Connection = row({
  id: "whatsapp:w1", kind: "whatsapp", provider: "whatsapp", label: "Front desk", owning_app: "whatsapp",
  scope: "org", owner: null, status: "needs_reconnect", last_error: "auth_failed", setup_href: null,
  can_disconnect: false,
});
const noop = () => undefined;

beforeEach(() => {
  Object.assign(hooks, { cells: [], rows: [COMPANY], access: who(), toasts: [], invalidated: [] });
  vi.unstubAllGlobals();
});

describe("who may connect a company number again (wa-reauth-company-button)", () => {
  it("needs the app and the right, a company row and the mark", () => {
    expect(companyNumberToReconnect(COMPANY, who())).toBe("w1");
    expect(companyNumberToReconnect(COMPANY, who({ features: ["integrations"] }))).toBeNull();
    expect(companyNumberToReconnect(COMPANY, who({ capabilities: ["admin:members:read"] }))).toBeNull();
    expect(companyNumberToReconnect({ ...COMPANY, scope: "member" }, who())).toBeNull();
    for (const status of ["connected", "error", "disconnected"] as const) {
      expect(companyNumberToReconnect({ ...COMPANY, status }, who())).toBeNull();
    }
    expect(companyNumberToReconnect({ ...COMPANY, id: "mailbox:w1", kind: "mailbox" }, who())).toBeNull();
  });

  it("draws one button on the row and in the panel, and none for another person", () => {
    const list = (access: Access) =>
      renderToStaticMarkup(createElement(ConnectionList, {
        rows: [COMPANY], total: 1, loading: false, canManage: true, onOpen: noop,
        numberToReconnect: (r: Connection) => companyNumberToReconnect(r, access), onNumberReconnect: noop,
      }));
    const sheet = (onNumberReconnect?: () => void) =>
      renderToStaticMarkup(createElement(SheetBody, {
        row: COMPANY, canManage: true, onNavigate: noop, onDisconnect: noop, onTest: noop, onNumberReconnect,
      }));
    for (const html of [list(who()), sheet(noop)]) {
      expect(html).toContain("Needs reconnect");
      expect(html.match(/Connect again<\//g)).toHaveLength(1);
      expect(html).not.toMatch(/reauth_needed|token_refused|auth_failed/);
    }
    for (const html of [list(who({ features: [] })), sheet()]) expect(html).not.toContain("Connect again<");
  });
});

describe("a marked number with no button says the way back (wa-reauth-way-back)", () => {
  const MEMBER: Connection = { ...COMPANY, scope: "member", owner: "A@x.test" };
  const words = (r: Connection, access: Access) => {
    const n = numberAgainNote(r, access);
    return n && [n.before + n.link.label + n.after, n.link.href];
  };
  const OWNER = "You manage this connection. Connect it again in WhatsApp, Numbers. Your chats stay.";
  const COMPANY_LINE = "An admin with the WhatsApp app can connect this number again.";

  it("tells the owner where to go, with a link to a person who has the app", () => {
    expect(words(MEMBER, who())).toEqual([OWNER, "/whatsapp/numbers"]);
    expect(words(MEMBER, who({ features: ["integrations"] }))).toEqual([OWNER, null]);
  });

  it("tells another person who connects it, with no link", () => {
    const other = who({ email: "b@x.test" });
    expect(words(MEMBER, other)).toEqual(["A@x.test connects it again in WhatsApp, Numbers.", null]);
    expect(words({ ...MEMBER, owner: null }, who({ email: "" }))).toEqual([
      "The owner connects it again in WhatsApp, Numbers.", null]);
  });

  it("tells a person with no act on a company number who can do it", () => {
    expect(words(COMPANY, who())).toBeNull();
    expect(words(COMPANY, who({ features: ["integrations"] }))).toEqual([COMPANY_LINE, null]);
    expect(words(COMPANY, who({ capabilities: [] }))).toEqual([COMPANY_LINE, null]);
  });

  it("says nothing for a healthy or a retired number, or for another kind", () => {
    for (const r of [MEMBER, { ...COMPANY, scope: "org" as const }]) {
      for (const status of ["connected", "error"] as const) {
        expect(numberAgainNote({ ...r, status }, who({ capabilities: [] }))).toBeNull();
      }
    }
    expect(numberAgainNote({ ...MEMBER, kind: "mailbox" }, who())).toBeNull();
  });

  it("draws the line in the panel in place of the member note, with no button", () => {
    const draws = (r: Connection, access: Access) =>
      renderToStaticMarkup(createElement(SheetBody, {
        row: r, canManage: true, viewer: access.email, onNavigate: noop, onDisconnect: noop, onTest: noop,
        numberNote: numberAgainNote(r, access),
      }));
    const mine = draws(MEMBER, who());
    expect(mine).toMatch(/Connect it again in <a[^>]*href="\/whatsapp\/numbers"[^>]*>WhatsApp, Numbers<\/a>\. Your chats stay\./);
    expect(mine.match(/You manage this connection/g)).toHaveLength(1);
    expect(mine).not.toMatch(/Connect again</);
    expect(draws(COMPANY, who({ features: [] }))).toContain(COMPANY_LINE);
    expect(draws({ ...MEMBER, status: "connected" }, who())).toContain("You manage this connection.");
  });

  it("uses the words of the spec", () => {
    const spec = readFileSync(
      join(__dirname, "../../../../../../project-docs/specs/whatsapp_message_manager.md"), { encoding: "utf-8" });
    for (const w of [OWNER, COMPANY_LINE, "{owner} connects it again in WhatsApp, Numbers."]) {
      expect(spec).toContain(`"${w}"`);
    }
  });
});

describe("the token dialog (wa-reauth-token-field)", () => {
  const open = (onSave: (t: string) => Promise<string | null>, onClose = noop) => {
    const tree = draw(WhatsAppReconnectDialog, { name: "Front desk", onSave, onClose });
    const form = on<{ children: unknown }>(tree, Modal).children as ReactElement<{
      onSubmit: (e: { preventDefault: () => void }) => Promise<void>;
    }>;
    return {
      input: on<{ value: string; type: string; autoComplete: string; onChange: (e: unknown) => void }>(tree, Input),
      modal: on<{ title: string; onClose: () => void }>(tree, Modal),
      submit: () => form.props.onSubmit({ preventDefault: noop }),
      alert: find<{ children: string }>(tree, "p"),
      tree,
    };
  };
  const type = (save: (t: string) => Promise<string | null>, close = noop) =>
    open(save, close).input.onChange({ target: { value: ` ${TOKEN} ` } });

  it("sends the token without its spaces, then empties the field and closes", async () => {
    const save = vi.fn(async () => null);
    const close = vi.fn();
    type(save, close);
    expect(open(save).input).toMatchObject({ type: "password", autoComplete: "off", value: ` ${TOKEN} ` });
    await open(save, close).submit();
    expect(save).toHaveBeenCalledWith(TOKEN);
    expect(save).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledOnce();
    expect(open(save).input.value).toBe("");
    expect(JSON.stringify(hooks.cells)).not.toContain("EAAG");
  });

  it("empties the field when it closes with no save", () => {
    const save = vi.fn(async () => null);
    const close = vi.fn();
    type(save);
    open(save, close).modal.onClose();
    expect(close).toHaveBeenCalledOnce();
    expect(open(save).input.value).toBe("");
    expect(save).not.toHaveBeenCalled();
  });

  it("stays open with the words of a refusal, and sends nothing for an empty field", async () => {
    const save = vi.fn(async () => "Meta did not accept this token. Make a new one and try again.");
    const close = vi.fn();
    await open(save, close).submit();
    expect(save).not.toHaveBeenCalled();
    type(save);
    await open(save, close).submit();
    expect(close).not.toHaveBeenCalled();
    expect(renderToStaticMarkup(createElement("div", null, ...[on<{ children: ReactElement }>(open(save).tree, Modal).children])))
      .toContain("Meta did not accept this token.");
  });

  it("saves on Enter: the first submit button of the form is Connect again", () => {
    // Enter in a field clicks the first button of the form that has no `type`
    // or has `type="submit"`. Cancel had no type, so Enter closed the dialog.
    const all = <P,>(node: unknown, of: unknown): P[] => {
      if (Array.isArray(node)) return node.flatMap((n) => all<P>(n, of));
      if (!node || typeof node !== "object" || !("props" in node)) return [];
      const el = node as ReactElement<{ children?: unknown }>;
      return [...(el.type === of ? [el.props as P] : []), ...all<P>(el.props.children, of)];
    };
    const { tree } = open(vi.fn(async () => null));
    const buttons = all<{ type?: string; children: string }>(on<{ children: unknown }>(tree, Modal).children, Button);
    expect(buttons.map((b) => [b.children, b.type])).toEqual([["Cancel", "button"], ["Connect again", "submit"]]);
  });

  it("sends one request and stays open while the save runs", async () => {
    let end: (words: string | null) => void = noop;
    const save = vi.fn(() => new Promise<string | null>((resolve) => (end = resolve)));
    const close = vi.fn();
    type(save);
    const first = open(save, close).submit();
    // A second Enter, the X, the backdrop and Escape do nothing now.
    void open(save, close).submit();
    open(save, close).modal.onClose();
    expect(save).toHaveBeenCalledTimes(1);
    expect(close).not.toHaveBeenCalled();
    expect(open(save).input.value).toContain(TOKEN);
    end(null);
    await first;
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("empties the state on each end of a save", () => {
    const busy = tokenStep({ ...EMPTY_TOKEN, token: TOKEN }, { type: "sent" });
    expect(busy).toMatchObject({ busy: true, token: TOKEN });
    expect(tokenStep(busy, { type: "saved" })).toEqual(EMPTY_TOKEN);
    expect(tokenStep(busy, { type: "closed" })).toEqual(EMPTY_TOKEN);
  });

  it("never names a storage, a URL or a log in the files that hold the token", () => {
    const src = readFileSync(join(__dirname, "WhatsAppReconnectDialog.tsx"), { encoding: "utf-8" });
    const code = src.replace(/\/\*[^]*?\*\/|\/\/.*/g, "");
    expect(code).not.toMatch(/Storage|location|history\.|URLSearchParams|router|document\.|console\.|useCachedResource|\bput\(/);
  });

  it("uses the words of the spec", () => {
    const spec = readFileSync(
      join(__dirname, "../../../../../../project-docs/specs/whatsapp_message_manager.md"), { encoding: "utf-8" });
    for (const words of Object.values(companyNumberCopy("{name}"))) expect(spec).toContain(`"${words}"`);
  });
});

describe("the view (wa-reauth-company-save)", () => {
  type Dialog = { name: string; onSave: (t: string) => Promise<string | null>; onClose: () => void };
  const view = () => draw(ConnectionsView, { canManage: true });
  const openDialog = () => {
    on<{ onNumberReconnect: (r: Connection) => void }>(view(), ConnectionList).onNumberReconnect(COMPANY);
    return on<Dialog>(view(), WhatsAppReconnectDialog);
  };
  function gateway(status: number, body: unknown) {
    const sent: Array<{ url: string; init?: RequestInit }> = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      sent.push({ url, init });
      return Response.json(body, { status });
    });
    return sent;
  }

  it("posts the token in the body only, says that it worked, and reads the list again", async () => {
    const sent = gateway(200, { account_id: "w1" });
    const dialog = openDialog();
    expect(dialog.name).toBe("Front desk");
    expect(await dialog.onSave(TOKEN)).toBeNull();
    expect(sent).toHaveLength(1);
    expect(sent[0].url).toBe("/api/whatsapp/org/numbers/w1/reconnect");
    expect(sent[0].init).toMatchObject({ method: "POST", body: JSON.stringify({ access_token: TOKEN }) });
    expect(hooks.toasts).toMatchObject([{ variant: "success", title: "Front desk is connected again." }]);
    expect(hooks.invalidated).toEqual(["integrations:", needsKey()]);
    expect(JSON.stringify([hooks.cells, hooks.toasts])).not.toContain(TOKEN);
    dialog.onClose();
    expect(find(view(), WhatsAppReconnectDialog)).toBeNull();
  });

  it.each([
    [400, { detail: "Meta did not accept this token. Make a new one and try again." },
      "Meta did not accept this token. Make a new one and try again."],
    [403, { detail: { code: "whatsapp_bots_off", message: "WhatsApp bots are not turned on for this organization." } },
      "WhatsApp bots are not turned on for this organization."],
  ])("gives the words of a %i to the dialog, and no toast", async (status, body, words) => {
    gateway(status, body);
    expect(await openDialog().onSave(TOKEN)).toBe(words);
    expect(hooks.toasts).toEqual([]);
    expect(hooks.invalidated).toEqual([]);
  });

  it("opens the same dialog from the panel, and the panel waits under it", () => {
    on<{ onOpen: (id: string) => void }>(view(), ConnectionList).onOpen(COMPANY.id);
    type Sheet = { onNumberReconnect?: () => void; onClose: () => void };
    on<Sheet>(view(), ConnectionSheet).onNumberReconnect?.();
    expect(on<Dialog>(view(), WhatsAppReconnectDialog).name).toBe("Front desk");
    on<Sheet>(view(), ConnectionSheet).onClose();
    expect(find(view(), ConnectionSheet)).not.toBeNull();
  });

  it("gives the panel no act for a person without the WhatsApp app", () => {
    hooks.access = who({ features: ["integrations"] });
    on<{ onOpen: (id: string) => void }>(view(), ConnectionList).onOpen(COMPANY.id);
    const sheet = on<{ onNumberReconnect?: () => void; numberNote: unknown }>(view(), ConnectionSheet);
    expect(sheet.onNumberReconnect).toBeUndefined();
    expect(sheet.numberNote).toEqual(numberAgainNote(COMPANY, hooks.access as Access));
  });
});
