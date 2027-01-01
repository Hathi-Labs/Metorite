/**
 * The undo history in the REAL provider (task 7535).
 *
 * `undo.test.ts` holds the rules of the runner over a fake host. This file
 * holds what only the provider can break: a new step and a change of the scope
 * must reach the runner at once, before React renders again.
 */
import { miniDocument } from "@/lib/testing/miniDom";

import { act, createElement, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { UndoEntry } from "@/lib/undo";
import { UndoProvider, useUndo, type UndoApi } from "./UndoProvider";

let api: UndoApi;
let root: Root | null = null;

function Probe() {
  const now = useUndo();
  useEffect(() => {
    api = now;
  });
  return null;
}

const step = (label: string, undo: UndoEntry["undo"] = () => {}): UndoEntry => ({ label, undo, redo: () => {} });

beforeEach(async () => {
  const box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await act(async () => root!.render(createElement(UndoProvider, null, createElement(Probe))));
});

afterEach(async () => {
  await act(async () => root?.unmount());
});

describe("UndoProvider", () => {
  it("keeps a new step that arrives in the same tick as the fault", async () => {
    let fail = () => {};
    await act(async () => api.record(step("A", () => new Promise((_ok, no) => { fail = () => no(new Error("busy")); }))));
    await act(async () => api.undo());
    expect(api.canUndo).toBe(false);
    await act(async () => {
      api.record(step("B"));
      fail();
    });
    expect(api.undoLabel).toBe("B");
    await act(async () => api.undo());
    expect(api.undoLabel).toBe("A");
  });

  it("brings no step of the old scope back", async () => {
    let fail = () => {};
    await act(async () => api.setScope("projects:one"));
    await act(async () => api.record(step("A", () => new Promise((_ok, no) => { fail = () => no(new Error("busy")); }))));
    await act(async () => api.undo());
    await act(async () => {
      api.setScope("projects:two");
      fail();
    });
    expect([api.canUndo, api.canRedo]).toEqual([false, false]);
  });
});
