/**
 * The Monaco language id of a file, by its extension. The Workshop and the Studio IDE share it
 * (ONE-1a lifted it out of the Workshop page). An extension that this list does not know gives
 * `plaintext`, because a wrong guess colours the code wrongly.
 */
export function monacoLanguage(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase() ?? "";
  switch (ext) {
    case "tsx":
    case "ts":
      return "typescript";
    case "jsx":
    case "js":
    case "mjs":
      return "javascript";
    case "json":
      return "json";
    case "html":
    case "htm":
      return "html";
    case "css":
      return "css";
    case "md":
      return "markdown";
    default:
      return "plaintext";
  }
}
