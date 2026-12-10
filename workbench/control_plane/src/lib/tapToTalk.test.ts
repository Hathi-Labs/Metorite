import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  heardSpeech,
  LISTENING_TEXT,
  listenStart,
  listenStep,
  listenVerdict,
  NOTHING_HEARD,
  NOTHING_HEARD_MS,
  parseSendWord,
  SILENCE_MS,
  SPEECH_LEVEL,
  SPEECH_MIN_MS,
  TAP_TEXT,
  tapAction,
  type ListenState,
} from "@/lib/tapToTalk";

const read = (p: string) => readFileSync(join(__dirname, "..", p), "utf-8");

/** Feed blocks of 85 ms at one level, from `from` for `ms`. */
function feed(state: ListenState, level: number, from: number, ms: number): ListenState {
  let s = state;
  for (let t = from + 85; t <= from + ms; t += 85) s = listenStep(s, level, t);
  return s;
}

describe("the thresholds", () => {
  it("are the named constants of the brief", () => {
    expect(SILENCE_MS).toBe(1500);
    expect(NOTHING_HEARD_MS).toBe(8000);
    expect(SPEECH_LEVEL).toBeGreaterThan(0.02);
    expect(SPEECH_LEVEL).toBeLessThan(0.2);
    expect(SPEECH_MIN_MS).toBeGreaterThan(0);
  });
});

describe("the silence rule", () => {
  it("after speech, 1.5 s of silence stops", () => {
    let s = listenStart(0);
    s = feed(s, 0.3, 0, 1000); // talk for 1 s
    expect(heardSpeech(s)).toBe(true);
    const lastLoud = s.lastLoudAt!;
    s = feed(s, 0.01, lastLoud, 1400);
    expect(listenVerdict(s, lastLoud + 1400)).toBe("go");
    expect(listenVerdict(s, lastLoud + SILENCE_MS)).toBe("stop");
  });
  it("a pause shorter than 1.5 s, then more speech, keeps listening", () => {
    let s = listenStart(0);
    s = feed(s, 0.3, 0, 800);
    s = feed(s, 0.01, 800, 1200);
    s = feed(s, 0.3, 2000, 500);
    expect(listenVerdict(s, 2600)).toBe("go");
  });
  it("a click is not speech: it does not arm the silence stop", () => {
    let s = listenStart(0);
    s = listenStep(s, 0.9, 85); // one loud block, 85 ms
    expect(heardSpeech(s)).toBe(false);
    expect(listenVerdict(s, 85 + SILENCE_MS + 10)).toBe("go");
  });
  it("a long gap between blocks counts as one block, not as speech", () => {
    let s = listenStart(0);
    s = listenStep(s, 0.5, 5000);
    expect(heardSpeech(s)).toBe(false);
  });
});

describe("the nothing-heard rule", () => {
  it("no speech for 8 s stops with nothing", () => {
    let s = listenStart(1000);
    s = feed(s, 0.01, 1000, 7900);
    expect(listenVerdict(s, 1000 + 7999)).toBe("go");
    expect(listenVerdict(s, 1000 + NOTHING_HEARD_MS)).toBe("nothing");
  });
  it("also when no meter block arrives at all", () => {
    expect(listenVerdict(listenStart(0), NOTHING_HEARD_MS)).toBe("nothing");
  });
  it("speech in the first 8 s turns it off: a long talk is not 'nothing'", () => {
    let s = listenStart(0);
    s = feed(s, 0.3, 0, 600);
    s = feed(s, 0.3, 600, 9000);
    expect(listenVerdict(s, 9600)).toBe("go");
  });
  it("the notice says what to do", () => {
    expect(NOTHING_HEARD).toBe("I didn't hear anything. Tap the mic to try again.");
  });
});

describe("a tap in each phase", () => {
  it("does something in every phase but transcribing", () => {
    expect(tapAction("idle")).toBe("start");
    expect(tapAction("asking")).toBe("cancel");
    expect(tapAction("recording")).toBe("stop");
    expect(tapAction("transcribing")).toBe("none");
  });
  it("the labels", () => {
    expect(TAP_TEXT).toBe("Tap to talk");
    expect(LISTENING_TEXT).toBe("Listening. Tap to stop");
  });
});

describe("the send-word parser", () => {
  it.each([
    ["Tell Ravi the meeting moved. Send.", "Tell Ravi the meeting moved."],
    ["Tell Ravi the meeting moved, send", "Tell Ravi the meeting moved"],
    ["the report is ready send it", "the report is ready"],
    ["The report is ready. Send message.", "The report is ready."],
    ["call me back SEND NOW!", "call me back"],
    ["kal ki meeting confirm karo, bhejo", "kal ki meeting confirm karo"],
    ["kal ki meeting confirm karo bhej do.", "kal ki meeting confirm karo"],
    ["कल की मीटिंग पक्की करो। भेजो।", "कल की मीटिंग पक्की करो।"],
    ["Is it ready?  Send", "Is it ready?"],
  ])("%j sends %j", (said, text) => {
    expect(parseSendWord(said)).toEqual({ text, send: true });
  });
  it("send that is not the last word does not send", () => {
    expect(parseSendWord("tell him to send the file")).toEqual({ text: "tell him to send the file", send: false });
    expect(parseSendWord("Send the file to Ravi.")).toEqual({ text: "Send the file to Ravi.", send: false });
  });
  it("a word that only ends in send does not send", () => {
    expect(parseSendWord("the godsend")).toEqual({ text: "the godsend", send: false });
    expect(parseSendWord("we resend")).toEqual({ text: "we resend", send: false });
    expect(parseSendWord("please re-send")).toEqual({ text: "please re-send", send: false });
  });
  it("only a send word leaves no text, so nothing is sent", () => {
    expect(parseSendWord("Send.")).toEqual({ text: "", send: true });
    expect(parseSendWord(" bhejo ")).toEqual({ text: "", send: true });
  });
  it("plain words pass through", () => {
    expect(parseSendWord("  hello there ")).toEqual({ text: "hello there", send: false });
  });
});

describe("source fences", () => {
  const button = read("components/VoiceInputButton.tsx");
  const hook = read("hooks/useVoiceDictation.ts");
  const chat = read("components/AgentChat.tsx");
  it("no state of the button waits on a pointerup (the Rung 0 stuck button)", () => {
    expect(button).not.toContain("onPointerUp");
    expect(button).not.toContain("setPointerCapture");
    expect(button).not.toContain("held.current");
  });
  it("one click handler maps the tap; Space and Enter click a button natively", () => {
    expect(button).toContain("tapAction(");
    expect(button).toContain("onClick=");
    expect(button).not.toContain("onKeyUp");
  });
  it("the hold-to-talk popover is gone", () => {
    expect(button).not.toContain("data-chat-voice-popover");
    expect(button).not.toContain("Hold to talk");
  });
  it("Escape still discards, with the page-level listener for a mouse tap", () => {
    expect(button).toContain('document.addEventListener("keydown"');
    expect(button).toContain('document.removeEventListener("keydown"');
  });
  it("the hook feeds the meter to the listen rules and stops on the verdict", () => {
    expect(hook).toContain("listenStep(");
    expect(hook).toContain("listenVerdict(");
    expect(hook).toContain("NOTHING_HEARD");
    expect(hook).toContain("parseSendWord(");
  });
  it("the composer sends a dictation that ends in a send word, through the one submit", () => {
    expect(chat).toContain("dictationSendRef");
    expect(chat).toContain("composerFormRef.current?.requestSubmit()");
    expect(chat).toContain("<form ref={composerFormRef} onSubmit={handleSubmit}");
  });
  it("no new flag: it sits on the same availability gate as before", () => {
    expect(chat).toContain("voiceAvailability.shown && (");
    expect(button).not.toMatch(/FLAG|_ORGS/);
  });
});
