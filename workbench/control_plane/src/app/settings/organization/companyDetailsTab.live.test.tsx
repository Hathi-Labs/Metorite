/**
 * OI-6a (task 7092): the "Company details" tab of the Organisation page.
 *
 * The real page, the real form and the real store run on the small DOM, with a
 * scripted gateway. All the values here are invented.
 */
import { MiniElement, MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

let search = "";
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search),
  useRouter: () => ({ push() {}, replace() {}, refresh() {} }),
  usePathname: () => "/settings/organization",
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => createElement("a", { href }, children),
}));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access, refresh: async () => {} }) }));
vi.mock("@/components/ViewModeProvider", () => ({ useViewMode: () => ({ isMobile: false }) }));
vi.mock("@/components/AppTopBar", () => ({
  AppTopBar: ({ tools }: { tools: ReactNode }) => createElement("header", null, tools),
}));
vi.mock("@/lib/shell/doJob", () => ({ ShellJob: () => null }));
vi.mock("./EmailTab", () => ({ default: () => createElement("p", null, "the email tab") }));
vi.mock("@/components/ScrollStrip", () => ({
  default: ({ children }: { children: ReactNode }) => createElement("div", null, children),
}));
vi.mock("@/lib/shell/phoneBarEvent", () => ({ usePhoneBar: () => {} }));

import OrganizationAdmin from "./OrganizationAdmin";
import { FIELDS, LOAD_FAILED, type DetailsDoc, type Group } from "./lib/documentDetails";

// React reads the options of a select, and the small DOM holds none.
Object.defineProperty(MiniElement.prototype, "options", {
  configurable: true,
  get(this: MiniElement) {
    return this.querySelectorAll("option");
  },
});

const RIGHTS = ["admin:members:read", "admin:settings:manage"];
let access: { email: string; is_admin: boolean; capabilities: string[] };

const empty = (group: Group) => Object.fromEntries(FIELDS[group].map((f) => [f.name, ""]));
const DOC: DetailsDoc = {
  company: { ...empty("company"), legal_name: "Kite & Co. Private Limited" },
  premises: [
    { name: "Pune factory", address: "1 Mill Road", state: "IN-MH", gstin: "27AAPFU0939F1ZV" },
    { name: "Bengaluru office", address: "2 Lake Road", state: "IN-KA", gstin: "29AAPFU0939F1ZR" },
  ],
  payment: empty("payment"),
  defaults: { ...empty("defaults"), currency: "INR", validity_days: 30 },
};
const T1 = "2026-12-01T10:00:00+00:00";
const T2 = "2026-12-02T10:00:00+00:00";
const reply = (details: DetailsDoc, at = T1) => ({
  details,
  updated_by: "asha@example.com",
  updated_at: at,
  choices: {
    states: [
      { code: "IN-MH", name: "Maharashtra", gstin: ["27"] },
      { code: "IN-KA", name: "Karnataka", gstin: ["29"] },
    ],
    currencies: ["INR", "USD"],
    max_premises: 30,
  },
});

let root: Root;
let script: { status: number; body: unknown }[];
let sent: { method: string; ifMatch: string | undefined; body: DetailsDoc }[];

const settle = () => act(async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); });
const text = () => miniDocument.body.textContent;
const button = (label: string) =>
  miniDocument.querySelectorAll("button").filter((b) => (b.getAttribute("aria-label") ?? b.textContent.trim()) === label).at(-1);
const field = (id: string) => miniDocument.getElementById(id)!;
/** The control that a label names, and the last one of that name. */
const named = (label: string) => {
  const it = miniDocument.querySelectorAll("label").filter((l) => l.textContent.trim() === label).at(-1)!;
  return field(it.getAttribute("for")!);
};
async function press(label: string) {
  await act(async () => button(label)!.press());
  await settle();
}
async function type(id: string, value: string) {
  await act(async () => field(id).enter(value));
}
async function submit() {
  await act(async () => { miniDocument.querySelector("form")!.dispatchEvent(new MiniEvent("submit")); });
  await settle();
}
async function open(...replies: { status: number; body: unknown }[]) {
  script = replies;
  search = "tab=company-details";
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(OrganizationAdmin)));
  await settle();
}

beforeEach(() => {
  access = { email: "admin@example.com", is_admin: true, capabilities: RIGHTS };
  sent = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url !== "/api/settings/document-details") return new Response("[]", { status: 200 });
    if (init?.method === "PUT") {
      const headers = init.headers as Record<string, string>;
      sent.push({ method: "PUT", ifMatch: headers["If-Match"], body: JSON.parse(String(init.body)) });
    }
    const next = script.shift();
    if (!next) throw new Error("no reply is scripted");
    return new Response(JSON.stringify(next.body), { status: next.status });
  });
});
afterEach(async () => {
  await act(async () => root.unmount());
  vi.unstubAllGlobals();
});

it("draws the form, both premises and no Invite button", async () => {
  await open({ status: 200, body: reply(DOC) });
  expect(button("Company details")).toBeDefined();
  expect(field("details-company-legal_name").value).toBe("Kite & Co. Private Limited");
  expect(text()).toContain("Premises 1");
  expect(text()).toContain("Premises 2");
  expect(text()).toContain("Last saved by asha@example.com");
  expect(button("Invite")).toBeUndefined();
  expect(button("Save details")!.disabled).toBe(true);
});

it.each([403, 404])("a %i draws no tab, and the link opens Members", async (status) => {
  await open({ status, body: { detail: "no" } });
  expect(button("Company details")).toBeUndefined();
  expect(miniDocument.querySelector("form")).toBeNull();
  expect(button("Invite")).toBeDefined();
});

it("an admin without the right sees no tab, and the page asks nothing", async () => {
  access = { ...access, capabilities: ["admin:members:read"] };
  await open();
  expect(button("Company details")).toBeUndefined();
});

it("a read fault draws the error and Try again, and no form to save", async () => {
  await open({ status: 503, body: { detail: { code: "details_unreadable" } } }, { status: 200, body: reply(DOC) });
  expect(text()).toContain(LOAD_FAILED);
  expect(miniDocument.querySelector("form")).toBeNull();
  expect(button("Save details")).toBeUndefined();
  await press("Try again");
  expect(field("details-company-legal_name").value).toBe("Kite & Co. Private Limited");
});

it("a look at another tab keeps what the admin typed", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "020 0000 0000");
  await press("Email");
  expect(text()).toContain("the email tab");
  await press("Company details");
  expect(field("details-company-phone").value).toBe("020 0000 0000");
  expect(text()).toContain("Unsaved changes");
});

it("a 422 puts each message beside its field, and moves the focus to the first one", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-pan", "WRONG");
  script.push({
    status: 422,
    body: {
      detail: {
        code: "bad_fields",
        message: "m",
        errors: [
          { field: "company.pan", label: "PAN", message: "The PAN is not right.", row: null },
          { field: "premises.1.gstin", label: "GSTIN", message: "The GSTIN is not right.", row: 2 },
        ],
      },
    },
  });
  await submit();
  const pan = field("details-company-pan");
  expect(pan.getAttribute("aria-invalid")).toBe("true");
  expect(field(pan.getAttribute("aria-describedby")!).textContent).toBe("The PAN is not right.");
  expect(miniDocument.activeElement).toBe(pan);
  // The last GSTIN label is the one of Premises 2.
  const gstin = named("GSTIN");
  expect(gstin.value).toBe("29AAPFU0939F1ZR");
  expect(field(gstin.getAttribute("aria-describedby")!).textContent).toBe("The GSTIN is not right.");
  expect(pan.value).toBe("WRONG");
  // The same save would fail again, so the mark offers no Try again.
  expect(button("Try again")).toBeUndefined();
});

it("a 412 says that someone else saved, keeps the typed text, and saves it on request", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  const theirs = { ...DOC, company: { ...DOC.company, phone: "99" } };
  script.push({ status: 412, body: { detail: { code: "precondition_failed", current: reply(theirs, T2) } } });
  await submit();
  expect(text()).toContain("Someone else changed these details");
  expect(text()).toContain("They changed: Phone.");
  expect(field("details-company-phone").value).toBe("12");
  expect(button("Save details")!.disabled).toBe(true);
  // A second press of Enter sends nothing while the question is open.
  await submit();
  expect(sent).toHaveLength(1);
  script.push({ status: 200, body: reply({ ...DOC, company: { ...DOC.company, phone: "12" } }, "T3") });
  await press("Keep what I typed and save");
  expect(sent[1].ifMatch).toBe(T2);
  expect(sent[1].body.company.phone).toBe("12");
  expect(text()).not.toContain("Someone else changed these details");
});

it("Use their version shows the other save", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  const theirs = { ...DOC, company: { ...DOC.company, phone: "99" } };
  script.push({ status: 412, body: { detail: { code: "precondition_failed", current: reply(theirs, T2) } } });
  await submit();
  await press("Use their version");
  expect(field("details-company-phone").value).toBe("99");
  expect(sent).toHaveLength(1);
});

it("adds a premises with the focus on its name, and removes one", async () => {
  await open({ status: 200, body: reply(DOC) });
  await press("Add premises");
  expect(text()).toContain("Premises 3");
  expect(miniDocument.activeElement).toBe(named("Name"));
  await press("Remove Premises 1");
  expect(text()).not.toContain("Premises 3");
  script.push({ status: 200, body: reply(DOC, T2) });
  await submit();
  expect(sent[0].body.premises.map((p) => p.name)).toEqual(["Bengaluru office", ""]);
});
