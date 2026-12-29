// WS-17 SG-3c: the picture inside an old signature, and the dark logo.
import { readFileSync } from "node:fs";

import { describe, expect, it, vi } from "vitest";

import {
  DARK_LOGO, NO_WHITE, WHITE_EDGE, embeddedImages, embeddedWords, fitEdge, fixedWords, isDarkLogo, onWhite,
} from "./signatureImages";
import { fixError, openSignature } from "./signatureForm";
import { runSave, savesDone } from "./signatureSave";
import { hiddenUploads, type PictureKind } from "../components/SignatureForm";

const PNG = "data:image/png;base64,iVBORw0KGgo=";
const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("a picture inside the signature", () => {
  it("counts each different picture once, in each form of a quote", () => {
    expect(embeddedImages(`<p>Ravi</p><img width="64" src="${PNG}"><IMG SRC='${PNG}'>`)).toBe(1);
    expect(embeddedImages(`<img src=${PNG}><img src="data:image/JPEG;base64,AAAA">`)).toBe(2);
  });
  it("counts no hosted picture, no text and no link", () => {
    for (const html of [undefined, "", "Ravi", `<p>${PNG}</p>`, `<a href="${PNG}">x</a>`,
      '<img src="https://example.com/a.png">', '<img data-src="data:image/png;base64,AA" src="https://a.b/c">']) {
      expect(embeddedImages(html), String(html)).toBe(0);
    }
  });
  it("skips a comment, and reads past a > in a quoted value, as the server does", () => {
    expect(embeddedImages(`<!-- <img src="${PNG}"> --><p>x</p>`)).toBe(0);
    expect(embeddedImages(`<!--a--><img alt="a > b" src="${PNG}"><!--b-->`)).toBe(1);
    expect(embeddedImages(`<img alt="x src=${PNG}">`)).toBe(0);
  });
  it("says that nothing changed when the server found no picture", () => {
    expect(fixedWords(1)).toContain("is repaired");
    expect(fixedWords(0)).toContain("Nothing changed.");
  });
  it("says one image, or how many", () => {
    expect(embeddedWords(1)).toBe("One image in your signature may not show in Gmail.");
    expect(embeddedWords(2)).toBe("2 images in your signature may not show in Gmail.");
  });
  it("reads the same pictures as the server hosts", () => {
    const server = read("../../../../../../apps/services/gateway/gateway/routes/email/signature.py");
    expect(server).toContain('_DATA_IMAGE = re.compile(r"data:image/[a-z0-9.+-]+;base64,", re.IGNORECASE)');
    expect(read("./signatureImages.ts")).toContain("/^data:image\\/[a-z0-9.+-]+;base64,/i");
  });
  it("tells a member who may only send whom to ask", () => {
    const e = Object.assign(new Error("Account not found"), { status: 404 });
    expect(fixError(e)).toMatch(/^Your signature was not changed\. .*Ask the owner of the mailbox\.$/);
    expect(fixError(new Error("Your signature holds 6 embedded images."))).toBe(
      "Your signature holds 6 embedded images.");
  });
});

describe("the warning of a dark logo (SG-Q5)", () => {
  const logo = (clear_share: number, dark_share: number, kind: PictureKind = "logo") =>
    isDarkLogo({ kind, clear_share, dark_share });
  it("holds the numbers that the owner accepted", () => {
    expect(DARK_LOGO).toEqual({ clear: 0.1, dark: 0.5 });
    expect(logo(0.1, 0.5)).toBe(true);
    expect(logo(0.099, 0.9)).toBe(false);
    expect(logo(0.9, 0.499)).toBe(false);
  });
  it("never warns about a photo", () => expect(logo(0.9, 0.9, "photo")).toBe(false));
});

describe("Add a white background", () => {
  const paint = (blob: Blob | null = new Blob(["x"]), context = true) => {
    const steps: unknown[] = [];
    const draw = {
      set fillStyle(v: string) { steps.push(v); },
      fillRect: (...a: number[]) => steps.push(["fill", ...a]),
      drawImage: (_: unknown, ...a: number[]) => steps.push(["draw", ...a]),
    };
    const canvas = {
      width: 0, height: 0, getContext: () => (context ? draw : null),
      toBlob: (done: (b: Blob | null) => void, type: string) => { steps.push(type); done(blob); },
    } as unknown as HTMLCanvasElement;
    const close = vi.fn();
    const open = async () => ({ width: 1920, height: 480, close }) as unknown as ImageBitmap;
    return { steps, canvas, open, close };
  };
  const file = new File(["x"], "our logo.v2.png", { type: "image/png" });

  it("paints the white first, and gives a PNG of the member's own file", async () => {
    const { steps, canvas, open, close } = paint();
    const out = await onWhite(file, open, canvas);
    expect(steps).toEqual(["white", ["fill", 0, 0, 960, 240], ["draw", 0, 0, 960, 240], "image/png"]);
    expect([out.name, out.type]).toEqual(["our logo.v2-white.png", "image/png"]);
    expect(close).toHaveBeenCalledOnce();
  });
  it("says what to do when the browser cannot", async () => {
    for (const p of [paint(null), paint(new Blob(), false)]) {
      await expect(onWhite(file, p.open, p.canvas)).rejects.toThrow(NO_WHITE);
      expect(p.close).toHaveBeenCalledOnce();
    }
  });
  it("keeps the shape, and never makes a small logo larger", () => {
    expect(fitEdge(300, 100)).toEqual([300, 100]);
    expect(fitEdge(4000, 3)).toEqual([WHITE_EDGE, 1]);
  });
});

describe("the errors of two pictures", () => {
  it("name the logo and the photo, so two equal errors stay two lines", () => {
    const of = () => ({ busy: false, error: "Try again." });
    expect(hiddenUploads({ of }, "minimal").errors).toEqual([
      { kind: "logo", words: "Your logo did not upload. Try again." },
      { kind: "photo", words: "Your photo did not upload. Try again." },
    ]);
    expect(hiddenUploads({ of }, "classic").errors.map((e) => e.kind)).toEqual(["photo"]);
  });
});

describe("a window that opens during a save of the last one", () => {
  it("reads the row after that save, so no old title comes back", async () => {
    const steps: string[] = [];
    let end = () => {};
    const save = runSave("acc-1", new Promise<void>((done) => { end = done; }).then(() => { steps.push("saved"); }));
    const api = {
      getSignatureSettings: async () => { steps.push("read"); throw Object.assign(new Error(), { status: 404 }); },
      getMyProfile: async () => ({}),
    };
    const other = openSignature("acc-2", api);
    await other;
    const open = openSignature("acc-1", api);
    await Promise.resolve();
    end();
    await Promise.all([save, open]);
    expect(steps).toEqual(["read", "saved", "read"]);
  });
  it("opens also after a save that failed", async () => {
    const save = runSave("acc-3", Promise.reject(new Error("no")));
    await expect(save).rejects.toThrow("no");
    await expect(savesDone("acc-3")).resolves.toBeUndefined();
  });
});
