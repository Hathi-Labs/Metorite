"use client";

import { useRef, useState } from "react";
import {
  answerLost,
  closeBlocked,
  closeSays,
  parseBody,
  readFound,
  readState,
  REASON_MAX,
  type Answer,
  type FoundForm,
} from "@/lib/formClose";
import { plain } from "@/lib/plain";

// The client half of /forms (task 5900): paste the link, look at whose form it
// is, say why, close it. It holds no credential.

type Result = { ok: boolean; text: string } | null;
/** The form that a link opened, with the link that opened it. */
type Found = FoundForm & { link: string };

async function post(path: string, body: unknown): Promise<Answer> {
  // Must not throw: a dropped network is an answer, and the busy flag must clear.
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return { status: res.status, body: parseBody(await res.text()) };
  } catch {
    return { status: null, body: plain("no answer — the network dropped.") };
  }
}

const words = (a: Answer): string => {
  const b = a.body as { error?: unknown; detail?: unknown } | string | null;
  if (typeof b === "string") return b || "no answer";
  const said = b?.error ?? b?.detail;
  return typeof said === "string" ? said : JSON.stringify(b);
};

export default function CloseForm() {
  const [link, setLink] = useState("");
  const [found, setFound] = useState<Found | null>(null);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const blocked = closeBlocked(reason);
  // The newest link. An answer to an older one shows nothing.
  const newest = useRef("");

  /** 🔴 Another link is another form. Nothing of the last one stays, so Close
   *  can never act on a form that is not the one of the box. */
  function changeLink(next: string) {
    newest.current = next;
    setLink(next);
    setFound(null);
    setReason("");
    setResult(null);
  }

  async function find(e: React.FormEvent) {
    e.preventDefault();
    const asked = link;
    setBusy(true);
    setFound(null);
    setResult(null);
    const a = await post("/api/operator/forms/find", { link: asked });
    setBusy(false);
    if (newest.current !== asked) return;
    const form = a.status === 200 ? readFound(a.body) : null;
    if (form) setFound({ ...form, link: asked.trim() });
    else setResult({ ok: false, text: words(a) });
  }

  async function close(e: React.FormEvent) {
    e.preventDefault();
    if (!found || blocked !== null) return;
    const target = { org_slug: found.slug, form_id: found.form_id };
    setBusy(true);
    const a = await post("/api/operator/forms/close", { ...target, reason });
    let state = null;
    if (answerLost(a)) {
      const now = await post("/api/operator/forms/state", target);
      state = now.status === 200 ? readState(now.body) : null;
    }
    const said = closeSays(found, a, state);
    if (said.ok) changeLink("");
    setResult(said);
    setBusy(false);
  }

  return (
    <>
      <form className="panel" onSubmit={find}>
        <h2 style={{ marginTop: 0 }}>Find the form</h2>
        <label htmlFor="form-link">Public link</label>
        <input
          id="form-link"
          value={link}
          disabled={busy}
          placeholder="https://forms.metorite.com/f/…"
          onChange={(e) => changeLink(e.target.value)}
        />
        <button
          type="submit"
          title={link.trim() ? "See whose form this is." : "Paste the link first."}
          disabled={busy || !link.trim()}
        >
          {busy && !found ? "Looking…" : "Find"}
        </button>
      </form>
      {found && (
        <form className="panel" onSubmit={close}>
          <h2 style={{ marginTop: 0 }}>{found.form || "A form with no name"}</h2>
          <p className="muted" style={{ overflowWrap: "anywhere" }}>
            A form of <strong>{found.organization}</strong> ({found.slug}). It is {found.status}.
            <br />
            {found.link}
          </p>
          <label htmlFor="form-reason">Why</label>
          <input
            id="form-reason"
            value={reason}
            maxLength={REASON_MAX}
            disabled={busy}
            onChange={(e) => setReason(e.target.value)}
          />
          <p className="muted small">
            The customer&apos;s admins read this. The link stops for good, and nobody can open this
            form again. Needs an admin.
          </p>
          <button
            type="submit"
            className="danger"
            title={blocked ?? "Take this form off the public host."}
            disabled={busy || blocked !== null}
          >
            {busy ? "Closing…" : "Close this form"}
          </button>
        </form>
      )}
      {result && (
        <div className={`result ${result.ok ? "ok" : "err"}`} role="status">
          {result.ok ? `✓ ${result.text}` : result.text}
        </div>
      )}
    </>
  );
}
