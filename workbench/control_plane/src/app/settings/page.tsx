import { redirect } from "next/navigation";

import SettingsAreaHome from "@/lib/shell/SettingsAreaHome";
import { settingsAreaOn } from "@/lib/shell/settingsArea";

export default function SettingsRoot() {
  // AROH-10g: an Aroh build draws the area page here (`aroh_look.md` §8.4).
  if (settingsAreaOn()) return <SettingsAreaHome />;
  // `/settings/models` was deleted (CP-5). Appearance is open to every member,
  // so it is the one landing that never refuses.
  redirect("/settings/appearance");
}
