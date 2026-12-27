/**
 * WS-64 PJM-2 (D-OP-18) — the Members dialog, drawn from props in `node`.
 *
 * `MembersView` calls nothing, so `renderToStaticMarkup` draws each state. The
 * page and the client are source tests, as `ConvertFolderDialog.test.ts` is.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import type { MembersRead } from "../lib/projectMembers";
import { MembersView, MembersWait } from "./MembersDialog";

const SRC = fileURLToPath(new URL("../../..", import.meta.url));
const source = (rel: string) => readFileSync(join(SRC, rel), "utf8").replace(/\r\n/g, "\n");

const READ: MembersRead = {
  members_on: true,
  personal: false,
  company: "Acme",
  open_here: null,
  open_above: null,
  may_write: true,
  refusal: "",
  admins: [{ address: "asha@x", name: "Asha Rao" }],
  rows: [
    { grant_id: "g1", subject: "riya@x", kind: "person", name: "Riya", role: "member", lead: false, you: true, active: true, people: null, source: null },
    { grant_id: null, subject: "lead@x", kind: "person", name: "Lena", role: "admin", lead: true, you: false, active: true, people: null, source: null },
    { grant_id: null, subject: "asha@x", kind: "person", name: "Asha Rao", role: "admin", lead: false, you: false, active: true, people: null, source: { id: null, name: null, hidden: true } },
  ],
};
const draw = (over: Partial<MembersRead> = {}, error: string | null = null) =>
  renderToStaticMarkup(
    <MembersView
      read={{ ...READ, ...over }}
      busy={false}
      error={error}
      search={async () => []}
      onAudience={vi.fn()}
      onAdd={async () => true}
      onRole={vi.fn()}
      onRemove={vi.fn()}
      onJoin={vi.fn()}
    />,
  );

describe("MembersView", () => {
  it("gives a project admin the controls of this project only", () => {
    const html = draw();
    expect(html).toContain('aria-label="Add people or a group"');
    expect(html).toContain("Leave");
    expect(html).not.toContain("Remove Lena");
    expect(html).not.toContain("Remove Asha Rao");
    expect(html).toContain("Project lead");
    expect(html).toContain("From a space you cannot see");
  });
  it("gives a reader the list, and the names to ask", () => {
    const html = draw({ may_write: false, refusal: "Only a project admin can add people." });
    expect(html).toContain("Only a project admin can add people. Ask Asha Rao.");
    expect(html).not.toContain("Remove ");
    expect(html).not.toContain("Add people or a group");
    expect(html).toContain("Riya");
  });
  it("does not offer Only members where a space above opens the project", () => {
    const html = draw({ open_above: { id: "s", name: "Marketing", hidden: false } });
    expect(html).toContain("Everyone at Acme");
    expect(html).toContain("Marketing is open to everyone, so this project is too");
    expect(html).not.toContain('aria-label="Who can see this project');
  });
  it("offers Join on an open project that I am not in, and nowhere else", () => {
    const open = { open_here: "g", may_write: false };
    expect(draw({ ...open, my_role: null, rows: [] })).toContain(">Join<");
    expect(draw({ ...open, my_role: "member" })).not.toContain(">Join<");
    expect(draw({ my_role: null, may_write: false })).not.toContain(">Join<");
  });
  it("shows a refusal in place, and an empty list in words", () => {
    expect(draw({}, "Make another person a project admin first.")).toContain('role="alert"');
    expect(draw({ rows: [] })).toContain("Nobody is a member yet.");
  });
});

describe("MembersWait", () => {
  it("offers Try again when the read failed, and says why", () => {
    const html = renderToStaticMarkup(<MembersWait error="No connection." onRetry={vi.fn()} />);
    expect(html).toContain("The members did not load. No connection.");
    expect(html).toContain("Try again");
    const old = renderToStaticMarkup(<MembersWait error="No connection." onRetry={vi.fn()} stale />);
    expect(old).toContain("This list may be old.");
    expect(source("app/projects/components/MembersDialog.tsx")).toContain("{read && readError ?");
    expect(renderToStaticMarkup(<MembersWait error={null} onRetry={vi.fn()} />)).toContain('role="status"');
  });
});

describe("the page and the client", () => {
  const page = source("app/projects/page.tsx");
  const api = source("app/projects/lib/api.ts");
  it("offers Share only where the server says members are on", () => {
    expect(page).toContain("const membersOn = Boolean(tree.data?.members_on);");
    expect(page).toContain("canShare(members.read)");
    expect(page).toMatch(/\.\.\.\(membersOn\s+\? \{\s+onShare:/);
  });
  it("opens the dialog before its answer, and reads again on each open", () => {
    expect(page).not.toContain("sharing && members.read");
    expect(page).toContain("`${treeKey}:${Boolean(sharing)}`");
  });
  it("holds the shortcuts of the page while the dialog is open", () => {
    expect(page).toContain("Boolean(sharing) ||");
  });
  it("writes through the grant routes", () => {
    expect(api).toMatch(/grantAccess:[\s\S]{0,200}nodes\/\$\{projectId\}\/grants`, \{\s+method: "POST"/);
    expect(api).toMatch(/revokeAccess:[\s\S]{0,400}grants\/\$\{grantId\}`[^{]+\{\s+method: "DELETE"/);
  });
});
