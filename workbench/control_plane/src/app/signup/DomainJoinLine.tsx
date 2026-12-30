"use client";

/**
 * "People with an @acmelabs.com address can join Acme Labs as members": the one
 * line of the sign-up form that opens a new company to its founder's mail domain
 * (SGN-5, task 6618). Both sign-up forms draw it.
 *
 * The switch starts ON (the owner's answer 1A of 2026-12-27), and the founder can
 * turn it off here. Settings, "Who can join", holds the same switch later.
 */
import { Switch } from "@/components/ui/Switch";

const ID = "signup-domain-join";

export function DomainJoinLine({
  domain,
  company,
  checked,
  onChange,
}: {
  domain: string;
  /** The company name as typed. Blank reads as "your company". */
  company: string;
  checked: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <div className="flex flex-col gap-1 text-left">
      <div className="flex items-start justify-between gap-4">
        <label htmlFor={ID} className="min-w-0 text-sm text-foreground [overflow-wrap:anywhere]">
          People with an @{domain} address can join {company.trim() || "your company"} as members.
        </label>
        <Switch id={ID} describedBy={`${ID}-hint`} classic="compact" checked={checked} onChange={onChange} />
      </div>
      <p id={`${ID}-hint`} className="text-xs text-muted-foreground">
        They need no invitation, and each one takes a seat. You can change this later in Settings.
      </p>
    </div>
  );
}
