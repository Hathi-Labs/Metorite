import type { ReactNode } from "react";

/** The old styles reach only what is inside this box (`@scope (.legacy)` in
 *  `globals.css`). A page that draws with the shared parts drops it. OPC-5
 *  deletes this file. */
export function Legacy({ children }: { children: ReactNode }) {
  return <div className="legacy">{children}</div>;
}
