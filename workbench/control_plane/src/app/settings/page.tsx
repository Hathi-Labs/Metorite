import { redirect } from "next/navigation";

export default function SettingsRoot() {
  // `/settings/models` was deleted (CP-5). Appearance is open to every member,
  // so it is the one landing that never refuses. An Aroh build lands here too
  // (AROH-11c, task 6221): Aroh is Metorite with a skin.
  redirect("/settings/appearance");
}
