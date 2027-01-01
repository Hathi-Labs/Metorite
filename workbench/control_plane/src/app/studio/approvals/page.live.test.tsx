/**
 * CONN-2 (task 7421): the approve of a code version whose account waits, on the real page and the small DOM.
 * A scripted gateway answers as the real one: the account route refuses a version with files that still waits.
 *
 * Mutations, run by hand:
 * 1. Call only the account route in `approveRow`. "approves the code first" turns red.
 * 2. Show the plain server sentence for a half-done approve. "says that the version is approved" turns red.
 * 3. Drop the reload after a failed account. "says that the version is approved" turns red.
 * 4. Drop `note` of the dialog (CONN-3b). "warns before the approve of an added API" turns red.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const PKG = "0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d";
const replace = vi.hoisted(() => vi.fn());
const query = vi.hoisted(() => new URLSearchParams("pkg=0b7e4d2a-1c3f-4a5b-8c9d-0e1f2a3b4c5d&v=2"));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }), useSearchParams: () => query }));
vi.mock("next/link", () => ({ default: ({ href, children }: { href: string; children: ReactNode }) => createElement("a", { href }, children) }));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: { user: { email: "ada@example.com" } } }) }));
vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
// The dialog asks the DOM for more than the small one has. The words and the press stay.
vi.mock("@/components/ui/ConfirmDialog", () => ({
  default: (p: { title: string; body: string; note?: string | null; confirmLabel: string; onConfirm: () => void }) =>
    createElement("div", { "data-dialog": "" }, p.title, p.body, p.note, createElement("button", { onClick: p.onConfirm }, `Yes: ${p.confirmLabel}`)),
}));

import ApprovalsPage from "./page";

const HASH = "a".repeat(64);
const OLD = "consent-1";
let root: Root;
let sent: { path: string; body: Record<string, unknown> | null }[];
let version: "pending" | "approved";
let account: "waits" | "approved";
let consent: string;
/** More facts of the one connection. */
let extra: Record<string, unknown>;
/** The next account call: the server says no once. */
let refuse: boolean;

const row = () => ({
  package_id: PKG, name: "Mold board", owner_email: "owen@example.com", version: 2, published_by: "owen@example.com",
  published_at: null, requested_by: "owen@example.com", requested_at: null, manifest: { studio: 1 },
  accounts: [{ provider: "mcp:erp", label: "ERP", ...extra, state: account === "approved" ? "approved" : "new",
    accounts: [{ connection_id: "c1", consent_id: consent, connected_by: "asha@example.com", sign_in: "account" }] }],
});
const no = (code: string, message: string) => Response.json({ detail: { code, message } }, { status: 409 });
const yes = () => Response.json({ package_id: PKG, version: 2, review_status: "approved" });

async function gateway(url: string, init?: RequestInit): Promise<Response> {
  const path = url.replace(/^\/api\/studio\//, "");
  if (init?.method !== "POST") {
    if (path.startsWith("approvals?")) {
      return Response.json({ state: "pending", truncated: false, accounts_truncated: false,
        approvals: version === "pending" ? [row()] : [],
        account_approvals: version === "approved" && account === "waits" ? [row()] : [] });
    }
    if (version === "approved") return Response.json({ detail: "Not found." }, { status: 404 });
    return Response.json({ ...row(), files: { "screens/App.tsx": "export default () => null" }, files_sha256: HASH,
      scopes: { read: null, write: null }, packages: {}, runs: [] });
  }
  const body = init.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null;
  sent.push({ path: path.split("/").slice(-2).join("/"), body });
  if (path.endsWith("/approve")) {
    if (body?.files_sha256 !== HASH) return no("review_conflict", "Read the files first.");
    version = "approved";
    return yes();
  }
  if (version === "pending") return no("review_conflict", "Read the files first.");
  if (refuse) {
    refuse = false;
    consent = "consent-2";
    return no("account_changed", "The account changed, so read it again.");
  }
  if (body?.consent_id !== consent) return no("account_changed", "The account changed, so read it again.");
  account = "approved";
  return yes();
}

const text = () => miniDocument.body.textContent;
const button = (label: string) => miniDocument.querySelectorAll("button").find((b) => b.textContent.trim() === label);
const settle = () => act(async () => { for (let i = 0; i < 6; i++) await new Promise((r) => setTimeout(r, 0)); });
async function press(label: string) {
  await act(async () => button(label)!.press());
  await settle();
}

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const style = () => ({ animationName: "none", transitionDuration: "0s", getPropertyValue: () => "" });
  Object.assign(window, { matchMedia: () => ({ matches: true }), getComputedStyle: style });
  vi.stubGlobal("getComputedStyle", style);
  sent = [];
  version = "pending";
  account = "waits";
  consent = OLD;
  refuse = false;
  extra = { kind: "api", added_api: true };
  replace.mockClear();
  vi.stubGlobal("fetch", gateway);
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root.render(createElement(ApprovalsPage)));
  await settle();
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it("approves the code first, with the hash on screen, and then its account", async () => {
  expect(text()).toContain("screens/App.tsx");
  await press("Approve");
  await press("Yes: Approve");
  expect(sent.map((s) => s.path)).toEqual(["approval/approve", "approval/account"]);
  expect(sent[0].body).toEqual({ files_sha256: HASH });
  expect(sent[1].body).toMatchObject({ provider: "mcp:erp", connection_id: "c1", consent_id: OLD });
  expect([version, account]).toEqual(["approved", "approved"]);
  expect(text()).toContain("Mold board, version 2: approved.");
  expect(replace).toHaveBeenCalledWith("/studio/approvals");
});

it("warns before the approve of an added API, and sends nothing until the second press (CONN-3b)", async () => {
  const warning = "Your company added this API.";
  expect(text()).not.toContain(warning);
  await press("Approve");
  expect(text()).toContain(warning);
  expect(sent).toEqual([]);
  await press("Yes: Approve");
  expect(sent).toHaveLength(2);
});

it("says that the version is approved when its account failed, and the row stays with a next step", async () => {
  refuse = true;
  await press("Approve");
  await press("Yes: Approve");
  expect([version, account]).toEqual(["approved", "waits"]);
  expect(text()).toContain("Mold board, version 2 is approved, but its account still waits, so it cannot read yet. The account changed, so read it again.");
  expect(replace).not.toHaveBeenCalled();
  expect(text()).toContain("Its account waits");
  expect(text()).not.toContain("Asked by owen@example.com");
  // The next press approves the account alone, with the consent of now.
  sent = [];
  await press(miniDocument.querySelectorAll("button").map((b) => b.textContent.trim()).find((l) => l.startsWith("Approve"))!);
  await press("Yes: Approve account");
  expect(sent.map((s) => s.path)).toEqual(["approval/account"]);
  expect(sent[0].body).toMatchObject({ consent_id: "consent-2" });
  expect(account).toBe("approved");
  expect(text()).toContain("account approved");
});
