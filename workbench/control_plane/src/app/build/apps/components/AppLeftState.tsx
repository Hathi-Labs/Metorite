"use client";

/**
 * The state of an app frame that left its page (task 4899). The page removed
 * the frame, so the app has no bridge now. The viewer can load the app again in
 * a new frame. The same block shows on the run page and in the Workshop preview.
 */

import Button from "@/components/ui/Button";
import AppIcon from "@/components/Icon";

export default function AppLeftState({ onReload }: { onReload: () => void }) {
  return (
    <div data-app-state="left" role="alert" className="flex flex-col items-center justify-center flex-1 gap-3 text-center px-6">
      <div className="w-11 h-11 rounded-xl bg-destructive/10 flex items-center justify-center">
        <AppIcon name="AlertTriangle" className="w-5 h-5 text-destructive" />
      </div>
      <p className="text-sm font-medium text-foreground">This app left its page</p>
      <p className="text-xs text-muted-foreground max-w-xs">
        The page stopped the app, because it tried to load another page in its frame. Reload the app to start it again.
      </p>
      <Button size="none" layout="" onClick={onReload} className="px-3 sm:px-4 py-2 text-sm">
        Reload app
      </Button>
    </div>
  );
}
