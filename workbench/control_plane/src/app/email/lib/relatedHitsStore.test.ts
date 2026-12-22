/**
 * MIQ-5a (task 5690): a move of a related row out of the list leaves
 * `emailsTotal` as it is. The gateway's `total` counts keyword hits only, so
 * a decrement for a related row made the list stop before its last keyword
 * hit (review of 254183178d, finding 2).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  updateEmail: vi.fn(),
  updateEmailLabels: vi.fn(),
  listEmails: vi.fn(),
}));
vi.mock("./api", async (importOriginal) => {
  const real = await importOriginal<typeof import("./api")>();
  return { ...real, ...api };
});

import { useEmailStore } from "./emailStore";
import { moreToLoad } from "./relatedHits";
import type { Email } from "./types";

function row(id: string, related = false): Email {
  return {
    id, accountId: "box-a", isRead: true, isFlagged: false, isStarred: false,
    folder: "inbox", categories: [], ...(related ? { related: true } : {}),
  } as unknown as Email;
}

describe("MIQ-5a: a related row has no share in emailsTotal", () => {
  const s = () => useEmailStore.getState();
  // T = 201, page 1 of 100 keyword rows and 10 related rows.
  const page = [
    ...Array.from({ length: 100 }, (_, i) => row(`k${i}`)),
    ...Array.from({ length: 10 }, (_, i) => row(`r${i}`, true)),
  ];

  beforeEach(() => {
    api.updateEmail.mockReset().mockImplementation(async (id: string) => ({ id }));
    useEmailStore.setState({
      emails: page, emailsTotal: 201, messagePatches: {}, selectedFolder: "inbox",
    });
  });

  it("an archive of a related row keeps the total, so hit 201 still loads", async () => {
    await s().updateEmail("r0", { folder: "archive" });
    expect(s().emails.some((e) => e.id === "r0")).toBe(false);
    expect(s().emailsTotal).toBe(201);
    expect(moreToLoad(s().emails, s().emailsTotal)).toBe(true);
  });

  it("an archive of a keyword row still takes one from the total", async () => {
    await s().updateEmail("k0", { folder: "archive" });
    expect(s().emailsTotal).toBe(200);
  });

  it("a failed archive of a related row puts back the same total", async () => {
    api.updateEmail.mockRejectedValueOnce(new Error("Gateway error 502"));
    await s().updateEmail("r1", { folder: "archive" });
    expect(s().emailsTotal).toBe(201);
    expect(s().emails.some((e) => e.id === "r1")).toBe(true);
  });
});
