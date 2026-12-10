/** The calm overlay of a file drop zone (task 5783). The zone must be `relative`. */
export function DropOverlay({ show }: { show: boolean }) {
  if (!show) return null;
  return (
    <div
      aria-hidden="true"
      data-drop-overlay=""
      className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-[inherit] border-2 border-dashed border-primary bg-primary/10 text-sm font-medium text-primary"
    >
      Drop files to attach
    </div>
  );
}
