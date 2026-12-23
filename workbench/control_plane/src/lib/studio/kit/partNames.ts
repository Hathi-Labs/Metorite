/**
 * The names of the shadcn-style parts that `@cc/ui/blocks` exports from `lib/studio/kit/`
 * (STU-CF-R1, task 5547). `kit.test.tsx` holds this list equal to the entry, so a part cannot join
 * the kit, or leave it, with no test noticing.
 */
export const KIT_PART_NAMES: readonly string[] = [
  "Card", "CardHeader", "CardTitle", "CardDescription", "CardContent", "CardFooter",
  "Table", "TableHeader", "TableBody", "TableRow", "TableHead", "TableCell", "TableCaption",
  "DataTable", "OverflowTip", "formatMoney", "formatNumber", "linkId", "linkIds", "sameLink", "moneyValue", "moneyMinor", "sumMoney", "useMe", "useChangesLeft",
  "Dialog", "DialogTrigger", "DialogClose", "DialogContent", "DialogHeader", "DialogTitle", "DialogDescription", "DialogFooter",
  "Sheet", "SheetTrigger", "SheetClose", "SheetContent", "SheetHeader", "SheetTitle", "SheetDescription", "SheetFooter",
  "Select", "SelectTrigger", "SelectValue", "SelectContent", "SelectItem", "SelectGroup", "SelectLabel",
  "TabsList", "TabsTrigger", "TabsContent",
  "Badge", "Label", "Switch", "Separator", "Alert", "AlertTitle", "AlertDescription", "Progress", "Skeleton",
  "Avatar", "AvatarImage", "AvatarFallback",
  "DropdownMenu", "DropdownMenuTrigger", "DropdownMenuContent", "DropdownMenuItem", "DropdownMenuLabel", "DropdownMenuSeparator",
  "Tooltip", "TooltipTrigger", "TooltipContent", "TooltipProvider",
  "AppShell", "PageHeader", "StatTile", "EmptyState", "FileDrop", "FileField", "FileView", "AppImage",
  "KanbanBoard", "RecordPanel", "ViewSwitcher", "FilterBar", "CalendarMonth",
  "BarChartCard", "LineChartCard", "AreaChartCard", "DonutChartCard", "chartTheme", "Timeline", "Stepper",
];
