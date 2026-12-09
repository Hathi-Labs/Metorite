// The captures of the app store (STORE-1, task 5573) on a port of their own,
// so a run does not meet the dev server of another lane on 3101. It is the
// shape of `myday.config.ts`. Name the spec on the command line: the
// `visual` project matches every `.visual.ts` file.
import base from "../../playwright.config";

export default {
  ...base,
  testDir: ".",
  use: { ...base.use, baseURL: "http://localhost:3197" },
  webServer: {
    ...(base.webServer as object),
    cwd: "../..",
    command: "npx next dev -p 3197",
    url: "http://127.0.0.1:3197/chat",
    reuseExistingServer: false,
  },
};
