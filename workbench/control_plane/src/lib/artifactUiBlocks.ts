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
export { default as Tabs } from "@/components/Tabs";
export type { TabDef, TabsProps } from "@/components/Tabs";
export { default as Button } from "@/components/ui/Button";
export type { ButtonProps, ButtonSize, ButtonVariant } from "@/components/ui/Button";
export { Input, Textarea } from "@/components/ui/Input";
export type { InputProps, InputSize, TextareaProps } from "@/components/ui/Input";
export { default as Checkbox } from "@/components/ui/Checkbox";
export type { CheckboxProps, CheckboxSize } from "@/components/ui/Checkbox";
// The runtime of the frame mounts the provider of these toasts (`screenRuntime.ts`).
export { useToast } from "@/components/ui/Toast";
export type { ToastAction, ToastApi, ToastPromiseSpec, ToastVariant } from "@/components/ui/Toast";
export { default as Icon } from "@/components/Icon";
export type { IconProps } from "@/components/Icon";
export type { Row, StudioDataDoor, StudioSource } from "@/lib/studio/dataDoor";
