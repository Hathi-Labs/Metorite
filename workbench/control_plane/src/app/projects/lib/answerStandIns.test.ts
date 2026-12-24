/**
 * Projects · Who answers for me — the rules of the panel (SW-121b, task 5038).
 *
 * Spec: `project-docs/specs/agent_coordination.md`, "The two surfaces".
 *
 * Mutations caught, by test:
 * - a read that fails draws an empty list (read test);
 * - a 404 of the list reads as "on" (flag test);
 * - the cap message differs from the spec (error test);
 * - the add body names a giver or an organization (body test);
 * - a row with no role looks like a working one (row test);
 * - the card action shows to a reader who is not the addressee (card test).
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  STAND_INS_COPY,
  addFailure,
  addBody,
  cardActionShown,
  confirmBody,
  endLine,
  panelOpenFrom,
  parseStandIns,
  roleLine,
  sinceLine,
  standInsApi,
  untilToIso,
} from "./answerStandIns";
import { ProjectsApiError } from "./api";

afterEach(() => vi.unstubAllGlobals());

function stub(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

const REC = {
  id: "r1",
  giver: "me@x.io",
  stand_in: "ada@x.io",
  created_at: "2026-12-06T09:00:00Z",
  created_via: "settings",
  expires_at: null,
  revoked_at: null,
  display_name: "Ada",
  holds_role: true,
};

describe("the words", () => {
  it("says the spec's lines", () => {
    expect(STAND_INS_COPY.empty).toBe("Only you can answer the questions that agents address to you.");
    expect(STAND_INS_COPY.cap).toBe("You can have at most 5. Remove one first.");
    expect(STAND_INS_COPY.noRole).toBe("No longer an admin. They cannot answer.");
    expect(STAND_INS_COPY.door).toBe("Who answers for me");
    expect(STAND_INS_COPY.cardAction).toBe("Let an admin answer for me");
  });
  it("words the confirm with the name and both names", () => {
    expect(confirmBody("Ada")).toBe("Let Ada answer agent questions for you? Each answer shows both names.");
  });
  it("says no notification text", () => {
    const all = JSON.stringify(STAND_INS_COPY).toLowerCase();
    expect(all).not.toContain("notified");
    expect(all).not.toContain("we told");
  });
  it("words since and the end", () => {
    expect(sinceLine("2026-12-06T09:00:00Z")).toMatch(/^since 6 Dec 2026$/);
    expect(endLine(null)).toBe("No end date");
    expect(endLine("2026-12-20T12:00:00Z")).toMatch(/^Until 20 Dec 2026$/);
  });
  it("marks a row whose holder lost the role", () => {
    expect(roleLine({ ...REC, holds_role: false })).toBe(STAND_INS_COPY.noRole);
    expect(roleLine(REC)).toBeNull();
    expect(roleLine({ ...REC, holds_role: undefined })).toBeNull();
  });
});

describe("the wire", () => {
  it("reads both lists defensively", () => {
    const page = parseStandIns({ mine: [REC, { nope: 1 }], for_others: [{ ...REC, id: "r2" }] });
    expect(page?.mine.map((r) => r.id)).toEqual(["r1"]);
    expect(page?.for_others[0].id).toBe("r2");
    expect(parseStandIns("x")).toBeNull();
  });
  it("sends the add body with no giver and no organization", () => {
    const body = addBody("Ada@X.io", "2026-12-20", "card");
    expect(Object.keys(body).sort()).toEqual(["expires_at", "stand_in", "via"]);
    expect(body.stand_in).toBe("ada@x.io");
    expect(body.via).toBe("card");
    expect(addBody("a@x.io", "", "settings").expires_at).toBeNull();
  });
  it("turns a day into the end of that day, with a zone", () => {
    expect(untilToIso("2026-12-20")).toMatch(/^2026-12-2[01]T\d\d:\d\d:\d\d\.\d{3}Z$/);
    expect(untilToIso("")).toBeNull();
    expect(untilToIso("not a date")).toBeNull();
  });
  it("reads 404 as off, and never as an empty list", async () => {
    stub(404, { detail: "Not Found" });
    expect(await standInsApi.list()).toBeNull();
  });
  it("throws on a failed read", async () => {
    stub(500, { detail: "boom" });
    await expect(standInsApi.list()).rejects.toBeInstanceOf(ProjectsApiError);
  });
  it("reads the lists from the route", async () => {
    const fn = stub(200, { mine: [REC], for_others: [] });
    const page = await standInsApi.list();
    expect(page?.mine).toHaveLength(1);
    expect(String((fn.mock.calls[0] as unknown[])[0])).toBe("/api/projects/answer-stand-ins");
  });
  it("maps the candidates to picker hits", async () => {
    const fn = stub(200, { rows: [{ email: "ada@x.io", display_name: "Ada" }] });
    expect(await standInsApi.candidates()).toEqual([{ id: "ada@x.io", name: "Ada" }]);
    expect(String((fn.mock.calls[0] as unknown[])[0])).toBe("/api/projects/answer-stand-ins/candidates");
  });
  it("posts the add and deletes the record", async () => {
    const fn = stub(201, REC);
    await standInsApi.add("ada@x.io", "", "card");
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/projects/answer-stand-ins");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body)).via).toBe("card");
    const del = stub(200, REC);
    await standInsApi.remove("r1");
    const [durl, dinit] = del.mock.calls[0] as unknown as [string, RequestInit];
    expect(durl).toBe("/api/projects/answer-stand-ins/r1");
    expect(dinit.method).toBe("DELETE");
  });
});

describe("the errors", () => {
  it("says the cap line for a 409 stand_in_cap", () => {
    const err = new ProjectsApiError("x", 409, { error: "stand_in_cap", message: "server text" });
    expect(addFailure(err)).toBe("You can have at most 5. Remove one first.");
  });
  it("shows the message of a 422 under the picker", () => {
    const err = new ProjectsApiError("A stand-in must be another admin.", 422, {
      error: "stand_in_refused",
      message: "A stand-in must be another admin.",
    });
    expect(addFailure(err)).toBe("A stand-in must be another admin.");
  });
  it("gives a plain line for any other failure", () => {
    expect(addFailure(new ProjectsApiError("down", 500))).toBe(STAND_INS_COPY.addFailed);
    expect(addFailure(new Error("net"))).toBe(STAND_INS_COPY.addFailed);
  });
});

describe("the doors", () => {
  it("opens the panel from the link", () => {
    expect(panelOpenFrom("stand-ins")).toBe(true);
    expect(panelOpenFrom(null)).toBe(false);
    expect(panelOpenFrom("other")).toBe(false);
  });
  it("shows the card action to the addressee only", () => {
    expect(cardActionShown("asked_you", true)).toBe(true);
    expect(cardActionShown("created", true)).toBe(false);
    expect(cardActionShown("assigned", true)).toBe(false);
    expect(cardActionShown("my_agent", true)).toBe(false);
    expect(cardActionShown(null, true)).toBe(false);
    expect(cardActionShown("asked_you", false)).toBe(false);
  });
});
