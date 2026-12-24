// IN-10c: the result card lists the apps that use the connection (the IN-10a read).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it } from "vitest";

import { clearAll, put } from "@/lib/dataCache";

import { connectResultCard } from "../lib/connectResult";
import { parseConnectionUsers, usersKey } from "../lib/usedBy";
import { ConnectResultCardView } from "./ApiConnect";

const noop = () => {};
const ID = "conn-1";
const CARD = () => connectResultCard("mcp:acme-crm")!;
const html = (id: string | null, kind: "mcp" | "mailbox" = "mcp") =>
  renderToStaticMarkup(
    createElement(ConnectResultCardView, {
      card: CARD(),
      onNext: noop,
      connection: id ? { id, kind } : null,
    }),
  );
const seed = (body: unknown, id = ID) => put(usersKey(id), parseConnectionUsers(body));
const read = (items: unknown[], hidden = {}) => ({
  available: true,
  listable: true,
  items,
  total: {},
  hidden,
});
const app = (id: string, name: string) => ({ kind: "app", id, name });

afterEach(() => clearAll());

describe("the result card apps (IN-10c)", () => {
  it("two apps show on the card and the build offer is gone", () => {
    seed(read([app("a", "Deal board"), app("b", "Quote desk")]));
    const out = html(ID);
    expect(out).toContain("These use it now: Deal board, Quote desk.");
    expect(out).not.toContain("Build an app");
  });
  it("no users: no app row, and the build offer stays", () => {
    seed(read([]));
    const out = html(ID);
    expect(out).not.toContain("These use it now");
    expect(out).toContain("Build an app on acme-crm");
  });
  it("a workflow is not named, and a hidden item is never named", () => {
    seed(read([{ kind: "workflow", id: "w", name: "Nightly sync" }], { app: 2 }));
    const out = html(ID);
    expect(out).not.toContain("Nightly sync");
    expect(out).not.toContain("These use it now");
    expect(out).not.toContain("cannot open");
  });
  it("flag off, a mailbox row and a failed read leave the card as it was", () => {
    const plain = html(null);
    seed({ available: false });
    expect(html(ID)).toBe(plain);
    clearAll();
    seed(read([app("a", "Deal board")], {}), "mb");
    expect(html("mb", "mailbox")).toBe(plain);
    clearAll();
    expect(html(ID)).toBe(plain); // nothing read yet (loading or error)
  });
  it("with no connection the card is as it was made", () => {
    expect(html(null)).toContain("Build an app on acme-crm");
  });
});
