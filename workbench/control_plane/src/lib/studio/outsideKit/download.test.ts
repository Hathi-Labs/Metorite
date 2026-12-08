// The "Build outside Studio" download (ONE-6, task 5278).
//
// Mutations, each turns a case red:
//   - point the address at another app path -> "goes through the one kit proxy".
//   - drop the brand key from the name -> "names the file as the gateway does".
import { describe, expect, it } from "vitest";

import { OUTSIDE_KIT_HREF, OUTSIDE_KIT_LABEL, outsideKitFileName } from "./download";

describe("the outside kit download", () => {
  it("goes through the one kit proxy, with a name that the proxy takes", () => {
    expect(OUTSIDE_KIT_HREF).toBe("/api/agent-kit/studio-app.zip");
    const file = OUTSIDE_KIT_HREF.split("/").pop() as string;
    expect(/^(claude|codex|copilot|gemini|antigravity|generic|studio-app)\.zip$/.test(file)).toBe(true);
  });

  it("names the file as the gateway does", () => {
    expect(outsideKitFileName()).toBe("metorite-studio-app-kit.zip");
  });

  it("says what the member gets", () => {
    expect(OUTSIDE_KIT_LABEL).toBe("Build outside Studio");
  });
});
