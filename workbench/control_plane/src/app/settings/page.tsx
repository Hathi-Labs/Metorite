import { redirect } from "next/navigation";

import { arohLook } from "@/lib/brand";
import SettingsAreaHome from "@/lib/shell/SettingsAreaHome";

export default function SettingsRoot() {
  // AROH-10g: an Aroh build draws the area page here (`aroh_look.md` §8.4).
  if (arohLook()) return <SettingsAreaHome />;
  // `/settings/models` was deleted (CP-5). Appearance is open to every member,
  // so it is the one landing that never refuses.
  redirect("/settings/appearance");
}
