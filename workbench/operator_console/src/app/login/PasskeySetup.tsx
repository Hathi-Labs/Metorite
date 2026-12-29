"use client";

import { useState } from "react";

import { answerOf, asPost, NO_ANSWER } from "@/lib/signinPost";
import { type CreateJson, makePasskey, promptWords } from "@/lib/webauthn";
import { Button } from "../ui/Button";
import { Notice } from "../ui/Layout";
import { NoPasskeys, usePasskeySupport } from "./PasskeyIn";
import s from "./login.module.css";

/** The step between a correct code and the console. The server gives no session
 *  before the passkey is there (R-3), so no link here goes past it. */
export default function PasskeySetup() {
  const has = usePasskeySupport();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ended, setEnded] = useState(false);

  async function go() {
    setBusy(true);
    setError(null);
    const stop = (said: { error: string; again: boolean }) => {
      setError(said.error);
      setEnded(said.again);
    };
    try {
      const asked = await answerOf<{ options: CreateJson }>(
        await fetch("/api/operator/signin/passkey/register/options", asPost()),
      );
      if (!asked.ok) return stop(asked);
      let credential: object;
      try {
        credential = await makePasskey(asked.body.options);
      } catch (e) {
        return setError(promptWords(e, "make"));
      }
      const said = await answerOf(await fetch("/api/operator/signin/passkey/register/verify", asPost({ credential })));
      if (!said.ok) return stop(said);
      window.location.href = "/";
    } catch {
      setError(NO_ANSWER);
    } finally {
      setBusy(false);
    }
  }

  /** The ticket is in a cookie that this page cannot read, so the server drops it. */
  async function leave() {
    setBusy(true);
    try {
      await fetch("/api/operator/session", { method: "DELETE" });
      window.location.href = "/login?use=code";
    } catch {
      setError(NO_ANSWER);
      setBusy(false);
    }
  }

  return (
    <div className={s.form}>
      <p>Your code is correct. From now on, you sign in with your finger, your face or your device PIN.</p>
      {has === false && <NoPasskeys />}
      {error && <Notice tone="danger">{error}</Notice>}
      {ended ? (
        <Button kind="main" icon="email" href="/login?use=code">
          Get a new code
        </Button>
      ) : (
        <>
          <Button
            kind="main"
            icon="key"
            disabled={busy || has === false}
            title={has === false ? "This browser cannot use passkeys" : undefined}
            onClick={() => void go()}
          >
            {busy ? "Waiting for your passkey…" : "Set up a passkey"}
          </Button>
          <Button disabled={busy} onClick={() => void leave()}>
            Other address
          </Button>
        </>
      )}
    </div>
  );
}
