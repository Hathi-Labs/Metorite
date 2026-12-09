// STU-CF-R3 (task 5554). A screen reads member words from the door and the SDK. Developer words stay in `err.hint`.
// Mutation: add "change the call" to READ_REFUSED_WORDS -> the copy fence turns red.
import { describe, expect, it } from "vitest";

import { STUDIO_CODE_ERRORS } from "./codeErrors";
import { CHANGE_REFUSED_WORDS, READ_REFUSED_WORDS, isMemberReason, memberWordsByCode } from "./screenMemberWords";

const DEV_PHRASES = [/change the call/i, /the door/i, /read its reason/i];

describe("the words a screen can receive (UX copy fence)", () => {
  it("holds no developer phrase in a member sentence", () => {
    const all = [READ_REFUSED_WORDS, CHANGE_REFUSED_WORDS, ...Object.values(memberWordsByCode())];
    for (const s of all) for (const re of DEV_PHRASES) expect(s, s).not.toMatch(re);
  });
  it("has a member sentence for each code, none equal to the golden sentence", () => {
    const words = memberWordsByCode();
    for (const [code, golden] of Object.entries(STUDIO_CODE_ERRORS)) {
      expect(words[code], code).toBeTruthy();
      expect(words[code], code).not.toBe(golden);
    }
  });
  it("takes a plain reason of the door and refuses a note for the author", () => {
    expect(isMemberReason("A publisher has not approved this yet.")).toBe(true);
    expect(isMemberReason('Unknown action "ticket_list".')).toBe(false);
    expect(isMemberReason(undefined)).toBe(false);
    expect(isMemberReason("x".repeat(300))).toBe(false);
  });
});
