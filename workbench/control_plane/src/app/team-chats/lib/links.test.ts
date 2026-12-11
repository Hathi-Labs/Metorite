import { describe, expect, it } from "vitest";

import { splitLinks } from "./links";

const links = (t: string) => splitLinks(t).filter((p) => p.kind === "link").map((p) => p.text);

describe("splitLinks (team_chats.md §8)", () => {
  it("makes an http and an https address a link, and keeps the text around it", () => {
    expect(splitLinks("see https://a.com/x?y=1 now")).toEqual([
      { kind: "text", text: "see " },
      { kind: "link", text: "https://a.com/x?y=1", href: "https://a.com/x?y=1" },
      { kind: "text", text: " now" },
    ]);
    expect(links("http://a.com and HTTPS://B.com")).toEqual(["http://a.com", "HTTPS://B.com"]);
  });

  it("the parts joined give the message back, and the link text is the real address", () => {
    const t = "a https://a.com/p, b (https://b.org/q). c";
    expect(splitLinks(t).map((p) => p.text).join("")).toBe(t);
    for (const p of splitLinks(t)) if (p.kind === "link") expect(p.href).toBe(p.text);
  });

  it("leaves the marks at the end of a sentence outside the link", () => {
    expect(links("go to https://a.com.")).toEqual(["https://a.com"]);
    expect(links("(https://a.com/x), https://b.com! https://c.com?")).toEqual([
      "https://a.com/x", "https://b.com", "https://c.com",
    ]);
    expect(links("https://a.com/x).")).toEqual(["https://a.com/x"]);
  });

  it("never links another scheme, a bare www address or a relative path", () => {
    expect(links("javascript:alert(1) data:text/html,x ftp://a.com")).toEqual([]);
    expect(links("www.x.com /team-chats/1 //a.com")).toEqual([]);
    expect(links("xhttps://a.com")).toEqual([]);
    expect(links("https://")).toEqual([]);
    expect(links("https://localhost")).toEqual([]);
  });

  it("refuses an address with a user or a password", () => {
    expect(links("https://user@a.com")).toEqual([]);
    expect(links("https://user:pw@a.com/x")).toEqual([]);
    expect(links("https://a.com/x@y")).toEqual(["https://a.com/x@y"]);
  });

  it("keeps an address with a bidi, invisible or non-ASCII character as plain text", () => {
    for (const bad of ["‮", "​", "⁦", "﻿", "­", "\u0007", "é"]) {
      expect(links(`https://a.com/x${bad}y`)).toEqual([]);
      expect(links(`https://a${bad}.com`)).toEqual([]);
    }
    expect(links("https://а.com")).toEqual([]); // Cyrillic a
  });

  it("holds a plain text and an empty text as they are", () => {
    expect(splitLinks("")).toEqual([]);
    expect(splitLinks("no link here")).toEqual([{ kind: "text", text: "no link here" }]);
  });

  it("stays fast on a long run of marks inside an address", () => {
    // A regex such as /[.,)!?]+$/ takes seconds here, and it stops the page of each reader.
    const text = `http://a.com/${".".repeat(60_000)}x`;
    const started = performance.now();
    expect(splitLinks(text).map((p) => p.text).join("")).toBe(text);
    expect(performance.now() - started).toBeLessThan(1_000);
  });
});
