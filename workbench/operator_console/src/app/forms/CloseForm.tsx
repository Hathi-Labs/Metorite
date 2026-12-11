"use client";

import { useState } from "react";
import { closeBlocked, parseBody, readFound, REASON_MAX, type FoundForm } from "@/lib/formClose";

// The client half of /forms (task 5900): paste the link, look at whose form it
// is, say why, close it. It holds no credential.

type Result = { ok: boolean; text: string } | null;

async function post(path: string, body: unknown): Promise<{ ok: boolean; text: string }> {
  // Must not throw: a dropped network is an answer, and the busy flag must clear.
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    return { ok: res.ok, text: await res.text() };
  } catch {
    return { ok: false, text: "no answer — the network dropped." };
  }
}

export default function CloseForm() {
  const [link, setLink] = useState("");
  const [found, setFound] = useState<FoundForm | null>(null);
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Result>(null);
  const [busy, setBusy] = useState(false);
  const blocked = closeBlocked(reason);

  async function find(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFound(null);
    setResult(null);
    const r = await post("/api/operator/forms/find", { link });
    const form = r.ok ? readFound(parseBody(r.text)) : null;
    setFound(form);
    if (!form) setResult({ ok: false, text: r.text });
    setBusy(false);
  }

  async function close(e: React.FormEvent) {
    e.preventDefault();
    if (!found || blocked !== null) return;
    setBusy(true);
    const r = await post("/api/operator/forms/close", {
      org_slug: found.slug,
      form_id: found.form_id,
      form: found.form,
      reason,
    });
    setResult(r.ok ? { ok: true, text: `“${found.form}” of ${found.organization} is down.` } : r);
    if (r.ok) {
      setFound(null);
      setReason("");
      setLink("");
    }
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
          placeholder="https://forms.metorite.com/f/…"
          onChange={(e) => setLink(e.target.value)}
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
          <p className="muted">
            A form of <strong>{found.organization}</strong> ({found.slug}). It is {found.status}.
          </p>
          <label htmlFor="form-reason">Why</label>
          <input
            id="form-reason"
            value={reason}
            maxLength={REASON_MAX}
            onChange={(e) => setReason(e.target.value)}
          />
          <p className="muted small">
            The customer&apos;s admins read this. The link stops for good, and nobody can open this
            form again. Needs an editor.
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
          {result.ok ? `✓ ${result.text}` : `Not done:\n${result.text}`}
        </div>
      )}
    </>
  );
}
