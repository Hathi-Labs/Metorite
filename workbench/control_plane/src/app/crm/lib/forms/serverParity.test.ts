// The editor must name only what the S2 server knows (task 4942). The test
// reads the Python source, so a rename on either side fails here.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { CONTACT_PATTERN, createFormsStub, seedForms, WORDING } from "./__fixtures__/formsStub";
import { BUTTON_MAX, cleanDesign, CORNERS, HEADLINE_MAX, INTRO_MAX, LOOKS, PICTURE_ALT_MAX } from "./design";
import { COMMON_FIELDS, commonField, SOURCE_TAG_PATTERN } from "./editorState";
import { FORM_ERROR_WORDS, PRIVACY_CODE } from "./formsErrors";
import * as landing from "./landing";
import { BODY_MAX, footerOf, MERGE_FIELDS, SUBJECT_MAX } from "./mailModel";

const gateway = (name: string) =>
  readFileSync(new URL(`../../../../../../../apps/services/gateway/gateway/routes/crm/${name}`, import.meta.url), "utf-8");

const keysOf = (constant: string) => {
  const body = new RegExp(`^${constant}[^\\n]*= \\(\\n([\\s\\S]*?)^\\)`, "m").exec(gateway("form_targets.py"));
  return [...(body?.[1] ?? "").matchAll(/^ {4}\("([a-z_.]+)"/gm)].map((m) => m[1]);
};

describe("the editor and the S2 server", () => {
  it.each([["lead", "LEAD_COLUMNS"], ["deal", "DEAL_COLUMNS"]])("each ready %s field maps to a server column", (target, constant) => {
    const keys = keysOf(constant);
    expect(keys.length).toBeGreaterThan(5);
    for (const { id } of COMMON_FIELDS) {
      const mapped = commonField(id, target, []).maps_to;
      if (mapped) expect(keys, id).toContain(mapped.field_key);
    }
  });
  it("takes the same source tags", () => {
    const rule = /^TAG_RE = re\.compile\(r"\\A(.*)\\Z"\)$/m.exec(gateway("forms.py"));
    expect(`^${rule?.[1]}$`).toBe(SOURCE_TAG_PATTERN.source);
  });
});

describe("the look and the server (WF-1a)", () => {
  const source = gateway("form_design.py");
  it("offers the looks and the corners of the server, and no other", () => {
    const list = (name: string) => {
      const body = new RegExp(`^${name}: tuple\\[str, \\.\\.\\.\\] = \\((.*)\\)$`, "m").exec(source)?.[1] ?? "";
      return [...body.matchAll(/"([a-z]+)"/g)].map((m) => m[1]);
    };
    expect(LOOKS.map((l) => l.id)).toEqual(list("LOOKS"));
    expect(CORNERS.map((c) => c.id)).toEqual(["auto", ...list("CORNERS")]);
  });
  it("sends the keys of the server, with its limits", () => {
    const body = /^class FormDesign[\s\S]*?\n\n {4}@field_validator/m.exec(source)?.[0] ?? "";
    const keys = [...body.matchAll(/^ {4}([a-z_]+): .* = /gm)].map((m) => m[1]);
    const every = cleanDesign({
      headline: "a", intro: "a", button: "a", look: "bold", columns: 2, corners: "soft", color: "#", background: "clear", logo: true,
      layout: "line", picture: "x", picture_alt: "a",
    });
    expect(Object.keys(every)).toEqual(keys);
    const limit = (name: string) => Number(new RegExp(`^${name} = (\\d+)$`, "m").exec(source)?.[1]);
    expect([HEADLINE_MAX, INTRO_MAX, BUTTON_MAX, PICTURE_ALT_MAX]).toEqual(["HEADLINE_MAX", "INTRO_MAX", "BUTTON_MAX", "PICTURE_ALT_MAX"].map(limit));
  });
});

describe("the landing page and the server (WF-4)", () => {
  const source = gateway("form_landing.py");
  const limit = (name: string) => Number(new RegExp(`^${name} = (\\d+)$`, "m").exec(source)?.[1]);
  it("holds each limit equal to form_landing.py", () => {
    const pairs: [string, number][] = [
      ["PARTS_MAX", landing.PARTS_MAX], ["TITLE_MAX", landing.TITLE_MAX], ["POINT_MAX", landing.POINT_MAX],
      ["POINT_TEXT_MAX", landing.POINT_TEXT_MAX], ["TEXT_MAX", landing.TEXT_MAX], ["QUOTE_MAX", landing.QUOTE_MAX],
      ["NAME_MAX", landing.NAME_MAX], ["QUESTION_MAX", landing.QUESTION_MAX], ["ANSWER_MAX", landing.ANSWER_MAX],
      ["POINTS_MIN", landing.POINTS_MIN], ["POINTS_MAX", landing.POINTS_MAX], ["QUESTIONS_MAX", landing.QUESTIONS_MAX], ["LANDING_MAX", landing.LANDING_MAX],
      ["ALT_MAX", landing.ALT_MAX], ["CAPTION_MAX", landing.CAPTION_MAX], ["PICTURES_MAX", landing.PICTURES_MAX],
    ];
    for (const [name, here] of pairs) expect(here, name).toBe(limit(name));
    const upload = /^UPLOAD_MAX = (\d+) \* 1024 \* 1024$/m.exec(gateway("form_pictures.py"))?.[1];
    expect(landing.PICTURE_BYTES).toBe(Number(upload) * 1024 * 1024);
  });
  it("offers the kinds of the server", () => {
    const body = /^KINDS: tuple\[str, \.\.\.\] = \((.*)\)$/m.exec(source)?.[1] ?? "";
    expect([...body.matchAll(/"([a-z]+)"/g)].map((m) => m[1])).toEqual([...landing.KINDS]);
  });
});

/** Each refusal code that the member routes raise, read from `forms.py`. */
const serverCodes = () => {
  const source = gateway("forms.py");
  const found = [
    ...source.matchAll(/\b_(?:refused|conflict)\(\s*"([a-z_]+)"/g),
    ...source.matchAll(/"code": "([a-z_]+)"/g),
  ].map((m) => m[1]);
  return [...new Set(found)].sort();
};

describe("the refusals and the consent wording of the server (task 5201)", () => {
  it("has plain words for each refusal code of the member routes", () => {
    const codes = serverCodes();
    expect(codes).toContain(PRIVACY_CODE);
    expect(codes.length).toBeGreaterThan(15);
    expect(codes.filter((c) => !FORM_ERROR_WORDS[c])).toEqual([]);
  });
  it("stubs the same wording and the same email rule", () => {
    const source = gateway("form_consent.py");
    // Python joins adjacent string parts. Join them the same way.
    const text = (key: string) => {
      const body = new RegExp(`${key}=\\(?((?:\\s*"[^"\\n]*")+)`).exec(source)?.[1] ?? "";
      return [...body.matchAll(/"([^"\n]*)"/g)].map((m) => m[1]).join("");
    };
    for (const key of ["version", "notice", "box", "note"] as const) expect(text(key), key).toBe(WORDING[key]);
    const email = /^EMAIL_RE = re\.compile\(r"\\A(.*)\\Z"\)$/m.exec(source);
    expect(`^${email?.[1]}$`).toBe(CONTACT_PATTERN.source);
  });
  it("sends consent_wording with the keys of `wording_out`", () => {
    const body = /def wording_out\([\s\S]*?return \{([\s\S]*?)\n {4}\}/.exec(gateway("form_consent.py"))?.[1] ?? "";
    const keys = [...body.matchAll(/"([a-z]+)":/g)].map((m) => m[1]);
    const stub = createFormsStub({ forms: seedForms() });
    const sent = JSON.parse(stub.handle("GET", "/api/crm/forms/form-live").body) as { consent_wording: object };
    expect(Object.keys(sent.consent_wording)).toEqual(keys);
  });
  it("refuses publish, resume and a live save with no contact, as the server does", () => {
    const stub = createFormsStub();
    const code = (method: string, path: string, body?: unknown) =>
      (JSON.parse(stub.handle(method, path, body).body) as { detail?: { code?: string } }).detail?.code;
    expect(code("POST", "/api/crm/forms/form-paused/publish")).toBe(PRIVACY_CODE);
    const live = stub.forms.find((f) => f.id === "form-live")!;
    expect(code("PATCH", "/api/crm/forms/form-live", { ...live, privacy_contact: null })).toBe(PRIVACY_CODE);
    expect(code("PATCH", "/api/crm/forms/form-live", { ...live, privacy_contact: "nobody" })).toBe(PRIVACY_CODE);
  });
});

describe("the thank-you mail card and the S13b server (task 5351)", () => {
  const mailSource = () => gateway("form_mail.py");
  it("holds the same limits and merge fields", () => {
    const source = mailSource();
    expect(Number(/^SUBJECT_MAX = (\d+)/m.exec(source)?.[1])).toBe(SUBJECT_MAX);
    expect(Number(/^BODY_MAX = (\d+)/m.exec(source)?.[1])).toBe(BODY_MAX);
    const fields = /^MERGE_FIELDS: tuple\[str, \.\.\.\] = \(([^)]*)\)/m.exec(source)?.[1] ?? "";
    expect([...fields.matchAll(/"([^"]+)"/g)].map((m) => m[1])).toEqual([...MERGE_FIELDS]);
  });
  it("previews the footer that `render_mail` adds", () => {
    const body = /footer = \(([\s\S]*?)\)\n/.exec(mailSource())?.[1] ?? "";
    const parts = [...body.matchAll(/f?"((?:[^"\\]|\\.)*)"/g)].map((m) => m[1]);
    const python = parts.join("").replace(/\\n/g, "\n").replace(/\{org\}/g, "ORG").replace(/\{optout_url\}/g, "LINK");
    expect(footerOf("ORG", "LINK")).toBe(python);
  });
  it("sends the keys of `ConfirmationMailIn` and no approval key", () => {
    const keys = /INPUT_KEYS: tuple\[str, \.\.\.\] = \(([^)]*)\)/.exec(mailSource())?.[1] ?? "";
    expect([...keys.matchAll(/"([a-z_]+)"/g)].map((m) => m[1])).toEqual(["enabled", "subject", "body", "mailbox_account_id"]);
  });
  it("has plain words for the three mail codes", () => {
    for (const code of ["mail_off", "mailbox_required", "not_mailbox_owner"]) expect(FORM_ERROR_WORDS[code], code).toBeTruthy();
  });
});
