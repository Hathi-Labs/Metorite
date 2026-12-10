/**
 * Dialog and Sheet, with the parts of shadcn/ui (STU-CF-R1), on `Modal`, the one dialog of the app.
 * `Modal` draws into the document of the frame. It traps the focus, locks the scroll and gives the
 * focus back to the trigger. A Sheet is a side panel on the same parts.
 *
 *     <Dialog>
 *       <DialogTrigger asChild><Button>Add</Button></DialogTrigger>
 *       <DialogContent>
 *         <DialogHeader><DialogTitle>Add a visit</DialogTitle></DialogHeader>
 *       </DialogContent>
 *     </Dialog>
 */
import { createContext, isValidElement, useContext } from "react";
import type { ReactElement, ReactNode } from "react";

import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import type { ModalSize } from "@/components/ui/Modal";

import { cx, flatten, mergeInto, textOf, useControllable } from "./cx";
import type { KitDivProps } from "./cx";

interface DialogState {
  open: boolean;
  setOpen: (open: boolean) => void;
}

const DialogContext = createContext<DialogState | null>(null);

function useDialog(part: string): DialogState {
  const ctx = useContext(DialogContext);
  if (!ctx) throw new Error(`${part} must sit inside a Dialog or a Sheet.`);
  return ctx;
}

export interface DialogProps {
  open?: boolean;
  defaultOpen?: boolean;
  onOpenChange?: (open: boolean) => void;
  children?: ReactNode;
}

export function Dialog({ open, defaultOpen = false, onOpenChange, children }: DialogProps): ReactElement {
  const [isOpen, setOpen] = useControllable<boolean>(open, defaultOpen, onOpenChange);
  return <DialogContext.Provider value={{ open: isOpen, setOpen }}>{children}</DialogContext.Provider>;
}

export interface DialogTriggerProps {
  /** Give the click to your own child, such as a `Button`, and draw no button of its own. */
  asChild?: boolean;
  children?: ReactNode;
}

export function DialogTrigger({ asChild, children }: DialogTriggerProps): ReactElement {
  const { open, setOpen } = useDialog("DialogTrigger");
  const props = { onClick: () => setOpen(true), "aria-haspopup": "dialog" as const, "aria-expanded": open };
  if (asChild && isValidElement(children)) return mergeInto(children, props);
  return (
    <Button variant="secondary" {...props}>
      {children}
    </Button>
  );
}

export interface DialogCloseProps {
  asChild?: boolean;
  children?: ReactNode;
}

export function DialogClose({ asChild, children }: DialogCloseProps): ReactElement {
  const { setOpen } = useDialog("DialogClose");
  if (asChild && isValidElement(children)) return mergeInto(children, { onClick: () => setOpen(false) });
  return (
    <Button variant="ghost" onClick={() => setOpen(false)}>
      {children}
    </Button>
  );
}

export interface DialogContentProps {
  /** The width. Default `md`. */
  size?: ModalSize;
  /** Draw the close button. On by default. */
  showClose?: boolean;
  className?: string;
  children?: ReactNode;
}

/** The name that a screen reader reads: the text of the first `DialogTitle` or `SheetTitle`. */
function nameOf(children: ReactNode): string {
  const title = flatten(children).find((el) => (el.type as { kitPart?: string }).kitPart === "title");
  return title ? textOf(title) : "";
}

interface BodyProps {
  size: ModalSize;
  placement: "center" | "end" | "sheet";
  showClose: boolean;
  className?: string;
  children?: ReactNode;
  part: string;
}

function Body({ size, placement, showClose, className, children, part }: BodyProps): ReactElement {
  const { open, setOpen } = useDialog(part);
  return (
    <Modal
      open={open}
      onClose={() => setOpen(false)}
      label={nameOf(children) || "Dialog"}
      size={size}
      placement={placement}
      showClose={false}
      className={placement === "end" ? cx("h-full", className) : className}
    >
      <div className="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
        {showClose ? (
          <div className="absolute right-2 top-2">
            <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close" onClick={() => setOpen(false)} />
          </div>
        ) : null}
        {children}
      </div>
    </Modal>
  );
}

export function DialogContent({ size = "md", showClose = true, className, children }: DialogContentProps): ReactElement {
  return (
    <Body part="DialogContent" size={size} placement="center" showClose={showClose} className={className}>
      {children}
    </Body>
  );
}

export function DialogHeader({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("flex flex-col gap-1.5 pr-8", className)} />;
}

export function DialogTitle({ className, ...rest }: KitDivProps): ReactElement {
  return <div role="heading" aria-level={2} {...rest} className={cx("text-base font-semibold text-foreground", className)} />;
}
(DialogTitle as unknown as { kitPart: string }).kitPart = "title";

export function DialogDescription({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("text-sm text-muted-foreground", className)} />;
}

export function DialogFooter({ className, ...rest }: KitDivProps): ReactElement {
  return <div {...rest} className={cx("flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end", className)} />;
}

/** A Sheet opens and closes as a Dialog does. */
export function Sheet(props: DialogProps): ReactElement {
  return <Dialog {...props} />;
}

export function SheetTrigger(props: DialogTriggerProps): ReactElement {
  return <DialogTrigger {...props} />;
}

export function SheetClose(props: DialogCloseProps): ReactElement {
  return <DialogClose {...props} />;
}

export interface SheetContentProps {
  /** The edge. `right` is a panel at the side, `bottom` is a panel from the foot. Default `right`. */
  side?: "right" | "bottom";
  showClose?: boolean;
  className?: string;
  children?: ReactNode;
}

export function SheetContent({ side = "right", showClose = true, className, children }: SheetContentProps): ReactElement {
  return (
    <Body
      part="SheetContent"
      size="md"
      placement={side === "bottom" ? "sheet" : "end"}
      showClose={showClose}
      className={className}
    >
      {children}
    </Body>
  );
}

export function SheetHeader(props: KitDivProps): ReactElement {
  return <DialogHeader {...props} />;
}

export function SheetTitle(props: KitDivProps): ReactElement {
  return <DialogTitle {...props} />;
}
(SheetTitle as unknown as { kitPart: string }).kitPart = "title";

export function SheetDescription(props: KitDivProps): ReactElement {
  return <DialogDescription {...props} />;
}

export function SheetFooter(props: KitDivProps): ReactElement {
  return <DialogFooter {...props} />;
}
