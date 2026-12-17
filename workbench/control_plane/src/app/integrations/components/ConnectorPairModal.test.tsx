// LNK-4 (task 3661): the screens of "Connect a computer", drawn to a string.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { approveFailure, companiesNote, connectTitle, defaultForm, lookupFailure, programName, replaceWarning, successLine, type Lookup } from "../lib/connectorPairing";
import { CONNECTOR_NOTICE_PARAGRAPHS } from "../lib/connectorNotice";
import { ApproveStep, CodeStep, DoneStep } from "./ConnectorPairModal";
import { DOWNLOAD_LABEL, DOWNLOAD_MACOS_LABEL } from "./ConnectorDownloadButton";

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
    form: { ...defaultForm("dana@acme.in", "OFFICE-PC", "on"), name: "tally-office-pc" },
    access: "on" as const,
    clash: { kind: "none" } as const,
    nowMs: Date.parse("2026-12-02T10:05:00Z"),
    noticeStale: false,
    ended: false,
    rowsUnknown: false,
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

describe("the Download button (LNK-5)", () => {
  const code = (extra: Record<string, unknown>) =>
    renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, onCode: noop, onLookup: noop, onCancel: noop, ...extra }),
    );
  it("shows no Download button while the signal is off", () => {
    expect(code({})).not.toContain("Download");
    expect(code({ downloadHref: null })).not.toContain("Download");
  });
  it("shows a link to the address when the signal gives one", () => {
    const html = code({ downloadHref: "https://link.example.test/connectors/download/installer" });
    // CONN-10b: one action has one label, the same in the app bar and in the guide.
    expect(html).toContain(DOWNLOAD_LABEL);
    expect(html).toContain('href="https://link.example.test/connectors/download/installer"');
  });
  it("shows a second button for macOS beside the Windows one (CONN-11f)", () => {
    const html = code({ downloadHref: "https://link.example.test/connectors/download/installer", downloadMacos: true });
    expect(html).toContain(DOWNLOAD_MACOS_LABEL);
    expect(DOWNLOAD_MACOS_LABEL).toBe("Download for macOS");
    expect(html).toContain('href="https://link.example.test/connectors/download/installer-macos"');
    expect(html.indexOf(DOWNLOAD_LABEL)).toBeLessThan(html.indexOf(DOWNLOAD_MACOS_LABEL));
  });
  it("shows no macOS button while the second signal is off", () => {
    const html = code({ downloadHref: "https://link.example.test/connectors/download/installer", downloadMacos: false });
    expect(html).toContain(DOWNLOAD_LABEL);
    expect(html).not.toContain("macOS");
    expect(code({ downloadHref: "https://link.example.test/connectors/download/installer" })).not.toContain("macOS");
  });
  it("shows no macOS button while the signal is off", () => {
    expect(code({})).not.toContain("macOS");
    expect(code({ downloadMacos: true })).not.toContain("macOS");
  });
  it("takes the signal from the page, so the box never appears after the dialog opens", () => {
    const src = readFileSync(join(__dirname, "ConnectorPairModal.tsx"), "utf-8");
    expect(src).not.toMatch(/getLinkDownloadFlag/);
    expect(src).toMatch(/download\?: boolean/);
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(page).toMatch(/useCachedResource\([^)]*getLinkDownloadFlag/);
    expect(page).toMatch(/<ConnectorPairModal[\s\S]*?download=\{/);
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
    const html = approve({ access: "off", form: { ...defaultForm("d@a.in", "PC", "off"), name: "tally-pc" } });
    expect(html).not.toContain("Only these people");
    expect(html).toContain("Everyone");
    expect(html).not.toMatch(/can limit this connector after/i);
  });
  it("offers Admins only and Everyone for an admin without the access permission", () => {
    const html = approve({ access: "no_manage", form: { ...defaultForm("d@a.in", "PC", "no_manage"), name: "tally-pc" } });
    expect(html).not.toContain("Only these people");
    expect(html).toContain("Admins only");
    expect(html).toContain("admin:access:manage");
  });
  it("shows the notice and a required checkbox, and disables Approve until it is ticked", () => {
    const html = approve();
    expect(html).toContain("stays on the customer");
    expect(html).toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
    const ticked = approve({ form: { ...defaultForm("d@a.in", "OFFICE-PC", "on"), name: "tally-pc", accepted: true } });
    expect(ticked).not.toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
  });
  it("shows the refusal of the server", () => {
    expect(approve({ error: "That name is taken." })).toContain("That name is taken.");
  });
});

describe("the replace confirm, the countdown and the stale notice", () => {
  it("shows the replace warning and a tick for a link row of the same name", () => {
    const html = approve({ clash: { kind: "link", machine: "OLD-PC" }, lookup: { ...LOOKUP, machine: "NEW-PC" } });
    expect(html).toContain("Replace OLD-PC with NEW-PC?");
    expect(html).toContain(`The ${programName()} on OLD-PC stops until you connect it again.`);
    expect(html).toContain(`I understand the ${programName()} there stops`);
  });
  it("shows a stop line for a URL row of the same name", () => {
    expect(approve({ clash: { kind: "url" } })).toContain("A connection with this name exists. Use another name.");
  });
  it("shows the time left", () => {
    expect(approve()).toContain("Code ends in 5:00");
  });
  it("says the code ended, disables Approve, and keeps the typed name", () => {
    const html = approve({ nowMs: Date.parse("2026-12-02T10:11:00Z") });
    expect(html).toContain("The code ended. Ask for a new code.");
    expect(html).toContain('value="tally-office-pc"');
    expect(html).toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
  });
  it("says that the connection list could not be read, and disables Approve", () => {
    const html = approve({ rowsUnknown: true });
    expect(html).toContain("Could not read the connections. Try again.");
    expect(html).toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
  });
  it("tells the admin to reload when the notice text is stale", () => {
    const html = approve({ noticeStale: true });
    expect(html).toMatch(/reload the page/i);
    expect(html).toMatch(/<button disabled=""[^>]*>Approve<\/button>/);
  });
});

describe("the access read", () => {
  it("blocks the code form with a Retry when the read failed", () => {
    const html = renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, blocked: "Could not read who can use integrations.", onRetry: noop, onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(html).toContain("Could not read who can use integrations.");
    expect(html).toContain("Try again");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Look up<\/button>/);
  });
});

describe("the layout of the approval step", () => {
  const html = approve();
  const at = (needle: string) => html.indexOf(needle);
  it("has a scroll body and a pinned footer, in that order", () => {
    expect(at("data-step-body")).toBeGreaterThan(-1);
    expect(at("data-step-footer")).toBeGreaterThan(at("data-step-body"));
    const body = html.slice(html.lastIndexOf("<div", at("data-step-body")), at("data-step-body") + 200);
    expect(body).toContain("overflow-y-auto");
    expect(body).toContain("min-h-0");
  });
  it("keeps the notice and its tick inside the scroll body", () => {
    expect(at("Data notice")).toBeGreaterThan(at("data-step-body"));
    expect(at("Data notice")).toBeLessThan(at("data-step-footer"));
    expect(at("I have read this notice")).toBeLessThan(at("data-step-footer"));
  });
  it("keeps Back, Approve and the error line outside the scroll body", () => {
    const err = approve({ error: "That name is taken." });
    const footer = err.indexOf("data-step-footer");
    expect(err.indexOf("That name is taken.")).toBeGreaterThan(footer);
    expect(err.indexOf(">Approve<")).toBeGreaterThan(footer);
    expect(err.indexOf(">Back<")).toBeGreaterThan(footer);
  });
  it("uses the same shell for the code step and the done step", () => {
    const code = renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(code).toContain("data-step-footer");
    const done = renderToStaticMarkup(createElement(DoneStep, { machine: "PC", onClose: noop }));
    expect(done).toContain("data-step-footer");
  });
});

describe("the words and the marker of the notice", () => {
  it("says the picker is above the notice", () => {
    const html = approve();
    expect(html).toContain("members that you choose above");
    expect(html).not.toContain("choose below");
  });
  it("marks the text as a draft beside the heading", () => {
    expect(approve()).toContain("Draft text, not final yet");
  });
});

describe("the link state line of a list row", () => {
  it("wraps and is not cut with an ellipsis", () => {
    const src = readFileSync(join(__dirname, "ConnectionList.tsx"), "utf-8");
    const at = src.indexOf("data-link-state");
    const tag = src.slice(src.lastIndexOf("<span", at), at);
    expect(tag).not.toContain("truncate");
    expect(tag).toContain("break-words");
  });
});

describe("the done step", () => {
  it("says who waits for the customer", () => {
    const html = renderToStaticMarkup(createElement(DoneStep, { machine: "OFFICE-PC", onClose: noop }));
    expect(html).toContain("Waiting for OFFICE-PC. Confirm the connection on that computer.");
  });
});

describe("the approval step of the Business Central kind (BC-OP-4a)", () => {
  const BC: Lookup = { ...LOOKUP, kind: "business-central", machine: "BC-PC", tally_release: "6.6.3" };
  const bcForm = { ...defaultForm("dana@acme.in", "BC-PC", "on", "business-central") };
  it("names the kind in words under a member label, and shows no Tally release", () => {
    const html = approve({ lookup: BC, form: bcForm });
    expect(html).toContain("Business Central (on-premises)");
    expect(html).toContain("Connects to");
    expect(html).not.toContain(">Kind<");
    expect(html).not.toContain("Tally release");
    expect(html).not.toContain("6.6.3");
  });
  it("suggests a bc- name and the Business Central placeholders", () => {
    expect(bcForm.name).toBe("bc-bc-pc");
    const html = approve({ lookup: BC, form: { ...bcForm, name: "", label: "" } });
    expect(html).toContain('placeholder="bc-office"');
    expect(html).toContain('placeholder="Office BC"');
  });
  it("keeps the Tally words for the Tally kind", () => {
    const html = approve({ form: { ...defaultForm("dana@acme.in", "OFFICE-PC", "on"), name: "", label: "" } });
    expect(html).toContain('placeholder="tally-office"');
    expect(html).toContain('placeholder="Office Tally"');
    expect(html).not.toContain("Business Central");
  });
});

describe("the stamp of the old pairing (LCJ-1c)", () => {
  const src = readFileSync(join(__dirname, "ConnectorPairModal.tsx"), "utf-8");
  it("notes the stamp of the row of the name before the approval, and keeps no client clock", () => {
    const note = src.indexOf("acceptedStampOf(rows, form.name)");
    const post = src.indexOf("await approvePairing(");
    expect(note).toBeGreaterThan(-1);
    expect(note).toBeLessThan(post);
    expect(src).not.toMatch(/approvedAtMs/);
    expect(src).toMatch(/approved\.name === form\.name \? prior : null/);
  });
});

// LCJ-2 (task 5679): plain words. No member-visible text of the dialog says one
// of these words. The Tally step of the guide may say "port" (ConnectGuideModal).
const BANNED = /local connector|\bpair(?:s|ed|ing)?\b|registry name|\bMCP\b|\bports?\b|\blinks?\b/i;
const textOf = (html: string) => html.replace(/<[^>]*>/g, " ").replace(/&[a-z]+;/g, "'");

describe("plain words in the dialog (LCJ-2)", () => {
  it("shows no banned word on the approval step, in any state", () => {
    const states = [
      approve(),
      approve({ lookup: { ...LOOKUP, domain_matches: false } }),
      approve({ clash: { kind: "link", machine: "OFFICE-PC" } as never, form: { ...defaultForm("d@acme.in", "OFFICE-PC", "on"), name: "tally-x" } }),
      approve({ clash: { kind: "url" } as never }),
      approve({ access: "no_manage" as never }),
    ];
    for (const html of states) expect(textOf(html)).not.toMatch(BANNED);
  });
  it("shows no banned word on the code step or the done step", () => {
    const code = renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, downloadHref: "https://x.test/i", onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(textOf(code)).not.toMatch(BANNED);
    expect(textOf(renderToStaticMarkup(createElement(DoneStep, { machine: "OFFICE-PC", onClose: noop })))).not.toMatch(BANNED);
  });
  it("names the kind and the computer in the title of the approval step", () => {
    expect(connectTitle("tally", "OFFICE-PC")).toBe("Connect Tally from OFFICE-PC");
    expect(connectTitle("business-central", "BC-SRV")).toBe("Connect Business Central from BC-SRV");
    expect(connectTitle(null, "")).toBe("Connect a computer");
    expect(connectTitle("", "OFFICE-PC")).toBe("Connect a computer");
  });
  it("keeps the banned words out of the default title, the menu entry and the refusals", () => {
    const src = readFileSync(join(__dirname, "ConnectorPairModal.tsx"), "utf-8");
    const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");
    expect(src).toContain('title = "Connect a computer"');
    expect(src).toMatch(/connectTitle\(lookup\.kind, lookup\.machine\)/);
    expect(page).toContain('label: "Connect a computer"');
    for (const f of [off(), notice()]) expect(f).not.toMatch(BANNED);
  });
});

function off() {
  return lookupFailure(404, null, null).text;
}
function notice() {
  return approveFailure(409, { code: "notice_changed" }, null, "everyone").text;
}

// LCJ-2c (task 5869): the words of every link screen. The program has one name,
// `programName()`. No screen says "the program", "the connector" or "the
// machine" in lower case. The notice paragraphs are DRAFT text that waits on the
// owner's wording (LNK-Q2), so this fence leaves them out.
const SOFT = /\b[Pp]rogram\b|\bconnector\b|\b[Mm]achine\b|\bcustomer's\b|waits on the owner/;
describe("plain words on the link screens (LCJ-2c)", () => {
  it("names the program with one brand name", () => {
    expect(programName()).toMatch(/ Connector$/);
  });
  it("keeps the soft words off the approval step, in any state", () => {
    const states = [
      approve(),
      approve({ lookup: { ...LOOKUP, domain_matches: false } }),
      approve({ clash: { kind: "link", machine: "OFFICE-PC" } as never, form: { ...defaultForm("d@acme.in", "OFFICE-PC", "on"), name: "tally-x" } }),
      approve({ clash: { kind: "url" } as never }),
      approve({ access: "no_manage" as never }),
    ];
    for (const html of states) {
      const text = textOf(html).replace(/&#x27;/g, "'");
      // The notice paragraphs are draft text. Cut them out before the check.
      const withoutNotice = CONNECTOR_NOTICE_PARAGRAPHS.reduce((t, p) => t.split(textOf(p)).join(" "), text);
      expect(withoutNotice).not.toMatch(SOFT);
    }
  });
  it("keeps the soft words off the code step and the done step", () => {
    const code = renderToStaticMarkup(
      createElement(CodeStep, { code: "", error: null, busy: false, downloadHref: "https://x.test/i", onCode: noop, onLookup: noop, onCancel: noop }),
    );
    expect(textOf(code)).not.toMatch(SOFT);
    expect(textOf(code)).toContain(`Code from the ${programName()}`);
    expect(textOf(renderToStaticMarkup(createElement(DoneStep, { machine: "OFFICE-PC", onClose: noop })))).not.toMatch(SOFT);
  });
  it("keeps the soft words out of every refusal, the replace warning and the success line", () => {
    const texts = [
      ...[0, 400, 403, 404, 409, 410, 422, 429, 500, 503].map((s) => lookupFailure(s, null, null).text),
      ...["notice_changed", "name_taken", "other_domain"].map((c) => approveFailure(409, { code: c } as never, null, "everyone").text),
      approveFailure(500, null, null, "everyone").text,
      replaceWarning({ kind: "link", machine: "OFFICE-PC" }, "tally-x", "NEW-PC"),
      successLine("OFFICE-PC"),
      companiesNote(),
    ];
    for (const t of texts) expect(t).not.toMatch(SOFT);
  });
});
