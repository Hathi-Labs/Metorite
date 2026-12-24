"use client";

/**
 * What Mira answers in one linked group, for an admin (FO-71b part 5,
 * `whatsapp_assistant_channel.md` §19.3).
 *
 * Who does what: an admin turns the answers on, names the team of the group,
 * picks what Mira may share, and says that the notice is in the group. The
 * other tab says who is in the group. Off is the default, and off keeps
 * nothing: a later turn-on starts with nothing picked and a new notice.
 *
 * The settings go with Save, all at once. A person and a pause change at once.
 */

import { useEffect, useState } from "react";

import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import Checkbox from "@/components/ui/Checkbox";
import Modal from "@/components/ui/Modal";
import SelectButton from "@/components/ui/SelectButton";
import { SkeletonRows } from "@/components/ui/Skeleton";
import Switch from "@/components/ui/Switch";

import {
  KINDS,
  NOTHING_SHARED,
  answersNotice,
  pauseLine,
  peopleLine,
  shareLine,
  toggled,
  toggledKind,
  withinChoices,
} from "../lib/answers";
import {
  asTeamChatError,
  isAbort,
  pauseAnswers,
  readAnswers,
  saveAnswers,
  type AnswerSettings,
  type AnswerShare,
  type TeamChat,
} from "../lib/api";
import type { Person } from "../lib/words";
import { Notice } from "./FileDialog";
import { GroupPeople, Line, useGroupPeople } from "./GroupPeople";

const PANEL = "mira-answers-panel";
const HEADING = "text-xs font-medium text-foreground";
const HINT = "text-xs text-muted-foreground";

export default function AnswersDialog({
  chat,
  me,
  onClose,
  onSaved,
}: {
  chat: TeamChat;
  me: Person;
  onClose: () => void;
  /** The settings are saved. `said` is the words of the result. */
  onSaved: (said: string) => void;
}) {
  const people = useGroupPeople();
  const group = people.groups?.find((g) => g.chat_id === chat.id);
  const waits = group ? group.unmatched : 0;
  const [tab, setTab] = useState<"answers" | "people">(chat.answers === "waiting" ? "people" : "answers");

  const [settings, setSettings] = useState<AnswerSettings | null>(null);
  const [on, setOn] = useState(false);
  const [team, setTeam] = useState<string | null>(null);
  const [share, setShare] = useState<AnswerShare>(NOTHING_SHARED);
  const [tasks, setTasks] = useState<boolean | null>(null);
  const [posted, setPosted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadingTeam, setLoadingTeam] = useState(false);
  const [pausing, setPausing] = useState<"group" | "company" | null>(null);
  const [round, setRound] = useState(0);

  const show = (found: AnswerSettings) => {
    setSettings(found);
    setOn(found.on);
    setTeam(found.team);
    setShare(found.share);
    setTasks(found.tasks);
    setPosted(false);
  };
  useEffect(() => {
    const stop = new AbortController();
    readAnswers(chat.id, undefined, stop.signal).then(show, (err) => {
      if (!isAbort(err)) setError(asTeamChatError(err).message);
    });
    return () => stop.abort();
  }, [chat.id, round]);

  const notice = answersNotice(me);
  const turnsOn = settings !== null && on && !settings.on;
  // Off always works. On needs a team, and a turn-on needs the notice.
  const ready = on ? Boolean(team) && !loadingTeam && (!turnsOn || posted) : settings?.on === true;
  // A change that fails must show here, so nothing closes the page before it ends.
  const held = busy || pausing !== null || people.busy !== null;
  const maySave = settings !== null && ready && !held;
  const line = on ? peopleLine(group) : null;

  async function pickTeam(slug: string) {
    if (!settings) return;
    setLoadingTeam(true);
    setError(null);
    try {
      const { choices } = await readAnswers(chat.id, slug);
      setSettings((s) => s && { ...s, choices });
      setTeam(slug);
      setShare((s) => withinChoices(s, choices));
    } catch (err) {
      setError(asTeamChatError(err).message);
    } finally {
      setLoadingTeam(false);
    }
  }

  /** A pause changes at once, and keeps what the admin picked and did not save. */
  async function pause(where: "group" | "company", paused: boolean) {
    setPausing(where);
    setError(null);
    try {
      const { paused: now } = await pauseAnswers(chat.id, where, paused);
      setSettings((s) => s && { ...s, paused: now });
    } catch (err) {
      setError(asTeamChatError(err).message);
    } finally {
      setPausing(null);
    }
  }

  async function save() {
    if (!settings || busy || (on && !team)) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await saveAnswers(chat.id, { on, team: team ?? "", share, tasks, seen: settings.seen, notice_confirmed: turnsOn && posted });
      const now = !saved.on ? "off" : saved.paused.group || saved.paused.company ? "on, and paused," : "on";
      onSaved(`Saved. Mira's answers are ${now} in ${chat.title}.`);
      onClose();
    } catch (err) {
      const refused = asTeamChatError(err);
      if (refused.code === "changed") {
        // Show what the other admin saved, and never save over it.
        try {
          show(await readAnswers(chat.id));
        } catch (again) {
          setSettings(null);
          setError(asTeamChatError(again).message);
          return;
        }
      }
      // Something in the list is archived now. Show the list again, without it.
      if (refused.code === "team_cannot_open" && team) await pickTeam(team);
      setError(refused.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      onClose={() => {
        if (!held) onClose();
      }}
      title="Mira's answers"
      description={chat.title}
      size="md"
      className="max-h-[calc(100dvh-2rem)]"
    >
      <Tabs
        variant="underline"
        chrome="inline"
        tabs={[
          { id: "answers", label: "Answers" },
          { id: "people", label: "People", count: waits > 0 ? waits : undefined, note: waits > 0 ? `${waits} not known` : undefined },
        ]}
        activeTab={tab}
        panelId={PANEL}
        onTabChange={(id) => setTab(id as typeof tab)}
      />
      <div id={PANEL} role="tabpanel" aria-labelledby={`${PANEL}-tab-${tab}`} className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {tab === "people" ? (
          <GroupPeople chatId={chat.id} people={people} />
        ) : settings === null ? (
          error ? null : <SkeletonRows count={4} label="Loading the settings" />
        ) : (
          <div className="flex flex-col gap-5">
            <div className="flex items-start gap-3">
              <label htmlFor="mira-answers-on" className="flex min-w-0 flex-1 flex-col gap-0.5 text-sm font-medium text-foreground">
                Mira answers in this group
                <span className="text-xs font-normal text-muted-foreground">
                  A person of your company tags Mira, and she answers in the group. Everyone there sees it.
                </span>
              </label>
              <Switch id="mira-answers-on" checked={on} disabled={busy} onChange={setOn} />
            </div>
            {line?.bad ? <Line {...line} /> : null}
            {settings.on && on ? (
              <Pauses paused={settings.paused} pausing={pausing} disabled={busy} onPause={(where, next) => void pause(where, next)} />
            ) : null}
            {!on && settings.on ? (
              <p className={HINT}>Off forgets the team and what Mira may share. To turn it on again, post the notice again.</p>
            ) : null}

            {on ? (
            <div className="flex flex-col items-start gap-1.5">
              <p className={HEADING}>Which team does this group belong to?</p>
              {settings.teams.length === 0 ? (
                <p className={HINT}>Your company has no team yet. Make a team first, and come back.</p>
              ) : (
                <SelectButton
                  label="Team of this group"
                  value={team ?? ""}
                  prompt="Choose a team"
                  options={settings.teams.map((t) => ({ value: t.slug, label: t.name }))}
                  disabled={busy || loadingTeam}
                  onChange={(slug) => void pickTeam(slug)}
                />
              )}
              <p className={HINT}>Mira can share only what this team can open.</p>
            </div>
            ) : null}

            {on && team ? <ShareFields settings={settings} share={share} disabled={busy || loadingTeam} onChange={setShare} /> : null}

            {on && team && tasks !== null ? (
              <div className="flex flex-col gap-1.5">
                <p className={HEADING}>What may people ask Mira to do?</p>
                <label className="flex items-center gap-2 text-sm text-foreground">
                  <Checkbox checked={tasks} disabled={busy} onChange={(e) => setTasks(e.target.checked)} />
                  Make a task
                </label>
                <p className={HINT}>
                  The task waits on a card that only the person who asked can see. Nothing is made until that person says Yes.
                </p>
              </div>
            ) : null}

            {turnsOn ? (
              <div className="flex flex-col gap-3">
                <Notice text={notice} />
                <p className={HINT}>Then pin it, and add it to the description of the group.</p>
                <label className="flex items-center gap-2 text-sm text-foreground">
                  <Checkbox checked={posted} disabled={busy} onChange={(e) => setPosted(e.target.checked)} />I posted and pinned this
                  notice in the group
                </label>
              </div>
            ) : null}
          </div>
        )}
        {error && tab === "answers" ? (
          <div className="mt-3 flex items-center gap-2">
            <p role="alert" className="text-xs text-destructive">
              {error}
            </p>
            {settings === null ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setError(null);
                  setRound((n) => n + 1);
                }}
              >
                Try again
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
      <footer className="flex shrink-0 items-center justify-end gap-2 border-t border-border px-4 py-3">
        {tab === "people" ? (
          <Button type="button" variant="secondary" size="sm" disabled={held} onClick={onClose}>
            Close
          </Button>
        ) : (
          <>
            <Button type="button" variant="secondary" size="sm" disabled={held} onClick={onClose}>
              Cancel
            </Button>
            <Button type="button" size="sm" loading={busy} disabled={!maySave} onClick={() => void save()}>
              Save
            </Button>
          </>
        )}
      </footer>
    </Modal>
  );
}

/** The two pauses. A pause keeps the settings and the notice, and off does not. */
function Pauses({
  paused,
  pausing,
  disabled,
  onPause,
}: {
  paused: AnswerSettings["paused"];
  pausing: "group" | "company" | null;
  disabled: boolean;
  onPause: (where: "group" | "company", paused: boolean) => void;
}) {
  const line = pauseLine(paused);
  const button = (where: "group" | "company", label: string) => (
    <Button
      type="button"
      variant="secondary"
      size="sm"
      icon={paused[where] ? "Play" : "Pause"}
      loading={pausing === where}
      disabled={disabled || pausing !== null}
      onClick={() => onPause(where, !paused[where])}
    >
      {label}
    </Button>
  );
  return (
    <div className="flex flex-col gap-2">
      {line ? <Line bad words={line} /> : null}
      <div className="flex flex-wrap items-center gap-2">
        {button("group", paused.group ? "Start again in this group" : "Pause this group")}
        {button("company", paused.company ? "Start again in every group" : "Pause every group")}
      </div>
    </div>
  );
}

/** What Mira may use beside the words of the group: nothing, until an admin picks it. */
function ShareFields({
  settings,
  share,
  disabled,
  onChange,
}: {
  settings: AnswerSettings;
  share: AnswerShare;
  disabled: boolean;
  onChange: (next: AnswerShare) => void;
}) {
  const { choices, details } = settings;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-0.5">
        <p className={HEADING}>What else may Mira share here?</p>
        <p role="status" className={HINT}>
          {shareLine(share)}
        </p>
      </div>
      <fieldset disabled={disabled} className="flex flex-col gap-1.5">
        <legend className="mb-1.5 text-xs text-muted-foreground">Tasks of these projects</legend>
        {choices.projects.length === 0 ? <p className={HINT}>This team can open no project.</p> : null}
        <div className="flex max-h-44 flex-col gap-1.5 overflow-y-auto">
          {choices.projects.map((p) => (
            <label key={p.id} className="flex items-center gap-2 text-sm text-foreground">
              <Checkbox checked={share.projects.includes(p.id)} onChange={() => onChange({ ...share, projects: toggled(share.projects, p.id) })} />
              <span className="min-w-0 truncate" title={p.name}>
                {p.name}
                {p.parent ? <span className="text-muted-foreground"> · {p.parent}</span> : null}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {choices.records ? (
        <fieldset disabled={disabled} className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-xs text-muted-foreground">Customer records</legend>
          {KINDS.map(({ kind, label }) => (
            <div key={kind} className="flex flex-col gap-1.5">
              <label className="flex items-center gap-2 text-sm text-foreground">
                <Checkbox checked={kind in share.records} onChange={() => onChange(toggledKind(share, kind))} />
                {label}
              </label>
              {kind in share.records ? (
                <div className="flex flex-col gap-1.5 pb-1 pl-6">
                  <p className={HINT}>Mira may say the name. She may also say:</p>
                  <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                    {(details[kind] ?? []).map((d) => (
                      <label key={d.key} className="flex items-center gap-2 text-xs text-foreground">
                        <Checkbox
                          size="sm"
                          checked={share.records[kind].includes(d.key)}
                          onChange={() =>
                            onChange({ ...share, records: { ...share.records, [kind]: toggled(share.records[kind], d.key) } })
                          }
                        />
                        {d.label}
                      </label>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          ))}
        </fieldset>
      ) : null}
    </div>
  );
}
