/**
 * Icon resolver — maps Lucide icon NAME strings to React components.
 *
 * Two callers:
 *   • App chrome (nav, sidebars) — uses the small curated ICON_MAP for zero
 *     ambiguity and named imports.
 *   • Generative UI (agent-driven, on the fly) — agents name any Lucide icon and
 *     resolveIcon looks it up against the FULL Lucide set (~1,600 icons) so an
 *     agent isn't limited to the curated few. Lucide is bundled (no network) and
 *     is the app's single icon language, so generated UI stays on-brand.
 *
 * ⚠️ **A brand may bring its own pack (AROH-10h, task 6080).** A build with
 * `BRAND=aroh` draws Phosphor glyphs (`project-docs/specs/aroh_look.md` §6,
 * decision 17). The Lucide NAME stays the vocabulary: `PHOSPHOR` below maps
 * each name in use to one Phosphor glyph. A Metorite build keeps Lucide, and
 * `resolveIcon` returns the same component as before.
 *   • This is still the one file that names an icon library. Fence:
 *     `lib/theme/conformance.test.ts` rule 2.
 *   • Each glyph has its own import line, from the server-safe build
 *     (`dist/ssr`). Never import the whole pack.
 *   • A name in use with no row fails `lib/iconPack.test.ts`.
 *   • A sandboxed frame keeps Lucide in each brand (`resolveLucideIcon`):
 *     the kit shim of a custom screen draws Lucide geometry.
 *
 * Usage:
 *   import { resolveIcon } from "@/lib/icons";
 *   const Icon = resolveIcon("MessageCircle");   // or "message-circle", "mail", …
 *   return <Icon size={18} />;
 */

import * as Lucide from "lucide-react";
import {
  MessageCircle,
  Mail,
  Brain,
  CheckSquare,
  StickyNote,
  LayoutDashboard,
  Cpu,
  Bot,
  Plug,
  Wrench,
  PlusSquare,
  Zap,
  FolderOpen,
  Activity,
  ShieldCheck,
  Workflow,
  type LucideIcon,
  type LucideProps,
} from "lucide-react";
import {
  createElement,
  forwardRef,
  type ForwardRefExoticComponent,
  type RefAttributes,
} from "react";
// The Aroh pack. One line for each glyph, so the bundler takes only these.
import type { Icon as PhosphorGlyph } from "@phosphor-icons/react";
import { AddressBookIcon } from "@phosphor-icons/react/dist/ssr/AddressBook";
import { AirplaneTiltIcon } from "@phosphor-icons/react/dist/ssr/AirplaneTilt";
import { AlarmIcon } from "@phosphor-icons/react/dist/ssr/Alarm";
import { AppWindowIcon } from "@phosphor-icons/react/dist/ssr/AppWindow";
import { AppleLogoIcon } from "@phosphor-icons/react/dist/ssr/AppleLogo";
import { ArchiveIcon } from "@phosphor-icons/react/dist/ssr/Archive";
import { ArrowBendDoubleUpLeftIcon } from "@phosphor-icons/react/dist/ssr/ArrowBendDoubleUpLeft";
import { ArrowBendUpLeftIcon } from "@phosphor-icons/react/dist/ssr/ArrowBendUpLeft";
import { ArrowBendUpRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowBendUpRight";
import { ArrowClockwiseIcon } from "@phosphor-icons/react/dist/ssr/ArrowClockwise";
import { ArrowCounterClockwiseIcon } from "@phosphor-icons/react/dist/ssr/ArrowCounterClockwise";
import { ArrowDownIcon } from "@phosphor-icons/react/dist/ssr/ArrowDown";
import { ArrowDownRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowDownRight";
import { ArrowElbowDownLeftIcon } from "@phosphor-icons/react/dist/ssr/ArrowElbowDownLeft";
import { ArrowElbowDownRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowElbowDownRight";
import { ArrowLeftIcon } from "@phosphor-icons/react/dist/ssr/ArrowLeft";
import { ArrowLineRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowLineRight";
import { ArrowLineUpIcon } from "@phosphor-icons/react/dist/ssr/ArrowLineUp";
import { ArrowRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowRight";
import { ArrowSquareInIcon } from "@phosphor-icons/react/dist/ssr/ArrowSquareIn";
import { ArrowSquareOutIcon } from "@phosphor-icons/react/dist/ssr/ArrowSquareOut";
import { ArrowUUpLeftIcon } from "@phosphor-icons/react/dist/ssr/ArrowUUpLeft";
import { ArrowUUpRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowUUpRight";
import { ArrowUpIcon } from "@phosphor-icons/react/dist/ssr/ArrowUp";
import { ArrowUpRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowUpRight";
import { ArrowsClockwiseIcon } from "@phosphor-icons/react/dist/ssr/ArrowsClockwise";
import { ArrowsCounterClockwiseIcon } from "@phosphor-icons/react/dist/ssr/ArrowsCounterClockwise";
import { ArrowsDownUpIcon } from "@phosphor-icons/react/dist/ssr/ArrowsDownUp";
import { ArrowsHorizontalIcon } from "@phosphor-icons/react/dist/ssr/ArrowsHorizontal";
import { ArrowsInLineHorizontalIcon } from "@phosphor-icons/react/dist/ssr/ArrowsInLineHorizontal";
import { ArrowsInLineVerticalIcon } from "@phosphor-icons/react/dist/ssr/ArrowsInLineVertical";
import { ArrowsInSimpleIcon } from "@phosphor-icons/react/dist/ssr/ArrowsInSimple";
import { ArrowsLeftRightIcon } from "@phosphor-icons/react/dist/ssr/ArrowsLeftRight";
import { ArrowsMergeIcon } from "@phosphor-icons/react/dist/ssr/ArrowsMerge";
import { ArrowsOutIcon } from "@phosphor-icons/react/dist/ssr/ArrowsOut";
import { ArrowsOutCardinalIcon } from "@phosphor-icons/react/dist/ssr/ArrowsOutCardinal";
import { ArrowsOutLineHorizontalIcon } from "@phosphor-icons/react/dist/ssr/ArrowsOutLineHorizontal";
import { ArrowsOutSimpleIcon } from "@phosphor-icons/react/dist/ssr/ArrowsOutSimple";
import { ArrowsSplitIcon } from "@phosphor-icons/react/dist/ssr/ArrowsSplit";
import { AtIcon } from "@phosphor-icons/react/dist/ssr/At";
import { BackspaceIcon } from "@phosphor-icons/react/dist/ssr/Backspace";
import { BankIcon } from "@phosphor-icons/react/dist/ssr/Bank";
import { BarcodeIcon } from "@phosphor-icons/react/dist/ssr/Barcode";
import { BatteryFullIcon } from "@phosphor-icons/react/dist/ssr/BatteryFull";
import { BatteryLowIcon } from "@phosphor-icons/react/dist/ssr/BatteryLow";
import { BatteryMediumIcon } from "@phosphor-icons/react/dist/ssr/BatteryMedium";
import { BellIcon } from "@phosphor-icons/react/dist/ssr/Bell";
import { BellRingingIcon } from "@phosphor-icons/react/dist/ssr/BellRinging";
import { BellSimpleRingingIcon } from "@phosphor-icons/react/dist/ssr/BellSimpleRinging";
import { BellSimpleSlashIcon } from "@phosphor-icons/react/dist/ssr/BellSimpleSlash";
import { BellSlashIcon } from "@phosphor-icons/react/dist/ssr/BellSlash";
import { BinocularsIcon } from "@phosphor-icons/react/dist/ssr/Binoculars";
import { BookBookmarkIcon } from "@phosphor-icons/react/dist/ssr/BookBookmark";
import { BookOpenIcon } from "@phosphor-icons/react/dist/ssr/BookOpen";
import { BookmarkSimpleIcon } from "@phosphor-icons/react/dist/ssr/BookmarkSimple";
import { BooksIcon } from "@phosphor-icons/react/dist/ssr/Books";
import { BoundingBoxIcon } from "@phosphor-icons/react/dist/ssr/BoundingBox";
import { BoxArrowUpIcon } from "@phosphor-icons/react/dist/ssr/BoxArrowUp";
import { BracketsCurlyIcon } from "@phosphor-icons/react/dist/ssr/BracketsCurly";
import { BrainIcon } from "@phosphor-icons/react/dist/ssr/Brain";
import { BriefcaseIcon } from "@phosphor-icons/react/dist/ssr/Briefcase";
import { BroadcastIcon } from "@phosphor-icons/react/dist/ssr/Broadcast";
import { BroomIcon } from "@phosphor-icons/react/dist/ssr/Broom";
import { BrowserIcon } from "@phosphor-icons/react/dist/ssr/Browser";
import { BugIcon } from "@phosphor-icons/react/dist/ssr/Bug";
import { BuildingIcon } from "@phosphor-icons/react/dist/ssr/Building";
import { BuildingsIcon } from "@phosphor-icons/react/dist/ssr/Buildings";
import { CalculatorIcon } from "@phosphor-icons/react/dist/ssr/Calculator";
import { CalendarBlankIcon } from "@phosphor-icons/react/dist/ssr/CalendarBlank";
import { CalendarCheckIcon } from "@phosphor-icons/react/dist/ssr/CalendarCheck";
import { CalendarDotIcon } from "@phosphor-icons/react/dist/ssr/CalendarDot";
import { CalendarDotsIcon } from "@phosphor-icons/react/dist/ssr/CalendarDots";
import { CalendarPlusIcon } from "@phosphor-icons/react/dist/ssr/CalendarPlus";
import { CalendarXIcon } from "@phosphor-icons/react/dist/ssr/CalendarX";
import { CameraIcon } from "@phosphor-icons/react/dist/ssr/Camera";
import { CarIcon } from "@phosphor-icons/react/dist/ssr/Car";
import { CaretDoubleLeftIcon } from "@phosphor-icons/react/dist/ssr/CaretDoubleLeft";
import { CaretDoubleRightIcon } from "@phosphor-icons/react/dist/ssr/CaretDoubleRight";
import { CaretDownIcon } from "@phosphor-icons/react/dist/ssr/CaretDown";
import { CaretLeftIcon } from "@phosphor-icons/react/dist/ssr/CaretLeft";
import { CaretRightIcon } from "@phosphor-icons/react/dist/ssr/CaretRight";
import { CaretUpIcon } from "@phosphor-icons/react/dist/ssr/CaretUp";
import { CaretUpDownIcon } from "@phosphor-icons/react/dist/ssr/CaretUpDown";
import { CatIcon } from "@phosphor-icons/react/dist/ssr/Cat";
import { ChartBarIcon } from "@phosphor-icons/react/dist/ssr/ChartBar";
import { ChartDonutIcon } from "@phosphor-icons/react/dist/ssr/ChartDonut";
import { ChartPolarIcon } from "@phosphor-icons/react/dist/ssr/ChartPolar";
import { ChatIcon } from "@phosphor-icons/react/dist/ssr/Chat";
import { ChatCircleIcon } from "@phosphor-icons/react/dist/ssr/ChatCircle";
import { ChatCircleDotsIcon } from "@phosphor-icons/react/dist/ssr/ChatCircleDots";
import { ChatDotsIcon } from "@phosphor-icons/react/dist/ssr/ChatDots";
import { ChatSlashIcon } from "@phosphor-icons/react/dist/ssr/ChatSlash";
import { ChatTextIcon } from "@phosphor-icons/react/dist/ssr/ChatText";
import { ChatsIcon } from "@phosphor-icons/react/dist/ssr/Chats";
import { CheckIcon } from "@phosphor-icons/react/dist/ssr/Check";
import { CheckCircleIcon } from "@phosphor-icons/react/dist/ssr/CheckCircle";
import { CheckSquareIcon } from "@phosphor-icons/react/dist/ssr/CheckSquare";
import { ChecksIcon } from "@phosphor-icons/react/dist/ssr/Checks";
import { ChefHatIcon } from "@phosphor-icons/react/dist/ssr/ChefHat";
import { CircleIcon } from "@phosphor-icons/react/dist/ssr/Circle";
import { CircleDashedIcon } from "@phosphor-icons/react/dist/ssr/CircleDashed";
import { CircleHalfIcon } from "@phosphor-icons/react/dist/ssr/CircleHalf";
import { CircleNotchIcon } from "@phosphor-icons/react/dist/ssr/CircleNotch";
import { ClipboardIcon } from "@phosphor-icons/react/dist/ssr/Clipboard";
import { ClipboardTextIcon } from "@phosphor-icons/react/dist/ssr/ClipboardText";
import { ClockIcon } from "@phosphor-icons/react/dist/ssr/Clock";
import { ClockCounterClockwiseIcon } from "@phosphor-icons/react/dist/ssr/ClockCounterClockwise";
import { CloudIcon } from "@phosphor-icons/react/dist/ssr/Cloud";
import { CloudSlashIcon } from "@phosphor-icons/react/dist/ssr/CloudSlash";
import { CloudSunIcon } from "@phosphor-icons/react/dist/ssr/CloudSun";
import { CodeIcon } from "@phosphor-icons/react/dist/ssr/Code";
import { CodeBlockIcon } from "@phosphor-icons/react/dist/ssr/CodeBlock";
import { CodeSimpleIcon } from "@phosphor-icons/react/dist/ssr/CodeSimple";
import { CoffeeIcon } from "@phosphor-icons/react/dist/ssr/Coffee";
import { CoinsIcon } from "@phosphor-icons/react/dist/ssr/Coins";
import { ColumnsIcon } from "@phosphor-icons/react/dist/ssr/Columns";
import { ColumnsPlusLeftIcon } from "@phosphor-icons/react/dist/ssr/ColumnsPlusLeft";
import { ColumnsPlusRightIcon } from "@phosphor-icons/react/dist/ssr/ColumnsPlusRight";
import { CommandIcon } from "@phosphor-icons/react/dist/ssr/Command";
import { CompassIcon } from "@phosphor-icons/react/dist/ssr/Compass";
import { CopyIcon } from "@phosphor-icons/react/dist/ssr/Copy";
import { CopySimpleIcon } from "@phosphor-icons/react/dist/ssr/CopySimple";
import { CornersInIcon } from "@phosphor-icons/react/dist/ssr/CornersIn";
import { CornersOutIcon } from "@phosphor-icons/react/dist/ssr/CornersOut";
import { CpuIcon } from "@phosphor-icons/react/dist/ssr/Cpu";
import { CreditCardIcon } from "@phosphor-icons/react/dist/ssr/CreditCard";
import { CrosshairIcon } from "@phosphor-icons/react/dist/ssr/Crosshair";
import { CrosshairSimpleIcon } from "@phosphor-icons/react/dist/ssr/CrosshairSimple";
import { CubeIcon } from "@phosphor-icons/react/dist/ssr/Cube";
import { CurrencyCircleDollarIcon } from "@phosphor-icons/react/dist/ssr/CurrencyCircleDollar";
import { CursorClickIcon } from "@phosphor-icons/react/dist/ssr/CursorClick";
import { DatabaseIcon } from "@phosphor-icons/react/dist/ssr/Database";
import { DesktopIcon } from "@phosphor-icons/react/dist/ssr/Desktop";
import { DeviceMobileIcon } from "@phosphor-icons/react/dist/ssr/DeviceMobile";
import { DoorOpenIcon } from "@phosphor-icons/react/dist/ssr/DoorOpen";
import { DotIcon } from "@phosphor-icons/react/dist/ssr/Dot";
import { DotsSixIcon } from "@phosphor-icons/react/dist/ssr/DotsSix";
import { DotsSixVerticalIcon } from "@phosphor-icons/react/dist/ssr/DotsSixVertical";
import { DotsThreeIcon } from "@phosphor-icons/react/dist/ssr/DotsThree";
import { DotsThreeVerticalIcon } from "@phosphor-icons/react/dist/ssr/DotsThreeVertical";
import { DownloadSimpleIcon } from "@phosphor-icons/react/dist/ssr/DownloadSimple";
import { DropIcon } from "@phosphor-icons/react/dist/ssr/Drop";
import { EnvelopeSimpleIcon } from "@phosphor-icons/react/dist/ssr/EnvelopeSimple";
import { EnvelopeSimpleOpenIcon } from "@phosphor-icons/react/dist/ssr/EnvelopeSimpleOpen";
import { EraserIcon } from "@phosphor-icons/react/dist/ssr/Eraser";
import { ExportIcon } from "@phosphor-icons/react/dist/ssr/Export";
import { EyeIcon } from "@phosphor-icons/react/dist/ssr/Eye";
import { EyeSlashIcon } from "@phosphor-icons/react/dist/ssr/EyeSlash";
import { EyeglassesIcon } from "@phosphor-icons/react/dist/ssr/Eyeglasses";
import { FactoryIcon } from "@phosphor-icons/react/dist/ssr/Factory";
import { FileIcon } from "@phosphor-icons/react/dist/ssr/File";
import { FileArrowDownIcon } from "@phosphor-icons/react/dist/ssr/FileArrowDown";
import { FileCodeIcon } from "@phosphor-icons/react/dist/ssr/FileCode";
import { FileImageIcon } from "@phosphor-icons/react/dist/ssr/FileImage";
import { FileMagnifyingGlassIcon } from "@phosphor-icons/react/dist/ssr/FileMagnifyingGlass";
import { FilePlusIcon } from "@phosphor-icons/react/dist/ssr/FilePlus";
import { FileTextIcon } from "@phosphor-icons/react/dist/ssr/FileText";
import { FileXIcon } from "@phosphor-icons/react/dist/ssr/FileX";
import { FileXlsIcon } from "@phosphor-icons/react/dist/ssr/FileXls";
import { FileZipIcon } from "@phosphor-icons/react/dist/ssr/FileZip";
import { FilesIcon } from "@phosphor-icons/react/dist/ssr/Files";
import { FireIcon } from "@phosphor-icons/react/dist/ssr/Fire";
import { FlagIcon } from "@phosphor-icons/react/dist/ssr/Flag";
import { FlagCheckeredIcon } from "@phosphor-icons/react/dist/ssr/FlagCheckered";
import { FlaskIcon } from "@phosphor-icons/react/dist/ssr/Flask";
import { FloppyDiskIcon } from "@phosphor-icons/react/dist/ssr/FloppyDisk";
import { FlowArrowIcon } from "@phosphor-icons/react/dist/ssr/FlowArrow";
import { FlowerIcon } from "@phosphor-icons/react/dist/ssr/Flower";
import { FolderIcon } from "@phosphor-icons/react/dist/ssr/Folder";
import { FolderOpenIcon } from "@phosphor-icons/react/dist/ssr/FolderOpen";
import { FolderPlusIcon } from "@phosphor-icons/react/dist/ssr/FolderPlus";
import { FolderSimpleIcon } from "@phosphor-icons/react/dist/ssr/FolderSimple";
import { FoldersIcon } from "@phosphor-icons/react/dist/ssr/Folders";
import { FootprintsIcon } from "@phosphor-icons/react/dist/ssr/Footprints";
import { ForkKnifeIcon } from "@phosphor-icons/react/dist/ssr/ForkKnife";
import { FunnelIcon } from "@phosphor-icons/react/dist/ssr/Funnel";
import { FunnelSimpleIcon } from "@phosphor-icons/react/dist/ssr/FunnelSimple";
import { FunnelXIcon } from "@phosphor-icons/react/dist/ssr/FunnelX";
import { GaugeIcon } from "@phosphor-icons/react/dist/ssr/Gauge";
import { GearIcon } from "@phosphor-icons/react/dist/ssr/Gear";
import { GearSixIcon } from "@phosphor-icons/react/dist/ssr/GearSix";
import { GitBranchIcon } from "@phosphor-icons/react/dist/ssr/GitBranch";
import { GitCommitIcon } from "@phosphor-icons/react/dist/ssr/GitCommit";
import { GitDiffIcon } from "@phosphor-icons/react/dist/ssr/GitDiff";
import { GitForkIcon } from "@phosphor-icons/react/dist/ssr/GitFork";
import { GitMergeIcon } from "@phosphor-icons/react/dist/ssr/GitMerge";
import { GitPullRequestIcon } from "@phosphor-icons/react/dist/ssr/GitPullRequest";
import { GlobeIcon } from "@phosphor-icons/react/dist/ssr/Globe";
import { GridNineIcon } from "@phosphor-icons/react/dist/ssr/GridNine";
import { HammerIcon } from "@phosphor-icons/react/dist/ssr/Hammer";
import { HandIcon } from "@phosphor-icons/react/dist/ssr/Hand";
import { HandHeartIcon } from "@phosphor-icons/react/dist/ssr/HandHeart";
import { HandPointingIcon } from "@phosphor-icons/react/dist/ssr/HandPointing";
import { HandshakeIcon } from "@phosphor-icons/react/dist/ssr/Handshake";
import { HardDriveIcon } from "@phosphor-icons/react/dist/ssr/HardDrive";
import { HardDrivesIcon } from "@phosphor-icons/react/dist/ssr/HardDrives";
import { HashIcon } from "@phosphor-icons/react/dist/ssr/Hash";
import { HeadphonesIcon } from "@phosphor-icons/react/dist/ssr/Headphones";
import { HeartbeatIcon } from "@phosphor-icons/react/dist/ssr/Heartbeat";
import { HourglassIcon } from "@phosphor-icons/react/dist/ssr/Hourglass";
import { HouseIcon } from "@phosphor-icons/react/dist/ssr/House";
import { IdentificationCardIcon } from "@phosphor-icons/react/dist/ssr/IdentificationCard";
import { ImageIcon } from "@phosphor-icons/react/dist/ssr/Image";
import { ImageBrokenIcon } from "@phosphor-icons/react/dist/ssr/ImageBroken";
import { InfinityIcon } from "@phosphor-icons/react/dist/ssr/Infinity";
import { InfoIcon } from "@phosphor-icons/react/dist/ssr/Info";
import { KanbanIcon } from "@phosphor-icons/react/dist/ssr/Kanban";
import { KeyIcon } from "@phosphor-icons/react/dist/ssr/Key";
import { KeyboardIcon } from "@phosphor-icons/react/dist/ssr/Keyboard";
import { LaptopIcon } from "@phosphor-icons/react/dist/ssr/Laptop";
import { LayoutIcon } from "@phosphor-icons/react/dist/ssr/Layout";
import { LeafIcon } from "@phosphor-icons/react/dist/ssr/Leaf";
import { LegoIcon } from "@phosphor-icons/react/dist/ssr/Lego";
import { LifebuoyIcon } from "@phosphor-icons/react/dist/ssr/Lifebuoy";
import { LightbulbIcon } from "@phosphor-icons/react/dist/ssr/Lightbulb";
import { LightningIcon } from "@phosphor-icons/react/dist/ssr/Lightning";
import { LinkIcon } from "@phosphor-icons/react/dist/ssr/Link";
import { LinkBreakIcon } from "@phosphor-icons/react/dist/ssr/LinkBreak";
import { LinkSimpleIcon } from "@phosphor-icons/react/dist/ssr/LinkSimple";
import { LinkSimpleBreakIcon } from "@phosphor-icons/react/dist/ssr/LinkSimpleBreak";
import { ListIcon } from "@phosphor-icons/react/dist/ssr/List";
import { ListBulletsIcon } from "@phosphor-icons/react/dist/ssr/ListBullets";
import { ListChecksIcon } from "@phosphor-icons/react/dist/ssr/ListChecks";
import { ListDashesIcon } from "@phosphor-icons/react/dist/ssr/ListDashes";
import { ListNumbersIcon } from "@phosphor-icons/react/dist/ssr/ListNumbers";
import { ListPlusIcon } from "@phosphor-icons/react/dist/ssr/ListPlus";
import { LockIcon } from "@phosphor-icons/react/dist/ssr/Lock";
import { LockOpenIcon } from "@phosphor-icons/react/dist/ssr/LockOpen";
import { MagicWandIcon } from "@phosphor-icons/react/dist/ssr/MagicWand";
import { MagnifyingGlassIcon } from "@phosphor-icons/react/dist/ssr/MagnifyingGlass";
import { MagnifyingGlassPlusIcon } from "@phosphor-icons/react/dist/ssr/MagnifyingGlassPlus";
import { MailboxIcon } from "@phosphor-icons/react/dist/ssr/Mailbox";
import { MapPinIcon } from "@phosphor-icons/react/dist/ssr/MapPin";
import { MapTrifoldIcon } from "@phosphor-icons/react/dist/ssr/MapTrifold";
import { MegaphoneIcon } from "@phosphor-icons/react/dist/ssr/Megaphone";
import { MicrophoneIcon } from "@phosphor-icons/react/dist/ssr/Microphone";
import { MicrophoneSlashIcon } from "@phosphor-icons/react/dist/ssr/MicrophoneSlash";
import { MinusIcon } from "@phosphor-icons/react/dist/ssr/Minus";
import { MinusCircleIcon } from "@phosphor-icons/react/dist/ssr/MinusCircle";
import { MonitorIcon } from "@phosphor-icons/react/dist/ssr/Monitor";
import { MoonIcon } from "@phosphor-icons/react/dist/ssr/Moon";
import { MoonStarsIcon } from "@phosphor-icons/react/dist/ssr/MoonStars";
import { MusicNoteIcon } from "@phosphor-icons/react/dist/ssr/MusicNote";
import { MountainsIcon } from "@phosphor-icons/react/dist/ssr/Mountains";
import { NetworkIcon } from "@phosphor-icons/react/dist/ssr/Network";
import { NewspaperIcon } from "@phosphor-icons/react/dist/ssr/Newspaper";
import { NoteIcon } from "@phosphor-icons/react/dist/ssr/Note";
import { NotePencilIcon } from "@phosphor-icons/react/dist/ssr/NotePencil";
import { PackageIcon } from "@phosphor-icons/react/dist/ssr/Package";
import { PaintBucketIcon } from "@phosphor-icons/react/dist/ssr/PaintBucket";
import { PaletteIcon } from "@phosphor-icons/react/dist/ssr/Palette";
import { PaperPlaneTiltIcon } from "@phosphor-icons/react/dist/ssr/PaperPlaneTilt";
import { PaperclipIcon } from "@phosphor-icons/react/dist/ssr/Paperclip";
import { ParagraphIcon } from "@phosphor-icons/react/dist/ssr/Paragraph";
import { PathIcon } from "@phosphor-icons/react/dist/ssr/Path";
import { PauseIcon } from "@phosphor-icons/react/dist/ssr/Pause";
import { PauseCircleIcon } from "@phosphor-icons/react/dist/ssr/PauseCircle";
import { PenNibIcon } from "@phosphor-icons/react/dist/ssr/PenNib";
import { PencilLineIcon } from "@phosphor-icons/react/dist/ssr/PencilLine";
import { PencilSimpleIcon } from "@phosphor-icons/react/dist/ssr/PencilSimple";
import { PencilSimpleLineIcon } from "@phosphor-icons/react/dist/ssr/PencilSimpleLine";
import { PercentIcon } from "@phosphor-icons/react/dist/ssr/Percent";
import { PhoneIcon } from "@phosphor-icons/react/dist/ssr/Phone";
import { PhoneCallIcon } from "@phosphor-icons/react/dist/ssr/PhoneCall";
import { PhoneIncomingIcon } from "@phosphor-icons/react/dist/ssr/PhoneIncoming";
import { PhoneSlashIcon } from "@phosphor-icons/react/dist/ssr/PhoneSlash";
import { PlayIcon } from "@phosphor-icons/react/dist/ssr/Play";
import { PlugIcon } from "@phosphor-icons/react/dist/ssr/Plug";
import { PlugChargingIcon } from "@phosphor-icons/react/dist/ssr/PlugCharging";
import { PlugsIcon } from "@phosphor-icons/react/dist/ssr/Plugs";
import { PlusIcon } from "@phosphor-icons/react/dist/ssr/Plus";
import { PlusCircleIcon } from "@phosphor-icons/react/dist/ssr/PlusCircle";
import { PlusMinusIcon } from "@phosphor-icons/react/dist/ssr/PlusMinus";
import { PowerIcon } from "@phosphor-icons/react/dist/ssr/Power";
import { PresentationIcon } from "@phosphor-icons/react/dist/ssr/Presentation";
import { PresentationChartIcon } from "@phosphor-icons/react/dist/ssr/PresentationChart";
import { PrinterIcon } from "@phosphor-icons/react/dist/ssr/Printer";
import { ProhibitIcon } from "@phosphor-icons/react/dist/ssr/Prohibit";
import { PulseIcon } from "@phosphor-icons/react/dist/ssr/Pulse";
import { PushPinIcon } from "@phosphor-icons/react/dist/ssr/PushPin";
import { PushPinSlashIcon } from "@phosphor-icons/react/dist/ssr/PushPinSlash";
import { PuzzlePieceIcon } from "@phosphor-icons/react/dist/ssr/PuzzlePiece";
import { QuestionIcon } from "@phosphor-icons/react/dist/ssr/Question";
import { QuotesIcon } from "@phosphor-icons/react/dist/ssr/Quotes";
import { RadioButtonIcon } from "@phosphor-icons/react/dist/ssr/RadioButton";
import { ReceiptIcon } from "@phosphor-icons/react/dist/ssr/Receipt";
import { RepeatIcon } from "@phosphor-icons/react/dist/ssr/Repeat";
import { RobotIcon } from "@phosphor-icons/react/dist/ssr/Robot";
import { RocketLaunchIcon } from "@phosphor-icons/react/dist/ssr/RocketLaunch";
import { RowsIcon } from "@phosphor-icons/react/dist/ssr/Rows";
import { RowsPlusBottomIcon } from "@phosphor-icons/react/dist/ssr/RowsPlusBottom";
import { RowsPlusTopIcon } from "@phosphor-icons/react/dist/ssr/RowsPlusTop";
import { ScalesIcon } from "@phosphor-icons/react/dist/ssr/Scales";
import { ScanIcon } from "@phosphor-icons/react/dist/ssr/Scan";
import { ScrollIcon } from "@phosphor-icons/react/dist/ssr/Scroll";
import { SealIcon } from "@phosphor-icons/react/dist/ssr/Seal";
import { SealCheckIcon } from "@phosphor-icons/react/dist/ssr/SealCheck";
import { SealWarningIcon } from "@phosphor-icons/react/dist/ssr/SealWarning";
import { ShapesIcon } from "@phosphor-icons/react/dist/ssr/Shapes";
import { ShareNetworkIcon } from "@phosphor-icons/react/dist/ssr/ShareNetwork";
import { ShieldIcon } from "@phosphor-icons/react/dist/ssr/Shield";
import { ShieldCheckIcon } from "@phosphor-icons/react/dist/ssr/ShieldCheck";
import { ShieldSlashIcon } from "@phosphor-icons/react/dist/ssr/ShieldSlash";
import { ShieldWarningIcon } from "@phosphor-icons/react/dist/ssr/ShieldWarning";
import { ShoppingCartIcon } from "@phosphor-icons/react/dist/ssr/ShoppingCart";
import { SidebarIcon } from "@phosphor-icons/react/dist/ssr/Sidebar";
import { SidebarSimpleIcon } from "@phosphor-icons/react/dist/ssr/SidebarSimple";
import { SigmaIcon } from "@phosphor-icons/react/dist/ssr/Sigma";
import { SignInIcon } from "@phosphor-icons/react/dist/ssr/SignIn";
import { SignOutIcon } from "@phosphor-icons/react/dist/ssr/SignOut";
import { SignatureIcon } from "@phosphor-icons/react/dist/ssr/Signature";
import { SignpostIcon } from "@phosphor-icons/react/dist/ssr/Signpost";
import { SirenIcon } from "@phosphor-icons/react/dist/ssr/Siren";
import { SketchLogoIcon } from "@phosphor-icons/react/dist/ssr/SketchLogo";
import { SkipForwardIcon } from "@phosphor-icons/react/dist/ssr/SkipForward";
import { SlidersIcon } from "@phosphor-icons/react/dist/ssr/Sliders";
import { SlidersHorizontalIcon } from "@phosphor-icons/react/dist/ssr/SlidersHorizontal";
import { SmileyIcon } from "@phosphor-icons/react/dist/ssr/Smiley";
import { SmileyStickerIcon } from "@phosphor-icons/react/dist/ssr/SmileySticker";
import { SortAscendingIcon } from "@phosphor-icons/react/dist/ssr/SortAscending";
import { SortDescendingIcon } from "@phosphor-icons/react/dist/ssr/SortDescending";
import { SparkleIcon } from "@phosphor-icons/react/dist/ssr/Sparkle";
import { SpeakerHifiIcon } from "@phosphor-icons/react/dist/ssr/SpeakerHifi";
import { SpeakerHighIcon } from "@phosphor-icons/react/dist/ssr/SpeakerHigh";
import { SplitVerticalIcon } from "@phosphor-icons/react/dist/ssr/SplitVertical";
import { SquareIcon } from "@phosphor-icons/react/dist/ssr/Square";
import { SquareSplitVerticalIcon } from "@phosphor-icons/react/dist/ssr/SquareSplitVertical";
import { SquaresFourIcon } from "@phosphor-icons/react/dist/ssr/SquaresFour";
import { StackIcon } from "@phosphor-icons/react/dist/ssr/Stack";
import { StackSimpleIcon } from "@phosphor-icons/react/dist/ssr/StackSimple";
import { SpinnerIcon } from "@phosphor-icons/react/dist/ssr/Spinner";
import { StarIcon } from "@phosphor-icons/react/dist/ssr/Star";
import { StickerIcon } from "@phosphor-icons/react/dist/ssr/Sticker";
import { StethoscopeIcon } from "@phosphor-icons/react/dist/ssr/Stethoscope";
import { StopCircleIcon } from "@phosphor-icons/react/dist/ssr/StopCircle";
import { SunIcon } from "@phosphor-icons/react/dist/ssr/Sun";
import { SunHorizonIcon } from "@phosphor-icons/react/dist/ssr/SunHorizon";
import { SwapIcon } from "@phosphor-icons/react/dist/ssr/Swap";
import { TableIcon } from "@phosphor-icons/react/dist/ssr/Table";
import { TagIcon } from "@phosphor-icons/react/dist/ssr/Tag";
import { TargetIcon } from "@phosphor-icons/react/dist/ssr/Target";
import { TerminalIcon } from "@phosphor-icons/react/dist/ssr/Terminal";
import { TerminalWindowIcon } from "@phosphor-icons/react/dist/ssr/TerminalWindow";
import { TextAUnderlineIcon } from "@phosphor-icons/react/dist/ssr/TextAUnderline";
import { TextAaIcon } from "@phosphor-icons/react/dist/ssr/TextAa";
import { TextAlignCenterIcon } from "@phosphor-icons/react/dist/ssr/TextAlignCenter";
import { TextAlignJustifyIcon } from "@phosphor-icons/react/dist/ssr/TextAlignJustify";
import { TextAlignLeftIcon } from "@phosphor-icons/react/dist/ssr/TextAlignLeft";
import { TextAlignRightIcon } from "@phosphor-icons/react/dist/ssr/TextAlignRight";
import { TextBIcon } from "@phosphor-icons/react/dist/ssr/TextB";
import { TextHOneIcon } from "@phosphor-icons/react/dist/ssr/TextHOne";
import { TextHThreeIcon } from "@phosphor-icons/react/dist/ssr/TextHThree";
import { TextHTwoIcon } from "@phosphor-icons/react/dist/ssr/TextHTwo";
import { TextItalicIcon } from "@phosphor-icons/react/dist/ssr/TextItalic";
import { TextStrikethroughIcon } from "@phosphor-icons/react/dist/ssr/TextStrikethrough";
import { TextSubscriptIcon } from "@phosphor-icons/react/dist/ssr/TextSubscript";
import { TextSuperscriptIcon } from "@phosphor-icons/react/dist/ssr/TextSuperscript";
import { TextTIcon } from "@phosphor-icons/react/dist/ssr/TextT";
import { TextTSlashIcon } from "@phosphor-icons/react/dist/ssr/TextTSlash";
import { TextUnderlineIcon } from "@phosphor-icons/react/dist/ssr/TextUnderline";
import { TextboxIcon } from "@phosphor-icons/react/dist/ssr/Textbox";
import { ThumbsDownIcon } from "@phosphor-icons/react/dist/ssr/ThumbsDown";
import { TimerIcon } from "@phosphor-icons/react/dist/ssr/Timer";
import { TrainIcon } from "@phosphor-icons/react/dist/ssr/Train";
import { TranslateIcon } from "@phosphor-icons/react/dist/ssr/Translate";
import { TrashIcon } from "@phosphor-icons/react/dist/ssr/Trash";
import { TrayIcon } from "@phosphor-icons/react/dist/ssr/Tray";
import { TreeStructureIcon } from "@phosphor-icons/react/dist/ssr/TreeStructure";
import { TreeViewIcon } from "@phosphor-icons/react/dist/ssr/TreeView";
import { TrendUpIcon } from "@phosphor-icons/react/dist/ssr/TrendUp";
import { TrophyIcon } from "@phosphor-icons/react/dist/ssr/Trophy";
import { TruckIcon } from "@phosphor-icons/react/dist/ssr/Truck";
import { UploadSimpleIcon } from "@phosphor-icons/react/dist/ssr/UploadSimple";
import { UniteIcon } from "@phosphor-icons/react/dist/ssr/Unite";
import { UserIcon } from "@phosphor-icons/react/dist/ssr/User";
import { UserCheckIcon } from "@phosphor-icons/react/dist/ssr/UserCheck";
import { UserCircleIcon } from "@phosphor-icons/react/dist/ssr/UserCircle";
import { UserFocusIcon } from "@phosphor-icons/react/dist/ssr/UserFocus";
import { UserGearIcon } from "@phosphor-icons/react/dist/ssr/UserGear";
import { UserMinusIcon } from "@phosphor-icons/react/dist/ssr/UserMinus";
import { UserPlusIcon } from "@phosphor-icons/react/dist/ssr/UserPlus";
import { UsersIcon } from "@phosphor-icons/react/dist/ssr/Users";
import { VideoCameraIcon } from "@phosphor-icons/react/dist/ssr/VideoCamera";
import { WalletIcon } from "@phosphor-icons/react/dist/ssr/Wallet";
import { WarningIcon } from "@phosphor-icons/react/dist/ssr/Warning";
import { WarningCircleIcon } from "@phosphor-icons/react/dist/ssr/WarningCircle";
import { WarningOctagonIcon } from "@phosphor-icons/react/dist/ssr/WarningOctagon";
import { WatchIcon } from "@phosphor-icons/react/dist/ssr/Watch";
import { WaveformIcon } from "@phosphor-icons/react/dist/ssr/Waveform";
import { WavesIcon } from "@phosphor-icons/react/dist/ssr/Waves";
import { WebhooksLogoIcon } from "@phosphor-icons/react/dist/ssr/WebhooksLogo";
import { WifiHighIcon } from "@phosphor-icons/react/dist/ssr/WifiHigh";
import { WindIcon } from "@phosphor-icons/react/dist/ssr/Wind";
import { WrenchIcon } from "@phosphor-icons/react/dist/ssr/Wrench";
import { XIcon } from "@phosphor-icons/react/dist/ssr/X";
import { XCircleIcon } from "@phosphor-icons/react/dist/ssr/XCircle";

// Curated, guaranteed-stable names used by app chrome.
const ICON_MAP: Record<string, LucideIcon> = {
  MessageCircle,
  Mail,
  Brain,
  CheckSquare,
  StickyNote,
  LayoutDashboard,
  Cpu,
  Bot,
  Plug,
  Wrench,
  PlusSquare,
  Zap,
  FolderOpen,
  Activity,
  ShieldCheck,
  Workflow,
};

/** "message-circle" | "message_circle" | "messageCircle" → "MessageCircle". */
function toPascal(name: string): string {
  return name
    .trim()
    .replace(/[-_\s]+(.)?/g, (_, c: string | undefined) => (c ? c.toUpperCase() : ""))
    .replace(/^(.)/, (c) => c.toUpperCase());
}

/**
 * The Lucide lookup, the same in each brand. `resolveIcon` is this function in
 * a Metorite build. `iconSvg.ts` calls it directly, because a sandboxed frame
 * draws Lucide in each brand.
 *
 * Returns the Lucide component for a given icon name (curated map first, then
 * the full Lucide export set with kebab/snake/camel normalization), or Zap as a
 * safe fallback so an unknown/hallucinated name never crashes the render.
 *
 * Only resolves real Lucide component exports — never returns arbitrary module
 * members (the `typeof === function` + PascalCase guard rules out helpers).
 */
export function resolveLucideIcon(name: string): LucideIcon {
  if (!name || typeof name !== "string") return Zap;
  if (ICON_MAP[name]) return ICON_MAP[name];

  const pascal = toPascal(name);
  const lib = Lucide as unknown as Record<string, unknown>;
  // Lucide exports both "Foo" and "FooIcon"; prefer the bare name.
  for (const key of [pascal, `${pascal}Icon`]) {
    const candidate = lib[key];
    if (
      /^[A-Z]/.test(key) &&
      (typeof candidate === "function" ||
        (typeof candidate === "object" && candidate !== null))
    ) {
      return candidate as LucideIcon;
    }
  }
  return Zap;
}

/** True when a name resolves to a real Lucide icon (not the Zap fallback). */
export function isKnownIcon(name: string): boolean {
  if (!name) return false;
  if (ICON_MAP[name]) return true;
  const pascal = toPascal(name);
  const lib = Lucide as unknown as Record<string, unknown>;
  return lib[pascal] != null || lib[`${pascal}Icon`] != null;
}

// ── The brand pack ──────────────────────────────────────────────────────────

/**
 * The weight of a glyph in a pack that has weights (Phosphor). Fill is the
 * default (Ishaan, 2026-12-11), and Bold is the default of a glyph in
 * `LINE_GLYPHS`. A Metorite build has no weights, and `Icon` drops the prop.
 */
export type IconWeight = "bold" | "fill" | "duotone";

/** A glyph of the seam: the props of a Lucide icon, plus the weight. */
export type IconGlyph = ForwardRefExoticComponent<
  Omit<LucideProps, "ref"> & { weight?: IconWeight } & RefAttributes<SVGSVGElement>
>;

/**
 * True in a build that draws the Phosphor pack: `BRAND=aroh`.
 *
 * ⚠️ This is the literal `process.env.NEXT_PUBLIC_BRAND` on purpose, and not
 * `arohLook()` of `lib/brand.ts`. Next replaces the literal at build time. The
 * bundler then drops the table below, and each Phosphor glyph, from a Metorite
 * build. A call into another module hides the value from it.
 * `lib/iconPack.test.ts` holds the two answers equal.
 */
export const iconWeights: boolean = process.env.NEXT_PUBLIC_BRAND === "aroh";

/**
 * A row of the table: a glyph, a glyph drawn as its mirror image, or a glyph
 * of `LINE_GLYPHS` that draws Fill all the same.
 */
type PackEntry = PhosphorGlyph | { flip: PhosphorGlyph } | { solid: PhosphorGlyph };

const mirrored = (flip: PhosphorGlyph): PackEntry => ({ flip });
const solid = (glyph: PhosphorGlyph): PackEntry => ({ solid: glyph });

/**
 * Lucide name to Phosphor glyph, for each name that the app uses.
 *
 * - A name with no row draws its Lucide glyph (`packIcon`), so the app never
 *   breaks. `lib/iconPack.test.ts` fails on a name in use with no row.
 * - Two Lucide names may share a glyph, where Phosphor has one drawing for
 *   both (`Trash` and `Trash2`), or has no closer one (`SearchX`).
 * - The apps of the navigation never share a glyph (`FolderKanban` is
 *   Projects, `KanbanSquare` is CRM), and the snooze choices do not (`Sunset`
 *   and `Sunrise`). `lib/iconPack.test.ts` holds these two lists, and no
 *   other. Known pairs that still share one: `Columns2` to `Columns4`, the
 *   three pull request states, `ClipboardList` and `ClipboardCheck`.
 * - Phosphor has no star with a stroke through it. `StarOff` is the solid
 *   star: the action that removes a star shows the star that is set.
 * - The right-hand panel names take the mirror image of the left-hand glyph.
 */
let PHOSPHOR: Record<string, PackEntry> | null = null;
if (process.env.NEXT_PUBLIC_BRAND === "aroh") {
  // prettier-ignore
  PHOSPHOR = {
    Activity: PulseIcon, AlarmClock: AlarmIcon, AlarmClockOff: BellSimpleSlashIcon,
    AlertCircle: WarningCircleIcon, AlertTriangle: WarningIcon, AlignCenter: TextAlignCenterIcon,
    AlignJustify: TextAlignJustifyIcon, AlignLeft: TextAlignLeftIcon,
    AlignRight: TextAlignRightIcon, AppWindow: AppWindowIcon, Apple: AppleLogoIcon,
    Archive: ArchiveIcon, ArchiveRestore: BoxArrowUpIcon, ArrowDown: ArrowDownIcon,
    ArrowDownRight: ArrowDownRightIcon, ArrowDownUp: ArrowsDownUpIcon,
    ArrowDownWideNarrow: SortDescendingIcon, ArrowLeft: ArrowLeftIcon,
    ArrowLeftRight: ArrowsLeftRightIcon, ArrowRight: ArrowRightIcon, ArrowRightLeft: SwapIcon,
    ArrowRightToLine: ArrowLineRightIcon, ArrowUp: ArrowUpIcon, ArrowUpDown: ArrowsDownUpIcon,
    ArrowUpNarrowWide: SortAscendingIcon, ArrowUpRight: ArrowUpRightIcon,
    ArrowUpToLine: ArrowLineUpIcon, AtSign: AtIcon, AudioLines: WaveformIcon, Badge: SealIcon,
    BadgeCheck: SealCheckIcon, Ban: ProhibitIcon, BarChart2: ChartBarIcon, BarChart3: ChartBarIcon,
    Barcode: BarcodeIcon, Battery: BatteryFullIcon, BatteryLow: BatteryLowIcon,
    BatteryMedium: BatteryMediumIcon, Bell: BellIcon, BellOff: BellSlashIcon,
    Baseline: TextAUnderlineIcon, BellPlus: BellSimpleRingingIcon, BellRing: BellRingingIcon,
    BetweenHorizontalEnd: RowsPlusBottomIcon, BetweenHorizontalStart: RowsPlusTopIcon,
    BetweenVerticalEnd: ColumnsPlusRightIcon, BetweenVerticalStart: ColumnsPlusLeftIcon,
    Blocks: LegoIcon, Bold: TextBIcon, BookMarked: BookBookmarkIcon, BookOpen: BookOpenIcon,
    BookUser: AddressBookIcon, Bookmark: BookmarkSimpleIcon, Bot: RobotIcon, Box: CubeIcon,
    Boxes: CubeIcon, Braces: BracketsCurlyIcon, Brain: BrainIcon, Briefcase: BriefcaseIcon,
    Bug: BugIcon, Building: BuildingIcon, Building2: BuildingsIcon, Calculator: CalculatorIcon,
    Calendar: CalendarBlankIcon, CalendarCheck: CalendarCheckIcon, CalendarClock: CalendarDotIcon,
    CalendarDays: CalendarDotsIcon, CalendarPlus: CalendarPlusIcon, CalendarX: CalendarXIcon, Calendars: CalendarDotsIcon,
    Camera: CameraIcon, Car: CarIcon, CaseSensitive: TextAaIcon, Cat: CatIcon,
    ChartColumn: ChartBarIcon, Check: CheckIcon, CheckCheck: ChecksIcon,
    CheckCircle: CheckCircleIcon, CheckCircle2: CheckCircleIcon, CheckSquare: CheckSquareIcon,
    ChevronDown: CaretDownIcon, ChevronLeft: CaretLeftIcon, ChevronRight: CaretRightIcon,
    ChevronUp: CaretUpIcon, ChevronsDownUp: ArrowsInLineVerticalIcon,
    ChevronsLeft: CaretDoubleLeftIcon, ChevronsLeftRight: ArrowsOutLineHorizontalIcon,
    ChevronsRight: CaretDoubleRightIcon, ChevronsRightLeft: ArrowsInLineHorizontalIcon,
    ChevronsUpDown: CaretUpDownIcon, Circle: CircleIcon, CircleAlert: WarningCircleIcon,
    CircleCheck: CheckCircleIcon, CircleCheckBig: CheckCircleIcon, CircleDashed: CircleDashedIcon,
    CircleDot: RadioButtonIcon, CircleHelp: QuestionIcon, CircleMinus: MinusCircleIcon,
    CirclePause: PauseCircleIcon, CirclePlus: PlusCircleIcon, CircleSlash: ProhibitIcon,
    CircleStop: StopCircleIcon, CircleX: XCircleIcon, ClipboardCheck: ClipboardTextIcon,
    ClipboardList: ClipboardTextIcon, ClipboardPaste: ClipboardIcon, Clock: ClockIcon,
    ChefHat: ChefHatIcon, Cloud: CloudIcon, CloudOff: CloudSlashIcon, CloudSun: CloudSunIcon, Cloudy: CloudIcon, Code: CodeSimpleIcon,
    Code2: CodeIcon, Coffee: CoffeeIcon, Cog: GearIcon, Coins: CoinsIcon, Columns: ColumnsIcon,
    Columns2: ColumnsIcon, Columns3: ColumnsIcon, Columns4: ColumnsIcon, Combine: UniteIcon,
    Command: CommandIcon,
    Compass: CompassIcon, Computer: DesktopIcon, Contact: IdentificationCardIcon, Copy: CopyIcon,
    CopyX: CopySimpleIcon, CornerDownLeft: ArrowElbowDownLeftIcon,
    CornerDownRight: ArrowElbowDownRightIcon, Cpu: CpuIcon, CreditCard: CreditCardIcon,
    Crosshair: CrosshairIcon, Currency: CurrencyCircleDollarIcon, Database: DatabaseIcon, DatabaseBackup: DatabaseIcon,
    Delete: BackspaceIcon, Diff: PlusMinusIcon, Donut: ChartDonutIcon, DoorOpen: DoorOpenIcon, Droplets: DropIcon, Dot: DotIcon,
    Download: DownloadSimpleIcon, Edit: NotePencilIcon, Ellipsis: DotsThreeIcon,
    Eraser: EraserIcon, Expand: ArrowsOutIcon, ExternalLink: ArrowSquareOutIcon, Eye: EyeIcon,
    EyeOff: EyeSlashIcon, Factory: FactoryIcon, File: FileIcon, FileArchive: FileZipIcon,
    FileChartColumn: PresentationChartIcon, FileCode: FileCodeIcon, FileDown: FileArrowDownIcon,
    FileImage: FileImageIcon, FilePen: NotePencilIcon, FilePlus: FilePlusIcon,
    FileSearch: FileMagnifyingGlassIcon, FileSpreadsheet: FileXlsIcon, FileText: FileTextIcon,
    FileX: FileXIcon, Files: FilesIcon, Filter: FunnelIcon, FilterX: FunnelXIcon, Flag: FlagIcon,
    Flame: FireIcon, FlaskConical: FlaskIcon, Focus: CrosshairSimpleIcon, Folder: FolderIcon,
    FolderClosed: FolderSimpleIcon, FolderInput: FolderOpenIcon, FolderKanban: FoldersIcon,
    FolderOpen: FolderOpenIcon, FolderPlus: FolderPlusIcon, FolderTree: TreeStructureIcon,
    FolderUp: UploadSimpleIcon, Folders: FoldersIcon, Footprints: FootprintsIcon,
    Form: TextboxIcon, Forward: ArrowBendUpRightIcon, Funnel: FunnelIcon, Gauge: GaugeIcon, Grid: GridNineIcon,
    Gem: SketchLogoIcon, GitBranch: GitBranchIcon, GitCommitHorizontal: GitCommitIcon,
    GitCompareArrows: GitDiffIcon, GitFork: GitForkIcon, GitMerge: GitMergeIcon,
    GitPullRequest: GitPullRequestIcon, GitPullRequestClosed: GitPullRequestIcon,
    GitPullRequestDraft: GitPullRequestIcon, Globe: GlobeIcon, Goal: FlagCheckeredIcon,
    GripHorizontal: DotsSixIcon, GripVertical: DotsSixVerticalIcon, Group: BoundingBoxIcon,
    Hammer: HammerIcon, Hand: HandIcon, HandHelping: HandHeartIcon, Handshake: HandshakeIcon,
    HardDrive: HardDriveIcon, Hash: HashIcon, Heading1: TextHOneIcon, Heading2: TextHTwoIcon,
    Heading3: TextHThreeIcon, Headphones: HeadphonesIcon, HeartPulse: HeartbeatIcon,
    HelpCircle: QuestionIcon, History: ClockCounterClockwiseIcon, Home: HouseIcon,
    Hourglass: HourglassIcon, Image: ImageIcon, ImageOff: ImageBrokenIcon,
    Import: ArrowSquareInIcon, Inbox: TrayIcon, Infinity: InfinityIcon, Info: InfoIcon,
    Italic: TextItalicIcon, Kanban: KanbanIcon, KanbanSquare: KanbanIcon, Key: KeyIcon,
    KeyRound: KeyIcon, Keyboard: KeyboardIcon, Landmark: BankIcon, Languages: TranslateIcon,
    Laptop: LaptopIcon, Layers: StackIcon, Layout: LayoutIcon, LayoutDashboard: SquaresFourIcon,
    LayoutGrid: GridNineIcon, LayoutList: RowsIcon, LayoutTemplate: LayoutIcon, Leaf: LeafIcon,
    Library: BooksIcon, LifeBuoy: LifebuoyIcon, Lightbulb: LightbulbIcon, Link: LinkIcon,
    Link2: LinkSimpleIcon, Link2Off: LinkSimpleBreakIcon, List: ListBulletsIcon,
    ListChecks: ListChecksIcon, ListCollapse: ListDashesIcon, ListFilter: FunnelSimpleIcon,
    ListOrdered: ListNumbersIcon, ListPlus: ListPlusIcon, ListTodo: ListChecksIcon,
    ListTree: TreeViewIcon, Loader2: CircleNotchIcon, LoaderCircle: CircleNotchIcon,
    Loader: SpinnerIcon, Lock: LockIcon, LogIn: SignInIcon, LogOut: SignOutIcon, Mail: EnvelopeSimpleIcon,
    MailMinus: BroomIcon, MailOpen: EnvelopeSimpleOpenIcon, MailX: EnvelopeSimpleIcon,
    Mailbox: MailboxIcon, Mails: StackSimpleIcon, Map: MapTrifoldIcon, MapPin: MapPinIcon,
    Maximize: CornersOutIcon, Maximize2: ArrowsOutSimpleIcon, Megaphone: MegaphoneIcon,
    Menu: ListIcon, Merge: ArrowsMergeIcon, MessageCircle: ChatCircleIcon,
    MessageCircleQuestion: ChatCircleDotsIcon, MessageSquare: ChatIcon,
    MessageSquarePlus: ChatDotsIcon, MessageSquareText: ChatTextIcon,
    MessageSquareWarning: SealWarningIcon, MessageSquareX: ChatSlashIcon,
    MessagesSquare: ChatsIcon, Mic: MicrophoneIcon, MicOff: MicrophoneSlashIcon,
    Milestone: SignpostIcon, Minimize: CornersInIcon, Minimize2: ArrowsInSimpleIcon,
    Minus: MinusIcon, MinusCircle: MinusCircleIcon, Monitor: MonitorIcon, Moon: MoonIcon,
    MoonStar: MoonStarsIcon, MoreHorizontal: DotsThreeIcon, MoreVertical: DotsThreeVerticalIcon,
    Mountain: MountainsIcon, MousePointerClick: CursorClickIcon, Move: ArrowsOutCardinalIcon,
    MoveHorizontal: ArrowsHorizontalIcon, MoveRight: ArrowRightIcon, Music: MusicNoteIcon,
    Network: NetworkIcon,
    Newspaper: NewspaperIcon, OctagonAlert: WarningOctagonIcon, Package: PackageIcon,
    PackageOpen: PackageIcon, PaintBucket: PaintBucketIcon, Palette: PaletteIcon,
    PanelLeft: SidebarSimpleIcon, PanelLeftClose: SidebarIcon,
    PanelLeftOpen: SidebarSimpleIcon, PanelRight: mirrored(SidebarSimpleIcon),
    PanelRightClose: mirrored(SidebarIcon), PanelRightOpen: mirrored(SidebarSimpleIcon),
    PanelTop: BrowserIcon, PanelsTopLeft: LayoutIcon, Paperclip: PaperclipIcon,
    Pause: PauseIcon, PauseCircle: PauseCircleIcon, PenLine: PencilSimpleLineIcon,
    PenSquare: NotePencilIcon, PenTool: PenNibIcon, Pencil: PencilSimpleIcon,
    PencilLine: PencilLineIcon, Percent: PercentIcon, Phone: PhoneIcon, PhoneCall: PhoneCallIcon,
    PhoneIncoming: PhoneIncomingIcon, PhoneOff: PhoneSlashIcon, Pilcrow: ParagraphIcon,
    Pin: PushPinIcon, PinOff: PushPinSlashIcon, Plane: AirplaneTiltIcon, Play: PlayIcon,
    Plug: PlugIcon, PlugZap: PlugChargingIcon, Plus: PlusIcon, Pointer: HandPointingIcon, Power: PowerIcon,
    PowerOff: PowerIcon, Presentation: PresentationIcon, Printer: PrinterIcon,
    Puzzle: PuzzlePieceIcon, Quote: QuotesIcon, Radar: ChartPolarIcon, Radio: BroadcastIcon, Receipt: ReceiptIcon,
    Redo: ArrowUUpRightIcon, Redo2: ArrowUUpRightIcon, RefreshCcw: ArrowsCounterClockwiseIcon,
    RefreshCw: ArrowsClockwiseIcon, RemoveFormatting: TextTSlashIcon, Repeat: RepeatIcon,
    Replace: SwapIcon, Reply: ArrowBendUpLeftIcon, ReplyAll: ArrowBendDoubleUpLeftIcon,
    Rocket: RocketLaunchIcon, Rose: FlowerIcon, RotateCcw: ArrowCounterClockwiseIcon,
    RotateCw: ArrowClockwiseIcon, Router: WifiHighIcon, Rows3: RowsIcon, Save: FloppyDiskIcon,
    Scale: ScalesIcon, Scan: ScanIcon, ScanEye: EyeglassesIcon, Scroll: ScrollIcon, ScrollText: ScrollIcon,
    Search: MagnifyingGlassIcon, SearchX: MagnifyingGlassIcon, Section: SquareSplitVerticalIcon,
    Send: PaperPlaneTiltIcon, SeparatorHorizontal: SplitVerticalIcon, Server: HardDrivesIcon,
    Settings: GearSixIcon, Settings2: SlidersHorizontalIcon, Shapes: ShapesIcon, Share: ExportIcon,
    Share2: ShareNetworkIcon, Sheet: TableIcon, Shield: ShieldIcon, ShieldAlert: ShieldWarningIcon,
    ShieldCheck: ShieldCheckIcon, ShieldOff: ShieldSlashIcon, ShieldX: ShieldSlashIcon,
    ShoppingCart: ShoppingCartIcon, Sidebar: SidebarSimpleIcon, Sigma: SigmaIcon,
    Signature: SignatureIcon, Siren: SirenIcon, SkipForward: SkipForwardIcon, Sliders: SlidersIcon,
    SlidersHorizontal: SlidersHorizontalIcon, Smartphone: DeviceMobileIcon, Smile: SmileyIcon,
    SmilePlus: SmileyStickerIcon, Space: MinusIcon, Sparkles: SparkleIcon,
    Speaker: SpeakerHifiIcon, Square: SquareIcon, SquareArrowOutUpRight: ArrowSquareOutIcon,
    SquareCheck: CheckSquareIcon, SquareCode: CodeBlockIcon, SquareKanban: KanbanIcon,
    SquarePen: NotePencilIcon, SquareTerminal: TerminalWindowIcon, Star: StarIcon,
    StarOff: solid(StarIcon), Stethoscope: StethoscopeIcon, Sticker: StickerIcon, StickyNote: NoteIcon,
    StretchHorizontal: ArrowsOutLineHorizontalIcon, Strikethrough: TextStrikethroughIcon,
    Subscript: TextSubscriptIcon, Sun: SunIcon, SunMoon: CircleHalfIcon, Sunrise: SunHorizonIcon,
    Sunset: MoonStarsIcon, Superscript: TextSuperscriptIcon, Table: TableIcon, Table2: TableIcon,
    TableCellsMerge: ArrowsMergeIcon, TableCellsSplit: ArrowsSplitIcon, Tag: TagIcon,
    Tags: TagIcon, Target: TargetIcon, Telescope: BinocularsIcon, Terminal: TerminalIcon,
    Text: TextAlignLeftIcon, TextCursorInput: TextboxIcon, ThumbsDown: ThumbsDownIcon,
    Timeline: PathIcon, Timer: TimerIcon, TrainFront: TrainIcon, Trash: TrashIcon,
    Trash2: TrashIcon, TrendingUp: TrendUpIcon, TriangleAlert: WarningIcon, Trophy: TrophyIcon,
    Truck: TruckIcon, Type: TextTIcon, Underline: TextUnderlineIcon, Undo: ArrowUUpLeftIcon,
    Undo2: ArrowUUpLeftIcon, Unlink: LinkBreakIcon, Unlock: LockOpenIcon, Unplug: PlugsIcon,
    Upload: UploadSimpleIcon, User: UserIcon, UserCheck: UserCheckIcon, UserCircle: UserCircleIcon,
    UserMinus: UserMinusIcon, UserPen: UserGearIcon, UserPlus: UserPlusIcon, UserRound: UserIcon,
    UserSearch: UserFocusIcon, UserX: UserMinusIcon, Users: UsersIcon, Utensils: ForkKnifeIcon,
    Verified: SealCheckIcon, Video: VideoCameraIcon, View: EyeIcon, Volume2: SpeakerHighIcon,
    Wallet: WalletIcon, Wand2: MagicWandIcon, Watch: WatchIcon, Waves: WavesIcon,
    Webhook: WebhooksLogoIcon, Wind: WindIcon, Workflow: FlowArrowIcon, Wrench: WrenchIcon,
    X: XIcon, XCircle: XCircleIcon, Zap: LightningIcon, ZoomIn: MagnifyingGlassPlusIcon,
  };
}

/**
 * The glyphs that draw Bold, and not Fill, when the call site names no weight.
 *
 * Fill paints the body of a glyph. A glyph with no body has nothing to paint:
 * Phosphor then draws a white mark on a solid square (`X`, `Check`, `List`),
 * or a thinner line than Bold (each arrow). `Circle`,
 * `Square`, `Star` and `Flag` are here for another reason. They show "off"
 * beside a filled "on".
 */
let LINE_GLYPHS: ReadonlySet<PhosphorGlyph> | null = null;
if (process.env.NEXT_PUBLIC_BRAND === "aroh") {
  // prettier-ignore
  LINE_GLYPHS = new Set<PhosphorGlyph>([
    // Arrows and carets.
    ArrowBendDoubleUpLeftIcon, ArrowBendUpLeftIcon, ArrowBendUpRightIcon,
    ArrowClockwiseIcon, ArrowCounterClockwiseIcon, ArrowDownIcon, ArrowDownRightIcon,
    ArrowElbowDownLeftIcon, ArrowElbowDownRightIcon, ArrowLeftIcon, ArrowLineRightIcon,
    ArrowLineUpIcon, ArrowRightIcon, ArrowSquareInIcon, ArrowSquareOutIcon,
    ArrowUUpLeftIcon, ArrowUUpRightIcon, ArrowUpIcon, ArrowUpRightIcon, ArrowsClockwiseIcon,
    ArrowsCounterClockwiseIcon, ArrowsDownUpIcon, ArrowsHorizontalIcon,
    ArrowsInLineHorizontalIcon, ArrowsInLineVerticalIcon, ArrowsInSimpleIcon,
    ArrowsLeftRightIcon, ArrowsMergeIcon, ArrowsOutIcon, ArrowsOutCardinalIcon,
    ArrowsOutLineHorizontalIcon, ArrowsOutSimpleIcon, ArrowsSplitIcon, CaretDoubleLeftIcon,
    CaretDoubleRightIcon, CaretDownIcon, CaretLeftIcon, CaretRightIcon, CaretUpIcon,
    CaretUpDownIcon, ClockCounterClockwiseIcon, CornersInIcon, CornersOutIcon,
    DownloadSimpleIcon, FlowArrowIcon, PathIcon, RepeatIcon, SignInIcon, SignOutIcon,
    SplitVerticalIcon, SwapIcon, TrendUpIcon, UploadSimpleIcon,
    // Marks, lists and dots.
    CheckIcon, ChecksIcon, CircleNotchIcon, DotIcon, DotsSixIcon, DotsSixVerticalIcon,
    DotsThreeIcon, DotsThreeVerticalIcon, FunnelSimpleIcon, ListIcon, ListBulletsIcon,
    ListChecksIcon, ListDashesIcon, ListNumbersIcon, ListPlusIcon, MinusIcon, PlusIcon,
    PlusMinusIcon, SortAscendingIcon, SortDescendingIcon, SpinnerIcon, XIcon,
    // Text and code.
    BracketsCurlyIcon, CodeIcon, CodeSimpleIcon, HashIcon, InfinityIcon, PercentIcon,
    SigmaIcon, TerminalIcon, TextAUnderlineIcon, TextAaIcon, TextAlignCenterIcon,
    TextAlignJustifyIcon, TextAlignLeftIcon, TextAlignRightIcon, TextBIcon, TextHOneIcon,
    TextHThreeIcon, TextHTwoIcon, TextItalicIcon, TextStrikethroughIcon, TextSubscriptIcon,
    TextSuperscriptIcon, TextTIcon, TextTSlashIcon, TextUnderlineIcon, TranslateIcon,
    // Drawings made of one line.
    AtIcon, MagnifyingGlassIcon, MagnifyingGlassPlusIcon, WifiHighIcon,
    BarcodeIcon, BroadcastIcon, CommandIcon, CrosshairIcon, CrosshairSimpleIcon,
    GitBranchIcon, GitCommitIcon, GitDiffIcon, GitForkIcon, GitMergeIcon,
    GitPullRequestIcon, LinkIcon, LinkBreakIcon, LinkSimpleIcon, LinkSimpleBreakIcon,
    PaperclipIcon, PowerIcon, ProhibitIcon, PulseIcon, SignatureIcon, SlidersIcon,
    SlidersHorizontalIcon, StethoscopeIcon, WaveformIcon, WavesIcon, WebhooksLogoIcon,
    WindIcon,
    // An empty shape is a state: Fill would read as ticked, flagged or starred.
    CircleIcon, CircleDashedIcon, FlagIcon, SquareIcon, StarIcon,
  ]);
}

/** True when the props name the glyph for a screen reader, as Lucide tests it. */
function hasA11yProp(props: Record<string, unknown>): boolean {
  for (const key in props) {
    if (key.startsWith("aria-") || key === "role" || key === "title") return true;
  }
  return false;
}

/**
 * The Tailwind class for no fill, in two parts. Tailwind reads this file for
 * class names, so the whole word would add the class to each Studio frame.
 * Fence: `lib/studio/kitMainSheet.test.ts`.
 */
const NO_FILL = "fill-" + "none";

/**
 * A Phosphor glyph behind the props of a Lucide icon, so no call site changes.
 *
 * - `strokeWidth` has no meaning for a filled shape, so it is dropped.
 * - The weight is Fill, and Bold for a glyph of `LINE_GLYPHS`. A caller that
 *   fills a Lucide glyph (`fill="currentColor"`, or a `fill-*` class) gets
 *   Fill for each glyph. One that asks for no fill (`fill="none"`, or
 *   the class in `NO_FILL`) gets Bold, and that value must never reach the `<svg>`:
 *   Phosphor paints with `fill`, so the glyph would vanish.
 * - Lucide hides a glyph with no accessible name from a screen reader. This
 *   keeps that.
 */
function phosphorAdapter(name: string, entry: PackEntry): IconGlyph {
  const flip = "flip" in entry;
  const preset = "solid" in entry;
  const Glyph: PhosphorGlyph = "flip" in entry ? entry.flip : "solid" in entry ? entry.solid : entry;
  const line = LINE_GLYPHS?.has(Glyph) ?? false;
  const Adapter: IconGlyph = forwardRef(function PhosphorAdapter(props, ref) {
    const { size = 24, strokeWidth, absoluteStrokeWidth, fill, color, weight, ...rest } = props;
    void strokeWidth;
    void absoluteStrokeWidth;
    const painted = fill !== undefined && fill !== "none";
    const className = rest.className ?? "";
    const filled = preset || painted || /(^|\s)fill-(?!none)/.test(className);
    const outlined = fill === "none" || className.split(/\s+/).includes(NO_FILL) || line;
    return createElement(Glyph, {
      ref,
      size,
      weight: weight ?? (filled || !outlined ? "fill" : "bold"),
      color: color ?? (painted && fill !== "currentColor" ? fill : undefined),
      ...(flip ? { mirrored: true } : null),
      ...(hasA11yProp(rest) ? null : { "aria-hidden": true }),
      ...rest,
    });
  });
  Adapter.displayName = `Phosphor(${name})`;
  return Adapter;
}

/** The Lucide stroke that reads as heavy as Phosphor Bold (24 of 256 units). */
const BOLD_STROKE = 2.25;

/**
 * A Lucide glyph inside the pack build: a name with no row. It drops the
 * weight, so the prop never becomes an attribute, and it draws a heavier
 * stroke, so the glyph sits beside the Phosphor ones.
 */
function lucideInPack(name: string, Glyph: LucideIcon): IconGlyph {
  const Adapter: IconGlyph = forwardRef(function LucideInPack(props, ref) {
    const { weight, strokeWidth = BOLD_STROKE, ...rest } = props;
    void weight;
    return createElement(Glyph, { ref, strokeWidth, ...rest });
  });
  Adapter.displayName = `LucideInPack(${name})`;
  return Adapter;
}

/** One component for each name. A new one on each call would remount the icon. */
const packGlyphs = new Map<string, IconGlyph>();

function packIcon(table: Record<string, PackEntry>, name: string): IconGlyph {
  const key = name && typeof name === "string" ? name : "Zap";
  // `Object.hasOwn`: an agent can name anything, and "constructor" is not a row.
  // The map key is the row name, so "home" and "Home" give one component and
  // a spelling that an agent invents takes no new place.
  const row = Object.hasOwn(table, key) ? key : toPascal(key);
  const known = packGlyphs.get(row);
  if (known) return known;
  const entry = Object.hasOwn(table, row) ? table[row] : undefined;
  // A name that no pack knows draws the fallback of the pack, and takes no
  // place in the map.
  if (!entry && (key in Object.prototype || !isKnownIcon(key))) return packIcon(table, "Zap");
  const glyph = entry ? phosphorAdapter(row, entry) : lucideInPack(row, resolveLucideIcon(key));
  packGlyphs.set(row, glyph);
  return glyph;
}

/**
 * The component for an icon name, in the pack of this build. A Metorite build
 * returns the Lucide component itself, as before the pack. An Aroh build
 * returns the Phosphor glyph of the name, and the Lucide glyph for a name with
 * no row. An unknown name draws the fallback and never crashes the render.
 */
export function resolveIcon(name: string): IconGlyph {
  if (PHOSPHOR) return packIcon(PHOSPHOR, name);
  return resolveLucideIcon(name);
}

/**
 * True when the pack of this build has its own glyph for the name. Always
 * false in a Metorite build. `lib/iconPack.test.ts` asks it for each name
 * that the app uses.
 */
export function hasPackGlyph(name: string): boolean {
  if (!PHOSPHOR || !name) return false;
  return Object.hasOwn(PHOSPHOR, name) || Object.hasOwn(PHOSPHOR, toPascal(name));
}

/** The Lucide names that have a row in the pack table. Empty in a Metorite build. */
export function packGlyphNames(): string[] {
  return PHOSPHOR ? Object.keys(PHOSPHOR) : [];
}
