/**
 * The layout classes that a custom screen may use (STU-CF-R1).
 *
 * The frame stylesheet holds only the utilities that a file of the kit closure names
 * (`frameBuild.ts`, `buildFrameCss`). A screen draws its own layout with the same classes as the
 * kit, so a screen that writes `grid grid-cols-3 gap-4` needs those classes in the sheet. This
 * file names the layout classes that a small app uses, so Tailwind emits them. It holds no colour:
 * a colour comes from a part of the kit, or from a token class such as `text-muted-foreground`.
 */
export const SCREEN_LAYOUT_CLASSES: readonly string[] = [
  "flex flex-col flex-row flex-wrap flex-1 grow shrink-0 items-start items-center items-end justify-start justify-center justify-between justify-end",
  "grid grid-cols-1 grid-cols-2 grid-cols-3 grid-cols-4 sm:grid-cols-2 sm:grid-cols-3 sm:grid-cols-4 md:grid-cols-2 md:grid-cols-3 md:grid-cols-4 lg:grid-cols-3 lg:grid-cols-4 col-span-2 col-span-3",
  "gap-1 gap-2 gap-3 gap-4 gap-6 gap-8 space-y-1 space-y-2 space-y-3 space-y-4 space-y-6",
  "p-0 p-1 p-2 p-3 p-4 p-6 px-2 px-3 px-4 py-1 py-2 py-3 py-4 pt-2 pt-4 pb-2 pb-4 m-0 mx-auto mt-1 mt-2 mt-4 mb-2 mb-4 ml-auto",
  "w-full w-fit w-16 w-24 w-32 w-48 w-64 min-w-0 max-w-sm max-w-md max-w-lg max-w-xl max-w-2xl max-w-4xl h-full h-8 h-10 h-12 h-16 min-h-0 min-h-screen",
  "text-xs text-sm text-base text-lg text-xl text-2xl font-medium font-semibold truncate tabular-nums text-left text-center text-right uppercase",
  "overflow-auto overflow-hidden overflow-x-auto overflow-y-auto relative absolute sticky top-0 hidden block inline-flex sm:flex-row sm:items-center sm:justify-between md:flex-row md:w-64 md:block md:hidden sm:hidden sm:block",
  "rounded-md rounded-lg rounded-xl rounded-full border border-b border-t border-dashed",
  "text-foreground text-muted-foreground text-primary text-destructive text-success text-warning bg-background bg-card bg-secondary bg-muted bg-primary/10 bg-destructive/10 border-border border-primary",
];
