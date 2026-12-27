"use client";

/**
 * "Who can join": people with the owner's company address join with no invitation
 * (SGN-3, task 6616).
 *
 * Spec: `project-docs/specs/signin_and_joining.md` §4.2.
 *
 * The gateway decides all of it: the flag, the owner, and the domain of the
 * session address. This control sends one word, `join`. A 404 (the flag is off)
 * and a 403 (not an owner) draw nothing, so nobody meets a control that they
 * cannot use.
 */

import { useCallback, useEffect, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Button from "@/components/ui/Button";
import { Switch } from "@/components/ui/Switch";

const PATH = "/api/admin/organization/domain-join";

/** The answer of the gateway (`gateway/routes/admin/domain_join.py`). */
export type DomainJoin = {
  /** The domain of the reader's own address. */
  domain: string | null;
  /** True when anyone can have an address there, for example gmail.com. */
  public: boolean;
  join: boolean;
  /** The domains whose people can join now. */
  domains: string[];
};

export type JoinRead = { kind: "hidden" } | { kind: "error" } | { kind: "ready"; state: DomainJoin };

/** What a read means. Only a 404 and a 403 hide the control. */
export function readOutcome(status: number, body: unknown): JoinRead {
  if (status === 404 || status === 403) return { kind: "hidden" };
  const state = body as Partial<DomainJoin> | null;
  if (status !== 200 || !state || !Array.isArray(state.domains)) return { kind: "error" };
  return { kind: "ready", state: state as DomainJoin };
}

/** "@a.com", "@a.com or @b.com", "@a.com, @b.com or @c.com". */
export function domainWords(domains: string[]): string {
  const at = domains.map((d) => `@${d}`);
  return at.length < 2 ? at.join("") : `${at.slice(0, -1).join(", ")} or ${at[at.length - 1]}`;
}

/** The control itself, with no request in it. */
export function WhoCanJoinCard({
  state,
  busy,
  error,
  onChange,
}: {
  state: DomainJoin;
  busy: boolean;
  error: string;
  onChange: (join: boolean) => void;
}) {
  const names = state.join ? state.domains : state.domain && !state.public ? [state.domain] : [];
  return (
    <section className="max-w-2xl rounded-xl border border-border p-4 sm:p-5">
      <h2 className="text-sm font-semibold text-foreground">Who can join</h2>
      {names.length > 0 ? (
        <>
          <div className="mt-3 flex items-start justify-between gap-4">
            <label htmlFor="who-can-join" className="min-w-0 break-words text-sm text-foreground">
              People with an {domainWords(names)} address can join
            </label>
            <Switch
              id="who-can-join"
              classic="compact"
              checked={state.join}
              disabled={busy}
              onChange={onChange}
            />
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            They join as members with no invitation, and each one takes a seat. You can
            turn this off at any time. People who already joined stay.
          </p>
        </>
      ) : (
        <p className="mt-1 break-words text-xs text-muted-foreground">
          {state.domain
            ? `Anyone can get an address at ${state.domain}, so people can't join by address here. To turn this on, sign in with your company address. `
            : "To let people join by address, sign in with your company address. "}
          You can still invite people from Members.
        </p>
      )}
      <p role="status" className="text-xs text-muted-foreground">
        {busy ? <span className="mt-2 block">Saving…</span> : null}
      </p>
      {error ? (
        <p
          role="alert"
          className="mt-3 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
        >
          {error}
        </p>
      ) : null}
    </section>
  );
}

export default function WhoCanJoin() {
  const { access } = useAccess();
  const isOwner = access?.roles?.includes("owner") ?? false;
  const [read, setRead] = useState<JoinRead>({ kind: "hidden" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const r = await fetch(PATH, { cache: "no-store" });
      setRead(readOutcome(r.status, await r.json().catch(() => null)));
    } catch {
      setRead({ kind: "error" });
    }
  }, []);

  useEffect(() => {
    if (isOwner) void load();
  }, [isOwner, load]);

  const change = async (join: boolean) => {
    setBusy(true);
    setError("");
    try {
      const r = await fetch(PATH, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ join }),
      });
      const body = await r.json().catch(() => null);
      const next = readOutcome(r.status, body);
      if (next.kind === "ready") {
        setRead(next);
      } else {
        const detail = (body as { detail?: unknown } | null)?.detail;
        setError(
          typeof detail === "string" && r.status < 500 && r.status !== 404
            ? detail
            : "Could not save who can join. Nothing changed. Try again.",
        );
      }
    } catch {
      // The answer was lost, so the change may be saved. Read what is true now.
      setError("The connection dropped. Check the switch, then try again.");
      await load();
    } finally {
      setBusy(false);
    }
  };

  if (!isOwner || read.kind === "hidden") return null;
  if (read.kind === "error") {
    return (
      <section className="max-w-2xl rounded-xl border border-border p-4 sm:p-5">
        <h2 className="text-sm font-semibold text-foreground">Who can join</h2>
        <p role="alert" className="mt-1 text-xs text-muted-foreground">
          Could not load this setting. The server may be busy or restarting.
        </p>
        <Button variant="secondary" size="sm" className="mt-3" onClick={() => void load()}>
          Try again
        </Button>
      </section>
    );
  }
  return (
    <WhoCanJoinCard
      state={read.state}
      busy={busy}
      error={error}
      onChange={(join) => void change(join)}
    />
  );
}
