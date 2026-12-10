"use client";

/**
 * The question before a chat goes, while its files stay (WS-60 AM-10).
 *
 * Mounted once, in the root layout. `lib/chatDelete.ts` opens it. It shows at
 * once, and the count of the files comes in when the registry answers.
 */
import { useEffect, useState } from "react";

import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { answerDeleteChat, chatFiles, deleteWords, useDeleteAsk, type ChatFiles } from "@/lib/chatDelete";

export default function ChatDeleteDialog() {
  const asked = useDeleteAsk();
  const [count, setCount] = useState<{ chatId: string; files: ChatFiles | null } | null>(null);
  const chatId = asked?.chatId;
  useEffect(() => {
    if (!chatId) return;
    let live = true;
    void chatFiles(chatId).then((files) => {
      if (live) setCount({ chatId, files });
    });
    return () => {
      live = false;
    };
  }, [chatId]);
  return (
    <ConfirmDialog
      open={asked !== null}
      title="Delete this chat?"
      // Until the count comes, only the question: a chat may have no file.
      body={count !== null && count.chatId === chatId ? deleteWords(count.files) : ""}
      confirmLabel="Delete"
      onConfirm={() => answerDeleteChat(true)}
      onCancel={() => answerDeleteChat(false)}
    />
  );
}
