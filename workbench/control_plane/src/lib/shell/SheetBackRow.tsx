/**
 * The back row of the phone sheet (ONE-1d, task 5273): "← <app name>". The
 * dock draws it only when `sheetBackLabel` gives a name, and passes `toPeek`
 * as `onBack`, so the row and the sheet handle drop the sheet the same way.
 *
 * Fence (R7): `sheetBack.test.tsx`.
 */
import Button from "@/components/ui/Button";

export default function SheetBackRow({
  label,
  onBack,
  className = "",
}: {
  label: string;
  onBack: () => void;
  className?: string;
}) {
  return (
    <div data-sheet-back="" className="flex shrink-0 items-center px-2 pb-1">
      <Button
        variant="ghost"
        size="sm"
        icon="ArrowLeft"
        aria-label={`Back to ${label}`}
        title={`Back to ${label}`}
        className={`min-w-0 max-w-full ${className}`.trim()}
        onClick={onBack}
      >
        <span className="truncate">{label}</span>
      </Button>
    </div>
  );
}
