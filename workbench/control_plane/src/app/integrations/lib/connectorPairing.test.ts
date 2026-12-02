// LNK-4 (task 3661): the pure rules of the "Pair a local connector" form.
// Spec: integrations_console.md §3.8.4, §3.8.8 and §3.9 (d).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  CONNECTOR_NOTICE_PARAGRAPHS,
  CONNECTOR_NOTICE_VERSION,
} from "./connectorNotice";
import {
  accessChoices,
  approveBlock,
  approveBody,
  approveFailure,
  defaultForm,
  formatCode,
  lookupFailure,
  nameProblem,
  normaliseCode,
  parseLookup,
  successLine,
  suggestName,
  type Lookup,
} from "./connectorPairing";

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

describe("the user code", () => {
  it("ignores case, spaces and dashes", () => {
    expect(normaliseCode("abcd-2345")).toBe("ABCD-2345");
    expect(normaliseCode(" abcd 2345 ")).toBe("ABCD-2345");
    expect(normaliseCode("ABCD2345")).toBe("ABCD-2345");
  });
  it("reads O as 0 and I or L as 1, as the server does", () => {
    expect(normaliseCode("OILA-2345")).toBe("011A-2345");
  });
  it("refuses a short code, a U and a symbol", () => {
    expect(normaliseCode("ABC")).toBeNull();
    expect(normaliseCode("ABCU-2345")).toBeNull();
    expect(normaliseCode("ABC!-2345")).toBeNull();
    expect(normaliseCode("")).toBeNull();
  });
  it("shows the dash while the admin types", () => {
    expect(formatCode("abcd23")).toBe("ABCD-23");
    expect(formatCode("abcd")).toBe("ABCD");
  });
});

describe("the answers of the lookup", () => {
  it("maps 404 to a hidden entry", () => {
    expect(lookupFailure(404, null, null).kind).toBe("off");
  });
  it("maps the two 422 codes", () => {
    expect(lookupFailure(422, "wrong_code", null).kind).toBe("wrong");
    expect(lookupFailure(422, "wrong_code", null).text).toMatch(/check the code/i);
    expect(lookupFailure(422, "malformed_code", null).kind).toBe("malformed");
  });
  it("maps 429 and names the wait from Retry-After", () => {
    const a = lookupFailure(429, "locked", 120);
    expect(a.kind).toBe("paused");
    expect(a.text).toContain("2 minutes");
  });
  it("maps 429 with no Retry-After", () => {
    expect(lookupFailure(429, "locked", null).text).toMatch(/try again later/i);
  });
  it("maps 503 busy", () => {
    expect(lookupFailure(503, "busy", null).kind).toBe("busy");
  });
  it("parses the lookup and drops a bad shape", () => {
    expect(parseLookup(LOOKUP)).toEqual(LOOKUP);
    expect(parseLookup({ machine: 3 })).toBeNull();
    expect(parseLookup(null)).toBeNull();
  });
  it("keeps the tally release and companies only when the answer has them", () => {
    expect(parseLookup(LOOKUP)?.tally_release).toBeUndefined();
    const more = parseLookup({ ...LOOKUP, tally_release: "6.6.3", companies: ["Acme Ltd"] });
    expect(more?.tally_release).toBe("6.6.3");
    expect(more?.companies).toEqual(["Acme Ltd"]);
  });
});

describe("the name", () => {
  it("follows the server name rule", () => {
    expect(nameProblem("tally-office")).toBeNull();
    expect(nameProblem("Tally")).not.toBeNull();
    expect(nameProblem("a")).not.toBeNull();
    expect(nameProblem("-ab")).not.toBeNull();
    expect(nameProblem("")).not.toBeNull();
  });
  it("suggests a valid name from the machine", () => {
    expect(nameProblem(suggestName("OFFICE-PC"))).toBeNull();
    expect(suggestName("OFFICE-PC")).toBe("tally-office-pc");
    expect(nameProblem(suggestName("!!"))).toBeNull();
  });
});

describe("who may use it", () => {
  it("offers Only these people first when the access rules are on", () => {
    const c = accessChoices(true);
    expect(c[0].value).toBe("chosen");
    expect(c[0].label).toBe("Only these people");
    expect(c.map((x) => x.value)).toEqual(["chosen", "admins", "everyone"]);
  });
  it("offers only Everyone in an org off INTEGRATION_ACCESS_ORGS (§3.9 d)", () => {
    expect(accessChoices(false).map((x) => x.value)).toEqual(["everyone"]);
  });
  it("starts with Only these people and the approving admin chosen", () => {
    const f = defaultForm("Dana@Acme.in", "OFFICE-PC", true);
    expect(f.mode).toBe("chosen");
    expect(f.people).toEqual(["dana@acme.in"]);
    expect(f.accepted).toBe(false);
    expect(f.confirmOther).toBe(false);
  });
  it("starts with Everyone when the rules are off", () => {
    expect(defaultForm("d@a.in", "PC", false).mode).toBe("everyone");
  });
});

describe("the approve gate", () => {
  const ready = () => ({ ...defaultForm("d@a.in", "PC", true), name: "tally-pc", accepted: true });
  it("is disabled until the notice is accepted", () => {
    expect(approveBlock({ ...ready(), accepted: false }, LOOKUP, true)).toBe("notice");
    expect(approveBlock(ready(), LOOKUP, true)).toBeNull();
  });
  it("needs a second confirm when the domain differs", () => {
    const other = { ...LOOKUP, domain_matches: false, org_domain: "beta.in" };
    expect(approveBlock(ready(), other, true)).toBe("other_domain");
    expect(approveBlock({ ...ready(), confirmOther: true }, other, true)).toBeNull();
  });
  it("needs a valid name", () => {
    expect(approveBlock({ ...ready(), name: "Bad Name" }, LOOKUP, true)).toBe("name");
  });
  it("needs at least one person for Only these people", () => {
    expect(approveBlock({ ...ready(), people: [], groups: [] }, LOOKUP, true)).toBe("nobody");
  });
});

describe("the approve payload", () => {
  it("sends the code, the name, the access, the notice version and the second confirm", () => {
    const form = {
      ...defaultForm("d@a.in", "PC", true),
      name: "tally-pc",
      label: " Office Tally ",
      accepted: true,
      groups: ["finance"],
    };
    expect(approveBody("abcd-2345", form)).toEqual({
      user_code: "ABCD-2345",
      name: "tally-pc",
      label: "Office Tally",
      access: { mode: "chosen", people: ["d@a.in"], groups: ["finance"] },
      notice_version: CONNECTOR_NOTICE_VERSION,
      confirm_other_domain: false,
    });
  });
  it("sends no names for Everyone and no empty label", () => {
    const form = { ...defaultForm("d@a.in", "PC", false), name: "tally-pc", accepted: true };
    const b = approveBody("ABCD2345", form, "lnk-q2-v2");
    expect(b.access).toEqual({ mode: "everyone", people: [], groups: [] });
    expect(b).not.toHaveProperty("label");
    expect(b.notice_version).toBe("lnk-q2-v2");
  });
});

describe("the answers of the approve", () => {
  it("409 notice_changed gives the new version", () => {
    const a = approveFailure(409, { code: "notice_changed", notice_version: "v9" }, null);
    expect(a.kind).toBe("notice_changed");
    expect(a.noticeVersion).toBe("v9");
  });
  it("409 name_taken and domain_mismatch", () => {
    expect(approveFailure(409, { code: "name_taken" }, null).kind).toBe("name_taken");
    const d = approveFailure(409, { code: "domain_mismatch", org_domain: "beta.in" }, null);
    expect(d.kind).toBe("domain_mismatch");
    expect(d.text).toContain("beta.in");
  });
  it("422 bad_name", () => {
    expect(approveFailure(422, { code: "bad_name" }, null).kind).toBe("bad_name");
  });
  it("403 access_manage_needed names the permission and who can open it", () => {
    const a = approveFailure(403, { code: "access_manage_needed", permission: "admin:access:manage" }, null);
    expect(a.kind).toBe("access_manage_needed");
    expect(a.text).toContain("admin:access:manage");
    expect(a.text).toMatch(/admin who holds it/i);
  });
  it("429, 503 and the wrong code reuse the lookup words", () => {
    expect(approveFailure(429, { code: "locked" }, 60).kind).toBe("paused");
    expect(approveFailure(503, { code: "busy" }, null).kind).toBe("busy");
    expect(approveFailure(422, { code: "wrong_code" }, null).kind).toBe("wrong");
  });
  it("names the machine on success", () => {
    expect(successLine("OFFICE-PC")).toBe("Waiting for OFFICE-PC. The customer confirms there.");
  });
});

describe("the data notice", () => {
  it("is one slot, marked as a draft in its file", () => {
    const src = readFileSync(join(__dirname, "connectorNotice.ts"), "utf-8");
    expect(src).toMatch(/DRAFT/);
    expect(src).toMatch(/LNK-Q2/);
    expect(CONNECTOR_NOTICE_PARAGRAPHS.length).toBeGreaterThan(0);
  });
  it("sends the version that the server holds", () => {
    const py = readFileSync(
      join(__dirname, "../../../../../../packages/acb_auth/acb_auth/connector_pairing.py"),
      "utf-8",
    );
    const m = py.match(/DATA_NOTICE_VERSION\s*=\s*"([^"]+)"/);
    expect(m?.[1]).toBe(CONNECTOR_NOTICE_VERSION);
  });
});
