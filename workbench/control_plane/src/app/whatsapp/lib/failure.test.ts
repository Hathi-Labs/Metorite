import { afterEach, describe, expect, it, vi } from "vitest";
import { disconnectAccount, startHistoryImport } from "./api";
import { failureWords, namesNoReason, NO_ANSWER, UNCLEAR } from "./failure";

/** Task 7466. The inbox showed "HTTP 500" under the message box. */
describe("the words of a failed WhatsApp call", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the words of the gateway", () => {
    expect(failureWords(409, "Connect it again.")).toBe("Connect it again.");
    expect(failureWords(422, [{ msg: "Field required" }])).toBe("Field required");
  });

  it.each([400, 401, 403, 404, 409, 413, 418, 422, 429, 500, 502, 503, 504])(
    "has a sentence with no number for a bare %i",
    (status) => {
      for (const detail of [undefined, null, "", {}, "gateway unreachable"]) {
        expect(failureWords(status, detail)).toMatch(/^[A-Z][^0-9]+\.$/);
      }
    },
  );

  it("never says that a failed send was not sent", () => {
    for (const status of [400, 500, 502]) expect(failureWords(status)).not.toMatch(/nothing was/i);
  });

  it.each([500, 502, 503, 504])("asks to check first after a bare %i, because Meta may have the message", (status) => {
    for (const detail of [undefined, "gateway unreachable"]) {
      expect(failureWords(status, detail)).toContain("Check what was saved or sent before you try again.");
    }
  });

  it("knows the words that name no reason", () => {
    for (const words of ["", UNCLEAR, NO_ANSWER, failureWords(502)]) expect(namesNoReason(words)).toBe(true);
    expect(namesNoReason("Ask an admin.")).toBe(false);
  });

  it.each([
    ["a bare 500", () => new Response("Internal Server Error", { status: 500 }), UNCLEAR],
    ["no answer", () => { throw new Error("down"); }, NO_ANSWER],
  ])("gives them for a post and for a delete: %s", async (_name, make, words) => {
    vi.stubGlobal("fetch", async () => (make as () => Response)());
    expect((await startHistoryImport("a")).error).toBe(words);
    expect((await disconnectAccount("a")).error).toBe(words);
  });
});
