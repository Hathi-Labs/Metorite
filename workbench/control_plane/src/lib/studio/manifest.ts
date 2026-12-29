// The Studio package manifest, schema v1 (STU-A2). Types only: no runtime code.
// The twin of packages/acb_common/acb_common/studio_manifest.py.
// tests/unit/test_studio_manifest_ts_parity.py holds the two equal.

export type StudioVersion = 1;

export type ClassLetter = "A" | "B" | "C" | "X";

export type FieldType =
  | "text"
  | "longText"
  | "number"
  | "money"
  | "date"
  | "datetime"
  | "checkbox"
  | "select"
  | "multiSelect"
  | "person"
  | "relation"
  | "file"
  | "url"
  | "email"
  | "phone"
  | "geo"
  | "richText"
  | "rating"
  | "duration"
  | "quantity"
  | "percent"
  | "barcode"
  | "autonumber"
  | "coded";

export type BlockName =
  | "table"
  | "form"
  | "detail"
  | "board"
  | "chart"
  | "stat"
  | "calendar"
  | "timeline"
  | "mindMap"
  | "processFlow"
  | "checklist"
  | "map"
  | "markdown"
  | "tree"
  | "recordPdf"
  | "code";

export type NavIcon =
  | "Home"
  | "LayoutDashboard"
  | "LayoutGrid"
  | "List"
  | "ListChecks"
  | "Table"
  | "Kanban"
  | "Calendar"
  | "CalendarDays"
  | "Clock"
  | "Users"
  | "User"
  | "Briefcase"
  | "Handshake"
  | "Inbox"
  | "Mail"
  | "Phone"
  | "MessageCircle"
  | "FileText"
  | "Files"
  | "FolderOpen"
  | "Tag"
  | "Star"
  | "Flag"
  | "Bell"
  | "Bookmark"
  | "Wallet"
  | "Receipt"
  | "Package"
  | "Truck"
  | "MapPin"
  | "Wrench"
  | "Settings"
  | "ClipboardList"
  | "CheckSquare"
  | "Target"
  | "Trophy"
  | "Lightbulb"
  | "BookOpen"
  | "Layers"
  | "Activity"
  | "Sparkles";

/** The icon list of a rail row. `NAV_ICONS` of `studio_manifest.py` is the twin, and a parity test holds them equal. */
export const NAV_ICONS: readonly NavIcon[] = [
  "Home",
  "LayoutDashboard",
  "LayoutGrid",
  "List",
  "ListChecks",
  "Table",
  "Kanban",
  "Calendar",
  "CalendarDays",
  "Clock",
  "Users",
  "User",
  "Briefcase",
  "Handshake",
  "Inbox",
  "Mail",
  "Phone",
  "MessageCircle",
  "FileText",
  "Files",
  "FolderOpen",
  "Tag",
  "Star",
  "Flag",
  "Bell",
  "Bookmark",
  "Wallet",
  "Receipt",
  "Package",
  "Truck",
  "MapPin",
  "Wrench",
  "Settings",
  "ClipboardList",
  "CheckSquare",
  "Target",
  "Trophy",
  "Lightbulb",
  "BookOpen",
  "Layers",
  "Activity",
  "Sparkles",
];

/** The caps of the rail (STU-AF2a). `navCaps.test.ts` holds them equal to the schema. */
export const MAX_NAV_SECTIONS = 4;
export const MAX_NAV_ROWS = 12;
/** A rail shows at most this many counts (STU-AF3a). `test_studio_manifest_ts_parity.py` holds it equal to the Python twin. */
export const MAX_NAV_COUNTS = 8;

/** The tab ids of a record page. `recordPageModel.ts` draws them. */
export type RecordTabName = "details" | "lines" | "related" | "files";

/** The cap of the tabs of a record page (STU-AF5b). `recordCaps.test.ts` holds it equal to the schema. */
export const MAX_RECORD_TABS = 6;

export interface FieldDef {
  key: string;
  type: FieldType;
  label?: string | null;
  required?: boolean;
  many?: boolean;
  options?: string[] | null;
  to?: string | null;
  // The field gets a row in the index side table of C1 (studio_record_hot).
  hot?: boolean;
  // C14. The bounds of a rating, the units of a quantity and the format of a barcode.
  min?: number | null;
  max?: number | null;
  units?: string[] | null;
  // C24a. The ranges of a quantity in its base unit, and the conversions to it.
  normal?: { low?: string | null; high?: string | null } | null;
  critical?: { low?: string | null; high?: string | null } | null;
  conversions?: Array<{ from: string; to: string; factor: string }> | null;
  format?: string | null;
  // C13. A lines relation: the field of the object `to` that names this one.
  lines?: string | null;
  // C15a. The parts of an autonumber: the text before the number, the pad width and `never` or `day`.
  prefix?: string | null;
  pad?: number | null;
  reset?: string | null;
  // C23a. The code system of a `coded` field.
  system?: string | null;
  // D22b-1. The store fills the field on a create: a person with the author, a datetime with the clock.
  fill?: "author" | "created" | null;
  // SHARE-2a. How sensitive the value is. No level says nothing, and the stored level stays.
  sensitivity?: "normal" | "personal" | "restricted" | null;
}

export interface RecordDef {
  tabs: RecordTabName[];
}

// BRAIN-10a. The most fields of one object that the search by meaning reads.
export const MAX_SEARCH_FIELDS = 4;

// BRAIN-10a. The opt-in of one object to the search by meaning. `draftProblems.ts` checks it.
export interface SearchDef {
  fields: string[];
  semantic: true;
}

export interface ObjectDef {
  name: string;
  label?: string | null;
  fields?: FieldDef[];
  // The constraints and state machines of the object (C6).
  rules?: Record<string, unknown>[];
  // C8a. The grant of each role: read "all" or { where: "<person field> = $me" },
  // write "all", hide, and reveal (SHARE-2a). No access means an open object.
  access?: Record<string, unknown>[] | null;
  // The tabs of the record page of this object (STU-AF5b). No `record` means the defaults of §5.5 rule 3.
  record?: RecordDef | null;
  // OPM-1a. A record of the object never changes and never goes. A publish cannot turn it off.
  append_only?: boolean;
  // OPM-1a. The one logic module that writes records of the object. No `writer` means any path.
  writer?: string | null;
  // D22b-1. The object holds the comments of the object that it names. `draftProblems.ts` checks its shape.
  notes_of?: string | null;
  // STU-CF-R3. At most 8 sample rows for the preview of the Studio IDE: field keys and values, no `id`. Publish and the live door never read them.
  samples?: Array<Record<string, unknown>>;
  // BRAIN-10a. The search by meaning reads these fields. No `search` means that it reads none.
  search?: SearchDef | null;
}

export interface ActionDef {
  id: string;
  uses: string;
  title?: string | null;
  set?: Record<string, unknown> | null;
}

export interface Source {
  object?: string | null;
  action?: string | null;
  args?: Record<string, unknown> | null;
}

export interface Card {
  title?: string | null;
  meta?: string[];
}

// STU task 4848: the field types that a form of a logic action may declare as its own inputs.
// `FORM_INPUT_TYPES` of studio_manifest.py holds the same list, and the parity test checks it.
export type FormInputType =
  | "text"
  | "longText"
  | "number"
  | "money"
  | "date"
  | "datetime"
  | "checkbox"
  | "select"
  | "relation"
  | "url"
  | "email"
  | "phone";

// STU task 4848: the caps of a form of a logic action. studio_manifest.py holds the same numbers.
export const MAX_FORM_INPUTS = 16;
export const MAX_LINE_FIELDS = 12;
export const MAX_FORM_LINES = 50;
export const MAX_WHEN_VALUES = 16;
// The body key of the client idempotency key. No input and no lines group takes it.
export const FORM_KEY = "key";

// STU task 4848: the input shows only when the select input `field` holds one of `values`.
export interface FormWhen {
  field: string;
  values: string[];
}

// STU task 4848: one input that a form of a logic action declares itself.
export interface FormInputDef {
  key: string;
  type: FormInputType;
  label?: string | null;
  required?: boolean;
  options?: string[] | null;
  // A relation names its target object, so the picker of the form works.
  to?: string | null;
  when?: FormWhen | null;
}

// STU task 4848: the lines group of a form of a logic action. The body sends `<key>: [{...}]`.
export interface LinesDef {
  // Default "lines".
  key?: string;
  label?: string | null;
  fields: FormInputDef[];
  // The most rows, 1 to MAX_FORM_LINES.
  max: number;
}

// STU task 4849: the caps of the row actions of a table view. studio_manifest.py holds the same numbers.
export const MAX_ROW_ACTIONS = 3;
export const MAX_ROW_ARGS = 8;
export const MAX_ROW_FIXED = 4;
export const MAX_FIXED_CHARS = 80;
// The body names that no row action sends. The door takes the tenant and the member from the session.
export const ROW_RESERVED_NAMES = [
  "key", "org", "org_id", "organization_id", "tenant", "tenant_id",
  "member", "member_email", "user", "user_id", "actor", "email",
] as const;

// OPM-1e-4: the longest question text of a row action. studio_manifest.py holds the same number.
export const MAX_CONFIRM_TEXT_CHARS = 160;

// STU task 4849: a button on each row of a table view. It runs the declared action `action`.
export interface RowActionDef {
  action: string;
  label: string;
  // Arg name to `row.<field>`: the value of that field of the row that the member sees.
  args?: Record<string, string>;
  // Constant body values, such as kind: "reversal". The bound args go over them.
  fixed?: Record<string, string | number | boolean>;
  // The button asks before it runs. An action that writes must set it.
  confirm?: boolean;
  // OPM-1e-4. The field that names the row in the question, as `row.<field>`. A relation shows its title.
  subject?: string | null;
  // OPM-1e-4. The question text in place of the default sentence: what the act changes. Plain text.
  confirm_text?: string | null;
}

// STU-LY-5a: the caps of the steps of a form view. studio_manifest.py holds the same numbers.
export const MAX_FORM_STEPS = 10;
export const MAX_STEP_TITLE = 60;

// STU-LY-5a: one step of a form view.
export interface StepDef {
  title: string;
  fields: string[];
}

export interface ViewDef {
  id: string;
  block: BlockName;
  title?: string | null;
  source?: Source | null;
  object?: string | null;
  fields?: string[];
  submit?: string | null;
  group_by?: string | null;
  card?: Card | null;
  start?: string | null;
  end?: string | null;
  columns?: string[];
  sort?: string | null;
  actions?: string[];
  text?: string | null;
  // STU-LOOK-2: an icon of the icon list before the title of a stat tile. A stat view only.
  icon?: NavIcon | null;
  // STU-LOOK-2b: a target for a stat tile (above 0). The tile draws the share of it as a bar. A stat view only.
  target?: number | null;
  // STU-LOOK-2c: a table view draws its rows as cards, through the Gallery block (D19a). A table view only.
  emphasis?: "card" | null;
  // STU-LOOK-2c: the file field of the view's object that gives the image at the top of a card. With `emphasis` only.
  cover?: string | null;
  // STU task 4848: the own inputs and the lines group of a form whose `submit` is a logic action.
  inputs?: FormInputDef[];
  lines?: LinesDef | null;
  // STU task 4849: a button on each row of a table view. `actions` stays a list of action ids.
  row_actions?: RowActionDef[];
  // L1b D1: the custom screen of a `code` view, the file `screens/<Name>.tsx` of the version files (L1b-2 D9).
  screen?: string | null;
  // STU-LY-5a: the steps of a form of an object, 1 to MAX_FORM_STEPS. Each field of the form is in one step.
  steps?: StepDef[] | null;
}

// STU-D11a: how the views sit on a page. A view stays one block.
export interface CellDef {
  view: string;
  // Columns the cell spans, 1 to 4, and never more than the page `cols`.
  span?: number | null;
}

export interface SideDef {
  view: string;
}

export interface TabDef {
  id: string;
  title: string;
  cells: CellDef[];
}

// STU-LY-0: the page presets. The enum is closed, and `studio_manifest.py` holds the twin of
// `LAYOUTS` and `PRESET_REGIONS`. A page with a `layout` has `regions` and no tabs, cells or side.
export const LAYOUTS = [
  "table_workspace", "list_detail", "board", "dashboard", "work_queue", "approval_queue",
  "app_home",
] as const;
export type LayoutName = (typeof LAYOUTS)[number];

export type RegionRule = {
  /** The block type that the region takes. */
  block: string;
  /** The most views in the region. */
  cap: number;
  required: boolean;
};

const LIST_DETAIL: Record<string, RegionRule> = {
  list: { block: "table", cap: 1, required: true },
  detail: { block: "detail", cap: 1, required: true },
};

export const PRESET_REGIONS: Record<LayoutName, Record<string, RegionRule>> = {
  table_workspace: { main: { block: "table", cap: 1, required: true } },
  list_detail: LIST_DETAIL,
  board: { main: { block: "board", cap: 1, required: true } },
  dashboard: {
    kpis: { block: "stat", cap: 6, required: true },
    charts: { block: "chart", cap: 4, required: false },
    worklist: { block: "table", cap: 1, required: false },
  },
  work_queue: LIST_DETAIL,
  approval_queue: LIST_DETAIL,
  // LOOK-1: the first screen of an app. No region is required.
  app_home: {
    kpis: { block: "stat", cap: 4, required: false },
    worklist: { block: "table", cap: 1, required: false },
    recent: { block: "table", cap: 1, required: false },
  },
};

export const REGION_NAMES = ["list", "main", "detail", "kpis", "charts", "worklist", "recent"] as const;

// STU-LY-2b: the most actions of the bulk bar of a table workspace (`MAX_BULK_ACTIONS` of `studio_manifest.py`).
export const MAX_BULK_ACTIONS = 3;

// STU-AF7: the count of a page header. It counts the records of one object.
export interface HeaderCount {
  object: string;
  // What the count names. The label of the object when it is missing.
  label?: string | null;
}

// STU-AF7: one sentence, as text, and an optional count. Drawn by `PageHeader`.
export interface HeaderDef {
  text: string;
  count?: HeaderCount | null;
}

// STU-AF7: a titled group of cells that folds. The id keys the folded state of a viewer.
export interface SectionDef {
  id: string;
  title: string;
  cells: CellDef[];
}

export interface PageDef {
  id: string;
  title?: string | null;
  header?: HeaderDef | null;
  cols?: number;
  tabs?: TabDef[];
  cells?: CellDef[];
  sections?: SectionDef[];
  side?: SideDef | null;
  layout?: LayoutName | null;
  regions?: Record<string, string[]>;
  // STU-LY-2b: the ids of the actions of the bulk bar of a table workspace.
  bulk?: string[];
}

export interface NavRow {
  page: string;
  icon?: NavIcon | null;
  label?: string | null;
  count?: boolean | null;
}

export interface NavSection {
  title: string;
  rows: NavRow[];
}

export interface Trigger {
  record?: string | null;
  when?: Record<string, unknown> | null;
  schedule?: string | null;
}

export interface WorkflowDef {
  id: string;
  trigger?: Trigger | null;
  graph?: string | null;
}

export interface SkillExample {
  prompt: string;
  action?: string | null;
  args?: Record<string, unknown> | null;
}

export interface Skill {
  description: string;
  instructions?: string;
  actions?: string[];
  cards?: string[];
  knowledge?: string[];
  examples?: SkillExample[];
}

export interface ShellJob {
  verb: string;
  view: string;
}

export interface ShellNeed {
  object: string;
  where?: Record<string, unknown> | null;
}

export interface Shell {
  jobs?: ShellJob[];
  needs?: ShellNeed[];
  search?: string[];
}

// PKG-5a (package_host.md sections 3.1, 4, 5.4, 8). The shapes are loose on purpose.
// PKG-14 to PKG-16 give `slots`, `needs` and `overrides` their meaning.
export type ManifestKind = "studio" | "system";

export type ContributionEntry = Record<string, unknown>;

// A contribution point (section 4, or a P0-only key) to its entries.
export type Contributes = Record<string, ContributionEntry[]>;

export type SlotDecl = Record<string, unknown>;

export type NeedDecl = Record<string, unknown>;

export type OverrideDecl = Record<string, unknown>;

// STU-B7a (ai_studio.md 19.3). Where member code runs. It has no `hosts` key.
export type RuntimeKind = "none" | "browser" | "sandbox" | "packages";

export interface RuntimeDef {
  kind?: RuntimeKind;
  packages?: Record<string, string>;
}

// STU-I9a. One connection that the app needs. `as` is `org` or `member`. With
// none, the connector list gives the default. `scopes` are a declaration only.
export interface ConnectionNeed {
  name: string;
  as?: "org" | "member" | null;
  scopes?: string[] | null;
}

// STU-ART. One graphic of an app. The bytes live in the gateway store.
export type AssetKind = "icon" | "illustration" | "banner" | "cover";

export interface AssetRef {
  stamp: string;
  kind: AssetKind;
}

// BRAIN-9a. One object that other apps may read, and the fields that they get. The server
// holds the check (`_check_exports`): a relation, lines and a file never leave the app.
// BRAIN-9c. `copy` is true or absent. With it, another app may keep a copy of the fields.
export interface ExportDef {
  object: string;
  fields: string[];
  copy?: true;
}

export interface StudioManifest {
  studio: StudioVersion;
  kind?: ManifestKind;
  id: string;
  // Required for `studio`. A `system` file holds neither.
  name?: string | null;
  purpose?: string | null;
  team?: string | null;
  // STU-LOGO. The stamp of the app logo: 12 hex digits. The bytes live in the gateway store.
  logo?: string | null;
  // STU-ART. The graphics of the app, by name. No key keeps the stored map.
  assets?: Record<string, AssetRef> | null;
  // STU-I1a. Each name is `mcp:<server>` or a provider id, once, at most 32.
  // The server holds the check (`_check_connections`), and a missing one
  // makes the install `needs_setup`. STU-I9a: an item is a name, or an object
  // that adds the account (`as`) and the scopes.
  connections?: Array<string | ConnectionNeed>;
  // C8a. The roles of the app. An install maps each one to members (C8b).
  roles?: string[];
  objects?: ObjectDef[];
  actions?: ActionDef[];
  // BRAIN-9a. Absent means that no other app reads a record of this app.
  exports?: ExportDef[];
  views?: ViewDef[];
  pages?: PageDef[];
  nav?: NavSection[];
  workflows?: WorkflowDef[];
  skill?: Skill | null;
  shell?: Shell | null;
  contributes?: Contributes;
  extends?: string | null;
  slots?: SlotDecl[];
  needs?: NeedDecl[];
  overrides?: OverrideDecl[];
  runtime?: RuntimeDef | null;
}

// One refusal of the validator: a JSON path and one sentence.
export interface ManifestError {
  path: string;
  message: string;
}
