"use client";

import { useCallback, useEffect, useState } from "react";

import { actionWords, describeDetail } from "@/lib/activityWords";

import { formatDateTime } from "@/lib/format";
import { chipClass } from "@/lib/tone";
import { refusalTitle } from "@/lib/refusal";
import { plain } from "@/lib/plain";
import Plain from "@/app/Plain";

// The audit feed — WS-31 CP-12f.
//
// ⚠️ **The cursor is EPHEMERAL and lives only in this component's state.**
// That is not an implementation detail, it is the property that makes the
// ordering safe. `operator_activity.py::CURSOR_IS_EPHEMERAL` carries the
// measured reason: `now()` is a transaction-start stamp, so a late commit can
// land behind a row already read, and a scroll can miss it. Every fresh read
// starts at the newest row, so the loss is bounded to one scroll.
//
// **Do not persist this cursor.** Putting it in the URL, in localStorage or in
// a saved view would turn a bounded miss into a permanent one, which is H-7 on
// migration 168 exactly.

type Row = {
  id: string;
  actor: string;
  action: string;
  detail: Record<string, unknown>;
  created_at: string | null;
  org_slug: string | null;
  org_name: string | null;
};

// ⚠️ `toLocaleString()` lived here and read the RUNTIME's locale, so the
// server and the browser formatted the same instant differently. See
// `formatDateTime` for what that costs.
const when = formatDateTime;

// `breakglass` is the shared token: it bypasses every role and every window.
// It should be rare, so it is marked rather than left to blend in.
function ActorCell({ actor }: { actor: string }) {
  if (actor === "breakglass") {
    return (
      <span
        className="warnbadge"
        title={plain("The shared token. It bypasses roles and elevation — every use is also logged as a warning.")}
      >
        break-glass
      </span>
    );
  }
  return <>{actor}</>;
}

export default function ActivityFeed({ actions }: { actions: string[] }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [org, setOrg] = useState("");

  const load = useCallback(
    async (next: string | null, append: boolean) => {
      setBusy(true);
      setError(null);
      const q = new URLSearchParams();
      if (actor.trim()) q.set("actor", actor.trim());
      if (action) q.set("action", action);
      if (org.trim()) q.set("org_slug", org.trim());
      if (next) q.set("cursor", next);
      try {
        const res = await fetch(`/api/operator/activity?${q.toString()}`);
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as {
            detail?: string;
            error?: string;
          };
          setError(
            res.status === 500
              ? "The Console answered 500. On a newly deployed box, the " +
                "activity log is usually not set up on this Console yet."
              // The BFF gate speaks in `error`, the Console in `detail` —
              // read both, or a signed-out 401 loses its one useful sentence.
              : body.detail ?? body.error ?? `The Console answered ${res.status}.`,
          );
          return;
        }
        const body = (await res.json()) as {
          activity: Row[];
          next_cursor: string | null;
        };
        setRows((prev) => (append ? [...prev, ...body.activity] : body.activity));
        setCursor(body.next_cursor);
      } catch {
        setError(plain("The Console did not answer — check the network and reload."));
      } finally {
        setBusy(false);
      }
    },
    [actor, action, org],
  );

  // Re-read from the top whenever a filter changes. ⚠️ From the TOP, and with
  // the cursor dropped: keeping a cursor across a filter change would page
  // into a position that belonged to a different query.
  useEffect(() => {
    void load(null, false);
  }, [load]);

  return (
    <>
      <div className="panel">
        <div className="row">
          <div>
            <label htmlFor="f-actor">Person</label>
            <input
              id="f-actor"
              value={actor}
              placeholder="somebody@fracktal.in"
              onChange={(e) => setActor(e.target.value)}
            />
          </div>
          <div>
            <label htmlFor="f-action">Action</label>
            <select
              id="f-action"
              value={action}
              onChange={(e) => setAction(e.target.value)}
            >
              <option value="">Everything</option>
              {actions.map((a) => (
                <option key={a} value={a}>
                  {actionWords(a)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="f-org">Company</label>
            <input
              id="f-org"
              value={org}
              placeholder="acme"
              onChange={(e) => setOrg(e.target.value)}
            />
          </div>
        </div>
      </div>

      {error && <div className="result err">{error}</div>}

      <div className="panel">
        <div className="tablewrap">
          {/* ⚠️ A wide table must scroll INSIDE its own box. Without this the
            table widens the document and the whole page scrolls
            sideways, which moves the nav and every other panel with
            it. Measured at 390px on 2026-09-20. */}
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Who</th>
                <th>Action</th>
                <th>Company</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && !busy && (
                <tr>
                  <td colSpan={5} className="empty">
                    Nothing matches. An unknown company or person returns an
                    empty page rather than an error, on purpose.
                  </td>
                </tr>
              )}
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="small">{when(r.created_at)}</td>
                  <td>
                    <ActorCell actor={r.actor} />
                  </td>
                  {/* 🔴 A refusal is the row you came here to find, so it
                      does not look like every other row. The trail recorded
                      successes only until 2026-09-22 — the owner spent days
                      on a tier save that never landed, and nothing on this
                      page could have told them why. Making the answer
                      present but indistinguishable would repeat the fault in
                      a quieter way. */}
                  <td>
                    {r.action === "refused" ? (
                      <span className={chipClass("danger")} title={refusalTitle(r.detail)}>
                        refused
                      </span>
                    ) : (
                      <span title={r.action}>{actionWords(r.action)}</span>
                    )}
                  </td>
                  <td>
                    {/* A null company is normal: `operator.*` acts name none, and
                        a purged customer's rows keep their history with the
                        organization set to NULL (D63). */}
                    {r.org_slug ? (
                      <span title={r.org_name ?? undefined}>{r.org_slug}</span>
                    ) : (
                      <span className="muted"><Plain>—</Plain></span>
                    )}
                  </td>
                  <td className="small">
                    {/* A refusal reads as a sentence, because "why did this
                        not work" is answered by prose and not by a JSON blob
                        the reader has to parse by eye. */}
                    {r.action === "refused" ? (
                      <span>{refusalTitle(r.detail)}</span>
                    ) : (
                      <span>{describeDetail(r.detail)}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="row">
        {cursor && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void load(cursor, true)}
          >
            {busy ? "Loading…" : "Older"}
          </button>
        )}
        <button
          type="button"
          className="linklike"
          disabled={busy}
          onClick={() => void load(null, false)}
        >
          Back to newest
        </button>
      </div>
    </>
  );
}
