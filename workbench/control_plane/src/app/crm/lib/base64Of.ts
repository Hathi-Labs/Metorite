/** The file as base64, with no `data:` in front. */
export function base64Of(file: File): Promise<string> {
  return new Promise((ok, no) => {
    const reader = new FileReader();
    reader.onload = () => ok(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => no(new Error("That file could not be opened."));
    reader.readAsDataURL(file);
  });
}
