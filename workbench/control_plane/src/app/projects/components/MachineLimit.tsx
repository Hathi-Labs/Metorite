/**
 * The Claude limit of a machine (LIMIT-1c, task 4704, `agent_coordination.md`
 * §3.12.20). Reading this as: a red badge on a machine row and a machine node,
 * with the shared `Badge`. It matches the badges of the Machines panel.
 *
 * The Machines panel, the map and the whole map draw this one component. Each
 * value is untrusted display data of the box, drawn as text. No limit draws
 * nothing.
 */
import Badge from "@/components/ui/Badge";

import { type MachineLimit, limitSpoken, limitWords } from "../lib/agentMachines";

export function MachineLimitBadges({
  limits,
  nowMs,
}: {
  limits: readonly MachineLimit[] | null | undefined;
  nowMs: number;
}) {
  if (!limits || limits.length === 0) return null;
  return (
    // Spans only: a row and a node card are buttons. The map layouts reserve the
    // height of each limit (`machineLimitsHeight`).
    <span data-machine-limits="" className="flex w-full min-w-0 flex-col items-start gap-0.5">
      {limits.map((limit) => (
        <span key={limit.kind} data-machine-limit={limit.kind} className="flex w-full min-w-0 flex-col items-start">
          <Badge tone="destructive" size="md" icon="CircleAlert" title={limitSpoken(limit, nowMs)} className="min-w-0 max-w-full">
            {/* It wraps and never cuts: the reset time is the end of the words. */}
            <span className="min-w-0 text-left">{limitWords(limit, nowMs)}</span>
          </Badge>
          {limit.account_masked ? (
            <span data-machine-limit-account="" title={limit.account_masked} className="max-w-full truncate text-[11px] leading-4 text-muted-foreground">
              {limit.account_masked}
            </span>
          ) : null}
        </span>
      ))}
    </span>
  );
}

export default MachineLimitBadges;
