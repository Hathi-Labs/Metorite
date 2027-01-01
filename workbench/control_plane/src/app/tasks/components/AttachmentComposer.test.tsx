/**
 * The name of a picked file (task 7268). Mutation: draw the link for each file,
 * and "a file with no address" turns red.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { AttachmentChip } from "./AttachmentComposer";

const draw = (url: string) => renderToStaticMarkup(<AttachmentChip att={{ kind: "file", name: "plan.html", url }} onRemove={() => {}} />);

describe("the chip of an attachment", () => {
  it("a file with no address is a plain name, and it can still go", () => {
    const html = draw("");
    expect(html).toContain("plan.html");
    expect(html).not.toContain("<a");
    expect(html).toContain("you can open it after you save");
    expect(html).toContain("Remove plan.html");
  });
  it("a file with an address is a link", () => {
    expect(draw("/api/projects/attachments/a1/plan.html")).toMatch(/<a href="\/api\/projects[^>]*target="_blank"/);
  });
});
