/**
 * The one line of use for each library of `SCREEN_VENDOR_IMPORTS` (STU-LIB-2, task 7367).
 *
 * `scripts/build-studio-kit.mjs` writes each line to `screen_imports.json`. Mira reads that file with
 * `studio_describe(part="libraries")`, and the outside kit renders it in `AGENTS.md`. So there is one source.
 * A line shows the import, and it says what is easy to get wrong. Keep each line short. The map libraries have no
 * line, because the map rules own them. Fence: `screenVendors.test.ts`.
 */
export const LIBRARY_HINT: Readonly<Record<string, string>> = Object.freeze({
  recharts: 'Charts. import { BarChart, Bar } from "recharts". Colors: chartTheme() of @cc/ui/blocks.',
  "date-fns": 'Dates. import { format } from "date-fns".',
  zod: 'Data checks, version 4. import { z } from "zod".',
  "react-hook-form": 'Forms. import { useForm } from "react-hook-form".',
  "@tanstack/react-table": "Table logic, version 9: useTable and tableFeatures. For a plain table use DataTable of the kit.",
  papaparse: 'CSV. import Papa from "papaparse".',
  three: '3D. import * as THREE from "three".',
  "@react-three/fiber": "3D in React: Canvas, useFrame.",
  "@react-three/drei": "3D helpers: OrbitControls, Html.",
  mathjs: "Maths and units.",
  "@dnd-kit/core": "Drag and drop: DndContext, useDraggable.",
  "@dnd-kit/sortable": "Sortable lists: SortableContext, useSortable.",
  "@dnd-kit/utilities": 'import { CSS } from "@dnd-kit/utilities".',
  "@xyflow/react": "Flow diagrams: ReactFlow, Handle. The parent needs a height.",
  "@dagrejs/dagre": 'Layout for a diagram. import dagre from "@dagrejs/dagre".',
  "motion/react": 'Animation. import { motion, AnimatePresence } from "motion/react".',
  "@fullcalendar/core": "The calendar engine. You do not import it for a normal calendar.",
  "@fullcalendar/react": 'import FullCalendar from "@fullcalendar/react", then pass plugins={[...]}. Leave url out of an event: use eventClick.',
  "@fullcalendar/daygrid": "Month view: the default import is the plugin, view dayGridMonth.",
  "@fullcalendar/timegrid": "Week and day view: views timeGridWeek and timeGridDay.",
  "@fullcalendar/list": "Agenda view: view listWeek.",
  "@fullcalendar/interaction": "Plugin for dateClick, selectable and editable.",
  "react-day-picker": 'Date picker, version 9. import { DayPicker } from "react-day-picker".',
  "react-grid-layout": "Dashboard grid, version 2: ReactGridLayout and useContainerWidth.",
  "react-resizable-panels": "Panes, version 4: Group, Panel, Separator. The parent needs a height.",
  echarts: 'Heatmap, gauge, sankey, treemap. import * as echarts from "echarts". Read colors with getComputedStyle. Set tooltip.renderMode "richText": HTML is unsafe.',
  konva: 'Canvas drawing. import Konva from "konva". Read colors with getComputedStyle.',
  "react-konva": 'import { Stage, Layer, Rect } from "react-konva". Read colors with getComputedStyle.',
  "@tanstack/react-virtual": "Long lists: useVirtualizer.",
  cmdk: 'Command menu in your screen: import { Command } from "cmdk". No global key.',
  "embla-carousel-react": 'Carousel. import useEmblaCarousel from "embla-carousel-react".',
  "react-markdown": 'import ReactMarkdown from "react-markdown".',
  "remark-gfm": 'Tables in Markdown. import remarkGfm from "remark-gfm".',
  "fuse.js": 'Fuzzy search. import Fuse from "fuse.js".',
  qrcode: 'QR code. import QRCode from "qrcode", then QRCode.toDataURL(text).',
  jsbarcode: 'Barcode. import JsBarcode from "jsbarcode", then draw into an <svg> ref.',
  signature_pad: 'Signature. import SignaturePad from "signature_pad". First set canvas.width to canvas.offsetWidth.',
  zustand: 'Shared state. import { create } from "zustand".',
  "@tiptap/react": "useEditor, EditorContent. Save JSON.stringify(editor.getJSON()) in a longText field (max 20,000 chars). getJSON throws on a bad load: use try. No raw HTML.",
  "@tiptap/starter-kit": 'import StarterKit from "@tiptap/starter-kit". No tables or images. Outside links never open (openOnClick: false). New editor per record: deps [id].',
});
