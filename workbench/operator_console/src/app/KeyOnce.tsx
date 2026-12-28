"use client";

// A new API key. The create of a customer and the "New key" dialog both show it
// here, so there is one look for it.
//
// 🔴 This is the only moment that the key exists. The Console stores a hash.
// Keep it in the state of the dialog: never in a URL, a log or a browser store.

import { useState } from "react";

import s from "./customers.module.css";
import { Button } from "./ui/Button";

export default function KeyOnce({ token }: { token: string }) {
  const [said, setSaid] = useState<string | null>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(token);
      setSaid("Copied");
    } catch {
      // No permission, or no secure page. The text is there to select.
      setSaid("Select it and copy");
    }
  }
  return (
    <div className={s.key}>
      <strong>Copy it now. It never shows again.</strong>
      <code>{token}</code>
      <span className={s.keyEnd}>
        <Button icon="copy" onClick={copy}>
          Copy key
        </Button>
        <span role="status">{said ?? "It goes on their server."}</span>
      </span>
    </div>
  );
}
