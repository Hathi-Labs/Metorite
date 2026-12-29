"use client";

import { useEffect, useState } from "react";

import { answerOf, asPost, NO_ANSWER } from "@/lib/signinPost";
import { type GetJson, hasPasskeys, promptWords, usePasskey } from "@/lib/webauthn";
import { Button } from "../ui/Button";
import { Notice } from "../ui/Layout";
import s from "./login.module.css";

/** Null until the browser has said it, so the first draw never warns. */
export function usePasskeySupport(): boolean | null {
  const [has, setHas] = useState<boolean | null>(null);
  useEffect(() => setHas(hasPasskeys()), []);
  return has;
}

export const NoPasskeys = () => (
  <Notice>This browser cannot use passkeys. Open this page in another browser, or ask an admin for the emergency way in.</Notice>
);

/** The way in for a person who has a passkey. No address: the page shows nobody
 *  who is staff (operator_passkey_signin.md §3.3). */
export default function PasskeyIn() {
  const has = usePasskeySupport();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** The words of a refusal, or null when the person is in. */
  async function attempt(): Promise<string | null> {
    const asked = await answerOf<{ options: GetJson }>(await fetch("/api/operator/signin/passkey/options", asPost()));
    if (!asked.ok) return asked.error;
    let credential: object;
    try {
      credential = await usePasskey(asked.body.options);
    } catch (e) {
      return promptWords(e, "use");
    }
    const said = await answerOf(await fetch("/api/operator/signin/passkey/verify", asPost({ credential })));
    return said.ok ? null : said.error;
  }

  async function go() {
    setBusy(true);
    setError(null);
    const refused = await attempt().catch(() => NO_ANSWER);
    // The button stays off while the next page loads.
    if (refused === null) return void (window.location.href = "/");
    setError(refused);
    setBusy(false);
  }

  return (
    <div className={s.form}>
      {has === false && <NoPasskeys />}
      {error && <Notice tone="danger">{error}</Notice>}
      <Button
        kind="main"
        icon="key"
        disabled={busy || has === false}
        title={has === false ? "This browser cannot use passkeys" : undefined}
        onClick={() => void go()}
      >
        {busy ? "Waiting for your passkey…" : "Sign in with a passkey"}
      </Button>
      {/* A code leads to a new passkey, and this browser cannot make one. */}
      {has !== false && (
        <>
          <p className={s.note}>First time here?</p>
          <Button icon="email" href="/login?use=code">
            Use a code
          </Button>
          <p className={s.note}>On a new device, use the passkey of your phone, or ask an admin to reset it.</p>
        </>
      )}
    </div>
  );
}
