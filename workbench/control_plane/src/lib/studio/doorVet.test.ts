/**
 * STU-CF-R3 (task 5554): the unknown action of a screen. Mutation: return null for the shape test -> "names
 * an invented action" turns red. Mutation: drop the `OTHER_SOURCE` test -> "lets the other kinds of source pass" turns red.
 */
import { describe, expect, it } from "vitest";

import { UNKNOWN_ACTION, unknownActionMessage } from "./doorVet";

describe("unknownActionMessage", () => {
  it("names an invented action and the call that works", () => {
    expect(unknownActionMessage("ticket_list")).toBe('Unknown action "ticket_list". Read rows with door.read({action: "object:ticket.list"}).');
    expect(unknownActionMessage("list_tickets")).toContain("Unknown action");
    expect(unknownActionMessage("quote_create")).toBe('Unknown action "quote_create". Change rows with door.run("object:quote.create", {data: {...}}).');
    expect(unknownActionMessage("doStuff")).toMatch(/^Unknown action "doStuff"\. Read rows with door\.read/);
    for (const a of ["ticket_list", "quote_create", "doStuff"]) expect(unknownActionMessage(a)!.startsWith(UNKNOWN_ACTION)).toBe(true);
  });
  it("names a verb that an object lacks, and an object that the app lacks", () => {
    expect(unknownActionMessage("object:ticket.approve")).toContain("An object has these verbs");
    const msg = unknownActionMessage("object:tickets.list", { objects: ["ticket", "customer"] });
    expect(msg).toBe('Unknown action "object:tickets.list". The app has no object "tickets". The app declares: ticket, customer.');
  });
  it("lets the verbs of a declared object, a declared id and the other kinds of source pass", () => {
    for (const a of ["list", "get", "aggregate", "tree", "history", "runs", "create", "update", "delete"]) {
      expect(unknownActionMessage(`object:ticket.${a}`, { objects: ["ticket"] }), a).toBeNull();
    }
    expect(unknownActionMessage("close_ticket", { actions: ["close_ticket"] })).toBeNull();
    for (const a of ["integration:x.y", "logic:z", "workflow:w", "manifest:app", "mcp:srv.tool"]) expect(unknownActionMessage(a), a).toBeNull();
    // With no object list the shape test alone runs.
    expect(unknownActionMessage("object:anything.list")).toBeNull();
  });
  it("never throws on a bad value", () => {
    for (const v of [undefined, null, 7, {}, ""]) expect(unknownActionMessage(v)).toBeNull();
    expect(unknownActionMessage("x".repeat(500))!.length).toBeLessThan(400);
  });
});
