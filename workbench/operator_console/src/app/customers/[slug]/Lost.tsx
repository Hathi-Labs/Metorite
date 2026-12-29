"use client";

// A read of the Usage tab that failed. The reason goes in the log of the
// server (`load.ts`), because a status code is no word for staff.

import { useRouter } from "next/navigation";
import { useTransition } from "react";

import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Layout";
import u from "./usage.module.css";

export function Lost({ what }: { what: string }) {
  const router = useRouter();
  const [busy, start] = useTransition();
  return (
    <Notice tone="warn">
      <span className={u.lost}>
        {what} did not load.
        <Button icon="refresh" onClick={() => start(() => router.refresh())}>
          {busy ? "Loading" : "Try again"}
        </Button>
      </span>
    </Notice>
  );
}
