"use client";

/**
 * Connect WhatsApp (TC-WA-3, `team_chats.md` §7.12.6).
 *
 * Who does what: an admin reads the words of the risk, ticks "I read this",
 * and scans the QR code with the phone of the company. The dialog then shows
 * "Connected", the name of the number and its groups. The admin picks a group,
 * names who can read it, and confirms that the notice is in the group. An Unlink
 * that deletes photos and files asks first (task 7317).
 *
 * Every decision is in `lib/connect.ts`. The QR code is drawn on a canvas in
 * the browser, from the string of the server. It lives in memory only.
 */

import { toCanvas } from "qrcode";
import { useCallback, useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";
import { SkeletonRows } from "@/components/ui/Skeleton";

import {
  asTeamChatError,
  cancelWhatsApp,
  connectWhatsApp,
  disconnectWhatsApp,
  isAbort,
  linkWhatsAppGroup,
  readWhatsApp,
  readWhatsAppGroups,
  setWhatsAppTeam,
  unlinkWhatsAppGroup,
  type TeamChat,
  type WaGroup,
  type WaStatus,
} from "../lib/api";
import {
  NO_READER_LINE,
  POLL_MS,
  SCAN_STEPS,
  UNLINK_LINE,
  TEAM_WORDS,
  allReaders,
  askDisconnect,
  countsAgain,
  groupSize,
  holeLines,
  lastMessageLine,
  mayLink,
  mayStart,
  pickNotice,
  polls,
  riskWords,
  screenOf,
  stateLine,
  stateTitle,
  stateTone,
  stayingReaders,
  unlinkLineShows,
  unlinkQuestion,
  teamLine,
  type Screen,
} from "../lib/connect";
import { LEFT_LINE, errorWords, keepDays, type Keep, type Person } from "../lib/words";
import { KeepSelect, Notice } from "./FileDialog";
import { UnknownPeople } from "./GroupPeople";
import PeoplePicker from "./PeoplePicker";

type Act = "unlink" | "disconnect";

/**
 * One act at a time in the dialog (task 7317). From the press on Unlink or Disconnect
 * to the end of its read, its question and its request, no other one starts. Else a
 * second press could change the group of an open question.
 */
export interface OneAct {
  /** An act runs, so the other buttons are off. */
  held: boolean;
  /** False when another act runs. The caller then does nothing. */
  start: (who: Act) => boolean;
  /** Ends the act of `who`, and never the one of the other. */
  end: (who: Act) => void;
}

function useOneAct(): OneAct {
  // The ref decides, because two presses can come before the next draw.
  const running = useRef<Act | null>(null);
  const [held, setHeld] = useState(false);
  const start = useCallback((who: Act) => {
    if (running.current) return false;
    running.current = who;
    setHeld(true);
    return true;
  }, []);
  const end = useCallback((who: Act) => {
    if (running.current !== who) return;
    running.current = null;
    setHeld(false);
  }, []);
  return { held, start, end };
}

export default function WhatsAppDialog({
  me,
  filesOn,
  chats,
  first,
  onClose,
  onStatus,
  onLinked,
}: {
  me: Person;
  /** Metorite keeps the photos and the files too, so the words name them. */
  filesOn: boolean;
  /** The groups of the page. A link again keeps the readers of its group. */
  chats: readonly TeamChat[];
  /** The answer that showed the entry, so the dialog opens with no wait. */
  first: WaStatus | null;
  onClose: () => void;
  /** Each new answer, so the entry keeps its label. */
  onStatus: (status: WaStatus) => void;
  /** A group is linked. */
  onLinked: (chat: TeamChat, title: string) => void;
}) {
  const [status, setStatus] = useState<WaStatus | null>(first);
  const [askedRisk, setAskedRisk] = useState(false);
  const [riskRead, setRiskRead] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const one = useOneAct();
  /** The Disconnect question, while it is open. A later answer does not change it. */
  const [asking, setAsking] = useState<{ name: string; words: string } | null>(null);
  const [counting, setCounting] = useState(false);
  const pressed = useRef<HTMLButtonElement>(null);
  const [picked, setPicked] = useState<WaGroup | null>(null);
  const screen = screenOf(status, askedRisk);

  const take = useCallback(
    (next: WaStatus) => {
      setStatus(next);
      onStatus(next);
    },
    [onStatus],
  );

  // A fresh read on each open. The answer of the entry shows until it comes.
  useEffect(() => {
    const stop = new AbortController();
    readWhatsApp(stop.signal).then(take, (err) => {
      if (!isAbort(err)) setError(asTeamChatError(err).message);
    });
    return () => stop.abort();
  }, [take]);

  // While a pairing runs, ask each 2 seconds. A new QR code replaces the old one.
  const polling = polls(screen);
  useEffect(() => {
    if (!polling) return;
    const stop = new AbortController();
    const timer = window.setInterval(() => {
      readWhatsApp(stop.signal).then(take, () => {
        // A lost answer keeps the screen. The next one comes in 2 seconds.
      });
    }, POLL_MS);
    return () => {
      window.clearInterval(timer);
      stop.abort();
    };
  }, [polling, take]);

  async function act(work: () => Promise<WaStatus | void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const next = await work();
      if (next) take(next);
    } catch (err) {
      setError(asTeamChatError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const start = () =>
    act(async () => {
      const next = await connectWhatsApp();
      setAskedRisk(false);
      setRiskRead(false);
      return next;
    });

  async function pressDisconnect() {
    if (!one.start("disconnect")) return;
    setCounting(true);
    const { words, next } = await askDisconnect(filesOn, status, readWhatsApp);
    if (next) take(next);
    setCounting(false);
    if (words) setAsking({ name: (next ?? status)?.name ?? "", words });
    else one.end("disconnect");
  }

  function endDisconnect() {
    setAsking(null);
    one.end("disconnect");
  }

  // A close while my QR code shows ends my pairing. A paired phone stays.
  const close = () => {
    if (screen === "qr" || screen === "starting") void cancelWhatsApp().catch(() => undefined);
    onClose();
  };

  return (
    <Modal
      open
      onClose={close}
      title="WhatsApp"
      description={picked ? undefined : stateTitle(screen)}
      size="md"
    >
      <div className="flex min-h-0 flex-1 flex-col">
        {picked && status ? (
          <PickForm
            group={picked}
            me={me}
            filesOn={filesOn}
            chats={chats}
            onBack={() => setPicked(null)}
            onLinked={(chat) => {
              onLinked(chat, picked.title);
              setPicked(null);
            }}
          />
        ) : (
          <>
            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
              <div className="flex flex-col gap-4">
                {screen === "loading" ? (
                  error ? null : <SkeletonRows count={3} label="Loading WhatsApp" />
                ) : null}
                {screen === "risk" ? (
                  <RiskStep read={riskRead} onRead={setRiskRead} words={riskWords(status)} />
                ) : null}
                {screen === "qr" && status?.qr ? <QrStep qr={status.qr} /> : null}
                {screen === "starting" ? (
                  <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Icon name="Loader2" size={14} className="motion-safe:animate-spin" aria-hidden />
                    Getting the code from WhatsApp…
                  </p>
                ) : null}
                {screen !== "loading" && screen !== "risk" && screen !== "qr" && screen !== "starting" ? (
                  <StateBlock screen={screen} status={status} />
                ) : null}
                {screen === "banned" ? <WordList words={riskWords(status)} /> : null}
                {screen === "connected" && status?.team !== undefined ? (
                  <TeamMessages
                    on={status.team}
                    busy={busy}
                    onSet={(on) => void act(() => setWhatsAppTeam(on))}
                  />
                ) : null}
                {screen === "connected" ? (
                  <>
                    <Groups one={one} onPick={setPicked} />
                    <UnknownPeople />
                  </>
                ) : null}
                {error ? (
                  <p role="alert" className="text-xs text-destructive">
                    {error}
                  </p>
                ) : null}
              </div>
            </div>
            <footer className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-border px-4 py-3">
              {screen === "connected" || screen === "lost" ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="mr-auto"
                  loading={counting}
                  disabled={one.held}
                  onClick={(e) => {
                    pressed.current = e.currentTarget;
                    void pressDisconnect();
                  }}
                >
                  Disconnect
                </Button>
              ) : null}
              {screen === "risk" ? (
                <>
                  <Button type="button" variant="ghost" size="sm" onClick={() => setAskedRisk(false)}>
                    Back
                  </Button>
                  <Button type="button" size="sm" disabled={!riskRead} loading={busy} onClick={() => void start()}>
                    Show the QR code
                  </Button>
                </>
              ) : null}
              {screen === "qr" || screen === "starting" ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  loading={busy}
                  onClick={() => void act(() => cancelWhatsApp())}
                >
                  Cancel
                </Button>
              ) : null}
              {mayStart(screen) ? (
                <>
                  <Button type="button" variant="ghost" size="sm" onClick={close}>
                    Close
                  </Button>
                  <Button type="button" size="sm" onClick={() => setAskedRisk(true)}>
                    {screen === "none" ? "Connect WhatsApp" : screen === "banned" ? "Connect another number" : "Connect again"}
                  </Button>
                </>
              ) : null}
              {screen === "connected" || screen === "lost" || screen === "by_other" || screen === "loading" ? (
                <Button type="button" variant="secondary" size="sm" onClick={close}>
                  Close
                </Button>
              ) : null}
            </footer>
          </>
        )}
      </div>
      {asking ? (
        <ConfirmDialog
          open
          title="Disconnect WhatsApp?"
          subject={asking.name || null}
          body={asking.words}
          confirmLabel="Disconnect"
          defaultFocus="cancel"
          busy={busy}
          finalFocus={pressed}
          onCancel={() => {
            if (!busy) endDisconnect();
          }}
          onConfirm={() => void act(() => disconnectWhatsApp()).then(endDisconnect)}
        />
      ) : null}
    </Modal>
  );
}

// ── The parts ───────────────────────────────────────────────────────────────

function WordList({ words }: { words: readonly string[] }) {
  return (
    <ul className="flex list-disc flex-col gap-1.5 pl-5 text-sm text-foreground marker:text-muted-foreground">
      {words.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

/** Step 1: the words of the risk, before any QR code. */
export function RiskStep({
  read,
  onRead,
  words = riskWords(null),
}: {
  read: boolean;
  onRead: (read: boolean) => void;
  words?: readonly string[];
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start gap-2.5 rounded-lg bg-warning/10 px-3 py-3">
        <Icon name="AlertTriangle" size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium text-foreground">Read this before you connect</p>
          <WordList words={words} />
        </div>
      </div>
      <label className="flex items-center gap-2 text-sm text-foreground">
        <Checkbox checked={read} onChange={(e) => onRead(e.target.checked)} />I read this
      </label>
    </div>
  );
}

/** Step 2: the QR code, drawn in the browser. A new code replaces the old one. */
function QrStep({ qr }: { qr: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!canvas.current) return;
    toCanvas(canvas.current, qr, { errorCorrectionLevel: "L", margin: 2, width: 240 }).then(
      () => setFailed(false),
      () => setFailed(true),
    );
  }, [qr]);
  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-start">
      <canvas
        ref={canvas}
        width={240}
        height={240}
        aria-label="QR code to link the phone"
        role="img"
        className="h-60 w-60 shrink-0 rounded-md border border-border"
      />
      <div className="flex flex-col gap-2">
        <ol className="flex list-decimal flex-col gap-1.5 pl-5 text-sm text-foreground marker:text-muted-foreground">
          {SCAN_STEPS.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ol>
        <p className="text-xs text-muted-foreground">The code changes every few seconds. Keep this window open.</p>
        {failed ? (
          <p role="alert" className="text-xs text-destructive">
            We could not draw the code. Cancel, and try again.
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** The state, the name of the number, the last message and each hole. */
export function StateBlock({ screen, status }: { screen: Screen; status: WaStatus | null }) {
  const line = stateLine(screen);
  const holes = status && screen === "connected" ? holeLines(status.holes) : [];
  return (
    <div className="flex flex-col gap-2" role="status">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={stateTone(screen)} icon={screen === "connected" ? "Check" : undefined}>
          {stateTitle(screen)}
        </Badge>
        {status?.name && (screen === "connected" || screen === "lost") ? (
          <span className="min-w-0 truncate text-sm font-medium text-foreground">{status.name}</span>
        ) : null}
      </div>
      {line ? <p className="text-sm text-muted-foreground">{line}</p> : null}
      {screen === "connected" || screen === "lost" ? (
        <p className="text-xs text-muted-foreground">{lastMessageLine(status?.last_message_at ?? null)}</p>
      ) : null}
      {holes.map((hole) => (
        <p key={hole} className="flex items-start gap-1.5 text-xs text-warning">
          <Icon name="AlertTriangle" size={12} className="mt-0.5 shrink-0" aria-hidden />
          {hole}
        </p>
      ))}
    </div>
  );
}

/**
 * WN-10: let the number write to the team. The words and the tick come first, and
 * a number that was linked for the groups only starts with it off.
 */
export function TeamMessages({ on, busy, onSet }: { on: boolean; busy: boolean; onSet: (on: boolean) => void }) {
  const [read, setRead] = useState(false);
  return (
    <section className="flex flex-col gap-2" aria-label="Messages to your team">
      <h3 className="text-xs font-medium text-foreground">Messages to your team</h3>
      <div className="flex flex-col gap-3 rounded-lg border border-border px-3 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 flex-1 basis-48 text-sm text-foreground" role="status">
            {teamLine(on)}
          </p>
          {on ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              loading={busy}
              onClick={() => {
                setRead(false); // a new "on" needs a new tick
                onSet(false);
              }}
            >
              Turn off
            </Button>
          ) : null}
        </div>
        {on ? null : (
          <>
            <WordList words={TEAM_WORDS} />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-sm text-foreground">
                <Checkbox checked={read} onChange={(e) => setRead(e.target.checked)} />I read this
              </label>
              <Button type="button" variant="secondary" size="sm" disabled={!read} loading={busy} onClick={() => onSet(true)}>
                Turn on
              </Button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

/** Step 3: the groups of the number, each with Pick or Unlink. */
export function Groups({ one, onPick }: { one: OneAct; onPick: (group: WaGroup) => void }) {
  const [groups, setGroups] = useState<WaGroup[] | null>(null);
  /** The flag of the files or of Mira's answers, from the newest list. The one of the page can be older. */
  const [flagOn, setFlagOn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** Why a press did nothing. */
  const [note, setNote] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const [unlinking, setUnlinking] = useState<string | null>(null);
  /** The open question, as it was at its press. No later list changes it. Null count: a group that is gone. */
  const [asking, setAsking] = useState<{ id: string; title: string; count: number | null; answers: boolean } | null>(null);
  const pressed = useRef<HTMLButtonElement>(null);
  const life = useRef<AbortController | null>(null);
  const { start, end } = one;
  // A closed dialog, or a number that lost its line, ends a press that waits. It then unlinks nothing.
  useEffect(() => {
    const here = new AbortController();
    life.current = here;
    return () => {
      here.abort();
      end("unlink");
    };
  }, [end]);
  useEffect(() => {
    const stop = new AbortController();
    readWhatsAppGroups(stop.signal).then(
      (found) => {
        setGroups(found.groups);
        setFlagOn(found.filesOn || found.answersOpen);
        setError(null);
      },
      (err) => {
        if (!isAbort(err)) setError(asTeamChatError(err).message);
      },
    );
    return () => stop.abort();
  }, [round]);

  // A file can come in at any minute, and another admin can unlink or turn on Mira's answers.
  // So the press reads the list again while a flag is on, or while a group has one of the two.
  async function press(group: WaGroup) {
    const here = life.current?.signal;
    if (here === undefined || here.aborted || !start("unlink")) return;
    let asks = false;
    setUnlinking(group.id);
    setNote(null);
    try {
      let count: number | null = 0;
      let answers = false;
      if (countsAgain(flagOn, groups ?? [])) {
        const found = await readWhatsAppGroups(here);
        if (here.aborted) return;
        setGroups(found.groups);
        setFlagOn(found.filesOn || found.answersOpen);
        setError(null);
        const now = found.groups.find((g) => g.id === group.id);
        if (now && !now.linked) {
          setNote(errorWords("not_linked"));
          return;
        }
        count = now ? (now.live_files ?? 0) : null;
        answers = (now ?? group).answers_on === true;
      }
      if (count === 0 && !answers) {
        await unlinkWhatsAppGroup(group.id);
        setRound((n) => n + 1);
      } else {
        // The question holds the act until its answer.
        asks = true;
        setAsking({ id: group.id, title: group.title, count, answers });
      }
    } catch (err) {
      if (!isAbort(err)) setError(asTeamChatError(err).message);
    } finally {
      setUnlinking(null);
      if (!asks && !here.aborted) end("unlink");
    }
  }

  function endQuestion() {
    setAsking(null);
    end("unlink");
  }

  async function confirm(id: string) {
    const here = life.current?.signal;
    setUnlinking(id);
    try {
      await unlinkWhatsAppGroup(id);
      setRound((n) => n + 1);
    } catch (err) {
      setError(asTeamChatError(err).message);
    } finally {
      setUnlinking(null);
      if (!here?.aborted) endQuestion();
    }
  }

  return (
    <section className="flex flex-col gap-2" aria-label="Groups of the number">
      <h3 className="text-xs font-medium text-foreground">Groups of this number</h3>
      {groups === null && !error ? <SkeletonRows count={3} label="Loading the groups" /> : null}
      {groups !== null && groups.length === 0 ? (
        <p className="text-sm text-muted-foreground">This number is in no group yet.</p>
      ) : null}
      {groups && groups.length > 0 ? (
        <ul className="flex flex-col divide-y divide-border rounded-lg border border-border">
          {groups.map((g) => (
            <li key={g.id} className="flex items-center gap-3 px-3 py-2">
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-sm text-foreground" title={g.title}>
                  {g.title || "A group with no name"}
                </span>
                <span className="text-xs text-muted-foreground">
                  {g.left ? LEFT_LINE : groupSize(g.size)}
                  {g.file_channel_id ? " · Also here from a file" : ""}
                </span>
              </div>
              {g.linked ? (
                <>
                  <Badge tone="success" size="xs">
                    Linked
                  </Badge>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    loading={unlinking === g.id}
                    disabled={one.held}
                    aria-label={`Unlink ${g.title}`}
                    onClick={(e) => {
                      pressed.current = e.currentTarget;
                      void press(g);
                    }}
                  >
                    Unlink
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  aria-label={`Pick ${g.title}`}
                  disabled={one.held}
                  onClick={() => {
                    // A press on Unlink or Disconnect in the same moment comes first.
                    if (!start("unlink")) return;
                    end("unlink");
                    onPick(g);
                  }}
                >
                  Pick
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {error ? (
        <div className="flex items-center gap-2">
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
          <Button type="button" variant="ghost" size="sm" onClick={() => setRound((n) => n + 1)}>
            Try again
          </Button>
        </div>
      ) : null}
      {note ? (
        <p role="status" className="text-xs text-muted-foreground">
          {note}
        </p>
      ) : null}
      {unlinkLineShows(groups) ? <p className="text-xs text-muted-foreground">{UNLINK_LINE}</p> : null}
      {asking ? (
        <ConfirmDialog
          open
          title="Unlink this group?"
          subject={asking.title || "A group with no name"}
          body={unlinkQuestion(asking.count, asking.answers).body}
          confirmLabel={unlinkQuestion(asking.count, asking.answers).button}
          defaultFocus="cancel"
          busy={unlinking === asking.id}
          finalFocus={pressed}
          onCancel={() => {
            if (unlinking === null) endQuestion();
          }}
          onConfirm={() => void confirm(asking.id)}
        />
      ) : null}
    </section>
  );
}

/** The form of one group: who can read it, how long, the notice, and the join. */
export function PickForm({
  group,
  me,
  filesOn,
  chats,
  onBack,
  onLinked,
}: {
  group: WaGroup;
  me: Person;
  filesOn: boolean;
  chats: readonly TeamChat[];
  onBack: () => void;
  onLinked: (chat: TeamChat) => void;
}) {
  const [people, setPeople] = useState<Person[]>([]);
  const [keep, setKeep] = useState<Keep>("365");
  /**
   * The words that the admin says they posted. A change of the readers gives
   * other words, also when another admin makes it, so the tick is off again.
   */
  const [postedWords, setPostedWords] = useState<string | null>(null);
  const [join, setJoin] = useState(group.file_channel_id !== null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const stay = stayingReaders(group, join, chats);
  const notice = people.length > 0 && stay !== null ? pickNotice(allReaders(stay, people), me, filesOn) : null;
  const posted = notice !== null && postedWords === notice;
  const goesOn = Boolean(group.kept_channel_id) || (join && group.file_channel_id !== null);

  async function send() {
    if (sending) return;
    if (people.length === 0) {
      setError("Choose one person or more who can read it.");
      return;
    }
    if (!posted) {
      setError("Post the notice in the group, and tick the box.");
      return;
    }
    setSending(true);
    setError(null);
    try {
      const { chat } = await linkWhatsAppGroup({
        group_id: group.id,
        title: group.title,
        readers: people.map((p) => p.email),
        keep_days: keepDays(keep),
        notice_confirmed: true,
        ...(join && group.file_channel_id && !group.kept_channel_id ? { join_channel_id: group.file_channel_id } : {}),
      });
      onLinked(chat);
    } catch (err) {
      setError(asTeamChatError(err).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <form
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4 py-4">
        <p className="truncate text-sm font-medium text-foreground" title={group.title}>
          {group.title || "A group with no name"}
        </p>
        <PeoplePicker
          people={people}
          me={me.email}
          onChange={setPeople}
          already={stay ?? []}
          disabled={sending}
        />
        {group.kept_channel_id ? (
          <p className="text-xs text-muted-foreground">
            This group was linked before. New messages go to the same group, and it keeps its time.
          </p>
        ) : group.file_channel_id ? (
          <label className="flex items-start gap-2 text-sm text-foreground">
            <Checkbox checked={join} onChange={(e) => setJoin(e.target.checked)} className="mt-0.5" />
            <span className="flex flex-col gap-0.5">
              Join the history from the file
              <span className="text-xs text-muted-foreground">
                A group with this name came from a file. New messages go to that group, and it keeps
                its time.
              </span>
            </span>
          </label>
        ) : null}
        {goesOn ? null : (
          <div className="flex flex-col gap-1.5">
            <label htmlFor="wa-keep" className="text-xs font-medium text-foreground">
              Keep messages for
            </label>
            <KeepSelect id="wa-keep" value={keep} onChange={setKeep} disabled={sending} />
          </div>
        )}
        {stay === null ? (
          <p role="alert" className="text-xs text-destructive">
            The people who read this group did not load yet. Wait a minute, or open the page again.
          </p>
        ) : notice === null ? (
          <p className="rounded-lg bg-muted px-3 py-3 text-sm text-muted-foreground">{NO_READER_LINE}</p>
        ) : (
          <>
            <Notice text={notice} />
            <label className="flex items-center gap-2 text-sm text-foreground">
              <Checkbox checked={posted} onChange={(e) => setPostedWords(e.target.checked ? notice : null)} />I posted this notice
              in the group
            </label>
          </>
        )}
        {error ? (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        ) : null}
      </div>
      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        <Button type="button" variant="ghost" size="sm" onClick={onBack} disabled={sending}>
          Back
        </Button>
        <Button type="submit" size="sm" loading={sending} disabled={stay === null || !mayLink(people, posted, sending)}>
          Link group
        </Button>
      </footer>
    </form>
  );
}
