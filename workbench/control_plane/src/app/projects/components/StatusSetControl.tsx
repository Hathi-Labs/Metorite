"use client";

/**
 * Projects · where a project's statuses come from (migration 196).
 *
 * Owner directive 2026-09-06. It sits at the top of the status editor and is
 * the whole of the new model's surface:
 *
 *     ( ) Inherit from Product Engineering
 *     (o) Use its own statuses          [ Copy from… ]
 *
 * ⚠️ **The name on the first line is the PARENT's owner, never this node's.**
 * `info.owner_name` answers "where do the lanes come from today", which is this
 * node itself the moment it owns a set — so using it here produced "Inherit
 * from Mobile App" on Mobile App's own editor (owner report, 2026-09-16). The
 * label has to name where the button would MOVE it, which is
 * `inherit_from_name`. The two agree while a node inherits, which is precisely
 * why the wrong one looked right in every screenshot taken before somebody
 * clicked "Use its own statuses".
 *
 * The model behind it is one sentence — *a project uses the status set of the
 * nearest node at or above it that owns one* — and this control is deliberately
 * the only place it is stated, because a control that says it is better than a
 * paragraph explaining it. Three sentences of prose came OUT of the editor when
 * this went in.
 *
 * ## Why the mapping is inline and not a second dialog
 *
 * Changing which set applies moves tasks between lanes, and the person doing it
 * must see where they land before they agree. That could be a modal over a
 * modal; it is a panel in the same dialog instead, because the lane list behind
 * it is the context that makes the choice readable — you are choosing between
 * two lists, and hiding one of them under a sheet is how the choice gets made
 * blind.
 *
 * ## Two things it will not do
 *
 * **It will not confirm while a row is unset.** The automatic rule fills every
 * row it can (exact name, then the first lane of the same stage), so a blank is
 * a case the rule genuinely could not decide. Guessing there is silent and
 * permanent, and the whole point of asking is to not guess.
 *
 * **It will not offer itself without the right.** `may_switch` is the server's
 * answer for a switch of the set of this project (WS-64 PJM-2), and `may_edit` is
 * its answer for the lanes. Without the right the control renders as a sentence
 * naming what this project uses and who to ask — an act you cannot perform
 * should not look like one you have not tried.
 */

import { ControlLink } from "@/components/ControlLink";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import SelectButton from "@/components/ui/SelectButton";
import { type ProjectNode, nodeKind } from "../lib/tree";
import { ProjectSelect } from "./ProjectSelect";
import { useCallback, useEffect, useMemo, useState } from "react";

import { findMerges, mergeWarning } from "../lib/statusSwitch";
import {
  exceptionsNote,
  hiddenOverridesLine,
  openStatusesLabel,
  overridePath,
  overrideShared,
  overridesHeading,
  readOnlyLine,
  scopeLine,
} from "../lib/statusSetCopy";
import {
  type ProjectRow,
  type StatusSetChange,
  type StatusSetInfo,
  type StatusSetPreview,
  projectsApi,
} from "../lib/api";

interface Props {
  projectId: string;
  /** Refetch the lanes — the set they came from has changed underneath. */
  onSwitched: (summary: string) => void;
  onError: (message: string) => void;
  busy: boolean;
  /**
   * Drawn in the settings pane (PST-1). The pane lists each project that
   * keeps its own set, with a link. The dialog keeps a one-line note.
   */
  inline?: boolean;
  /** Opens one project's own Statuses editor, from a row of the pane's list. */
  onOpenStatuses?: (project: { id: string; name: string }) => void;
}

export function StatusSetControl({
  projectId,
  onSwitched,
  onError,
  busy,
  inline = false,
  onOpenStatuses,
}: Props) {
  const [info, setInfo] = useState<StatusSetInfo | null>(null);
  /** The change being considered, and what it would do. Null = nothing asked. */
  const [pending, setPending] = useState<StatusSetChange | null>(null);
  const [preview, setPreview] = useState<StatusSetPreview | null>(null);
  /** `{old status id: target lane NAME}` — see `projectsApi.setStatusSet`. */
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [working, setWorking] = useState(false);
  const [sources, setSources] = useState<ProjectRow[]>([]);

  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const [set, tree] = await Promise.all([
          projectsApi.statusSet(projectId),
          projectsApi.tree(),
        ]);
        if (!live) return;
        setInfo(set);
        // The whole TREE (owner, 2026-10-10: the picker every other project
        // list uses). This node and the folders are offered but refused, with
        // the reason, by `copyRule` below.
        setSources(tree.rows);
      } catch (err) {
        if (live) onError(String((err as Error).message));
      }
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  /** Rows the human actually has to answer: they carry tasks and they move. */
  /**
   * Which nodes may lend their lanes: only a node that OWNS a set. This one
   * cannot (a copy from yourself is a no-op), a folder holds none
   * (`hasStatusSet`), and a node that inherits would lend its owner's lanes
   * under its own name — or this node's own, a silent no-op (review of #866).
   * Every refused node stays in the tree, with the reason, so the tree keeps
   * its shape. `owns_statuses` absent (an old gateway) refuses nothing more.
   */
  const copyRule = useCallback(
    (node: ProjectNode) =>
      node.id === projectId
        ? "This is the project you are changing."
        : nodeKind(node) === "folder"
          ? "A folder has no statuses of its own."
          : node.owns_statuses === false
            ? "It uses the statuses of a project above it. Pick that one."
            : null,
    [projectId],
  );

  const questions = useMemo(
    () => (preview?.moves ?? []).filter((m) => m.tasks > 0 && !m.unchanged),
    [preview]
  );
  const unanswered = questions.filter((m) => !choices[m.status_id]);

  /**
   * Target lanes that TWO OR MORE source lanes land in, as `[target, sources]`.
   *
   * Read off `choices` rather than off the suggestions, so it tracks what the
   * human has picked: resolving a merge by hand must make the warning go away,
   * and creating one by hand must make it appear.
   */
  const merges = useMemo(
    () => findMerges(questions, choices),
    [questions, choices]
  );

  async function ask(change: StatusSetChange) {
    setWorking(true);
    try {
      const seen = await projectsApi.previewStatusSet(projectId, change);
      // Nothing to move: no card, no confirm. There is nothing to decide, and
      // asking anyway teaches people to click through the card without reading.
      if (seen.moving === 0) {
        await apply(change);
        return;
      }
      setPending(change);
      setPreview(seen);
      setChoices(
        Object.fromEntries(
          seen.moves
            .filter((m) => m.tasks > 0 && !m.unchanged && m.suggested)
            .map((m) => [m.status_id, m.suggested as string])
        )
      );
    } catch (err) {
      onError(String((err as Error).message));
    } finally {
      setWorking(false);
    }
  }

  async function apply(change: StatusSetChange) {
    setWorking(true);
    try {
      const done = await projectsApi.setStatusSet(projectId, {
        ...change,
        mapping: change.mapping ?? choices,
      });
      setPending(null);
      setPreview(null);
      setChoices({});
      setInfo(await projectsApi.statusSet(projectId));
      onSwitched(
        done.moved
          ? `Switched, and moved ${done.moved} task(s).` +
              (done.completed ? ` ${done.completed} now count as complete.` : "") +
              (done.reopened ? ` ${done.reopened} are open again.` : "")
          : "Switched. Nothing needed moving."
      );
    } catch (err) {
      onError(String((err as Error).message));
    } finally {
      setWorking(false);
    }
  }

  if (!info) return null;

  /**
   * WS-42 PST-1 (§9.5). The scope line, and under it the projects that left
   * this set. Every word comes from `statusSetCopy`, so no sentence is built
   * here. ⚠️ It used to write a possessive of the owner name, and a name
   * that ends in "s" then read wrong. The copy module writes no possessive.
   */
  const scope = (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs leading-snug text-foreground">{scopeLine(info)}</p>
      {inline ? (
        <OverrideList info={info} onOpen={onOpenStatuses} />
      ) : exceptionsNote(info) ? (
        <p className="text-[11px] leading-snug text-muted-foreground">
          {exceptionsNote(info)}
        </p>
      ) : null}
    </div>
  );

  // Read-only, and it says who to ask. A person can act on that sentence.
  // "You cannot do this" cannot be acted on at all.
  // PJM-2: a member of this project may switch its set, also when the lanes
  // belong to a space above. An older or a dark server sends no `may_switch`.
  if (!(info.may_switch ?? info.may_edit)) {
    return (
      <div className="flex flex-col gap-1.5 border-b border-border px-3 py-2.5">
        {scope}
        <p className="text-[11px] leading-snug text-muted-foreground">{readOnlyLine(info)}</p>
      </div>
    );
  }

  const disabled = busy || working;

  /**
   * Which option the radios SHOW — the pending choice while one is open.
   *
   * ⚠️ **Without this the click appeared to do nothing.** Seen on a screenshot
   * 2026-09-16: clicking "Inherit from ZZ Shot Space" raised the mapping card,
   * and the radio stayed on "Use its own statuses" — because `info` is the
   * SERVER's answer and nothing had been written yet. Technically honest, and
   * it reads as a dead control. That is most of what the owner meant by
   * *"switching ... I don't think it works properly"*.
   *
   * The card IS the pending state, so the radio should say so too. Cancel
   * clears `pending` and the pair snaps back to what the server holds.
   */
  const showingInherit = pending ? pending.mode === "inherit" : !info.owns;

  return (
    <div className="border-b border-border px-3 py-2.5">
      {/* The scope line leads: whose set this is, and who shares it. While a
          switch waits on the card below, the list steps aside, as the old
          note did. */}
      {pending ? (
        <p className="mb-2 text-xs leading-snug text-foreground">{scopeLine(info)}</p>
      ) : (
        <div className="mb-2.5">{scope}</div>
      )}
      {/* ⚠️ The choice row holds the CHOICE and nothing else.
          "Copy from…" used to sit here as a third flex sibling with `ml-auto`,
          which said two wrong things: that it was a peer of the two options,
          and — once the row wrapped — that it belonged to the right edge of a
          dialog it had no other relationship with. The owner reported it as
          looking "a little odd" (2026-09-16); it is below now, under the
          option it actually depends on. */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
        <Choice
          on={showingInherit}
          disabled={disabled || !info.can_inherit}
          // ⚠️ `inherit_from_name`, NOT `owner_name`. The owner is where the
          // lanes come from TODAY, which is this node itself once it owns a
          // set — so this read "Inherit from Mobile App" while configuring
          // Mobile App. The label must name where the button WOULD take it.
          label={
            info.can_inherit && info.inherit_from_name
              ? `Inherit from ${info.inherit_from_name}`
              : "Inherit from a parent"
          }
          // A space has nothing above it, so this is not a choice it can make.
          // Disabled and explained, never hidden — an absent option reads as a
          // missing feature rather than an impossible one.
          hint={
            info.can_inherit
              ? undefined
              : "A space has nothing above it to inherit from."
          }
          onPick={() => void ask({ mode: "inherit" })}
        />
        <Choice
          on={!showingInherit}
          disabled={disabled}
          label="Use its own statuses"
          // ⚠️ "still here" was true and read as more than it said. The LANES
          // come back; the TASKS do not necessarily. Measured 2026-09-16: a
          // set with "Next up" and "Parked" (both `todo`) switched out to a
          // parent holding one `todo` lane, both landed there, and switching
          // back could not tell them apart again — two lanes in, one lane out.
          // A hint that implies a safe round trip, over an act that is lossy
          // for tasks, is the kind of promise somebody only tests once.
          hint={
            info.owns
              ? undefined
              : info.has_dormant_set
                ? "Its previous lanes come back. Tasks move by name and stage, so they may not."
                : undefined
          }
          onPick={() => void ask({ mode: "own" })}
        />
      </div>

      {/* Subordinate to the option above, and indented to say so. The label is
          a sentence rather than a bare "Copy from…", because the pill alone
          never said what copying would DO — it replaces these lanes with
          another project's, which is a destructive act wearing a dropdown. */}
      {info.owns && !pending ? (
        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 pl-6">
          <span className="text-[11px] text-muted-foreground">
            Start from another project&apos;s lanes:
          </span>
          <div className="w-48">
            <ProjectSelect
              label="Copy statuses from another project"
              prompt="Choose a project…"
              widthClass="w-full"
              disabled={disabled}
              roots={sources}
              rule={copyRule}
              // Stays on the placeholder: this control ACTS rather than
              // holds a value, so binding it to a selection would leave the
              // last project it copied sitting in the box as if it were a
              // setting.
              value=""
              onChange={(next) => {
                if (!next) return;
                void ask({ mode: "own", copy_from: next });
              }}
            />
          </div>
        </div>
      ) : null}

      {/* ⚠️ The one-line brief that stood here moved to the top, as the scope
          line of PST-1. The owner asked for "a short brief ... in very brief"
          (2026-09-16) after meeting this screen cold. What was missing is
          WHOSE lanes these are, and the scope line says it with the count.
          The EXCEPTIONS stay named: the dialog says them in one note, and the
          pane lists them with a link each. */}

      {preview && pending ? (
        <div className="mt-3 rounded-lg border border-border">
          <p className="border-b border-border px-3 py-2 text-xs font-medium text-foreground">
            Move {preview.moving} task(s) into the new statuses
          </p>
          {/* The rule, where the reader meets its RESULT. Every row below is
              pre-filled by it, and a table of pre-chosen answers with no
              stated rule reads as a machine deciding for you. */}
          <p className="border-b border-border px-3 py-1.5 text-[11px] leading-snug text-muted-foreground">
            Each lane goes to one with the same name, or else the first at the
            same stage. Change any row before you confirm.
          </p>
          <div className="max-h-56 overflow-y-auto">
            <table className="w-full text-xs">
              <tbody>
                {questions.map((m) => (
                  <tr key={m.status_id} className="border-b border-border/60">
                    <td className="px-3 py-1.5 text-foreground">{m.name}</td>
                    <td className="px-2 py-1.5 tabular-nums text-muted-foreground">
                      {m.tasks}
                    </td>
                    <td className="py-1 pr-3">
                      <SelectButton
                        label={`Where ${m.name} lands`}
                        widthClass="w-full"
                        value={choices[m.status_id] ?? ""}
                        onChange={(next) =>
                          setChoices((c) => ({ ...c, [m.status_id]: next }))
                        }
                        options={[
                          { value: "", label: "Pick a status…" },
                          ...preview.lanes.map((lane) => ({
                            value: lane.name,
                            label: lane.name,
                          })),
                        ]}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* ⚠️ A MERGE is one-way, and the table cannot show it.
              Each row reads correctly on its own — two rows both pointing at
              "Waiting" are two true sentences — and nothing says the two lanes
              become one. That matters because switching back cannot separate
              them again: the lanes return, the tasks stay merged. Measured
              2026-09-16 with "Next up" and "Parked", both `todo`. */}
          {merges.length ? (
            <p className="flex items-start gap-1.5 border-t border-border px-3 py-2 text-xs text-foreground">
              <Icon name="TriangleAlert" className="mt-0.5 h-3 w-3 shrink-0" />
              <span>
                {mergeWarning(merges)}
              </span>
            </p>
          ) : null}

          {/* The one effect that reaches outside Projects, said before the
              click rather than discovered afterwards. */}
          {preview.completing || preview.reopening ? (
            <p className="flex items-start gap-1.5 border-t border-border px-3 py-2 text-xs text-foreground">
              <Icon name="TriangleAlert" className="mt-0.5 h-3 w-3 shrink-0" />
              <span>
                {preview.completing
                  ? `${preview.completing} task(s) will be marked complete.`
                  : ""}
                {preview.completing && preview.reopening ? " " : ""}
                {preview.reopening
                  ? `${preview.reopening} will be re-opened.`
                  : ""}
              </span>
            </p>
          ) : null}

          <div className="flex items-center gap-2 border-t border-border px-3 py-2">
            <Button
              variant="primary"
              size="sm"
              disabled={disabled || unanswered.length > 0}
              // Named, so a disabled button is never a mystery.
              title={
                unanswered.length
                  ? `Still to answer: ${unanswered
                      .map((m) => m.name)
                      .join(", ")}`
                  : undefined
              }
              onClick={() => void apply(pending)}
            >
              Move and switch
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={disabled}
              onClick={() => {
                setPending(null);
                setPreview(null);
                setChoices({});
              }}
            >
              Cancel
            </Button>
            {unanswered.length ? (
              <span className="text-[11px] text-muted-foreground">
                {unanswered.length} still to answer
              </span>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

/**
 * The pane's list of projects that keep their own set (PST-1, §9.5).
 *
 * Each row is one real link. A plain click opens that project's Statuses
 * editor in place, and a modified click opens the project in a new tab
 * (`ControlLink`). Only projects the member can see arrive from the server.
 * The rest are a count, and no name of them is drawn.
 *
 * ⚠️ An old gateway, for a few minutes in a release, sends no `path` and no
 * `used_by`. The row then draws its name alone, and nothing throws.
 */
function OverrideList({
  info,
  onOpen,
}: {
  info: StatusSetInfo;
  onOpen?: (project: { id: string; name: string }) => void;
}) {
  const hidden = hiddenOverridesLine(info);
  const rows = info.overrides ?? [];
  return (
    <div className="flex flex-col gap-1">
      <p className="text-[11px] font-medium text-muted-foreground">{overridesHeading(info)}</p>
      {rows.length > 0 ? (
        <ul className="flex flex-col gap-1">
          {rows.map((row) => {
            const shared = overrideShared(row);
            const path = overridePath(row);
            return (
              <li key={row.id}>
                <ControlLink
                  href={`/projects?project=${encodeURIComponent(row.id)}`}
                  aria-label={openStatusesLabel(row)}
                  onActivate={() => onOpen?.({ id: row.id, name: row.name })}
                  className="flex min-w-0 items-center gap-2 rounded-md border border-border px-2 py-1.5 hover:bg-muted"
                >
                  <Icon name="Columns3" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-xs font-medium text-foreground">{row.name}</span>
                    {path ? (
                      <span className="truncate text-[11px] text-muted-foreground">{path}</span>
                    ) : null}
                  </span>
                  {shared ? (
                    <span className="shrink-0 text-[11px] text-muted-foreground">{shared}</span>
                  ) : null}
                  <Icon name="ChevronRight" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                </ControlLink>
              </li>
            );
          })}
        </ul>
      ) : null}
      {hidden ? <p className="text-[11px] text-muted-foreground">{hidden}</p> : null}
    </div>
  );
}

/** A radio, in the house's own parts rather than a bare `<input>`. */
function Choice({
  on,
  label,
  hint,
  disabled,
  onPick,
}: {
  on: boolean;
  label: string;
  hint?: string;
  disabled: boolean;
  onPick: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={on}
      disabled={disabled || on}
      title={hint}
      onClick={onPick}
      className={`flex items-center gap-2 text-xs ${
        disabled && !on
          ? "cursor-not-allowed text-muted-foreground"
          : "text-foreground"
      }`}
    >
      <span
        className={`h-3.5 w-3.5 shrink-0 rounded-full border ${
          on ? "border-primary bg-primary/20 ring-2 ring-inset ring-primary" : "border-border"
        }`}
      />
      <span>{label}</span>
    </button>
  );
}

export default StatusSetControl;
