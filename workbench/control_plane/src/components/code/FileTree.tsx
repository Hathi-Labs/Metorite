"use client";

/**
 * The file tree of a code view (ONE-1a lifted it out of the Workshop page). The folders come first,
 * then the files, each A to Z (`treeLevel`). A folder opens and closes. A click on a file picks it.
 * Each row is `RailRow`, the one tree row, so the tree has no hand-rolled control. The caller holds
 * the closed folders, so a re-render keeps them.
 */
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { RailRow } from "@/components/ui/RailRow";
import { treeLevel, type FileTreeDir, type TreeFile } from "@/lib/code/fileTree";

export interface FileTreeProps<F extends TreeFile> {
  dir: FileTreeDir<F>;
  selectedPath: string | null;
  onSelect: (path: string) => void;
  /** Absent: the tree has no delete control. */
  onDelete?: (path: string) => void;
  /** The paths of the folders that are closed. */
  collapsedDirs: ReadonlySet<string>;
  onToggleDir: (path: string) => void;
  /** The tooltip of a file row. Default: its full path. */
  fileTitle?: (file: F) => string;
}

export default function FileTree<F extends TreeFile>(props: FileTreeProps<F>) {
  return <Level {...props} pathPrefix="" depth={0} />;
}

function Level<F extends TreeFile>({
  dir, pathPrefix, depth, selectedPath, onSelect, onDelete, collapsedDirs, onToggleDir, fileTitle,
}: FileTreeProps<F> & { pathPrefix: string; depth: number }) {
  const { dirs, files } = treeLevel(dir);
  return (
    <>
      {dirs.map((name) => {
        const childPath = pathPrefix ? `${pathPrefix}/${name}` : name;
        const collapsed = collapsedDirs.has(childPath);
        const child = dir.dirs.get(name)!;
        return (
          <div key={childPath}>
            <RailRow
              label={name}
              depth={depth}
              tree
              icon={<Icon name={collapsed ? "Folder" : "FolderOpen"} size={14} />}
              expand={{ expanded: !collapsed, onToggle: () => onToggleDir(childPath) }}
              buttonProps={{ title: childPath }}
              onSelect={() => onToggleDir(childPath)}
            />
            {collapsed ? null : (
              <Level dir={child} pathPrefix={childPath} depth={depth + 1} selectedPath={selectedPath} onSelect={onSelect}
                onDelete={onDelete} collapsedDirs={collapsedDirs} onToggleDir={onToggleDir} fileTitle={fileTitle} />
            )}
          </div>
        );
      })}
      {files.map((f) => {
        const del = onDelete ? (
          <Button variant="ghost" size="icon-xs" radius="keep" className="rounded" icon="Trash2"
            aria-label={`Delete ${f.path}`} title={`Delete ${f.path}`} onClick={() => onDelete(f.path)} />
        ) : undefined;
        return (
          <RailRow
            key={f.path}
            label={f.path.split("/").pop() ?? f.path}
            depth={depth}
            tree
            icon={<Icon name="FileCode" size={14} />}
            selected={selectedPath === f.path}
            buttonProps={{ title: fileTitle ? fileTitle(f) : f.path }}
            actions={del}
            phoneActions={del}
            onSelect={() => onSelect(f.path)}
          />
        );
      })}
    </>
  );
}
