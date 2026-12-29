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

  async function go() {
    setBusy(true);
    setError(null);
    try {
      const asked = await answerOf<{ options: GetJson }>(await fetch("/api/operator/signin/passkey/options", asPost()));
      if (!asked.ok) return setError(asked.error);
      let credential: object;
      try {
        credential = await usePasskey(asked.body.options);
      } catch (e) {
        return setError(promptWords(e, "use"));
      }
      const said = await answerOf(await fetch("/api/operator/signin/passkey/verify", asPost({ credential })));
      if (!said.ok) return setError(said.error);
      window.location.href = "/";
    } catch {
      setError(NO_ANSWER);
    } finally {
      setBusy(false);
    }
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
      <p className={s.note}>First time, or a new device?</p>
      <Button icon="email" href="/login?use=code">
        Use a code
      </Button>
    </div>
  );
}
