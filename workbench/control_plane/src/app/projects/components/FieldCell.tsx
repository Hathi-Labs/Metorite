/**
 * One property row of the task card. It lives in its own file so that the
 * milestone page draws the same row without an import of `TaskBody`.
 *
 * ⚠️ **A row, not a bordered card (owner, 2026-10-19).** Each field was a
 * card with an uppercase label above its control, so nine fields filled the
 * first screen of the side panel. Description and Tags sat below the fold,
 * and the owner could not find where to add a tag. A row is half the height.
 * It is the property list every tracker the owner compared draws: Linear,
 * Plane, Jira. The label is sentence case, like the section headings above it
 * (`Collapsible.tsx` filed the uppercase here as the wrong side).
 */
import Icon from "@/components/Icon";

export function FieldCell({
  label,
  icon,
  children,
}: {
  label: string;
  icon: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-w-0 items-start gap-3 rounded-md px-1 py-1 hover:bg-muted/30">
      <span className="flex h-8 w-24 shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
        <Icon name={icon} className="h-3.5 w-3.5 shrink-0" />
        <span className="truncate">{label}</span>
      </span>
      <div className="flex min-h-8 min-w-0 flex-1 items-center gap-2 text-sm text-foreground">
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  );
}
