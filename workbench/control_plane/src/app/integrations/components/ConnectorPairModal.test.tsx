// LNK-4 (task 3661): the screens of "Pair a local connector", drawn to a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { defaultForm, type Lookup } from "../lib/connectorPairing";
import { ApproveStep, CodeStep, DoneStep } from "./ConnectorPairModal";

const noop = () => undefined;
const LOOKUP: Lookup = {
  kind: "tally",
  machine: "OFFICE-PC",
  version: "0.1.0",
  domain: "acme.in",
  domain_matches: true,
  org_domain: "acme.in",
  source_addr: "203.0.113.9",
  started_at: "2026-12-02T10:00:00+00:00",
  expires_at: "2026-12-02T10:10:00+00:00",
};
const list = { options: [], loading: false, error: null, onRetry: noop };

function approve(over: Partial<Parameters<typeof ApproveStep>[0]> = {}) {
  const props = {
    lookup: LOOKUP,
    form: { ...defaultForm("dana@acme.in", "OFFICE-PC", true), name: "tally-office-pc" },
    accessOn: true,
    teams: list,
    members: { ...list, options: [{ value: "dana@acme.in", label: "Dana", hint: "dana@acme.in" }] },
    query: "",
    error: null,
    busy: false,
    onForm: noop,
    onQuery: noop,
    onApprove: noop,
    onBack: noop,
    ...over,
  };
  return renderToStaticMarkup(createElement(ApproveStep, props));
}

describe("the code step", () => {
  it("has one code field and a Look up button", () => {
    const html = renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(html).toContain("XXXX-XXXX");
    expect(html).toContain("Look up");
  });
  it("shows the error words", () => {
    const html = renderToStaticMarkup(
      createElement(CodeStep, { code: "ABCD", error: "Check the code.", busy: false, onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(html).toContain("Check the code.");
  });
});

describe("the approval step", () => {
  it("shows what the program sent", () => {
    const html = approve();
    for (const t of ["OFFICE-PC", "tally", "0.1.0", "acme.in", "203.0.113.9"]) expect(html).toContain(t);
  });
  it("draws no tally release or company line when the answer has none", () => {
    const html = approve();
    expect(html).not.toContain("Tally release");
    expect(html).not.toContain("Companies");
  });
  it("draws them when the answer has them", () => {
    const html = approve({ lookup: { ...LOOKUP, tally_release: "6.6.3", companies: ["Acme Ltd"] } });
    expect(html).toContain("6.6.3");
    expect(html).toContain("Acme Ltd");
  });
  it("shows no domain warning when the domain matches", () => {
    expect(approve()).not.toContain("beta.in");
  });
  it("warns, and asks a second confirm, when the domain differs", () => {
    const html = approve({ lookup: { ...LOOKUP, domain_matches: false, org_domain: "beta.in" } });
    expect(html).toContain("beta.in");
    expect(html).toContain("I know this company");
  });
  it("lists Only these people before Everyone", () => {
    const html = approve();
    expect(html.indexOf("Only these people")).toBeGreaterThan(-1);
    expect(html.indexOf("Only these people")).toBeLessThan(html.indexOf("Everyone"));
  });
  it("offers only Everyone when the access rules are off", () => {
    const html = approve({ accessOn: false, form: { ...defaultForm("d@a.in", "PC", false), name: "tally-pc" } });
    expect(html).not.toContain("Only these people");
    expect(html).toContain("Everyone");
  });
  it("shows the notice and a required checkbox, and disables Approve until it is ticked", () => {
    const html = approve();
    expect(html).toContain("stays on the customer");
    expect(html).toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
    const ticked = approve({ form: { ...defaultForm("d@a.in", "OFFICE-PC", true), name: "tally-pc", accepted: true } });
    expect(ticked).not.toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
  });
  it("shows the refusal of the server", () => {
    expect(approve({ error: "That name is taken." })).toContain("That name is taken.");
  });
});

describe("the done step", () => {
  it("says who waits for the customer", () => {
    const html = renderToStaticMarkup(createElement(DoneStep, { machine: "OFFICE-PC", onClose: noop }));
    expect(html).toContain("Waiting for OFFICE-PC. The customer confirms there.");
  });
});
