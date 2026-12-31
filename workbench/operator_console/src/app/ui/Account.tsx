"use client";

// Who I am, the elevation window, the theme and the way out.
//
// 🔴 The name is the one that the next write is audited under. The shared
// token names nobody, so it draws no name: a made-up one would teach the team
// to trust it. `lib/whoami.ts` decides, and `whoami.test.ts` is the fence.

import { useEffect, useState } from "react";

import { displayName, readWhoami, showable, type Whoami } from "@/lib/whoami";
import { Acts, IconButton } from "./Button";
import Elevation from "./Elevation";
import MyPasskeys from "./MyPasskeys";
import ThemeToggle from "./ThemeToggle";
import s from "./ui.module.css";

export default function Account({ passkeys }: { passkeys?: boolean }) {
  const [who, setWho] = useState<Whoami | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const res = await fetch("/api/operator/session");
        if (!res.ok) return;
        const parsed = readWhoami(await res.json());
        if (live) setWho(parsed);
      } catch {
        // A console that cannot answer gets no name, not a guessed one.
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  async function signOut() {
    // On the session path this REVOKES the row server-side before the cookie
    // is cleared, so the token is dead everywhere rather than just forgotten
    // by this browser.
    try {
      await fetch("/api/operator/session", { method: "DELETE" });
    } catch {
      // The revoke did not reach the server. Still leave: /login's gate treats
      // the cookie as dead, and the row expires on its own clock.
    }
    window.location.href = "/login";
  }

  return (
    <div className={s.account}>
      <Elevation />
      <div className={s.who}>
        {showable(who) && (
          <span data-tip={who.actor}>
            {displayName(who.actor)}
            {who.role && <small>{who.role.replace(/_/g, " ")}</small>}
          </span>
        )}
        <Acts end>
          {passkeys && showable(who) && <IconButton icon="key" label="Your passkeys" onClick={() => setOpen(true)} />}
          <ThemeToggle />
          <IconButton icon="signOut" label="Sign out" onClick={signOut} />
        </Acts>
      </div>
      {open && showable(who) && <MyPasskeys email={who.actor} onClose={() => setOpen(false)} />}
    </div>
  );
}
