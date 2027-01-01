"use client";

/**
 * The one dialog that asks before a switch or a sign-out drops typed text
 * (task 7249). The rules are `lib/accountQuestion.ts`. The shell mounts it once
 * (`AppShell.tsx`, the chrome hosts), so each account menu shares it.
 *
 * `data-leave-question` keeps an open account menu in its place (`useDismiss`), so
 * "Stay" gives the focus back to the control that asked.
 *
 * Fence: `accountLeaveQuestion.live.test.tsx`.
 */
import { useEffect, useSyncExternalStore } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { answerLeave, mountQuestion, onQuestion, questionOpen, takeBackLeave } from "@/lib/accountQuestion";

const CLOSED = () => false;

export default function AccountLeaveQuestion() {
  const open = useSyncExternalStore(onQuestion, questionOpen, CLOSED);
  useEffect(() => mountQuestion(), []);
  useEffect(() => {
    // The Back button can bring this page back as it was. The old "Leave" is over then.
    const onShow = (e: PageTransitionEvent) => {
      if (e.persisted) takeBackLeave();
    };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);
  return (
    <ConfirmDialog
      open={open}
      title="Leave without saving?"
      body="You have unsaved changes on this page. If you leave this account now, you lose them."
      confirmLabel="Leave"
      cancelLabel="Stay"
      defaultFocus="cancel"
      icon="LogOut"
      onConfirm={() => answerLeave(true)}
      onCancel={() => answerLeave(false)}
    >
      {open && <span hidden data-leave-question="" />}
    </ConfirmDialog>
  );
}
