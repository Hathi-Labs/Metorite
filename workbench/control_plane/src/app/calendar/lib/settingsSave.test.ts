// CAL-UX-1 and 7: the mark follows every write, and "Try again" sends what the member set.
import { describe, expect, it } from "vitest";
import { createSettingsSave, type SaveState } from "./settingsSave";

type S = { text: string; auto: boolean };

function rig() {
  const sent: Partial<S>[] = [];
  const gates: Array<(ok: boolean) => void> = [];
  let state: SaveState = { running: 0, failed: new Set(), saved: false };
  const save = createSettingsSave<S>(
    (patch) => {
      sent.push(patch);
      return new Promise<void>((res, rej) => gates.push((ok) => (ok ? res() : rej(new Error("500")))));
    },
    (s) => (state = s),
  );
  const answer = async (i: number, ok: boolean) => {
    gates[i](ok);
    await new Promise((r) => setTimeout(r, 0));
  };
  return { save, sent, answer, state: () => state };
}

describe("the Saved mark of Calendar settings", () => {
  it("shows a failure of the second write, also when the first succeeds", async () => {
    const r = rig();
    void r.save.change({ auto: true });
    void r.save.change({ auto: false });
    await r.answer(0, true);
    await r.answer(1, false);
    expect(r.state().running).toBe(0);
    expect([...r.state().failed]).toEqual(["auto"]);
  });
  it("stays running until each write answered", async () => {
    const r = rig();
    void r.save.change({ text: "a" });
    void r.save.change({ auto: true });
    await r.answer(0, true);
    expect(r.state().running).toBe(1);
  });
  it("sends the newest value of a key on Try again, not an older one", async () => {
    const r = rig();
    void r.save.change({ text: "d" });
    void r.save.change({ text: "deep work first" });
    await r.answer(0, false);
    await r.answer(1, false);
    void r.save.retry();
    expect(r.sent.at(-1)).toEqual({ text: "deep work first" });
  });
  it("keeps the failed value after another setting saves (CAL-UX-7)", async () => {
    // The server answer of the second write puts the old switch back on screen.
    const r = rig();
    void r.save.change({ auto: true });
    await r.answer(0, false);
    void r.save.change({ text: "x" });
    await r.answer(1, true);
    expect([...r.state().failed]).toEqual(["auto"]);
    void r.save.retry();
    expect(r.sent.at(-1)).toEqual({ auto: true });
  });
  it("forgets a failure when a newer write of the same key succeeds", async () => {
    const r = rig();
    void r.save.change({ text: "d" });
    void r.save.change({ text: "de" });
    await r.answer(1, true);
    await r.answer(0, false);
    expect(r.state().failed.size).toBe(0);
  });
});
