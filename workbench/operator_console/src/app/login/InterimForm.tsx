"use client";

import { useState } from "react";

import { Button } from "../ui/Button";
import { Field } from "../ui/Form";
import { Notice } from "../ui/Layout";
import s from "./login.module.css";

// The INTERIM staff sign-in. Posts the shared secret to the server, which
// validates it and sets an httpOnly cookie.
//
// ⚠️ **This is F1, F2, F5 and F6 all at once, and it is still what runs.** One
// passphrase admits everybody, and the cookie holds the passphrase itself. To
// remove one person, the whole team changes the secret. The limit on a guess
// (`lib/staffLimit.ts`) raises an alarm and stops nobody. It stays only until
// the owner finishes H-54 and flips `OPERATOR_IDENTITY_ENABLED`. Deleting it
// before that would lock the team out of a live console: the order is in H-56.

/** `main`: this is the strongest door that is on, so it holds the one main
 *  button of the page (D71.4). */
export default function InterimForm({ main, focus = true }: { main: boolean; focus?: boolean }) {
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/operator/session", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ secret }),
      });
      if (res.ok) {
        window.location.href = "/";
        return;
      }
      const body = (await res.json().catch(() => ({}))) as {
        error?: string;
        detail?: string;
      };
      setError(body.error ?? body.detail ?? `Sign-in failed (${res.status})`);
    } catch {
      setError("No answer from the server. Check the network, then try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className={s.form} onSubmit={submit}>
      <Field
        label="Staff passphrase"
        type="password"
        value={secret}
        autoFocus={focus}
        onChange={(e) => setSecret(e.target.value)}
        autoComplete="off"
      />
      {error && <Notice tone="danger">{error}</Notice>}
      <Button type="submit" kind={main ? "main" : "plain"} disabled={busy || secret.length === 0}>
        {busy ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
