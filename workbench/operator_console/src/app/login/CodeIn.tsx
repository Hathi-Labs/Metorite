"use client";

import { useState } from "react";

import { answerOf, asPost, NO_ANSWER } from "@/lib/signinPost";
import { Button } from "../ui/Button";
import { Field } from "../ui/Form";
import { Notice } from "../ui/Layout";
import s from "./login.module.css";

/** An address, then 6 digits. A correct code opens the passkey step, and no page.
 *
 * 🔴 Each address gets the same words, staff or not (R-2). The page cannot know
 * more, because the server gives one answer. */
export default function CodeIn() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(work: () => Promise<string | null>) {
    setBusy(true);
    setError(null);
    try {
      setError(await work());
    } catch {
      setError(NO_ANSWER);
    } finally {
      setBusy(false);
    }
  }
  const send = async () => {
    const said = await answerOf(await fetch("/api/operator/signin/code", asPost({ email })));
    if (!said.ok) return said.error;
    setSent(true);
    setCode("");
    return null;
  };
  const check = async () => {
    const said = await answerOf(await fetch("/api/operator/signin/code/verify", asPost({ email, code })));
    if (!said.ok) return said.error;
    // The page draws the passkey step, because the ticket is in its cookie now.
    window.location.href = "/login";
    return null;
  };

  return (
    <form
      className={s.form}
      onSubmit={(e) => {
        e.preventDefault();
        void run(sent ? check : send);
      }}
    >
      {sent ? (
        <>
          <p role="status">If this address is on the staff list, a code is on its way.</p>
          <Field
            key="code"
            label="Code"
            hint={`6 digits, for ${email}`}
            type="text"
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </>
      ) : (
        <Field
          key="email"
          label="Work email"
          type="email"
          autoComplete="email"
          autoFocus
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      )}
      {error && <Notice tone="danger">{error}</Notice>}
      <Button type="submit" kind="main" disabled={busy}>
        {busy ? "Working…" : sent ? "Continue" : "Email me a code"}
      </Button>
      {sent ? (
        <div className={s.pair}>
          <Button disabled={busy} onClick={() => void run(send)}>
            New code
          </Button>
          <Button
            disabled={busy}
            onClick={() => {
              setSent(false);
              setError(null);
            }}
          >
            Other address
          </Button>
        </div>
      ) : (
        <Button icon="key" href="/login">
          Use a passkey
        </Button>
      )}
      <p className={s.note}>If you have a passkey already, no code comes. If you lost it, ask an admin to reset it.</p>
    </form>
  );
}
