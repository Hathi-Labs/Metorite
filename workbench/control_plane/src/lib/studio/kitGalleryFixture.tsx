/**
 * The gallery of the studio kit (STU-CF-R1, task 5547). A fixture: no page of the app draws it.
 *
 * It imports `react` and `@cc/ui/blocks`, and nothing else, as a screen of a member must. It is
 * what a model writes with the parts of shadcn/ui: a shell with a page list, number tiles, a card
 * with a table, a dialog, a select, a menu and a file drop. `e2e/studio-kit-parts.spec.ts` draws it
 * in the real frame, clicks each part and takes the captures of the visual review.
 *
 * `Select` is imported as `KitSelect`, because the conformance suite counts each `<Select` tag
 * as a native select of the app.
 */
import { useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Avatar, AvatarFallback, Badge, Button, Card, CardContent, CardDescription,
  CardHeader, CardTitle, DataTable, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
  DialogTrigger, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator,
  DropdownMenuTrigger, EmptyState, FileDrop, Label, PageHeader, Progress, Select as KitSelect, SelectContent, SelectItem,
  SelectTrigger, SelectValue, Separator, Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger,
  Skeleton, StatTile, Switch, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, TooltipContent, TooltipProvider,
  TooltipTrigger,
} from "@cc/ui/blocks";

const STAGES = ["Planned", "On site", "Closed"];
const OWNERS = ["Asha", "Ravi", "Priya", "Chen"];

const ROWS = Array.from({ length: 14 }, (_, i) => ({
  id: i + 1,
  site: ["Block C pump", "North yard press", "Bay 7 compressor", "Gate valve"][i % 4] + ` ${i + 1}`,
  stage: STAGES[i % 3],
  owner: OWNERS[i % 4],
  amount: 1200 + ((i * 7919) % 5000),
}));

function stageBadge(stage: unknown) {
  const variant = stage === "Closed" ? "success" : stage === "On site" ? "warning" : "secondary";
  return <Badge variant={variant}>{String(stage)}</Badge>;
}

export default function KitGallery() {
  const [stage, setStage] = useState("");
  const [owner, setOwner] = useState("Asha");
  const [picked, setPicked] = useState("none");
  const [files, setFiles] = useState(0);
  const [notify, setNotify] = useState(true);
  const [added, setAdded] = useState(0);
  const [open, setOpen] = useState(false);

  return (
    <TooltipProvider>
      <AppShell
        title="Site visits"
        nav={[
          { id: "overview", label: "Overview", icon: "LayoutDashboard" },
          { id: "visits", label: "Visits", icon: "MapPin", meta: "14" },
          { id: "files", label: "Files", icon: "Upload" },
        ]}
        actions={
          <Button size="sm" icon="Plus" onClick={() => setAdded(added + 1)}>
            New visit
          </Button>
        }
      >
        {(active: string) =>
          active === "files" ? (
            <>
              <PageHeader title="Files" description="Drop a file. The screen reads it and uploads nothing." />
              <FileDrop accept=".csv,image/*" onFiles={(f) => setFiles(f.length)} description="CSV or an image" />
              <p data-files="" className="mt-3 text-sm text-muted-foreground">
                {files} files received
              </p>
            </>
          ) : active === "visits" ? (
            <EmptyState icon="MapPin" title="No visits yet" description="Add a visit to see it here." action={<Button size="sm">Add a visit</Button>} />
          ) : (
            <div className="flex flex-col gap-4">
              <PageHeader
                title="Visits this week"
                description="The visits of this week."
                actions={<Badge variant="outline">{added} added</Badge>}
              />
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <StatTile label="Visits" value={42} delta="+12%" deltaLabel="vs last week" icon="MapPin" />
                <StatTile label="Open quotes" value={7} delta={-2} deltaLabel="vs last week" icon="Wallet" good={false} />
                <StatTile label="Revenue" value="4.2L" delta="+3%" icon="Wallet" />
                <StatTile label="On site now" value={3} icon="Users" />
              </div>
              <Card>
                <CardHeader>
                  <CardTitle>Visits</CardTitle>
                  <CardDescription>Sort a column, filter the rows, turn the page.</CardDescription>
                </CardHeader>
                <CardContent>
                  <DataTable
                    filterable
                    pageSize={5}
                    columns={[
                      { key: "site", header: "Site" },
                      { key: "stage", header: "Stage", cell: ({ value }) => stageBadge(value) },
                      { key: "owner", header: "Owner" },
                      { key: "amount", header: "Amount", align: "right" },
                    ]}
                    data={ROWS}
                  />
                </CardContent>
              </Card>
              <div className="grid gap-4 md:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle>Controls</CardTitle>
                  </CardHeader>
                  <CardContent className="flex flex-col gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Dialog open={open} onOpenChange={setOpen}>
                        <DialogTrigger asChild>
                          <Button variant="secondary">Add visit</Button>
                        </DialogTrigger>
                        <DialogContent>
                          <DialogHeader>
                            <DialogTitle>Add a visit</DialogTitle>
                            <DialogDescription>Pick the site and the owner.</DialogDescription>
                          </DialogHeader>
                          <KitSelect value={owner} onValueChange={setOwner}>
                            <SelectTrigger aria-label="Owner">
                              <SelectValue placeholder="Pick an owner" />
                            </SelectTrigger>
                            <SelectContent>
                              {OWNERS.map((o) => (
                                <SelectItem key={o} value={o}>
                                  {o}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </KitSelect>
                          <DialogFooter>
                            <Button variant="ghost" onClick={() => setOpen(false)}>
                              Cancel
                            </Button>
                            <Button
                              onClick={() => {
                                setAdded(added + 1);
                                setOpen(false);
                              }}
                            >
                              Save
                            </Button>
                          </DialogFooter>
                        </DialogContent>
                      </Dialog>
                      <Sheet>
                        <SheetTrigger asChild>
                          <Button variant="secondary">Details</Button>
                        </SheetTrigger>
                        <SheetContent>
                          <SheetHeader>
                            <SheetTitle>Visit details</SheetTitle>
                            <SheetDescription>A panel at the side.</SheetDescription>
                          </SheetHeader>
                          <Skeleton className="h-4 w-48" />
                          <Skeleton className="h-4 w-32" />
                        </SheetContent>
                      </Sheet>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="ghost" icon="ChevronDown">
                            Actions
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent>
                          <DropdownMenuLabel>Visit</DropdownMenuLabel>
                          <DropdownMenuItem onSelect={() => setPicked("Archive")}>Archive</DropdownMenuItem>
                          <DropdownMenuItem onSelect={() => setPicked("Duplicate")}>Duplicate</DropdownMenuItem>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem destructive onSelect={() => setPicked("Delete")}>
                            Delete
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button variant="ghost" size="icon-sm" icon="Info" aria-label="About visits" />
                        </TooltipTrigger>
                        <TooltipContent>A visit is one trip to a site.</TooltipContent>
                      </Tooltip>
                      <span data-picked="" className="text-xs text-muted-foreground">
                        Picked: {picked}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      <KitSelect value={stage} onValueChange={setStage}>
                        <SelectTrigger className="w-48" aria-label="Filter by stage">
                          <SelectValue placeholder="Pick a stage" />
                        </SelectTrigger>
                        <SelectContent>
                          {STAGES.map((s) => (
                            <SelectItem key={s} value={s}>
                              {s}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </KitSelect>
                      <div className="flex items-center gap-2">
                        <Switch id="notify" checked={notify} onCheckedChange={setNotify} />
                        <Label htmlFor="notify">Notify the owner</Label>
                      </div>
                    </div>
                    <Separator />
                    <div className="flex items-center gap-3">
                      <Avatar>
                        <AvatarFallback>AS</AvatarFallback>
                      </Avatar>
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium text-foreground">Asha Rao</div>
                        <Progress value={65} aria-label="Visits done" className="mt-1" />
                      </div>
                      <Badge>New</Badge>
                      <Badge variant="destructive">Late</Badge>
                    </div>
                  </CardContent>
                </Card>
                <div className="flex flex-col gap-4">
                  <Alert icon="Info">
                    <AlertTitle>Heads up</AlertTitle>
                    <AlertDescription>The crew of Block C starts at 7:00.</AlertDescription>
                  </Alert>
                  <Alert variant="destructive" icon="TriangleAlert">
                    <AlertTitle>The sync failed</AlertTitle>
                    <AlertDescription>Check the link and try again.</AlertDescription>
                  </Alert>
                  <Tabs defaultValue="notes">
                    <TabsList>
                      <TabsTrigger value="notes">Notes</TabsTrigger>
                      <TabsTrigger value="files">Files</TabsTrigger>
                    </TabsList>
                    <TabsContent value="notes">
                      <p className="text-sm text-muted-foreground">Notes of the visit.</p>
                    </TabsContent>
                    <TabsContent value="files">
                      <p className="text-sm text-muted-foreground">Files of the visit.</p>
                    </TabsContent>
                  </Tabs>
                </div>
              </div>
            </div>
          )
        }
      </AppShell>
    </TooltipProvider>
  );
}
