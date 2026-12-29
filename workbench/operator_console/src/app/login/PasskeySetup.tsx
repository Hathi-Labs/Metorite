"use client";

import { useState } from "react";

import { setUpPasskey } from "@/lib/passkeySetup";
import { NO_ANSWER } from "@/lib/signinPost";
import { Button } from "../ui/Button";
import { Notice } from "../ui/Layout";
import { NoPasskeys, usePasskeySupport } from "./PasskeyIn";
import s from "./login.module.css";

/** The step between a correct code and the console. The server gives no session
 *  before the passkey is there (R-3), so no link here goes past it. */
export default function PasskeySetup({ email }: { email: string }) {
  const has = usePasskeySupport();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ended, setEnded] = useState(false);

  async function go() {
    setBusy(true);
    setError(null);
    const end = await setUpPasskey(email);
    // The button stays off while the next page loads.
    if ("next" in end) return void window.location.assign(end.next);
    setError(end.error);
    setEnded(end.again);
    setBusy(false);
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
      <p>
        Your code is correct. This passkey is for <strong>{email}</strong>.{" "}
        From now on, you sign in with your finger, your face or your device PIN.
      </p>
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
