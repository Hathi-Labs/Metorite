/**
 * The size of the code files of an app, as the server counts it (G8a, STU-CAP-4, task 7368).
 *
 * The page, the compile of a screen and the outside kit all count here. The server twin is `_files_size` of
 * `gateway/studio/packages_store.py`. `tests/fixtures/studio_code_size_cases.json` holds the two equal.
 */

/** The bytes of the jsonb text that the server counts: `json.dumps` with its default separators, UTF-8. */
export function filesBytes(files: Readonly<Record<string, string>>): number {
  const n = Object.keys(files).length;
  const compact = new TextEncoder().encode(JSON.stringify(files)).length;
  return n === 0 ? compact : compact + (n - 1) + n;
}
