// A failed screen cell gives a true reason (task 5197).
// Mutation: drop `refusedHint` in ScreenFailure. The first two cases turn red.
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { codeError } from "@/lib/studio/screenCompile";

import { ScreenCellBoundary, ScreenFailure } from "./CustomScreen";

const REFUSED_READ = "cannot read";

function draw(author: boolean) {
  const error = codeError("compile_failed", [{ file: "screens/Home.tsx", line: 3, column: 8, text: "Expected a name" }]);
  return renderToStaticMarkup(createElement(ScreenFailure, { error, author, onRetry: () => undefined }));
}

describe("ScreenFailure", () => {
  it("tells the author that the reason is below, and shows the file and line", () => {
    const html = draw(true);
    expect(html).toContain("The reason is below.");
    expect(html).toContain("screens/Home.tsx:3:8 Expected a name");
    expect(html).not.toContain(REFUSED_READ);
  });

  it("tells a viewer that the screen has a fault, with no file and no line", () => {
    const html = draw(false);
    expect(html).toContain("This screen has a fault. Tell the owner of the app.");
    expect(html).not.toContain("screens/Home.tsx");
    expect(html).not.toContain(REFUSED_READ);
  });

  it("gives a cell that stopped while it drew the same true reason", () => {
    const boundary = new ScreenCellBoundary({ children: null });
    boundary.state = ScreenCellBoundary.getDerivedStateFromError();
    const html = renderToStaticMarkup(boundary.render() as ReactElement);
    expect(html).toContain("This screen has a fault. Tell the owner of the app.");
    expect(html).not.toContain(REFUSED_READ);
  });
});
