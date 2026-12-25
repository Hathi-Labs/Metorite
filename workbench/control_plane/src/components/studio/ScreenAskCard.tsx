"use client";

/**
 * The card of a screen write, in the cell of the screen (STU-L1c D4, task 4878,
 * `ai_studio_rows/L1.md`).
 *
 * `useScreenAsk(door)` gives the ask handler that `CustomScreen` passes to the dispatcher of
 * its frame, and the card to draw under the frame. The card is the ONE card of an app
 * request, `AppRequestCard`, with no wrapper of its own look. Each rule of the flow is in
 * `screenAskModel.ts`. The client of the request routes is `appRequests.ts`.
 *
 * At most one card draws, because the dispatcher holds one open ask for each frame (D5).
 *
 * STU-L1d D3: the card passes `asker="app"`, because the request came from the screen of the
 * cell. Only `CodeScreenCell` uses this hook, so no other host of the card passes it.
 *
 * BRAIN-8c: a core write that was refused, or whose result nobody knows, keeps the card with its state and one
 * sentence until the member closes it (`OpenAskCard.end`).
 *
 * STU-L1e (task 6191): when the dispatcher says that a real click started the call (`clicked`), the
 * handler stores the create or the update at once (`runClickWrite`), and no card draws.
 */
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import type { ScreenAskHandler } from "@/app/build/apps/lib/ccBridge";
import { decideRequest, readRequest } from "@/app/integrations/lib/appRequests";
import AppRequestCard from "@/components/AppRequestCard";
import type { StudioDataDoor } from "@/lib/studio/dataDoor";
import { isTestDoor } from "@/lib/studio/sampleRows";
import { type OpenAskCard, nextCard, runClickWrite, runScreenAsk, runTestAsk } from "./screenAskModel";

export interface ScreenAsk {
  /** The ask handler for `CustomScreen`. Its identity stays the same for the life of the cell. */
  onAsk: ScreenAskHandler;
  /** The card that waits for the member, or null. */
  card: ReactNode;
}

export function useScreenAsk(door: StudioDataDoor): ScreenAsk {
  const [open, setOpen] = useState<OpenAskCard | null>(null);
  const doorRef = useRef(door);
  useEffect(() => {
    doorRef.current = door;
  });
  // A removal names its request, so a late end of an old ask never clears a newer card (fix round 2).
  const show = useCallback((card: OpenAskCard | null, requestId?: string) => {
    setOpen((prev) => nextCard(prev, card, requestId));
  }, []);
  const onAsk = useCallback<ScreenAskHandler>(
    (action, args, gone, clicked) =>
      // Task 6001: a test door of the Studio IDE runs the write on memory, with no card.
      isTestDoor(doorRef.current) ? runTestAsk(doorRef.current, action, args, gone)
        // STU-L1e: a real click of the member stores at once, with one new key and no card.
        : clicked === true ? runClickWrite(doorRef.current, action, args, gone, crypto.randomUUID())
          : runScreenAsk(
            { door: doorRef.current, readRequest, decideRequest, newKey: () => crypto.randomUUID(), show },
            action, args, gone,
          ),
    [show],
  );
  const card = open ? (
    <div data-screen-ask="" className="mt-2">
      <AppRequestCard key={open.request.request_id} request={open.request} onDecide={open.decide}
        busy={open.busy} error={open.retry ? null : open.error} note={open.end ? open.end.sentence : open.retry ? open.error : null}
        act={open.end ? { label: "Close", icon: "X", onClick: open.end.close } : open.retry ? { label: open.retrying ? "Trying again…" : "Try again", icon: "RefreshCw", onClick: open.retry } : null}
        asker="app" />
    </div>
  ) : null;
  return { onAsk, card };
}
