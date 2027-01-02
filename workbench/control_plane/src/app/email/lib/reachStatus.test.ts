import { describe, expect, it } from "vitest";

import { ACTION_TYPES } from "../components/automation/ai-settings/actionFormat";
import {
  actionOptions, defaultChannel, LINK_FIRST, notifyChannel, notifyChannels, PUSH_FIRST, START_FIRST,
  readReachStatus, REACH_OFF,
} from "./reachStatus";

describe("Tell me on WhatsApp in the Rules UI (WS-59 RE-5, P1-4)", () => {
  it("leaves the action out when Reach is not available", () => {
    const got = actionOptions(ACTION_TYPES, REACH_OFF, "LABEL");
    expect(got.map((o) => o.type)).not.toContain("NOTIFY_ME");
    expect(got.length).toBe(ACTION_TYPES.length - 1);
  });

  it("shows the action disabled with the step when there is no link", () => {
    const got = actionOptions(ACTION_TYPES, { ...REACH_OFF, available: true }, "LABEL");
    expect(got.find((o) => o.type === "NOTIFY_ME")).toEqual({
      type: "NOTIFY_ME", disabled: true, hint: LINK_FIRST,
    });
  });

  it("asks a linked member with no yes to send START", () => {
    const reach = readReachStatus(200, {
      available: true, linked: false, whatsapp_needs_yes: true,
    });
    const got = actionOptions(ACTION_TYPES, reach, "LABEL");
    expect(got.find((o) => o.type === "NOTIFY_ME")).toEqual({
      type: "NOTIFY_ME", disabled: true, hint: START_FIRST,
    });
  });

  it("offers the action when Reach is available and linked", () => {
    const got = actionOptions(ACTION_TYPES, { ...REACH_OFF, available: true, linked: true }, "LABEL");
    expect(got.find((o) => o.type === "NOTIFY_ME")).toEqual({
      type: "NOTIFY_ME", disabled: false, hint: null,
    });
  });

  it("keeps the type an existing action already holds", () => {
    const got = actionOptions(ACTION_TYPES, REACH_OFF, "NOTIFY_ME");
    expect(got.find((o) => o.type === "NOTIFY_ME")?.disabled).toBe(false);
  });

  it("reads only a 200 with available true as available", () => {
    expect(readReachStatus(200, { available: true, linked: true })).toEqual({
      ...REACH_OFF, available: true, linked: true,
    });
    expect(readReachStatus(200, { available: false, linked: true })).toEqual(REACH_OFF);
    expect(readReachStatus(403, { available: true, linked: true })).toEqual(REACH_OFF);
    expect(readReachStatus(200, null)).toEqual(REACH_OFF);
  });
});

describe("the notification channel of Notify me (task 6997)", () => {
  const push = { ...REACH_OFF, pushAvailable: true, pushDevice: true };
  const notify = (reach: typeof REACH_OFF) =>
    actionOptions(ACTION_TYPES, reach, "LABEL").find((o) => o.type === "NOTIFY_ME");

  it("offers the action with no WhatsApp when a device takes notifications", () => {
    expect(notify(push)).toEqual({ type: "NOTIFY_ME", disabled: false, hint: null });
  });

  it("names the step when no device takes notifications", () => {
    expect(notify({ ...push, pushDevice: false })).toEqual({
      type: "NOTIFY_ME", disabled: true, hint: PUSH_FIRST,
    });
  });

  it("starts a new action on the notification, and on WhatsApp when only that can go", () => {
    expect(defaultChannel(push)).toBe("push");
    expect(defaultChannel({ ...push, available: true, linked: true })).toBe("push");
    expect(defaultChannel({ ...REACH_OFF, available: true, linked: true })).toBe("normal");
  });

  it("offers only the channels that can deliver, and keeps the saved one", () => {
    expect(notifyChannels(push, "push")).toEqual(["push"]);
    expect(notifyChannels(push, "urgent")).toEqual(["push", "urgent"]);
    expect(notifyChannels({ ...push, linked: true }, "push")).toEqual(["push", "normal", "urgent"]);
  });

  it("reads an old rule with no label as WhatsApp", () => {
    expect(notifyChannel(null)).toBe("normal");
    expect(notifyChannel("push")).toBe("push");
    expect(notifyChannel(" Push ")).toBe("push"); // the server reads it so too
  });

  it("reads the push keys only from a true available", () => {
    expect(readReachStatus(200, { push_available: true, push_device: true })).toEqual(push);
    expect(readReachStatus(200, { push_device: true })).toEqual(REACH_OFF);
  });
});
