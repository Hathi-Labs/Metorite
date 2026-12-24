/** The rules of `FileDrop` (STU-CF-R1): which dropped files the `accept` text lets in. Pure, so a test reads it. */

export interface FileLike {
  name: string;
  type: string;
}

/** True when `file` matches one token of an `accept` text: an extension, `image/*`, or a full type. No accept lets all in. */
export function acceptsFile(file: FileLike, accept?: string): boolean {
  const tokens = (accept ?? "").split(",").map((t) => t.trim().toLowerCase()).filter(Boolean);
  if (tokens.length === 0) return true;
  const name = file.name.toLowerCase();
  const type = file.type.toLowerCase();
  return tokens.some((t) => {
    if (t.startsWith(".")) return name.endsWith(t);
    if (t.endsWith("/*")) return type.startsWith(t.slice(0, -1));
    return type === t;
  });
}

/** The files of a list that pass `accept`, as an array. With `multiple` false, at most the first one. */
export function filesFrom<T extends FileLike>(list: ArrayLike<T> | null | undefined, accept?: string, multiple = true): T[] {
  const all = Array.from(list ?? []).filter((f) => acceptsFile(f, accept));
  return multiple ? all : all.slice(0, 1);
}
