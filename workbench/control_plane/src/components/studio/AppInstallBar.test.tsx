/**
 * STU-UX-1 fence: the install button and the end date sit in the app bar and draw nothing before
 * their reads answer. The owner guard and the flag are in the mount (`InstallWords.test.tsx`, "the mount").
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import AppInstallBar from "@/components/studio/AppInstallBar";

describe("AppInstallBar", () => {
  it("draws nothing before the reads answer", () => {
    expect(renderToStaticMarkup(createElement(AppInstallBar, { pkg: "p1" }))).toBe("");
  });
});
