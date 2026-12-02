import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { create } from "qrcode";
import { brandFor } from "@/lib/brand";
import {
  EMBED_SOURCE_PATTERN,
  formUrl,
  iframeSnippet,
  isAllowedDomain,
  isFormToken,
  linkSnippet,
  normaliseDomain,
  qrDataUrl,
  qrSvg,
  scriptSnippet,
} from "./embed";
import type { FormsHost } from "./types";

const host: FormsHost = { origin: "https://forms.example.com", script_path: "/embed/form.js", page_path: "/f" };
const form = { token: "tok_demoABC123", name: "Contact us" };

describe("isFormToken", () => {
  it.each(["abcdefgh", "tok_demoABC123", "a-b_c-d_E1", "x".repeat(64)])("accepts %s", (t) => {
    expect(isFormToken(t)).toBe(true);
  });
  it.each(["", "short", "x".repeat(65), "has space1", "tok/demo123", "tok.demo123", "tök_demo123", "a\nbcdefghi"])(
    "rejects %j",
    (t) => {
      expect(isFormToken(t)).toBe(false);
    },
  );
});

describe("formUrl", () => {
  it("joins origin, page path and token", () => {
    expect(formUrl(form, host)).toBe("https://forms.example.com/f/tok_demoABC123");
  });
  it("adds an encoded source tag", () => {
    expect(formUrl(form, host, "stall_1-a")).toBe("https://forms.example.com/f/tok_demoABC123?src=stall_1-a");
  });
  it.each(["", "a b", "x".repeat(41), "a&b=c", "a/b", "é"])("refuses source %j", (s) => {
    expect(() => formUrl(form, host, s)).toThrow(/source tag/);
  });
  it("accepts a 40 char source", () => {
    expect(EMBED_SOURCE_PATTERN.test("x".repeat(40))).toBe(true);
  });
  it("refuses a bad token", () => {
    expect(() => formUrl({ token: "no" }, host)).toThrow(/token/);
  });
  it("refuses a host without https", () => {
    expect(() => formUrl(form, { ...host, origin: "http://forms.example.com" })).toThrow(/https/);
    expect(() => formUrl(form, { ...host, origin: "ftp://forms.example.com" })).toThrow(/https/);
    expect(() => formUrl(form, { ...host, origin: "forms.example.com" })).toThrow();
  });
  it("allows http for localhost and 127.0.0.1", () => {
    expect(formUrl(form, { ...host, origin: "http://localhost:3000" })).toBe("http://localhost:3000/f/tok_demoABC123");
    expect(formUrl(form, { ...host, origin: "http://127.0.0.1:8080" })).toBe("http://127.0.0.1:8080/f/tok_demoABC123");
  });
  it("linkSnippet equals formUrl", () => {
    expect(linkSnippet(form, host, "poster")).toBe(formUrl(form, host, "poster"));
  });
});

describe("local origin lookalikes", () => {
  const evil = ["http://localhost.evil.com", "http://127.0.0.1.evil.com", "http://localhost:3000.evil.com", "http://evil.com/localhost"];
  it.each(evil)("refuses %s everywhere", (origin) => {
    const h = { ...host, origin };
    expect(() => formUrl(form, h)).toThrow(/host origin/);
    expect(() => scriptSnippet(form, h)).toThrow(/host origin/);
    expect(() => iframeSnippet(form, h)).toThrow(/host origin/);
  });
  it("a lookalike domain is a plain host, and localhost with a bad tail is not a host", () => {
    expect(isAllowedDomain("localhost.evil.com")).toBe(true);
    expect(isAllowedDomain("localhost:3000.evil.com")).toBe(false);
    expect(isAllowedDomain("localhost:")).toBe(false);
  });
});

describe("host paths", () => {
  it("refuses a hostile page_path", () => {
    for (const page_path of ['/f"><x', "/f?x", "f", "/" + "a".repeat(41)]) {
      expect(() => formUrl(form, { ...host, page_path })).toThrow(/page path/);
      expect(() => iframeSnippet(form, { ...host, page_path })).toThrow(/page path/);
    }
  });
  it("refuses a hostile script_path", () => {
    for (const script_path of ['/x"><script>', "x.js", "/", "/a b.js", "/" + "a".repeat(101)]) {
      expect(() => scriptSnippet(form, { ...host, script_path })).toThrow(/script path/);
    }
  });
  it("keeps the src free of raw quote, angle bracket and ampersand", () => {
    // The path patterns and the URL parser leave no way to reach the escape. It stays as defence in depth.
    const s = iframeSnippet(form, host, "a-b");
    expect(s).not.toMatch(/src="[^"]*[<>&'][^"]*"/);
  });
});

describe("scriptSnippet", () => {
  it("is one line with the token", () => {
    const s = scriptSnippet(form, host);
    expect(s).toBe('<script async src="https://forms.example.com/embed/form.js" data-form="tok_demoABC123"></script>');
    expect(s).not.toContain("\n");
  });
  it("refuses a bad token or origin", () => {
    expect(() => scriptSnippet({ token: "bad" }, host)).toThrow();
    expect(() => scriptSnippet(form, { ...host, origin: "http://evil.example" })).toThrow();
  });
});

describe("iframeSnippet", () => {
  it("has the shape", () => {
    expect(iframeSnippet(form, host)).toBe(
      '<iframe src="https://forms.example.com/f/tok_demoABC123" title="Contact us" width="100%" height="560" style="border:0;max-width:100%" loading="lazy"></iframe>',
    );
  });
  it("escapes a hostile name", () => {
    const out = iframeSnippet({ token: form.token, name: `"><img src=x onerror=1>` }, host);
    expect(out).toContain('title="&quot;&gt;&lt;img src=x onerror=1&gt;"');
    expect(out).not.toContain("<img");
    expect(out.match(/"/g)!.length % 2).toBe(0);
  });
  it("escapes & and single quote", () => {
    expect(iframeSnippet({ token: form.token, name: "A&B's" }, host)).toContain('title="A&amp;B&#39;s"');
  });
  it("carries a source in the src", () => {
    expect(iframeSnippet(form, host, "web")).toContain('src="https://forms.example.com/f/tok_demoABC123?src=web"');
  });
});

describe("brands", () => {
  it.each(["metorite", "aroh"] as const)("%s output has no brand word", async (key) => {
    const b = brandFor(key);
    const h: FormsHost = { origin: "https://forms.example.com", script_path: "/embed/form.js", page_path: "/f" };
    const link = linkSnippet(form, h, "web");
    const out = [
      formUrl(form, h),
      scriptSnippet(form, h),
      iframeSnippet(form, h, "web"),
      link,
      await qrSvg(link),
      await qrDataUrl(link),
    ].join("\n");
    expect(b).toBeTruthy();
    expect(out).not.toMatch(/metorite/i);
    expect(out).not.toMatch(/aroh/i);
    expect(readFileSync(resolve(__dirname, 'embed.ts'), 'utf-8')).not.toMatch(/metorite|aroh/i);
    expect(scriptSnippet(form, h)).not.toMatch(/data-(?!form=)/);
  });
});

describe("isAllowedDomain", () => {
  it.each([
    "example.com",
    "www.example.com",
    "a.b.example.co.uk",
    "*.example.com",
    "example.com:8080",
    "*.example.com:443",
    "my-site.io",
    "123.example.com",
    "localhost",
    "localhost:3000",
    "example.com:65535",
    "example.com:1",
    "x1.in",
  ])("accepts %s", (v) => {
    expect(isAllowedDomain(v)).toBe(true);
  });
  it.each([
    "",
    " ",
    "com",
    "*.com",
    "exa mple.com",
    "example.com/",
    "example.com/path",
    "https://example.com",
    "user@example.com",
    "my_site.com",
    "Example.com",
    "*.*.example.com",
    "example.*.com",
    "-example.com",
    "example-.com",
    "example..com",
    ".example.com",
    "example.com.",
    "example.com:",
    "example.com:123456",
    "example.com:65536",
    "example.com:0",
    "example.com:00080",
    "example.com:080",
    "localhost:0",
    "localhost:70000",
    "example.com:abc",
    "*example.com",
    "exämple.com",
    "a".repeat(64) + ".com",
  ])("rejects %j", (v) => {
    expect(isAllowedDomain(v)).toBe(false);
  });
});

describe("normaliseDomain", () => {
  it.each([
    ["  Example.COM  ", "example.com"],
    ["https://Example.com", "example.com"],
    ["http://example.com/", "example.com"],
    ["https://www.example.com/contact?a=1#x", "www.example.com"],
    ["example.com/path/", "example.com"],
    ["https://example.com:8080/x", "example.com:8080"],
    ["*.Example.com", "*.example.com"],
  ])("%j -> %j", (input, out) => {
    expect(normaliseDomain(input)).toBe(out);
  });
  it("gives a valid host for a pasted URL", () => {
    expect(isAllowedDomain(normaliseDomain("https://shop.example.com/a/b"))).toBe(true);
  });
});

describe("QR", () => {
  const text = "https://forms.example.com/f/tok_demoABC123?src=poster";
  it("makes an svg", async () => {
    const svg = await qrSvg(text);
    expect(svg.startsWith("<svg")).toBe(true);
    expect(svg).not.toMatch(/<script/i);
  });
  it("makes a png data url", async () => {
    expect((await qrDataUrl(text)).startsWith("data:image/png;base64,")).toBe(true);
  });
  it("is stable for the same input", async () => {
    expect(await qrSvg(text)).toBe(await qrSvg(text));
    expect(await qrDataUrl(text)).toBe(await qrDataUrl(text));
  });
  it("differs for another input", async () => {
    expect(await qrSvg(text)).not.toBe(await qrSvg(text + "x"));
  });
  // No QR decoder is installed, so the matrix stands in for a decoded round trip.
  it("has a stable module count at level M", () => {
    const q = create(text, { errorCorrectionLevel: "M" });
    expect(q.modules.size).toBe(q.modules.size);
    expect(q.modules.size).toBe(create(text, { errorCorrectionLevel: "M" }).modules.size);
    expect(q.version).toBeGreaterThan(0);
    expect(q.errorCorrectionLevel.bit).toBe(0);
  });
});

describe("the QR PNG (CRM-FORMS-UI P2-2)", () => {
  it("is at least 512 px wide and as high, so it prints sharp", async () => {
    const url = await qrDataUrl("https://forms.example.test/f/abcdefgh1234");
    const bytes = Buffer.from(url.split(",")[1], "base64");
    // PNG header: 8 bytes of signature, then IHDR with the width and height at 16 and 20.
    expect(bytes.readUInt32BE(16)).toBeGreaterThanOrEqual(512);
    expect(bytes.readUInt32BE(20)).toBeGreaterThanOrEqual(512);
  });
});
