/**
 * `failureWords`: a failure becomes words a member reads (`DESIGN_SYSTEM.md`
 * §10 and §12 beat 4, CRM-U17b-1). Never a status code, never "Gateway
 * error", never "[object", never a stack.
 */
import { describe, expect, it } from "vitest";

import { CONNECTION_DROPPED, FAILURE_FALLBACK, failureWords } from "./failureWords";

const RAW_SHAPES: [string, unknown][] = [
  ["the CRM fallback with a status", new Error("Gateway error 502")],
  ["a bare HTTP status", new Error("HTTP 500")],
  ["a status line", new Error("500 Internal Server Error")],
  ["a status text", new Error("Bad Gateway")],
  ["a status in a sentence", new Error("Request failed with status code 404")],
  ["String(err) of an object", "[object Object]"],
  ["a plain object", { detail: "x" }],
  ["a JSON body", new Error('{"detail":"stage_locked"}')],
  ["an HTML page", new Error("<!DOCTYPE html><html>")],
  ["a stack", new Error("TypeError: x is undefined\n    at save (store.ts:12:3)")],
  ["an error name in front", new Error("TypeError: Cannot read properties of undefined")],
  ["an empty message", new Error("   ")],
  ["undefined", undefined],
  ["null", null],
  ["a number", 500],
  ["the word undefined", "undefined"],
  ["a dump", new Error("x".repeat(400))],
];

describe("failureWords never shows a raw failure", () => {
  it.each(RAW_SHAPES)("%s gives the fallback", (_name, error) => {
    const words = failureWords(error);
    expect(words).toBe(FAILURE_FALLBACK);
    expect(words).not.toMatch(/gateway error|\[object|\b[1-5]\d\d\b|\n\s*at\s/i);
  });

  it("FAILURE_FALLBACK says what to do (§10)", () => {
    expect(FAILURE_FALLBACK).toMatch(/Try again\.$/);
  });
});

describe("failureWords keeps a clean reason", () => {
  it("an Error with a sentence gives the sentence", () => {
    expect(failureWords(new Error("A stage with this name exists."))).toBe("A stage with this name exists.");
  });

  it("an object with a message gives it, so a CrmError works too", () => {
    expect(failureWords({ message: "  You cannot edit this stage.  " })).toBe("You cannot edit this stage.");
  });

  it("a plain string gives itself", () => {
    expect(failureWords("The rule has no field.")).toBe("The rule has no field.");
  });

  it("a number that is not a status stays", () => {
    expect(failureWords(new Error("A name has at most 120 letters."))).toBe("A name has at most 120 letters.");
  });
});

describe("a lost connection", () => {
  it.each(["Failed to fetch", "NetworkError when attempting to fetch resource.", "Load failed"])(
    "%s says the connection dropped",
    (message) => {
      expect(failureWords(new TypeError(message))).toBe(CONNECTION_DROPPED);
    },
  );
});

describe("the fallback", () => {
  it("the caller's words replace the default", () => {
    const mine = "Could not save the stage. Try again.";
    expect(failureWords(new Error("HTTP 503"), mine)).toBe(mine);
    expect(failureWords(undefined, mine)).toBe(mine);
  });

  it("a clean reason wins over the caller's words", () => {
    expect(failureWords(new Error("The name is taken."), "Could not save.")).toBe("The name is taken.");
  });
});
