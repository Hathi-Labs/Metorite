"use client";

/**
 * The Machines panel of the Agents map (MCAP-3, task 4490,
 * `agent_coordination.md` §3.12.19).
 *
 * One row for each machine that reports: the label, the owner, three thin bars
 * (CPU, RAM used, disk busy), the quota chip, the agent count and "Room for N".
 * A row click picks the machine, and the map lights its agents.
 *
 * LIMIT-1c (task 4704): a row of a machine that ran out of Claude capacity
 * shows a red badge under its owner (`MachineLimitBadges`).
 *
 * FLEET-9b (task 5157): a row of a machine with a `last_switch` record ends with
 * the time, the two masked names, the state and the test call of that switch.
 *
 * FLEET-11 (task 5093): a row shows the live account (the hub id, the provider
 * and the plan), the 5-hour and weekly use and the reset times. A row whose live
 * account is live on another machine too shows a warning. The panel names the
 * machine with the most room. Display only: no button starts or assigns.
 *
 * FORGE-W10b (task 6154): a live account with an `initial` adds one line, its
 * masked name and its week ("Account v…@…, 47% of the week, resets 18 Dec").
 *
 * CLI-3a (task 6676): a row lists each coding CLI of the machine with its
 * version. The server sends the list only while the flag holds the
 * organization. Display only.
 *
 * FORGE-10b (task 5963): the row of an own machine shows the agents that
 * stopped before they finished, with the one press that starts them again
 * (`StoppedAgents`). It is the only act of the panel, and it sits under the row,
 * because the row itself is one button.
 *
 * MCAP-6b (task 7142): with the machine states on, a machine that is down comes
 * first, in the error tone. A machine that rests says so in muted words. The
 * machines that nobody uses sit in one closed group at the end.
 *
 * The panel is the shared `Modal`, as the details dock of the map is: a side
 * panel on a wide screen and the bottom sheet on a phone. It adds no shell seam
 * (D87 to D89).
 *
 * ⚠️ Every figure is untrusted display data of the box. A figure that the box
 * does not report reads "Not reported", and a bar with no figure draws no fill.
 * The tone of a bar comes from `machineTone` (`lib/agentTree.ts`), the one rule.
 */
import Button from "@/components/ui/Button";
import Badge from "@/components/ui/Badge";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import Modal from "@/components/ui/Modal";
import ProgressBar from "@/components/ui/ProgressBar";
import { Skeleton } from "@/components/ui/Skeleton";

import {
  ACCOUNT_DOUBLE_USE_TEXT,
  type AccountRowView,
  accountRowView,
  bestRoomAdvice,
  doubleUseIds,
} from "../lib/agentAccounts";
import {
  type AgentMachine,
  type LastSwitch,
  type MachineCli,
  MACHINES_COPY,
  MACHINES_EMPTY,
  MACHINES_READ_FAILED,
  MACHINES_TITLE,
  MACHINE_CLIS_TITLE,
  MACHINE_NOT_REPORTED,
  cliWords,
  machineName,
  offlineWords,
  quotaChip,
  ramUsedPct,
  roomWords,
  sortMachines,
  switchAccountWords,
  switchStateBadge,
  switchTestWords,
  switchTimeWords,
} from "../lib/agentMachines";
import { machineTone } from "../lib/agentTree";
import {
  COMES_BACK,
  type MachineState,
  type PanelRow,
  NOT_IN_USE,
  machineStateName,
  maySetAside,
  panelRows,
  stateWords,
} from "../lib/machineStates";
import type { MachinesRead } from "../lib/useAgentMachines";
import { MachineDownWords, MachineUseButton } from "./MachineDown";
import { MachineLimitBadges } from "./MachineLimit";
import { StoppedAgents } from "./StoppedAgents";

/**
 * One line for one figure: the label, the shared `ProgressBar` (bar only), and
 * the value in the tone of `machineTone`. The bar sits on its own label's line.
 */
function MachineBar({
  label,
  pct,
  muted,
}: {
  label: string;
  pct: number | null;
  muted?: boolean;
}) {
  const tone = machineTone(pct);
  const value =
    pct === null ? null : Math.max(0, Math.min(100, Math.round(pct)));
  const valueTone =
    value === null
      ? ""
      : tone === "warning"
        ? "text-warning"
        : tone === "critical"
          ? "text-destructive"
          : "";
  return (
    <span
      className={`flex min-w-0 items-center gap-2 text-[11px] text-muted-foreground ${muted ? "opacity-50" : ""}`}
      data-machine-bar={label}
      data-machine-tone={value === null ? "none" : tone}
    >
      <span className="w-16 shrink-0 whitespace-nowrap">{label}</span>
      <span className="min-w-0 flex-1">
        <ProgressBar
          percent={pct}
          label={label}
          size="sm"
          caption={false}
          tone={
            tone === "ok"
              ? "neutral"
              : tone === "warning"
                ? "warning"
                : "critical"
          }
        />
      </span>
      <span
        className={`w-20 shrink-0 whitespace-nowrap text-right ${valueTone}`}
      >
        {value === null ? MACHINE_NOT_REPORTED : `${value}%`}
      </span>
    </span>
  );
}

/**
 * FLEET-9b: the newest account switch of the machine. Spans only, because the
 * row is one button. The names come masked from the server.
 */
function LastSwitchBlock({
  last,
  nowMs,
  muted,
}: {
  last: LastSwitch;
  nowMs: number;
  muted: boolean;
}) {
  const state = switchStateBadge(last);
  // FORGE-W10b: a reader who is not the person of the machine gets no names.
  const names = switchAccountWords(last);
  return (
    <span
      data-machine-switch={last.state ?? "unknown"}
      className={`flex min-w-0 flex-col gap-0.5 border-t border-border pt-2 text-xs text-muted-foreground ${muted ? "opacity-60" : ""}`}
    >
      <span className="flex min-w-0 items-center justify-between gap-2">
        <span className="min-w-0 whitespace-normal">
          {switchTimeWords(last, nowMs)}
        </span>
        <Badge tone={state.tone} size="sm" className="shrink-0">
          {state.text}
        </Badge>
      </span>
      {names !== null ? (
        <span className="min-w-0 whitespace-normal break-words text-foreground">
          {names}
        </span>
      ) : null}
      <span
        className={`whitespace-normal ${last.test === "failed" ? "text-destructive" : ""}`}
      >
        {switchTestWords(last.test)}
      </span>
    </span>
  );
}

/** CLI-3a: the coding CLIs of the machine, one line each. Spans only, as above. */
function CliBlock({ clis, muted }: { clis: MachineCli[]; muted: boolean }) {
  return (
    <span
      data-machine-clis=""
      className={`flex min-w-0 flex-col gap-0.5 border-t border-border pt-2 text-xs text-muted-foreground ${muted ? "opacity-60" : ""}`}
    >
      <span>{MACHINE_CLIS_TITLE}</span>
      {clis.map((cli) => (
        <span
          key={cli.agent}
          data-machine-cli={cli.agent}
          className="min-w-0 whitespace-normal break-words text-foreground"
        >
          {cliWords(cli)}
        </span>
      ))}
    </span>
  );
}

/**
 * FLEET-11: the account of the machine. Spans only, because the row is one
 * button. A value that the box does not know reads "Not reported".
 */
function AccountBlock({
  view,
  muted,
}: {
  view: AccountRowView;
  muted: boolean;
}) {
  return (
    <span
      data-machine-account={view.state}
      className={`flex min-w-0 flex-col gap-1 border-t border-border pt-2 text-xs text-muted-foreground ${muted ? "opacity-60" : ""}`}
    >
      <span className="flex min-w-0 items-center justify-between gap-2">
        <span className="shrink-0">Account</span>
        <span className="min-w-0 whitespace-normal break-words text-right text-foreground">
          {view.title}
        </span>
      </span>
      {/* FORGE-W10b: the masked name of the live account, only with an initial. */}
      {view.summary === null ? null : (
        <span
          data-machine-account-name=""
          className="min-w-0 whitespace-normal break-words text-foreground"
        >
          {view.summary}
        </span>
      )}
      {view.session && view.weekly ? (
        <>
          {[view.session, view.weekly].map((f) => (
            <span key={f.label} className="flex min-w-0 flex-col gap-0.5">
              <MachineBar label={f.label} pct={f.pct} muted={muted} />
              {f.reset === null ? null : <span className="pl-[4.5rem]">{f.reset}</span>}
            </span>
          ))}
        </>
      ) : null}
      {view.error ? (
        <span className="whitespace-normal">{view.error}</span>
      ) : null}
      {view.doubleUse ? (
        <span
          data-machine-double-use=""
          className="flex min-w-0 flex-col items-start gap-1 whitespace-normal text-warning"
        >
          <Badge tone="warning" size="sm" icon="CircleAlert">
            Same account on more than one machine
          </Badge>
          {ACCOUNT_DOUBLE_USE_TEXT}
        </span>
      ) : null}
    </span>
  );
}

function MachineRow({
  machine,
  picked,
  nowMs,
  ownerName,
  account,
  mine,
  state,
  mayChange,
  onReread,
  onPick,
}: {
  machine: AgentMachine;
  picked: boolean;
  nowMs: number;
  ownerName: string;
  account: AccountRowView;
  /** The machine of the reader. Only its person may start an agent there. */
  mine: boolean;
  /** MCAP-6b. Null while the states are off. */
  state: MachineState | null;
  mayChange: boolean;
  /** Reads the machines again, so the notice knows if this one is on. */
  onReread: () => void;
  onPick: () => void;
}) {
  const quota = quotaChip(machine.quota_state);
  const off = machine.offline;
  const down = state?.state === "down" ? state : null;
  const resting = state?.state === "resting" ? state : null;
  return (
    <li>
      <Button
        variant="ghost"
        size="none"
        selected={picked}
        aria-pressed={picked}
        data-machine-row={machine.connection_id}
        data-machine-offline={off ? "" : undefined}
        layout="flex w-full flex-col items-stretch gap-2 rounded-lg p-2 text-left"
        onClick={onPick}
      >
        <span
          className={`flex min-w-0 flex-col gap-0.5 ${off ? "opacity-60" : ""}`}
        >
          <span className="flex min-w-0 items-center gap-2">
            <span className="min-w-0 flex-1 truncate text-sm font-semibold text-foreground">
              {machineName(machine)}
            </span>
            {down || resting ? null : off ? (
              <span className="shrink-0 text-xs text-muted-foreground">
                {offlineWords(machine, nowMs)}
              </span>
            ) : (
              <Badge tone={quota.warn ? "warning" : "neutral"} size="sm">
                {quota.text}
              </Badge>
            )}
          </span>
          <span className="truncate text-xs text-muted-foreground">
            {ownerName}
          </span>
          {resting ? (
            <span data-machine-resting="" className="text-xs text-muted-foreground">
              {stateWords(resting, nowMs)}
            </span>
          ) : null}
        </span>
        {/* Outside the dim, as the limit badges are. */}
        {down ? <MachineDownWords down={down} nowMs={nowMs} /> : null}
        {/* LIMIT-1c: outside the dim of an offline row, so the alarm stays clear. */}
        <MachineLimitBadges limits={machine.limits} nowMs={nowMs} />
        <span className={`flex flex-col gap-2 ${off ? "opacity-60" : ""}`}>
          <MachineBar label="CPU" pct={machine.cpu_pct ?? null} muted={off} />
          <MachineBar label="RAM" pct={ramUsedPct(machine)} muted={off} />
          <MachineBar
            label="Disk busy"
            pct={machine.disk_busy_pct ?? null}
            muted={off}
          />
        </span>
        <span
          className={`flex items-center justify-between gap-2 text-xs text-muted-foreground ${off ? "opacity-60" : ""}`}
        >
          <span data-machine-agents="">
            {machine.sessions === null
              ? MACHINE_NOT_REPORTED
              : `${machine.sessions} ${machine.sessions === 1 ? "agent" : "agents"}`}
          </span>
          <span data-machine-room="" className="text-foreground">
            {roomWords(machine)}
          </span>
        </span>
        {machine.clis?.length ? (
          <CliBlock clis={machine.clis} muted={off} />
        ) : null}
        <AccountBlock view={account} muted={off} />
        {machine.last_switch ? (
          <LastSwitchBlock
            last={machine.last_switch}
            nowMs={nowMs}
            // As the limit badges (LIMIT-1c), a failed switch is not dimmed:
            // it can be the reason that the machine is offline.
            muted={off && machine.last_switch.state !== "failed"}
          />
        ) : null}
      </Button>
      {(down || resting) && state && mayChange ? (
        <div className="px-2 pb-2">
          <MachineUseButton machine={state} onChanged={onReread} />
        </div>
      ) : null}
      {mine ? (
        <div className="px-2 empty:hidden" data-machine-stopped="">
          <StoppedAgents connectionId={machine.connection_id} machineOff={off} onReread={onReread} />
        </div>
      ) : null}
    </li>
  );
}

/** MCAP-6b: a machine with no health record in use, or one in the group "Not in use". It has no figure to show. */
export function StateRow({
  state,
  nowMs,
  ownerName,
  mayChange,
  onChanged,
}: {
  state: MachineState;
  nowMs: number;
  ownerName: string;
  mayChange: boolean;
  onChanged: () => void;
}) {
  const down = state.state === "down";
  const button = mayChange && state.state !== "active" && (state.state !== "not_in_use" || state.marked);
  return (
    <li data-machine-state={state.state} className="flex flex-col gap-2 rounded-lg p-2">
      <span className={`flex min-w-0 flex-col gap-0.5 ${down || state.state === "active" ? "" : "opacity-60"}`}>
        <span className="truncate text-sm font-semibold text-foreground">{machineStateName(state)}</span>
        <span className="truncate text-xs text-muted-foreground">{ownerName}</span>
        {down ? null : <span className="text-xs text-muted-foreground">{stateWords(state, nowMs)}</span>}
        {/* MCAP-6d: a row with no button says why there is nothing to press. */}
        {state.state === "not_in_use" && !button ? <span className="text-xs text-muted-foreground">{COMES_BACK}</span> : null}
      </span>
      {down ? <MachineDownWords down={state} nowMs={nowMs} /> : null}
      {button ? (
        <MachineUseButton machine={state} onChanged={onChanged} />
      ) : null}
    </li>
  );
}

export interface MachinesPanelProps {
  open: boolean;
  onClose: () => void;
  read: MachinesRead;
  phone: boolean;
  nowMs: number;
  nameOf: (email: string) => string;
  /** The address of the reader. Absent: no row is the reader's own. */
  me?: string | null;
  /** MCAP-6b: an admin may set the machine of another person aside. */
  admin?: boolean;
  /** MCAP-6b: a machine changed its state, so the map also reads again. */
  onChanged?: () => void;
  /** The `connection_id` of the picked machine. */
  pickedId: string | null;
  onPick: (machine: AgentMachine) => void;
  onRetry: () => void;
}

/** The rows, or the words of the loading, the failure and the empty state. The panel puts it in the `Modal`. */
export function MachinesBody({
  read,
  nowMs,
  nameOf,
  me,
  admin = false,
  onChanged,
  pickedId,
  onPick,
  onRetry,
}: Omit<MachinesPanelProps, "open" | "onClose" | "phone">) {
  const rows = read.kind === "ready" ? sortMachines(read.data.machines) : [];
  const shared = doubleUseIds(rows);
  const advice = bestRoomAdvice(rows);
  const reader = (me ?? "").trim().toLowerCase();
  const { shown, notInUse } = panelRows(rows, read.kind === "ready" ? read.data.states : undefined);
  const changed = () => {
    onRetry();
    onChanged?.();
  };
  const may = (state: MachineState | null) => state !== null && maySetAside(state, me, admin);
  const row = ({ record: m, state }: PanelRow) =>
    m ? (
      <MachineRow
        key={m.connection_id}
        machine={m}
        picked={pickedId === m.connection_id}
        nowMs={nowMs}
        ownerName={nameOf(m.member_email)}
        account={accountRowView(m, nowMs, shared)}
        mine={reader !== "" && m.member_email.trim().toLowerCase() === reader}
        state={state}
        mayChange={may(state)}
        onReread={state ? changed : onRetry}
        onPick={() => onPick(m)}
      />
    ) : state ? (
      stateRow(state)
    ) : null;
  const stateRow = (state: MachineState) => (
    <StateRow
      key={`${state.person} ${state.host ?? ""}`}
      state={state}
      nowMs={nowMs}
      ownerName={nameOf(state.person)}
      mayChange={may(state)}
      onChanged={changed}
    />
  );
  return (
    <div data-machines-panel="" className="min-h-0 flex-1 overflow-y-auto p-3">
      {read.kind === "loading" ? (
        <div className="flex flex-col gap-2" aria-busy="true">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : read.kind === "error" ? (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-sm text-foreground">{MACHINES_READ_FAILED}</p>
          <Button size="sm" variant="ghost" onClick={onRetry}>
            Read again
          </Button>
        </div>
      ) : shown.length + notInUse.length === 0 ? (
        <p className="text-sm text-muted-foreground">{MACHINES_EMPTY}</p>
      ) : (
        <>
          {advice ? (
            <p data-machines-advice="" className="mb-2 text-xs text-foreground">
              {advice.text}
            </p>
          ) : null}
          <ul className="flex flex-col gap-1">
            {shown.map(row)}
          </ul>
          {notInUse.length > 0 ? (
            <CollapsibleSection label={NOT_IN_USE} count={notInUse.length} defaultOpen={false} className="mt-3 border-t border-border pt-3">
              <ul data-machines-not-in-use="" className="flex flex-col gap-1">
                {notInUse.map(({ state }) => (state ? stateRow(state) : null))}
              </ul>
            </CollapsibleSection>
          ) : null}
        </>
      )}
    </div>
  );
}

export function MachinesPanel({
  open,
  onClose,
  phone,
  ...body
}: MachinesPanelProps) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={MACHINES_TITLE}
      description={MACHINES_COPY}
      placement={phone ? "sheet" : "end"}
      size="md"
    >
      <MachinesBody {...body} />
    </Modal>
  );
}

/**
 * The panel in the details dock of the map, on a screen wide enough for the
 * dock. It is not modal, so the canvas stays clear and the agents of a picked
 * machine show lit. It takes the place of the details while it is open.
 */
export function MachinesAside({
  onClose,
  ...body
}: Omit<MachinesPanelProps, "open" | "phone">) {
  return (
    <aside
      aria-label="Machines"
      data-agent-dock="machines"
      className="flex min-h-0 w-[22rem] shrink-0 flex-col border-l border-border"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.defaultPrevented) onClose();
      }}
    >
      <div className="flex min-h-10 items-center gap-2 border-b border-border py-1 pl-3 pr-2">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold text-foreground">
            {MACHINES_TITLE}
          </h3>
          <p className="text-xs text-muted-foreground">{MACHINES_COPY}</p>
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          icon="X"
          aria-label="Close the machines"
          onClick={onClose}
        />
      </div>
      <MachinesBody {...body} />
    </aside>
  );
}

export default MachinesPanel;
