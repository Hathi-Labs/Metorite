/**
 * The tree of a flat file list, grouped by the segments of each path (ONE-1a lifted it out of the
 * Workshop page). `components/code/FileTree.tsx` draws it. Pure, so a test reads it with no DOM.
 */

/** The least that a tree file needs: its path. */
export interface TreeFile {
  path: string;
}

/** One directory level: `files` are the leaves at this level, `dirs` the subtrees by name. */
export interface FileTreeDir<F extends TreeFile = TreeFile> {
  dirs: Map<string, FileTreeDir<F>>;
  files: F[];
}

export function emptyTreeDir<F extends TreeFile = TreeFile>(): FileTreeDir<F> {
  return { dirs: new Map(), files: [] };
}

/** Groups a flat list into a tree by path segments, to any depth. */
export function buildFileTree<F extends TreeFile>(files: readonly F[]): FileTreeDir<F> {
  const root = emptyTreeDir<F>();
  for (const f of files) {
    const segments = f.path.split("/").filter(Boolean);
    let node = root;
    for (let i = 0; i < segments.length - 1; i++) {
      const name = segments[i];
      let child = node.dirs.get(name);
      if (!child) {
        child = emptyTreeDir<F>();
        node.dirs.set(name, child);
      }
      node = child;
    }
    node.files.push(f);
  }
  return root;
}

/** The order of one level, as an IDE explorer draws it: the folders A to Z, then the files A to Z. */
export function treeLevel<F extends TreeFile>(dir: FileTreeDir<F>): { dirs: string[]; files: F[] } {
  return {
    dirs: Array.from(dir.dirs.keys()).sort(),
    files: [...dir.files].sort((a, b) => a.path.localeCompare(b.path)),
  };
}
