/**
 * The import range of an IMAP mailbox (task 5225, `email_app_master_plan.md`
 * §10.4.18): the range step before the IMAP form, "Import older mail" of a
 * connected mailbox, and the two request bodies.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { accountMenuItems } from "../components/AccountSidebar";
import { ImportRangeStep } from "../components/ImportRangeStep";
import { createEmailAccount, updateEmailAccount } from "./api";
import {
  IMPORT_OLDER_CHOICES,
  IMPORT_OLDER_DEFAULT_MONTHS,
  IMPORT_OLDER_LABEL,
  importOlderCopy,
  rangeStepCopy,
} from "./connect";
import type { EmailAccount } from "./types";

const read = (rel: string) => readFileSync(join(__dirname, "..", rel), "utf8");

const account = (provider: "imap" | "gmail" | "microsoft") =>
  ({ id: "a-1", provider, emailAddress: "member@example.test", isDefault: true }) as EmailAccount;

const labels = (provider: "imap" | "gmail" | "microsoft") =>
  accountMenuItems(account(provider), [account(provider)], { onImportOlder: () => {} }).map((i) =>
    "label" in i ? i.label : "",
  );

function step(extra: Record<string, unknown> = {}): string {
  return renderToStaticMarkup(
    createElement(ImportRangeStep, {
      provider: "imap",
      months: 3,
      onChange: () => {},
      onBack: () => {},
      onContinue: () => {},
      ...extra,
    }),
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("the range step of a new IMAP mailbox", () => {
  it("offers 0 to 6 months, names the three folders, and goes on to the form", () => {
    const out = step();
    expect(out.match(/role="radio"/g)).toHaveLength(7);
    expect(out).toContain("Only new mail");
    expect(rangeStepCopy("imap").body).toContain("it imports the Inbox, Sent and Drafts");
    expect(out).toContain("it imports the Inbox, Sent and Drafts");
    expect(rangeStepCopy("imap").next).toBe("Continue");
    expect(rangeStepCopy("gmail").body).not.toContain("Inbox");
  });

  it("opens from the IMAP choice, and the form gets the chosen range", () => {
    const src = read("components/ConnectChoices.tsx");
    expect(src).toContain('onClick={() => setStep({ provider: "imap", months: storedImportMonths() })}');
    expect(src).toContain("<ImapConnectForm importMonths={imapMonths}");
    expect(read("components/ImapConnectForm.tsx")).toMatch(
      /createEmailAccount\(\{[^}]*credentials: imapCredentials\(form\),\s*importMonths,/,
    );
  });
});

describe("Import older mail of a connected IMAP mailbox", () => {
  it("is in the menu of an IMAP mailbox only", () => {
    expect(labels("imap")).toContain(IMPORT_OLDER_LABEL);
    expect(labels("gmail")).not.toContain(IMPORT_OLDER_LABEL);
    expect(labels("microsoft")).not.toContain(IMPORT_OLDER_LABEL);
  });

  it("draws the same range step with 1 to 6 months", () => {
    expect(IMPORT_OLDER_CHOICES.map((c) => c.months)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(IMPORT_OLDER_DEFAULT_MONTHS).toBe(3);
    const out = step({ copy: importOlderCopy(), choices: IMPORT_OLDER_CHOICES });
    expect(out.match(/role="radio"/g)).toHaveLength(6);
    expect(out).not.toContain("Only new mail");
    expect(out).toContain(">Cancel<");
    expect(out).toContain("Import mail");
    expect(read("components/ImportOlderMailDialog.tsx")).toContain("<ImportRangeStep");
  });

  it("the page wires the menu on the desktop rail and the phone drawer", () => {
    const page = read("page.tsx");
    expect(page.match(/onImportOlder=\{handleImportOlder\}/g)).toHaveLength(2);
    expect(page).toContain("await updateEmailAccount(id, { importMonths: months });");
  });
});

describe("the two request bodies", () => {
  const capture = () => {
    const sent: Array<{ url: string; method?: string; body: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        sent.push({ url, method: init?.method, body: JSON.parse(String(init?.body)) });
        return new Response(JSON.stringify({ id: "a-1", provider: "imap" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }),
    );
    return sent;
  };

  it("the create sends import_months, 0 included", async () => {
    const sent = capture();
    await createEmailAccount({ provider: "imap", emailAddress: "a@example.test", credentials: {}, importMonths: 0 });
    await createEmailAccount({ provider: "imap", emailAddress: "a@example.test", credentials: {} });
    expect(sent[0].body.import_months).toBe(0);
    expect(sent[1].body).not.toHaveProperty("import_months");
  });

  it("Import older mail sends import_months alone in a PATCH", async () => {
    const sent = capture();
    await updateEmailAccount("a-1", { importMonths: 6 });
    expect(sent[0].method).toBe("PATCH");
    expect(sent[0].url).toContain("/email/accounts/a-1");
    expect(sent[0].body).toEqual({ import_months: 6 });
  });
});
