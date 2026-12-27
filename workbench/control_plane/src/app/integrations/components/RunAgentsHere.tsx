"use client";

/**
 * "Run agents on this machine" (FORGE-8d-1, task 6831). Spec:
 * `project-docs/specs/metorite_forge.md` §14.2, D1 to D14.
 *
 * - `RunAgentsHere`: the form, then the steps with the two tokens. It takes
 *   props only and reads no switch, so another page can mount it (CLD-2). The
 *   host opens it only when `runAgentsReady` says yes.
 * - `RunAgentsRow`: the entry of the "AI agents" page, with its dialog.
 *
 * ⚠️ The two raw tokens live in the state of `RunAgentsHere`, which unmounts
 * when the dialog closes. They are in no URL, no storage, no log and no cached
 * list. `BoxConnect.test.tsx` scans this file. The requests and the rules are in
 * `../lib/runAgents.ts`. This file holds no timer: the poll is in
 * `../lib/boxSeen.ts`, and it gets the id of a connection and never a token.
 */

import { useCallback, useEffect, useRef, useState, type MutableRefObject, type ReactNode } from "react";

import { ProjectPicker, type PickerLeadGroup } from "@/app/projects/components/ProjectPicker";
import { pathLabel, pickerNodes } from "@/app/projects/lib/pickerTree";
import type { ProjectNode } from "@/app/projects/lib/tree";
import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { productName } from "@/lib/brand";

import { dayText, listMine } from "../lib/agents";
import { MACHINE_OS_LABELS, MACHINE_OS_ORDER, type MachineOs } from "../lib/box";
import {
  DEFAULT_MACHINE_NAME,
  MACHINE_NAME_MAX,
  MACHINE_SEEN_WORDS,
  REMOVE_COMMAND,
  allowCommand,
  closedWords,
  freeName,
  installCommand,
  machineNameProblem,
  machineSeen,
  makePair,
  runAgentsReady,
  type Leftover,
  type MachinePair,
} from "../lib/runAgents";
import { TokenField, useCopy, useTokenCloseGuard } from "./BoxConnect";
import { BoxSeenStatus, useBoxSeen } from "./BoxSeen";

export const RUN_AGENTS_TITLE = "Run agents on this machine";
/** The question of the close. This dialog holds two tokens. */
export const CLOSE_ASK_BOTH = "You will not see these tokens again. Close anyway?";
const NO_PROJECT = "Each team project that you can see";
/** One empty tree, so a render does not seed the picker again. */
const NO_ROOTS: readonly ProjectNode[] = [];
const LEAD: readonly PickerLeadGroup[] = [
  { key: "none", rows: [{ value: "", label: NO_PROJECT, icon: <Icon name="Layers" size={14} aria-hidden /> }] },
];

// ── The steps ──────────────────────────────────────────────────────────────

export function Command({ text, label }: { text: string; label: string }) {
  const copy = useCopy();
  return (
    <div className="flex items-center gap-2">
      <code
        data-testid="run-agents-command"
        className="min-w-0 flex-1 whitespace-pre-wrap break-words rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs"
      >
        {text}
      </code>
      <Button variant="ghost" size="icon-sm" icon="Copy" onClick={() => copy(text, "Command")} aria-label={label} />
    </div>
  );
}

export function Step({ id, title, children }: { id: string; title: string; children?: ReactNode }) {
  return (
    <li data-testid={`run-agents-step-${id}`} className="marker:text-muted-foreground">
      <div className="flex min-w-0 flex-col gap-1.5">
        <span>{title}</span>
        {children}
      </div>
    </li>
  );
}

export const Note = ({ children }: { children: ReactNode }) => (
  <span className="text-xs text-muted-foreground">{children}</span>
);

/** The two tokens with the steps. It draws only when both tokens exist (D7). */
export function RunAgentsSteps({
  pair,
  projectId,
  onDone,
  holdRef,
}: {
  pair: MachinePair;
  projectId: string | null;
  onDone: () => void;
  /** True until BOTH tokens are copied, so a close asks first. */
  holdRef?: MutableRefObject<boolean>;
}) {
  const [os, setOs] = useState<MachineOs>("linux");
  const copied = useRef(new Set<string>());
  // D12: the poll gets the id of the runner row and never a token.
  const seen = useBoxSeen(pair.runner.connection_id, false, machineSeen);
  useEffect(() => {
    if (holdRef) holdRef.current = copied.current.size < 2;
    return () => {
      if (holdRef) holdRef.current = false;
    };
  }, [holdRef]);
  const took = (kind: string) => {
    copied.current.add(kind);
    if (holdRef && copied.current.size === 2) holdRef.current = false;
  };
  const command = installCommand(os);
  const picked = allowCommand(projectId).includes("<project id>") === false;
  return (
    <div data-testid="run-agents-steps" className="flex flex-col gap-4">
      <ol className="flex list-decimal flex-col gap-4 pl-5 text-sm text-foreground">
        <Step id="tools" title={`On ${pair.agent.name}, install Node 20 or newer, Claude Code and git.`}>
          <Note>Skip the ones that are there. Sign in to Claude Code one time.</Note>
        </Step>
        <Step id="install" title={`Run this command. It installs ${productName()} Foreman, the program that starts your agents.`}>
          <Tabs
            variant="segmented"
            chrome="inline"
            tabs={MACHINE_OS_ORDER.map((o) => ({ id: o, label: MACHINE_OS_LABELS[o] }))}
            activeTab={os}
            onTabChange={(id) => setOs(id as MachineOs)}
          />
          {command ? <Command text={command} label="Copy the install command" /> : null}
          <Note>
            {os === "windows" ? "Use PowerShell, and not as an administrator." : "Use a terminal as yourself, and not as root."}{" "}
            If it says that the machine is signed in already, type n and press Enter.
          </Note>
        </Step>
        <Step id="agent-token" title="When it asks for the box token, paste this one.">
          <TokenField issued={pair.agent} label="Box token" onCopied={() => took("agent")} />
          <Note>Nothing shows while you paste. To give this token again later, run foreman connect.</Note>
        </Step>
        <Step id="runner-token" title="When it asks for the runner token, paste this one.">
          <TokenField issued={pair.runner} label="Runner token" onCopied={() => took("runner")} />
          <Note>
            To give this token again later, run foreman connect --runner. Both tokens stop on{" "}
            {dayText(pair.runner.expires_at)}.
          </Note>
        </Step>
        <Step id="allow" title="Choose a folder where agents may work. No agent starts before this step.">
          <Command text={allowCommand(projectId)} label="Copy the folder command" />
          <Note>
            Put your folder and a short name in place of the examples.
            {picked
              ? null
              : ` The project id is the long id with 4 dashes in the address of the project in ${productName()}.`}
          </Note>
        </Step>
      </ol>
      <BoxSeenStatus state={seen} words={MACHINE_SEEN_WORDS} />
      <div className="flex flex-col gap-1.5 border-t border-border pt-4">
        <span className="text-xs text-muted-foreground">To remove all of it from the machine later:</span>
        <Command text={REMOVE_COMMAND} label="Copy the remove command" />
      </div>
      <div className="flex justify-end">
        <Button variant="primary" size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

// ── The project choice ─────────────────────────────────────────────────────

/**
 * One optional project, with the picker of the Move dialog. It is drawn IN the
 * dialog: a panel outside it loses the caret of its search box to the focus trap.
 */
export function ProjectChoice({
  roots,
  value,
  disabled,
  onChange,
  initialPicking = false,
}: {
  /** `undefined` while the list loads, `null` when it did not load. */
  roots: readonly ProjectNode[] | null | undefined;
  value: string | null;
  /** True while the tokens are made. It closes an open picker too, so the project cannot change. */
  disabled: boolean;
  onChange: (id: string | null) => void;
  /** Starts with the picker open, for a render without a press. */
  initialPicking?: boolean;
}) {
  const [picking, setPicking] = useState(initialPicking);
  const node = value ? pickerNodes(roots ?? NO_ROOTS).find((n) => n.id === value) : undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">Project (optional)</span>
      {picking && roots && !disabled ? (
        // Enter in the search box picks a row. It never sends the form.
        <div onKeyDown={(e) => (e.key === "Enter" && e.target instanceof HTMLInputElement ? e.preventDefault() : undefined)}>
          <ProjectPicker
            roots={roots}
            lead={LEAD}
            value={value ?? ""}
            autoFocus
            label="Project of the agents"
            emptyTree="You have no project yet."
            listClass="max-h-48"
            onPick={(id) => {
              onChange(id || null);
              setPicking(false);
            }}
          />
        </div>
      ) : (
        <div
          data-testid="run-agents-project"
          className="flex min-h-10 items-center gap-2 rounded-md border border-border bg-background/40 px-2.5 py-1.5"
        >
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="truncate text-sm text-foreground">{node?.name ?? NO_PROJECT}</span>
            {node && node.path.length > 0 ? (
              <span className="truncate text-[10px] text-muted-foreground">{pathLabel(node.path)}</span>
            ) : null}
          </span>
          {roots === null ? null : (
            <Button
              variant="ghost"
              size="sm"
              type="button"
              loading={roots === undefined}
              disabled={disabled || roots === undefined}
              onClick={() => setPicking(true)}
            >
              Choose a project
            </Button>
          )}
        </div>
      )}
      <span className="text-xs text-muted-foreground">
        {roots === null
          ? "Your projects did not load. You can go on, and the agents then see each team project that you can see."
          : node
            ? "The agents on this machine see this project and the projects in it, and no other."
            : "Choose one, and the agents on this machine see that project and the projects in it, and no other."}
      </span>
    </div>
  );
}

// ── The dialog ─────────────────────────────────────────────────────────────

/** The form, then the steps. Mount it only while the dialog is open, so the tokens leave state on close. */
export function RunAgentsHere({
  onClose,
  onMade,
  onDone,
  holdRef,
}: {
  onClose: () => void;
  /** The list of the member's agents changed. */
  onMade: () => void;
  /** Done on the steps. Defaults to `onClose`. */
  onDone?: () => void;
  holdRef?: MutableRefObject<boolean>;
}) {
  const toast = useToast();
  const [name, setName] = useState<string | null>(null);
  const [suggested, setSuggested] = useState(DEFAULT_MACHINE_NAME);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [roots, setRoots] = useState<readonly ProjectNode[] | null | undefined>(undefined);
  const [blurred, setBlurred] = useState(false);
  // The project of the press that runs now. The form shows it, whatever the choice holds.
  const [pressed, setPressed] = useState<{ projectId: string | null } | null>(null);
  const busy = pressed !== null;
  const [error, setError] = useState<string | null>(null);
  // The raw tokens. They live here only, and they go when this component unmounts.
  // The project beside them is the one that the agent token has.
  const [made, setMade] = useState<{ pair: MachinePair; projectId: string | null } | null>(null);
  const left = useRef<readonly Leftover[]>([]);
  // The guard of a double press: a second one in the same tick sees it before the state paints.
  const pressing = useRef(false);
  const gone = useRef(false);

  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  useEffect(() => {
    let live = true;
    // The first free name. A failed read keeps the default, and the press checks again.
    void listMine()
      .then((rows) => {
        if (live && rows) setSuggested(freeName(rows));
      })
      .catch(() => undefined);
    void fetch("/api/projects/tree", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const body = (await res.json()) as { rows?: unknown };
        if (live) setRoots(Array.isArray(body.rows) ? (body.rows as ProjectNode[]) : NO_ROOTS);
      })
      .catch(() => {
        if (live) setRoots(null);
      });
    return () => {
      live = false;
    };
  }, []);

  if (made) {
    return <RunAgentsSteps pair={made.pair} projectId={made.projectId} onDone={onDone ?? onClose} holdRef={holdRef} />;
  }

  // The member did not type yet: the suggestion shows, and it can still move to a free name.
  const shown = name ?? suggested;
  const problem = machineNameProblem(shown);

  async function submit(): Promise<void> {
    setBlurred(true);
    if (problem || pressing.current) return;
    pressing.current = true;
    setName(shown);
    const asked = { projectId };
    setPressed(asked);
    setError(null);
    const result = await makePair({ name: shown, ...asked }, { left: left.current, closed: () => gone.current });
    pressing.current = false;
    if (result.ok) {
      setMade({ pair: result.pair, ...asked });
      onMade();
      return;
    }
    left.current = result.left;
    if (result.changed) onMade();
    if (gone.current) {
      // Nobody sees the form now. Speak only when a row can be left.
      if (result.left.length) {
        toast.show({ key: "agents:run-here", variant: "error", title: "The setup stopped", description: closedWords(result.left) });
      }
      return;
    }
    setPressed(null);
    setError(result.message);
  }

  return (
    <form
      data-testid="run-agents-form"
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <p className="text-sm text-foreground">
        Agents can start here when you press “Ask an agent”, also when your editor is closed.
      </p>
      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-muted-foreground">Name of the machine</span>
        <Input
          value={shown}
          maxLength={MACHINE_NAME_MAX}
          disabled={busy}
          aria-invalid={blurred && problem ? true : undefined}
          aria-describedby="run-agents-name-note"
          onChange={(e) => setName(e.target.value)}
          onBlur={() => setBlurred(true)}
          onFocus={(e) => e.currentTarget.select()}
          autoFocus
        />
        <span
          id="run-agents-name-note"
          className={`text-xs ${blurred && problem ? "text-destructive" : "text-muted-foreground"}`}
        >
          {(blurred && problem) || "You choose the machine by this name when you ask an agent."}
        </span>
      </label>
      <ProjectChoice roots={roots} value={pressed ? pressed.projectId : projectId} disabled={busy} onChange={setProjectId} />
      {error ? (
        <p data-testid="run-agents-error" role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button variant="secondary" size="sm" type="button" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button variant="primary" size="sm" type="submit" loading={busy}>
          {error ? "Try again" : "Set up this machine"}
        </Button>
      </div>
    </form>
  );
}

// ── The entry ──────────────────────────────────────────────────────────────

/**
 * The entry on the "AI agents" page. It draws nothing until each of the four
 * switches says yes (D1), so the page stays as it was while one is off.
 * `initialReady` skips the probes, for a render without effects.
 */
export function RunAgentsRow({
  quickStart,
  onMade,
  initialReady,
}: {
  /** `FORGE_ORGS`, as the list of the member says it. */
  quickStart: boolean;
  onMade: () => void;
  initialReady?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [ready, setReady] = useState(initialReady ?? false);
  const close = useCallback(() => setOpen(false), []);
  const guard = useTokenCloseGuard(close, CLOSE_ASK_BOTH);
  useEffect(() => {
    if (initialReady !== undefined) return;
    let live = true;
    void runAgentsReady(quickStart).then((on) => {
      if (live) setReady(on);
    });
    return () => {
      live = false;
    };
  }, [quickStart, initialReady]);
  // An open dialog stays: a switch that goes off must not take the tokens from the member.
  if (!ready && !open) return null;
  return (
    <div
      data-testid="agents-run-here"
      className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4"
    >
      <p className="min-w-0 flex-1 text-xs text-muted-foreground">
        Your own computer or a server can run agents for you, also when your editor is closed.
      </p>
      <Button variant="secondary" size="sm" icon="Bot" onClick={() => setOpen(true)}>
        {RUN_AGENTS_TITLE}
      </Button>
      <Modal open={open} onClose={guard.request} title={RUN_AGENTS_TITLE} icon="Bot" size="lg">
        {/* Mounted only while open, so the tokens leave state on close. */}
        {open ? (
          <div className="p-4">
            <RunAgentsHere onClose={close} onDone={guard.request} onMade={onMade} holdRef={guard.holdRef} />
          </div>
        ) : null}
      </Modal>
      {guard.dialog}
    </div>
  );
}
