/**
 * `@cc/ui/blocks` — the second entry of the one kit `@cc/ui` (L4a, task 4784).
 *
 * A custom screen (`ai_studio.md` §5.4) imports the blocks of the app from here.
 * This file ONLY re-exports. It declares no component, so a block in the frame is
 * the same source file that the app draws. `lib/artifactUi.tsx` stays the first
 * entry, for chat artifacts, and does not change.
 *
 * The frame build (`lib/studio/frameRuntime.ts`) bundles this entry with React
 * 19.2.4, the React of the app. Fence: `lib/studio/frameRuntime.test.ts`.
 *
 * A block takes its data from the screen. The screen reads through a door of the
 * type `StudioDataDoor` (L4 pin 5), so the type comes from this entry too.
 * Icons come through `Icon`, never from `lucide-react` (L4 pin 6).
 */
export { StudioStat } from "@/components/studio/StudioStat";
export { default as StudioBlockState } from "@/components/studio/StudioBlockState";
export type { BlockShape, StudioBlockStateProps } from "@/components/studio/StudioBlockState";
export { default as StudioDetail } from "@/components/studio/StudioDetail";
export type { StudioDetailProps } from "@/components/studio/StudioDetail";
// In the frame a save waits for the member to approve a card (STU-L1c), and a relation is
// read-only (task 5070).
export { default as StudioForm } from "@/components/studio/StudioForm";
export type { StudioFormProps } from "@/components/studio/StudioForm";
// In the frame the Table and the Board only show rows (task 5076).
export { default as StudioTable } from "@/components/studio/StudioTable";
export type { StudioTableProps } from "@/components/studio/StudioTable";
export { default as StudioBoard } from "@/components/studio/StudioBoard";
export type { StudioBoardProps } from "@/components/studio/StudioBoard";
export type { FieldSpec } from "@/lib/studio/fieldCheck";
// STU-CF-R1 (task 5547): the shadcn/ui parts of the studio kit, built on the own parts and tokens of
// the app. They come after the blocks of the app, and `lib/studio/kit/partNames.ts` names them.
export { TabsContent, TabsList, TabsTrigger } from "@/lib/studio/kit/tabsParts";
export type { TabsContentProps, TabsListProps, TabsTriggerProps } from "@/lib/studio/kit/tabsParts";
export type { TabsRootProps } from "@/lib/studio/kit/tabs";
export { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/lib/studio/kit/card";
export { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/lib/studio/kit/table";
export { DataTable } from "@/lib/studio/kit/dataTable";
export type { DataTableColumn, DataTableProps } from "@/lib/studio/kit/dataTable";
export { OverflowTip } from "@/lib/studio/kit/overflowTip";
// Money and numbers (task 5554): ₹ in lakh and crore by default. `StatTile` and `DataTable` call them for a money value.
export { formatMoney, formatNumber } from "@/lib/studio/kit/format";
export type { FormatOptions, MoneyValue } from "@/lib/studio/kit/format";
// Value shapes of the store (task 5554): a link is `{ id }`, money is `{ minor, currency }`.
export { linkId, linkIds, moneyValue, sameLink } from "@/lib/studio/kit/links";
// STU-CF-R4 (task 5554): totals that name the unit. `moneyValue` gives RUPEES, `moneyMinor` gives PAISE, `sumMoney` adds in paise.
export { moneyMinor, sumMoney } from "@/lib/studio/kit/money";
// STU-CF-R4: the signed-in member of the screen, `{ email, name }`. It reads `cc.me` of the frame.
export { useMe } from "@/lib/studio/screenMe";
export type { ScreenMe } from "@/lib/studio/screenMe";
// Task 6459: how many changes the page can still send, and whether an approval card waits. The page counts, never the screen.
export { useChangesLeft } from "@/lib/studio/kit/changesLeft";
export type { PageChanges } from "@/lib/studio/dataDoor";
export {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
  Sheet, SheetClose, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle, SheetTrigger,
} from "@/lib/studio/kit/dialog";
export type { DialogProps, DialogContentProps, SheetContentProps } from "@/lib/studio/kit/dialog";
export { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/lib/studio/kit/select";
export type { SelectProps, SelectItemProps } from "@/lib/studio/kit/select";
export {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
  Tooltip, TooltipContent, TooltipProvider, TooltipTrigger,
} from "@/lib/studio/kit/menu";
export {
  Alert, AlertDescription, AlertTitle, Avatar, AvatarFallback, AvatarImage, Badge, Label, Progress, Separator, Skeleton, Switch,
} from "@/lib/studio/kit/parts";
export { AppImage, AppShell, EmptyState, FileDrop, FileField, FileView, PageHeader, StatTile } from "@/lib/studio/kit/app";
export type { AppNavItem, AppShellProps, FileDropProps, AppImageProps, FileFieldProps, FileViewProps } from "@/lib/studio/kit/app";
// STU-FILE Q6: the shapes of a file call, for a screen that calls door.pickFile or door.file itself.
export type { FileBytes, FileRef, PickedFile, PickRequest } from "@/lib/studio/fileRef";
// Metorite app patterns (STU-CF-R1, KIT2): the board, the record panel, the view bar, the month, the charts and the feeds.
export { KanbanBoard } from "@/lib/studio/kit/kanban";
export type { KanbanBoardProps, KanbanCardData, KanbanColumnDef } from "@/lib/studio/kit/kanban";
export { FilterBar, RecordPanel, ViewSwitcher } from "@/lib/studio/kit/record";
export type { FilterBarProps, FilterChipDef, RecordField, RecordPanelProps, SortOption, ViewDef, ViewSwitcherProps } from "@/lib/studio/kit/record";
export { CalendarMonth } from "@/lib/studio/kit/calendar";
export type { CalendarEventData, CalendarMonthProps } from "@/lib/studio/kit/calendar";
export { AreaChartCard, BarChartCard, DonutChartCard, LineChartCard, chartTheme } from "@/lib/studio/kit/charts";
export type { ChartSeries, ChartTheme, DonutChartCardProps, NumberSystem, BarChartCardProps } from "@/lib/studio/kit/charts";
export { Stepper, Timeline } from "@/lib/studio/kit/flow";
export type { StepDef, StepperProps, TimelineItem, TimelineProps } from "@/lib/studio/kit/flow";
// `Tabs` is one name for the data-driven bar and for the compositional parts (STU-CF-R1).
export { Tabs } from "@/lib/studio/kit/tabs";
export type { TabDef, TabsProps } from "@/components/Tabs";
export { default as Button } from "@/components/ui/Button";
export type { ButtonProps, ButtonSize, ButtonVariant } from "@/components/ui/Button";
export { Input, Textarea } from "@/components/ui/Input";
export type { InputProps, InputSize, TextareaProps } from "@/components/ui/Input";
// Task 6673: the kit checkbox also takes onCheckedChange(checked), as the kit Switch does.
export { Checkbox } from "@/lib/studio/kit/checkbox";
export type { KitCheckboxProps as CheckboxProps } from "@/lib/studio/kit/checkbox";
export type { CheckboxSize } from "@/components/ui/Checkbox";
// The runtime of the frame mounts the provider of these toasts (`screenRuntime.ts`).
// STU-CF-R3: the kit hook adds `toast(...)`, the shadcn form that Mira writes, to the methods of the app hook.
export { useToast } from "@/lib/studio/kit/toast";
export type { KitToastApi, ToastCall } from "@/lib/studio/kit/toast";
export type { ToastAction, ToastApi, ToastPromiseSpec, ToastVariant } from "@/components/ui/Toast";
export { default as Icon } from "@/components/Icon";
export type { IconProps } from "@/components/Icon";
export type { Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
