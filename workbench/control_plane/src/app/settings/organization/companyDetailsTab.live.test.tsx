/**
 * OI-6a (task 7092): the "Company details" tab of the Organisation page.
 *
 * The real page, the real form and the real store run on the small DOM, with a
 * scripted gateway. All the values here are invented.
 */
import { MiniEvent, miniDocument } from "@/lib/testing/miniDom";

import { compile } from "tailwindcss";
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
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

interface Shown { key?: string; variant?: string; title: string; timeout?: number; action?: { label: string; onClick: () => void } }
/** The toasts on the screen, by key. */
let toasts: Map<string, Shown>;
const toastApi = {
  show: (t: Shown) => { toasts.set(t.key ?? t.title, t); return ""; },
  dismiss: (key: string) => { toasts.delete(key); },
};
vi.mock("@/components/ui/Toast", async (real) => ({ ...(await real<object>()), useToast: () => toastApi }));

import { UndoProvider } from "@/components/UndoProvider";
import { Input } from "@/components/ui/Input";
import { SelectButton } from "@/components/ui/SelectButton";
import OrganizationAdmin from "./OrganizationAdmin";
import { WAITING_HOLD_MS } from "./lib/seatWaiting";
import { MOVED_ON, REFUSED } from "./CompanyDetailsTab";
import { ACCOUNT_CHANGED, EXPECTED_ORG, FIELDS, LOAD_FAILED, NO_RIGHT, SAVE_FAILED, SAVE_UNSURE, type DetailsDoc, type Group } from "./lib/documentDetails";

const RIGHTS = ["admin:members:read", "admin:settings:manage"];
let access: { email: string; is_admin: boolean; capabilities: string[]; organization: { id?: string; display_name?: string } };

const empty = (group: Group) => Object.fromEntries(FIELDS[group].map((f) => [f.name, ""]));
const DOC: DetailsDoc = {
  company: { ...empty("company"), legal_name: "Kite & Co. Private Limited" },
  premises: [
    { name: "Pune factory", address: "1 Mill Road", state: "MH", gstin: "27AAPFU0939F1ZV" },
    { name: "Bengaluru office", address: "2 Lake Road", state: "KA", gstin: "29AAPFU0939F1ZR" },
  ],
  payment: empty("payment"),
  defaults: { ...empty("defaults"), currency: "INR", validity_days: 30 },
  format: { layout: "standard", hsn_sac: "show", unit: "show", discount: "show", picture: "hide" },
  tax: { mode: "none", seller_gstin: "" },
  numbers: { prefix: "", start: "1" },
};
const T1 = "2026-12-01T10:00:00+00:00";
const T2 = "2026-12-02T10:00:00+00:00";
const ORG = "11111111-1111-4111-8111-111111111111";
const reply = (details: DetailsDoc, at = T1) => ({
  organization_id: ORG,
  details,
  updated_by: "asha@example.com",
  updated_at: at,
  choices: {
    states: [
      { code: "MH", name: "Maharashtra", gstin: ["27"] },
      { code: "KA", name: "Karnataka", gstin: ["29"] },
    ],
    currencies: ["INR", "USD"],
    max_premises: 30,
  },
});

let root: Root;
let script: { status: number; body: unknown }[];
/** An answer waits for it, so a test can look at a read that runs. */
let hold: Promise<void> | undefined;
/** The answer of the usage check, which draws the Usage tab. */
let usage: () => Promise<Response>;
let sent: { method: string; ifMatch: string | undefined; org: string | undefined; body: DetailsDoc }[];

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
  await act(async () => root.render(createElement(UndoProvider, null, createElement(OrganizationAdmin))));
  await settle();
}
/** The labels of the tab strip, in order. */
const tabs = () => miniDocument.querySelectorAll('[role="tab"]').map((t) => t.textContent.trim());
const toast = () => [...toasts.values()].at(-1);
async function pressUndo() {
  await act(async () => toast()!.action!.onClick());
  await settle();
}
/** An event that the window hears. The DOM of this test reads no class selector, so a key names its tag alone. */
function onWindow(event: MiniEvent): MiniEvent {
  (window as unknown as { hear: (e: MiniEvent, capture: boolean) => void }).hear(event, false);
  return event;
}
async function ctrlZ() {
  const target = { tagName: miniDocument.activeElement.tagName };
  const keys = { key: "z", ctrlKey: true, metaKey: false, shiftKey: false, altKey: false };
  await act(async () => void onWindow(new MiniEvent("keydown", { target, ...keys })));
  await settle();
}
/** True when the page asks before a reload. */
const reloadAsks = () => onWindow(new MiniEvent("beforeunload")).defaultPrevented;

beforeEach(() => {
  access = { email: "admin@example.com", is_admin: true, capabilities: RIGHTS, organization: { id: ORG } };
  sent = [];
  hold = undefined;
  toasts = new Map();
  usage = async () => new Response("[]", { status: 200 });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url === "/api/admin/usage/status") return usage();
    if (url !== "/api/settings/document-details") return new Response("[]", { status: 200 });
    if (init?.method === "PUT") {
      const headers = init.headers as Record<string, string>;
      sent.push({ method: "PUT", ifMatch: headers["If-Match"], org: headers[EXPECTED_ORG], body: JSON.parse(String(init.body)) });
    }
    const next = script.shift();
    if (!next) throw new Error("no reply is scripted");
    await hold;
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

it("turns GST on, picks who sells, and shows a refusal beside the pick", async () => {
  const gone = { detail: { code: "bad_fields", errors: [{ field: "tax.seller_gstin", message: "Choose another one." }] } };
  await open({ status: 200, body: reply(DOC) }, { status: 422, body: gone });
  expect(miniDocument.getElementById("details-tax-seller_gstin")).toBeNull();
  await act(async () => named("GST on quotes").press());
  expect(named("GST on quotes").getAttribute("aria-checked")).toBe("true");
  // Two GSTINs, so the admin picks.
  expect(text()).toContain("Choose a GSTIN");
  await submit();
  expect(sent.at(-1)!.body.tax).toEqual({ mode: "gst", seller_gstin: "" });
  expect(text()).toContain("Choose another one.");
  expect(field("details-tax-seller_gstin").getAttribute("aria-invalid")).toBe("true");
});

it("shows a pick that is not in the form any more", async () => {
  const on = { ...DOC, tax: { mode: "gst", seller_gstin: "29AAPFU0939F1ZR" } };
  await open({ status: 200, body: reply(on) });
  expect(text()).toContain("29AAPFU0939F1ZR - Bengaluru office");
  await press("Remove Premises 2");
  expect(text()).toContain("29AAPFU0939F1ZR - not in this form now");
});

it("one GSTIN needs no pick", async () => {
  await open({ status: 200, body: reply({ ...DOC, premises: [DOC.premises[1]] }) }, { status: 503, body: {} });
  await act(async () => named("GST on quotes").press());
  await submit();
  expect(sent.at(-1)!.body.tax).toEqual({ mode: "gst", seller_gstin: "29AAPFU0939F1ZR" });
});

it("picks a layout of a quote and saves it, and the columns stay", async () => {
  const compact = { ...DOC, format: { ...DOC.format, layout: "compact" } };
  await open({ status: 200, body: reply(DOC) }, { status: 200, body: reply(compact, T2) });
  const control = () => miniDocument.getElementById("details-format-layout")!;
  expect(control().textContent).toContain("Standard");
  await act(async () => control().press());
  await act(async () => { miniDocument.querySelectorAll('[role="option"]').find((o) => o.textContent.startsWith("Compact"))!.press(); });
  await submit();
  expect(sent.at(-1)!.body.format).toEqual(compact.format);
  expect(control().textContent).toContain("Compact");
});

/** Mutations: the group stays out of the save; the message of a bad prefix goes nowhere. */
it("saves the number series, and shows why a prefix is refused", async () => {
  const bad = { detail: { code: "details_invalid", message: "x", errors: [{ field: "numbers.prefix", label: "Start of the number", message: "Do not end with a digit." }] } };
  const numbers = { prefix: "KM-", start: "142" };
  await open({ status: 200, body: reply(DOC) }, { status: 422, body: bad }, { status: 200, body: reply({ ...DOC, numbers }, T2) });
  await type("details-numbers-prefix", "KM1");
  await submit();
  expect(text()).toContain("Do not end with a digit.");
  await type("details-numbers-prefix", "KM-");
  await type("details-numbers-start", "142");
  await submit();
  expect(sent.at(-1)!.body.numbers).toEqual(numbers);
});

it("turns a column of a quote off and saves it", async () => {
  const off = { ...DOC, format: { ...DOC.format, hsn_sac: "hide" } };
  await open({ status: 200, body: reply(DOC) }, { status: 200, body: reply(off, T2) });
  const control = () => named("HSN/SAC column");
  expect(control().getAttribute("aria-checked")).toBe("true");
  await act(async () => control().press());
  expect(control().getAttribute("aria-checked")).toBe("false");
  await submit();
  expect(sent.at(-1)!.body.format).toEqual(off.format);
  expect(control().getAttribute("aria-checked")).toBe("false");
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
  expect(button("Save details")).toBeUndefined();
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

const theirs = { ...DOC, company: { ...DOC.company, phone: "99" } };
const conflict = { status: 412, body: { detail: { code: "precondition_failed", current: reply(theirs, T2) } } };

it("asks before a reload or a link for as long as the form holds an edit, on each tab", async () => {
  await open({ status: 200, body: reply(DOC) });
  expect(reloadAsks()).toBe(false);
  await type("details-company-phone", "12");
  expect(reloadAsks()).toBe(true);
  await press("Email");
  expect(miniDocument.querySelector("form")).toBeNull();
  expect(reloadAsks()).toBe(true);
  await press("Company details");
  await press("Discard changes");
  expect(reloadAsks()).toBe(false);
});

it("a look at another tab keeps why the save did not land, and Try again", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push({ status: 503, body: { detail: { code: "details_not_saved" } } });
  await submit();
  expect(text()).toContain(SAVE_FAILED);
  await press("Email");
  expect(text()).not.toContain(SAVE_FAILED);
  await press("Company details");
  expect(text()).toContain(SAVE_FAILED);
  script.push({ status: 200, body: reply({ ...DOC, company: { ...DOC.company, phone: "12" } }, T2) });
  await press("Try again");
  expect(sent).toHaveLength(2);
  expect(text()).not.toContain(SAVE_FAILED);
  expect(text()).toContain("Saved");
});

it("a 403 on a save says what to do, and offers no Try again", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push({ status: 403, body: { detail: { code: "forbidden", message: "m" } } });
  await submit();
  expect(text()).toContain(NO_RIGHT);
  expect(button("Try again")).toBeUndefined();
});

it("Undo in the toast puts a removed premises back, and the toast goes", async () => {
  await open({ status: 200, body: reply(DOC) });
  await press("Remove Premises 1");
  expect(toast()).toMatchObject({ title: "Removed Pune factory", action: { label: "Undo" } });
  expect(text()).not.toContain("Premises 2");
  await pressUndo();
  expect(named("Name").value).toBe("Bengaluru office");
  expect(text()).toContain("Premises 2");
  expect(button("Save details")!.disabled).toBe(true);
  expect(toasts.size).toBe(0);
});

it("Ctrl+Z puts discarded text back, since the form took the focus", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  await press("Discard changes");
  expect(field("details-company-phone").value).toBe("");
  expect(miniDocument.activeElement).toBe(miniDocument.querySelector("form"));
  await ctrlZ();
  expect(field("details-company-phone").value).toBe("12");
  expect(toasts.size).toBe(0);
});

it("a late Undo keeps the newer typing, and says so", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  await press("Discard changes");
  await type("details-company-email", "new@example.com");
  await pressUndo();
  expect(field("details-company-phone").value).toBe("");
  expect(field("details-company-email").value).toBe("new@example.com");
  expect(toast()).toMatchObject({ variant: "error", title: MOVED_ON });
});

it("Undo after Use their version asks the question again", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push(conflict);
  await submit();
  await press("Use their version");
  expect(field("details-company-phone").value).toBe("99");
  await pressUndo();
  expect(field("details-company-phone").value).toBe("12");
  expect(button("Keep what I typed and save")).toBeDefined();
});

it("an offer of Undo goes away with the tab", async () => {
  await open({ status: 200, body: reply(DOC) });
  await press("Remove Premises 1");
  expect(toasts.size).toBe(1);
  await press("Email");
  expect(toasts.size).toBe(0);
  await ctrlZ();
  await press("Company details");
  expect(text()).not.toContain("Premises 2");
});

// Task 7249. Mutation: drop the `onScreen` check of `useOfferUndo` -> red.
it("each offer of Undo stays on this tab", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push({ status: 503, body: { detail: { code: "gateway_unreachable" } } });
  await submit();
  let answer = () => {};
  hold = new Promise((r) => (answer = r));
  script.push({ status: 200, body: reply(DOC) });
  await press("Discard changes");
  await press("Email");
  answer();
  await settle();
  expect(text()).toContain("the email tab");
  expect(toasts.size).toBe(0);
  // Ctrl+Z on the other tab has nothing of this form to put back.
  await ctrlZ();
  await press("Company details");
  expect(field("details-company-phone").value).toBe("");
});

// Mutation: ask whether the tab that started the discard is gone -> red.
it("a slow discard still offers Undo when the admin is back on the tab", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push({ status: 503, body: { detail: { code: "gateway_unreachable" } } });
  await submit();
  let answer = () => {};
  hold = new Promise((r) => (answer = r));
  script.push({ status: 200, body: reply(DOC) });
  await press("Discard changes");
  await press("Email");
  await press("Company details");
  answer();
  await settle();
  expect(field("details-company-phone").value).toBe("");
  await pressUndo();
  expect(field("details-company-phone").value).toBe("12");
  await press("Discard changes");
  expect(toasts.size).toBe(1);
  await press("Email");
  expect(toasts.size).toBe(0);
});

// Mutation: read before the page knows its organization, or only once -> red.
it("draws only the details of the organization that the page shows", async () => {
  const other = "22222222-2222-4222-8222-222222222222";
  const show = async (organization: { id?: string }) => {
    access = { ...access, organization };
    await act(async () => root.render(createElement(UndoProvider, null, createElement(OrganizationAdmin))));
    await settle();
  };
  access = { ...access, organization: {} };
  await open({ status: 200, body: reply(DOC) });
  expect(script).toHaveLength(1); // no read yet
  await show({ id: other });
  expect(script).toHaveLength(0);
  expect(tabs()).not.toContain("Company details");
  script.push({ status: 200, body: reply(DOC) });
  await show({ id: ORG });
  expect(tabs()).toContain("Company details");
  // The page moves on, and the text stays in the form of the first organization.
  await type("details-company-phone", "12");
  await show({ id: other });
  expect(script).toHaveLength(0);
  expect(field("details-company-phone").value).toBe("12");
  script.push({ status: 409, body: { detail: { code: "other_organization", message: "m" } } });
  await submit();
  expect(sent.at(-1)!.org).toBe(ORG);
});

/** The page shows another organization, or none for a moment, while the first read runs. */
async function duringTheRead(then: string | undefined, ...replies: { status: number; body: unknown }[]) {
  let answer = () => {};
  hold = new Promise((r) => (answer = r));
  await open(...replies);
  const show = async (id?: string) => {
    access = { ...access, organization: { id } };
    await act(async () => root.render(createElement(UndoProvider, null, createElement(OrganizationAdmin))));
    await settle();
  };
  await show(then);
  answer();
  await settle();
  return show;
}
const OTHER = "22222222-2222-4222-8222-222222222222";
const ofOther = { status: 200, body: { ...reply(DOC), organization_id: OTHER } };

// Mutation: read again although the first answer drew the form -> red.
it("reads once when the first answer is of the organization that the page shows by then", async () => {
  await duringTheRead(OTHER, ofOther, ofOther);
  expect(tabs()).toContain("Company details");
  expect(script).toHaveLength(1);
});

// Mutation: drop the loop of the first read -> red.
it("reads again when the page moved on and the first answer drew nothing", async () => {
  await duringTheRead(OTHER, { status: 200, body: reply(DOC) }, ofOther);
  expect(tabs()).toContain("Company details");
  expect(script).toHaveLength(0);
});

it("reads again when the organization of the page comes back", async () => {
  const show = await duringTheRead(undefined, { status: 200, body: reply(DOC) }, { status: 200, body: reply(DOC) });
  expect(tabs()).not.toContain("Company details");
  await show(ORG);
  expect(tabs()).toContain("Company details");
});

it("a save after the account changed keeps the text, says so, and offers no Try again", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  script.push({ status: 409, body: { detail: { code: "other_organization", message: "m" } } });
  await submit();
  expect(sent.map((s) => s.org)).toEqual([ORG]);
  expect(text()).toContain(ACCOUNT_CHANGED);
  expect(field("details-company-phone").value).toBe("12");
  expect(button("Try again")).toBeUndefined();
  // The text is still at risk, so a reload still asks.
  expect(reloadAsks()).toBe(true);
});

it("a save keeps the focus in the field of a premises", async () => {
  await open({ status: 200, body: reply(DOC) });
  const address = named("Address");
  await act(async () => address.focus());
  await act(async () => address.enter("3 Lake Road"));
  const saved = { ...DOC, premises: [DOC.premises[0], { ...DOC.premises[1], address: "3 Lake Road" }] };
  script.push({ status: 200, body: reply(saved, T2) });
  await submit();
  expect(sent[0].body.premises[1].address).toBe("3 Lake Road");
  expect(text()).toContain("Saved");
  expect(named("Address")).toBe(address);
  expect(miniDocument.activeElement).toBe(address);
});

it("the state and the currency say their value in the accessible name", async () => {
  await open({ status: 200, body: reply(DOC) });
  expect(named("State").getAttribute("aria-label")).toBe("State: Karnataka");
  expect(named("Currency").getAttribute("aria-label")).toBe("Currency: INR - Indian Rupee");
});

it("the tab comes last, after the usage check, so no other tab moves", async () => {
  access = { ...access, capabilities: [...RIGHTS, "admin:audit:read"] };
  let answer: (res: Response) => void = () => {};
  usage = () => new Promise<Response>((resolve) => { answer = resolve; });
  await open({ status: 200, body: reply(DOC) });
  expect(tabs().at(-1)).toBe("Email");
  await act(async () => answer(new Response("{}", { status: 200 })));
  await settle();
  expect(tabs().slice(-4)).toEqual(["Requests", "Email", "Usage", "Company details"]);
});

it("brings the open tab into view", async () => {
  const seen: string[] = [];
  const spy = vi.spyOn(HTMLElement.prototype, "scrollIntoView").mockImplementation(function (this: HTMLElement) {
    seen.push(this.textContent!.trim());
  });
  await open({ status: 200, body: reply(DOC) });
  expect(seen.at(-1)).toBe("Company details");
  await press("Email");
  expect(seen.at(-1)).toBe("Email");
  spy.mockRestore();
});

it("still asks before a reload when the session ends, and the page hides the form", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-company-phone", "12");
  access = { email: "", is_admin: false, capabilities: [], organization: {} };
  await act(async () => root.render(createElement(UndoProvider, null, createElement(OrganizationAdmin))));
  await settle();
  expect(text()).toContain("Organisation is admin-only");
  expect(miniDocument.querySelector("form")).toBeNull();
  expect(reloadAsks()).toBe(true);
});

it("a discard after a lost answer shows what is saved now", async () => {
  await open({ status: 200, body: reply(DOC) });
  await type("details-payment-account_number", "000111222333");
  script.push({ status: 503, body: { detail: { code: "gateway_unreachable" } } });
  await submit();
  expect(text()).toContain(SAVE_UNSURE);
  script.push({ status: 502, body: null });
  await press("Discard changes");
  expect(text()).toContain("Nothing was discarded.");
  expect(text()).not.toContain("Last saved");
  expect(toasts.size).toBe(0);
  script.push({ status: 200, body: reply({ ...DOC, payment: { ...DOC.payment, account_number: "000111222333" } }, T2) });
  await press("Try again");
  expect(field("details-payment-account_number").value).toBe("000111222333");
  expect(toast()).toMatchObject({ title: "The form shows what is saved now", action: { label: "Undo" } });
  expect(text()).toContain("Last saved");
  expect(sent).toHaveLength(1);
});

it("Try again after a read fault is busy while it runs", async () => {
  await open({ status: 503, body: { detail: { code: "details_unreadable" } } });
  script.push({ status: 200, body: reply(DOC) });
  let answer = () => {};
  hold = new Promise((r) => (answer = r));
  await press("Try again");
  expect(button("Try again")!.disabled).toBe(true);
  answer();
  await settle();
  expect(miniDocument.querySelector("form")).not.toBeNull();
});

it("the tab does not wait for ever on a usage check with no answer", async () => {
  access = { ...access, capabilities: [...RIGHTS, "admin:audit:read"] };
  usage = () => new Promise<Response>(() => {});
  await open({ status: 200, body: reply(DOC) });
  expect(tabs()).not.toContain("Company details");
  await act(() => new Promise((r) => setTimeout(r, WAITING_HOLD_MS + 50)));
  expect(tabs().at(-1)).toBe("Company details");
});

it("a usage check that fails holds the tab back no longer", async () => {
  access = { ...access, capabilities: [...RIGHTS, "admin:audit:read"] };
  usage = async () => { throw new TypeError("fetch failed"); };
  await open({ status: 200, body: reply(DOC) });
  expect(tabs().at(-1)).toBe("Company details");
});

it("the border of a refused field wins over each border that the control sets", async () => {
  const glass = '@custom-variant glass (&:where([data-look="glass"], [data-look="glass"] *));';
  const css = `@theme { --color-destructive: red; --color-border: grey; --color-input: grey; --color-primary: blue; }\n${glass}\n@tailwind utilities;`;
  const markup =
    renderToStaticMarkup(createElement(Input, { className: REFUSED })) +
    renderToStaticMarkup(createElement(SelectButton, { label: "State", value: "", options: [], onChange: () => {}, className: REFUSED }));
  const classes = [...markup.matchAll(/class="([^"]*)"/g)].flatMap((m) => m[1].replace(/&amp;/g, "&").split(/\s+/));
  const borders = [...new Set(classes)].filter((c) => /(^|:)border-(border|input|primary|destructive)/.test(c));
  const out = (await compile(css)).build(borders);
  // The specificity of each selector (`:where` counts nothing), then its place in the sheet.
  const rank = (name: string) => {
    const at = out.indexOf(`.${name.replace(/[:/]/g, "\\$&")} {`);
    expect(at, name).toBeGreaterThan(-1);
    return [/(^|:)(focus|aria-invalid):/.test(name) ? 1 : 0, at];
  };
  const mine = borders.filter((c) => c.endsWith("border-destructive")).map(rank).sort((a, b) => a[0] - b[0] || a[1] - b[1]).at(-1)!;
  const theirs = borders.filter((c) => !c.endsWith("border-destructive"));
  expect(theirs).toEqual(expect.arrayContaining(["border-border", "glass:border-input", "glass:focus:border-primary/60"]));
  for (const name of theirs) {
    const [weight, at] = rank(name);
    expect(weight < mine[0] || (weight === mine[0] && at < mine[1]), name).toBe(true);
  }
});

it("each field wears the border of a refusal, and the bar covers the room of the Ask bar", async () => {
  await open({ status: 200, body: reply(DOC) });
  for (const id of ["details-company-gstin", "details-company-registered_address", "details-defaults-currency"]) {
    expect(field(id).getAttribute("class"), id).toContain(REFUSED);
  }
  // That room is in px, so a shadow in rem alone is too short in compact density.
  const bar = miniDocument.querySelectorAll("div").find((d) => /(^| )sticky /.test(d.getAttribute("class") ?? ""))!;
  expect(bar.getAttribute("class")).toContain("[--below:max(4rem,calc(var(--askbar-extra,0px)+0.5rem))]");
  expect(bar.getAttribute("class")).toContain("0_var(--below)_0_0_var(--bar)");
});
