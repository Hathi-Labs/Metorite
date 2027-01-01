"use client";

/**
 * "Run agents on this machine" (FORGE-8d-1, task 6831, and FORGE-8f-2, task 7000). Spec:
 * `project-docs/specs/metorite_forge.md` §14.2, D1 to D14.
 *
 * - `RunAgentsHere`: the form, then three steps with one code. It takes
 *   props only and reads no switch, so another page can mount it (CLD-2). The
 *   host opens it only when `runAgentsReady` says yes.
 * - `RunAgentsRow`: the section of the "AI agents" page, with its dialog and the
 *   commands to open, update and remove the program (FORGE-8g, task 7149).
 *
 * ⚠️ The two raw tokens live in the state of `RunAgentsHere`, which unmounts
 * when the dialog closes. They are in no URL, no storage, no log and no cached
 * list. `BoxConnect.test.tsx` scans this file. The requests and the rules are in
 * `../lib/runAgents.ts`. This file holds no timer: the poll is in
 * `../lib/boxSeen.ts`, and it gets the id of a connection and never a token.
 */

import { useCallback, useEffect, useRef, useState, type MutableRefObject, type ReactNode } from "react";

import { ProjectPicker } from "@/app/projects/components/ProjectPicker";
import { pathLabel, pickerNodes } from "@/app/projects/lib/pickerTree";
import type { ProjectNode } from "@/app/projects/lib/tree";
import Icon from "@/components/Icon";
import Tabs from "@/components/Tabs";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { productName } from "@/lib/brand";

import { dayText, listMine, type AgentConnection } from "../lib/agents";
import {
  DEFAULT_MACHINE_NAME,
  MACHINE_NAME_MAX,
  MACHINE_SEEN_WORDS,
  OPEN_COMMAND,
  REMOVE_COMMAND,
  FOLDER_NOTE,
  SETUP_SYSTEMS,
  STATUS_COMMAND,
  allowCommand,
  closedWords,
  freeName,
  installCommand,
  leftWords,
  REVOKED_WORDS,
  machineNameProblem,
  machineReady,
  makePair,
  runAgentsReady,
  setupCode,
  stepLeft,
  systemOf,
  type Leftover,
  type MachinePair,
  type SetupSystem,
  type StepLeft,
} from "../lib/runAgents";
import { useCopy, useTokenCloseGuard } from "./BoxConnect";
import { BoxSeenStatus, useBoxSeen } from "./BoxSeen";

export const RUN_AGENTS_TITLE = "Set up a machine";
/** The question of the close. */
export const CLOSE_ASK_CODE = "You will not see this code again. Close anyway?";
const NO_PROJECT = "No project yet";
const PROJECT_MISSING = "Choose the project that agents work on here.";
const PROJECTS_NOT_READ = "Your projects did not load. Close this dialog and try again.";
/** One empty tree, so a render does not seed the picker again. */
const NO_ROOTS: readonly ProjectNode[] = [];

// ── The steps ──────────────────────────────────────────────────────────────

/** With `options`, a line breaks before an option such as `--label`, and never inside it. */
export function Command({ text, label, options = false }: { text: string; label: string; options?: boolean }) {
  const copy = useCopy();
  return (
    <div className="flex items-center gap-2">
      <code
        data-testid="run-agents-command"
        className="min-w-0 flex-1 whitespace-pre-wrap break-words rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs"
      >
        {options
          ? text.split(/(?<=\s)(--[\w-]+)/).map((part, i) =>
              i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part,
            )
          : text}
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

/** The one code, with one Copy. It holds both tokens, so the warnings say what it can do. */
function CodeField({ code, stops, main, onCopied }: { code: string; stops: string; main: boolean; onCopied: () => void }) {
  const copy = useCopy();
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2">
        <Input
          readOnly
          value={code}
          aria-label="Setup code"
          data-testid="run-agents-code"
          autoComplete="off"
          spellCheck={false}
          onFocus={(e) => e.currentTarget.select()}
          className="min-w-0 flex-1 font-mono"
        />
        <Button variant={main ? "primary" : "secondary"} size="sm" icon="Copy" onClick={() => copy(code, "Code", onCopied)} aria-label="Copy the setup code">
          Copy
        </Button>
      </div>
      <p className="flex items-start gap-1.5 text-xs text-warning">
        <Icon name="TriangleAlert" size={14} className="mt-px shrink-0" />
        <span>Copy it now. You cannot see it again. Do not paste it into a chat or a screenshot.</span>
      </p>
      <Note>Nothing shows on the machine while you paste. The code stops on {stops}.</Note>
    </div>
  );
}

const SYSTEM_NOTES: Record<SetupSystem, string> = {
  windows: "Open PowerShell from the Start menu, and not as an administrator. Paste the line and press Enter.",
  macos: "Open the Terminal app as yourself. Paste the line and press Enter.",
  linux: "Open a terminal as yourself, and not as root. Paste the line and press Enter.",
  server: "Sign in to the server first. Then paste the line and press Enter. Only root there? The command stops, and it shows how to make a user.",
};

/** The three steps with the one code. It draws only when both tokens exist (D7). */
export function RunAgentsSteps({
  pair,
  projectId,
  onDone,
  holdRef,
  initialSystem,
  initialLeft = null,
}: {
  pair: MachinePair;
  projectId: string;
  onDone: () => void;
  /** True until the code is copied, so a close asks first. */
  holdRef?: MutableRefObject<boolean>;
  /** For a render without a browser. */
  initialSystem?: SetupSystem;
  initialLeft?: StepLeft | null;
}) {
  const [system, setSystem] = useState<SetupSystem>(
    () => initialSystem ?? systemOf(typeof navigator === "undefined" ? "" : navigator.userAgent),
  );
  const copied = useRef(false);
  // The machine called, and one step is left before an agent can start.
  const [left, setLeft] = useState<StepLeft | null>(initialLeft);
  // D12: the poll gets the id of the runner row and never a token.
  const ready = useCallback((row: AgentConnection) => machineReady(row, projectId), [projectId]);
  // The last read had no row of this machine, so a person revoked it.
  const [revoked, setRevoked] = useState(false);
  const between = useCallback(
    (row: AgentConnection | null) => {
      setLeft(row ? stepLeft(row, projectId) : null);
      setRevoked(row === null);
    },
    [projectId],
  );
  const seen = useBoxSeen(pair.runner.connection_id, false, ready, between);
  useEffect(() => {
    if (holdRef) holdRef.current = !copied.current;
    return () => {
      if (holdRef) holdRef.current = false;
    };
  }, [holdRef]);
  const took = () => {
    copied.current = true;
    if (holdRef) holdRef.current = false;
  };
  const command = installCommand(SETUP_SYSTEMS.find((s) => s.id === system)?.os ?? "linux");
  const step = seen === "connected" ? null : left;
  return (
    <div data-testid="run-agents-steps" className="flex flex-col gap-4">
      <ol className="flex list-decimal flex-col gap-4 pl-5 text-sm text-foreground">
        <Step id="run" title={`On ${pair.agent.name}, run this command.`}>
          <Tabs
            variant="segmented"
            chrome="inline"
            tabs={SETUP_SYSTEMS.map((s) => ({ id: s.id, label: s.label }))}
            activeTab={system}
            onTabChange={(id) => setSystem(id as SetupSystem)}
          />
          {command ? <Command text={command} label="Copy the install command" /> : null}
          <Note>
            {SYSTEM_NOTES[system]} The machine needs Node 20 or newer, git, and Claude Code that is signed in. If it says that
            the machine is signed in already, type n and press Enter.
          </Note>
        </Step>
        <Step id="paste" title="When it asks for the setup code, paste this one.">
          <CodeField code={setupCode(pair, projectId)} stops={dayText(pair.runner.expires_at)} main={seen !== "connected"} onCopied={took} />
        </Step>
        <Step id="folder" title="When it asks for a folder, give the folder of your project.">
          <Note>Then say if agents may run commands there, such as tests. You choose both on the machine.</Note>
        </Step>
      </ol>
      {/* One region that stays, so a screen reader hears each change. */}
      <BoxSeenStatus state={seen} words={revoked ? REVOKED_WORDS : step ? leftWords(step) : MACHINE_SEEN_WORDS} />
      {step === "folder" ? (
        <div data-testid="run-agents-folder-left" className="flex flex-col gap-1.5">
          <Command options text={allowCommand(projectId)} label="Copy the folder command" />
          <Note>{FOLDER_NOTE}</Note>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
        <Note>
          To remove it from the machine later, run <code className="font-mono">{REMOVE_COMMAND}</code> there.
        </Note>
        {/* One main button: Copy while the setup runs, and Done when the machine is ready. */}
        <Button variant={seen === "connected" ? "primary" : "secondary"} size="sm" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

// ── The project choice ─────────────────────────────────────────────────────

/**
 * The one project, with the picker of the Move dialog. It is drawn IN the
 * dialog: a panel outside it loses the caret of its search box to the focus trap.
 */
export function ProjectChoice({
  roots,
  value,
  disabled,
  onChange,
  initialPicking = false,
  missing = false,
}: {
  /** `undefined` while the list loads, `null` when it did not load. */
  roots: readonly ProjectNode[] | null | undefined;
  value: string | null;
  /** True while the tokens are made. It closes an open picker too, so the project cannot change. */
  disabled: boolean;
  onChange: (id: string | null) => void;
  /** Starts with the picker open, for a render without a press. */
  initialPicking?: boolean;
  /** The member pressed with no project. */
  missing?: boolean;
}) {
  const [picking, setPicking] = useState(initialPicking);
  const node = value ? pickerNodes(roots ?? NO_ROOTS).find((n) => n.id === value) : undefined;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">Project</span>
      {picking && roots && !disabled ? (
        // Enter in the search box picks a row. It never sends the form.
        <div onKeyDown={(e) => (e.key === "Enter" && e.target instanceof HTMLInputElement ? e.preventDefault() : undefined)}>
          <ProjectPicker
            roots={roots}
            value={value ?? ""}
            autoFocus
            label="Project of the agents"
            emptyTree="You have no project yet. Make one in Projects, then come back."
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
      {/* The key makes it a new element, so a screen reader says it after a press. */}
      <span
        key={missing ? "missing" : "note"}
        role={missing ? "alert" : undefined}
        className={`text-xs ${roots === null || missing ? "text-destructive" : "text-muted-foreground"}`}
      >
        {roots === null
          ? PROJECTS_NOT_READ
          : missing
            ? PROJECT_MISSING
            : "Agents start on the tasks of this project. They also see the projects in it, and no other."}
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
  // The project turns red after a press only, not when the member leaves the name.
  const [tried, setTried] = useState(false);
  // The project of the press that runs now. The form shows it, whatever the choice holds.
  const [pressed, setPressed] = useState<{ projectId: string } | null>(null);
  const busy = pressed !== null;
  const [error, setError] = useState<string | null>(null);
  // The raw tokens. They live here only, and they go when this component unmounts.
  // The project beside them is the one that the agent token has.
  const [made, setMade] = useState<{ pair: MachinePair; projectId: string } | null>(null);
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
    setTried(true);
    if (problem || !projectId || pressing.current) return;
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
        Agents can start on this machine when you press “Ask an agent”, also when your editor is closed.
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
      <ProjectChoice
        roots={roots}
        value={pressed ? pressed.projectId : projectId}
        disabled={busy}
        onChange={setProjectId}
        missing={tried && !projectId}
      />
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
          {error ? "Try again" : "Set up the machine"}
        </Button>
      </div>
    </form>
  );
}

// ── The entry ──────────────────────────────────────────────────────────────

const MANAGE_NOTES: Record<SetupSystem, string> = {
  windows: "On that machine, open PowerShell from the Start menu. Paste one of these lines and press Enter.",
  macos: "On that machine, open the Terminal app. Paste one of these lines and press Enter.",
  linux: "On that machine, open a terminal. Paste one of these lines and press Enter.",
  server: "Sign in to the server first. Then paste one of these lines and press Enter.",
};

/** The three commands of a machine that is set up (FORGE-8g). None holds a token or a name. */
export function MachineCommands({ initialSystem }: { initialSystem?: SetupSystem }) {
  const [system, setSystem] = useState<SetupSystem>(
    () => initialSystem ?? systemOf(typeof navigator === "undefined" ? "" : navigator.userAgent),
  );
  const update = installCommand(SETUP_SYSTEMS.find((s) => s.id === system)?.os ?? "linux");
  return (
    <div data-testid="run-agents-manage" className="flex flex-col gap-4 pt-2">
      <Tabs
        variant="segmented"
        chrome="inline"
        tabs={SETUP_SYSTEMS.map((s) => ({ id: s.id, label: s.label }))}
        activeTab={system}
        onTabChange={(id) => setSystem(id as SetupSystem)}
      />
      <Note>{MANAGE_NOTES[system]}</Note>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-foreground">{system === "server" ? "See its state" : "Open its screen"}</span>
        <Command
          text={system === "server" ? STATUS_COMMAND : OPEN_COMMAND}
          label={system === "server" ? "Copy the state command" : "Copy the open command"}
        />
      </div>
      {update ? (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-foreground">Update it</span>
          <Command text={update} label="Copy the update command" />
          <Note>This is the install command. When it asks, press Enter to keep the sign-in.</Note>
        </div>
      ) : null}
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-foreground">Remove it</span>
        <Command text={REMOVE_COMMAND} label="Copy the remove command" />
        <Note>Then disconnect the machine on this page, under Connected computers. Your projects on the machine stay.</Note>
      </div>
      <Note>If the terminal does not find foreman, use its full path. The last lines of the installer show it.</Note>
    </div>
  );
}

/**
 * The section on the "AI agents" page (FORGE-8g). It draws nothing until each of the four
 * switches says yes (D1), so the page stays as it was while one is off.
 * `initialReady` skips the probes, for a render without effects.
 */
export function RunAgentsRow({
  quickStart,
  onMade,
  initialReady,
  initialMore = false,
}: {
  /** `FORGE_ORGS`, as the list of the member says it. */
  quickStart: boolean;
  onMade: () => void;
  initialReady?: boolean;
  /** Starts with the commands open, for a render without a press. */
  initialMore?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [ready, setReady] = useState(initialReady ?? false);
  const close = useCallback(() => setOpen(false), []);
  const guard = useTokenCloseGuard(close, CLOSE_ASK_CODE);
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
    <section
      aria-labelledby="agents-run-here-title"
      data-testid="agents-run-here"
      className="flex flex-col gap-4 rounded-lg border border-border bg-card p-4 sm:p-5"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex min-w-0 items-start gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <Icon name="Monitor" size={18} />
          </div>
          <div className="min-w-0">
            <h2 id="agents-run-here-title" className="text-sm font-semibold text-foreground">
              Run agents on your own machine
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Install {productName()} Foreman on your computer or on a server. It is a small program that starts an agent there
              when you press “Ask an agent”, also when your editor is closed.
            </p>
          </div>
        </div>
        <Button variant="primary" size="sm" icon="Download" className="shrink-0 self-start" onClick={() => setOpen(true)}>
          Set up a machine
        </Button>
      </div>
      <dl className="grid gap-4 sm:grid-cols-2">
        <div>
          <dt className="text-xs font-semibold text-foreground">What the machine needs</dt>
          <dd className="mt-1 text-xs text-muted-foreground">
            Windows, macOS or Linux, with Node 20 or newer, git, and Claude Code that is signed in.
            The install command tells you when one of these programs is missing.
          </dd>
        </div>
        <div>
          <dt className="text-xs font-semibold text-foreground">What you do</dt>
          <dd className="mt-1 text-xs text-muted-foreground">
            Run one command, paste one code, and choose the folder of your project.
          </dd>
        </div>
      </dl>
      <CollapsibleSection label="Open, update or remove it" defaultOpen={initialMore}>
        <MachineCommands />
      </CollapsibleSection>
      <Modal open={open} onClose={guard.request} title={RUN_AGENTS_TITLE} icon="Bot" size="lg">
        {/* Mounted only while open, so the tokens leave state on close. */}
        {open ? (
          <div className="p-4">
            <RunAgentsHere onClose={close} onDone={guard.request} onMade={onMade} holdRef={guard.holdRef} />
          </div>
        ) : null}
      </Modal>
      {guard.dialog}
    </section>
  );
}
