"use client";

/**
 * /settings/notifications — how the product may reach the member first (WS-59
 * WN-3, `proactive_reach.md` §20.4). Open to every member, as each page under
 * `/settings` about the member is.
 *
 * The way in is the "Notifications" row of the account menu, which shows only
 * for an org on `REACH_SETTINGS_ORGS`. It is not a nav pane
 * (`launch_surface.md` §2). Off, the page says that it is not available.
 */

import { AppTopBar } from "@/components/AppTopBar";
import { AssistantPageBody } from "@/app/settings/assistant/AssistantPageBody";
import { SETTINGS_PATH, fetchSettings, type SettingsRead } from "@/lib/notificationSettings";
import { useCachedResource } from "@/lib/useCachedResource";
import NotificationsPane from "./NotificationsPane";

export default function NotificationSettingsPage() {
  const { data, error, refresh } = useCachedResource<SettingsRead>(SETTINGS_PATH, fetchSettings);
  const state = data ? (data.available ? "on" : "off") : error ? "error" : "pending";
  return (
    <div className="flex h-full flex-col">
      <AppTopBar
        title="Notifications"
        subtitle={<span className="hidden sm:inline">What may reach you, where and when</span>}
      />
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        <AssistantPageBody state={state} onRetry={() => void refresh()}>
          {data?.available ? <NotificationsPane settings={data} /> : null}
        </AssistantPageBody>
      </div>
    </div>
  );
}
