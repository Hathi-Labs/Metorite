"use client";

/**
 * "Who can join": people with the owner's company address join with no invitation
 * (SGN-3, task 6616), and "Remove domain" takes that domain away again (SGN-4a,
 * task 6944). The switch off keeps the domain, so the company keeps its sign-in
 * requests from there. The removal ends both.
 *
 * Spec: `project-docs/specs/signin_and_joining.md` §4.2.
 *
 * The gateway decides all of it: the flag, the owner, and the domain of the
 * session address. This control sends one word, `join`, or a DELETE with no
 * body. A 404 (the flag is off) and a 403 (not an owner) draw nothing, so nobody
 * meets a control that they cannot use.
 */

import { type Ref, useCallback, useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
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
  /** Each domain that the company holds, with the join on or off. */
  claimed: string[];
};

export type JoinRead = { kind: "hidden" } | { kind: "error" } | { kind: "ready"; state: DomainJoin };

/** What a read means. Only a 404 and a 403 hide the control. */
export function readOutcome(status: number, body: unknown): JoinRead {
  if (status === 404 || status === 403) return { kind: "hidden" };
  const state = body as Partial<DomainJoin> | null;
  if (status !== 200 || !state || !Array.isArray(state.domains)) return { kind: "error" };
  // A gateway of one release back sends no `claimed`. Then there is nothing to remove yet.
  const claimed = Array.isArray(state.claimed) ? state.claimed : [];
  return { kind: "ready", state: { ...(state as DomainJoin), claimed } };
}

/** "@a.com", "@a.com or @b.com", "@a.com, @b.com or @c.com". */
export function domainWords(domains: string[], word: "or" | "and" = "or"): string {
  const at = domains.map((d) => `@${d}`);
  return at.length < 2 ? at.join("") : `${at.slice(0, -1).join(", ")} ${word} ${at[at.length - 1]}`;
}

/** The words of the confirm step. Each line must stay true for a join that is on and off. */
export function removalCopy(claimed: string[]) {
  const names = domainWords(claimed);
  const all = domainWords(claimed, "and");
  const many = claimed.length > 1;
  return {
    title: `Remove ${all}?`,
    body: `People with an ${names} address can no longer find your company. When they sign in, you may get no request from them.`,
    note: `People who already joined stay. You can still invite people from Members. To turn this on again, an owner signs in with an address at ${many ? "one of these domains" : "that domain"}.`,
    confirm: many ? "Remove domains" : "Remove domain",
    done: `Removed ${all}. People with ${many ? "these addresses" : "that address"} can no longer find your company.`,
  };
}

/** The control itself, with no request in it. */
export function WhoCanJoinCard({
  state,
  busy,
  error,
  done = "",
  checking = false,
  headingRef,
  onChange,
  onRemove,
}: {
  state: DomainJoin;
  busy: boolean;
  error: string;
  /** What the last act did, when the screen no longer shows it. */
  done?: string;
  /** A read before the question is out. */
  checking?: boolean;
  headingRef?: Ref<HTMLHeadingElement>;
  onChange: (join: boolean) => void;
  onRemove: () => void;
}) {
  const names = state.join ? state.domains : state.domain && !state.public ? [state.domain] : [];
  return (
    <section className="max-w-2xl rounded-xl border border-border p-4 sm:p-5">
      {/* It takes the focus when the "Remove domain" button goes away. */}
      <h2 ref={headingRef} tabIndex={-1} className="text-sm font-semibold text-foreground">
        Who can join
      </h2>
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
      {state.claimed.length > 0 ? (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border pt-3">
          <p className="min-w-0 break-words text-xs text-muted-foreground">
            {state.join
              ? `Your company uses ${domainWords(state.claimed, "and")}.`
              : `The join is off. Sign-in requests from ${domainWords(state.claimed, "and")} can still reach you.`}
          </p>
          <Button variant="secondary" size="sm" disabled={busy} onClick={onRemove}>
            {removalCopy(state.claimed).confirm}
          </Button>
        </div>
      ) : null}
      <p role="status" className="text-xs text-muted-foreground">
        {busy ? <span className="mt-2 block">Saving…</span> : null}
        {checking ? <span className="mt-2 block">Checking…</span> : null}
        {!busy && !checking && done ? <span className="mt-2 block break-words">{done}</span> : null}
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
  const [done, setDone] = useState("");
  /** The domains that the open confirm step names, or null when it is closed. */
  const [removing, setRemoving] = useState<string[] | null>(null);
  /** A read before the question is out. No other act starts, so no late answer wins. */
  const [checking, setChecking] = useState(false);
  const reading = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  /** Empty until a removal takes its own button away. Then focus goes to the heading. */
  const focusAfter = useRef<HTMLElement | null>(null);

  const load = useCallback(async (): Promise<JoinRead> => {
    let next: JoinRead;
    try {
      const r = await fetch(PATH, { cache: "no-store" });
      next = readOutcome(r.status, await r.json().catch(() => null));
    } catch {
      next = { kind: "error" };
    }
    setRead(next);
    return next;
  }, []);

  useEffect(() => {
    if (isOwner) void load();
  }, [isOwner, load]);

  /**
   * Run one act. True when it is done. `isDone` reads the state of the server.
   * After a lost answer or a 5xx, a new read decides, because the server can
   * hold the change: the proxy turns a dropped gateway into a 502.
   */
  const act = async (
    request: () => Promise<Response>,
    isDone: (now: DomainJoin) => boolean,
  ): Promise<boolean> => {
    setBusy(true);
    setError("");
    setDone("");
    try {
      const r = await request();
      if (r.status >= 500) throw new Error("the answer is unknown");
      const body = await r.json().catch(() => null);
      const next = readOutcome(r.status, body);
      if (next.kind === "ready") {
        setRead(next);
        const saved = isDone(next.state);
        if (!saved) setError("Somebody else changed this setting too. Check it, then try again.");
        return saved;
      }
      const detail = (body as { detail?: unknown } | null)?.detail;
      setError(
        typeof detail === "string" && r.status !== 404
          ? detail
          : "Could not save who can join. Nothing changed. Try again.",
      );
      return false;
    } catch {
      // The answer was lost, so the change may be saved. Read what is true now.
      const now = await load();
      const done = now.kind === "ready" && isDone(now.state);
      if (!done) {
        setError(
          now.kind === "ready"
            ? "Could not save who can join. Nothing changed. Try again."
            : "The connection dropped. Check the setting, then try again.",
        );
      }
      return done;
    } finally {
      setBusy(false);
    }
  };

  /**
   * Read first, so the question names each domain that the removal takes. The
   * button stays enabled, because a disabled one loses the focus, and the
   * dialog gives the focus back to the element that had it.
   */
  const askRemove = async () => {
    if (reading.current || busy) return;
    reading.current = true;
    setChecking(true);
    focusAfter.current = null;
    setError("");
    setDone("");
    const now = await load();
    reading.current = false;
    setChecking(false);
    if (now.kind !== "ready") return;
    if (now.state.claimed.length > 0) {
      setRemoving(now.state.claimed);
    } else {
      setDone("Your company has no domain here now. Somebody else removed it.");
      heading.current?.focus();
    }
  };

  const change = (join: boolean) =>
    act(
      () =>
        fetch(PATH, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ join }),
        }),
      (now) => now.join === join,
    );

  const remove = async (claimed: string[]) => {
    const done = await act(
      () => fetch(PATH, { method: "DELETE" }),
      (now) => now.claimed.length === 0,
    );
    if (done) {
      setDone(removalCopy(claimed).done);
      focusAfter.current = heading.current;
    }
    setRemoving(null);
  };

  if (!isOwner || read.kind === "hidden") return null;
  if (read.kind === "error") {
    return (
      <section className="max-w-2xl rounded-xl border border-border p-4 sm:p-5">
        <h2 className="text-sm font-semibold text-foreground">Who can join</h2>
        <p role="alert" className="mt-1 text-xs text-muted-foreground">
          Could not load this setting. The server may be busy or restarting.
        </p>
        <Button
          variant="secondary"
          size="sm"
          className="mt-3"
          onClick={() => {
            setError("");
            void load();
          }}
        >
          Try again
        </Button>
      </section>
    );
  }
  const words = removalCopy(removing ?? []);
  return (
    <>
      <WhoCanJoinCard
        state={read.state}
        busy={busy}
        error={error}
        done={done}
        headingRef={heading}
        checking={checking}
        onChange={(join) => {
          if (!reading.current) void change(join);
        }}
        onRemove={() => void askRemove()}
      />
      <ConfirmDialog
        open={removing !== null}
        title={words.title}
        body={words.body}
        note={words.note}
        confirmLabel={words.confirm}
        defaultFocus="cancel"
        busy={busy}
        finalFocus={focusAfter}
        onConfirm={() => void remove(removing ?? [])}
        onCancel={() => {
          // The request is out, and its result closes the dialog.
          if (!busy) setRemoving(null);
        }}
      />
    </>
  );
}
