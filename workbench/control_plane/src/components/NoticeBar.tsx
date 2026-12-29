/** The one-line notice above a page. The account state and the credits use it. */

import Link from "next/link";

import Icon from "@/components/Icon";

export default function NoticeBar({
  tone,
  text,
  cta,
  children,
}: {
  tone: "info" | "warn";
  text: string;
  cta: { label: string; href: string } | null;
  /** A control after the text, in place of a link. */
  children?: React.ReactNode;
}) {
  const warn = tone === "warn";
  return (
    <div
      role="status"
      className={`flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-2 text-sm ${
        warn
          ? "border-destructive/20 bg-destructive/5 text-destructive"
          : "border-border bg-secondary text-muted-foreground"
      }`}
    >
      <Icon
        name={warn ? "AlertTriangle" : "Info"}
        size={15}
        className="shrink-0"
      />
      <span className="min-w-0">{text}</span>
      {cta && (
        <Link
          href={cta.href}
          className="shrink-0 font-medium underline underline-offset-2 hover:opacity-80"
        >
          {cta.label}
        </Link>
      )}
      {children}
    </div>
  );
}
