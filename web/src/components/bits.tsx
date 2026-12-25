"use client";

import { AlertCircle, Check, CircleDashed, CircleHelp, Loader2 } from "lucide-react";
import { cn } from "cn";
import type { Proof } from "@/lib/skills";

/** The title of a page, what it is for, and its main action. */
export function PageHeader({
  title,
  about,
  children,
}: {
  title: React.ReactNode;
  about?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex items-start justify-between gap-x-4">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {about && <p className="mt-1 max-w-[68ch] text-muted-foreground">{about}</p>}
      </div>
      {children && <div className="flex shrink-0 items-center gap-2">{children}</div>}
    </header>
  );
}

export function Panel({ className, ...props }: React.ComponentProps<"section">) {
  return <section className={cn("rounded-lg border bg-card", className)} {...props} />;
}

/** The heading of a section on a page. */
export function Heading({
  children,
  about,
  className,
}: {
  children: React.ReactNode;
  about?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-3", className)}>
      <h2 className="font-medium">{children}</h2>
      {about && <p className="mt-0.5 max-w-[68ch] text-muted-foreground">{about}</p>}
    </div>
  );
}

export const PROOF: Record<
  Proof,
  { icon: typeof Check; label: string; mark: string; text: string; wash: string }
> = {
  shown: {
    icon: Check,
    label: "Shown",
    mark: "mark-shown",
    text: "text-shown-ink",
    wash: "bg-shown-wash",
  },
  unproven: {
    icon: CircleHelp,
    label: "Check it",
    mark: "mark-unproven",
    text: "text-unproven-ink",
    wash: "bg-unproven-wash",
  },
  missing: {
    icon: CircleDashed,
    label: "Missing",
    mark: "mark-missing",
    text: "text-missing-ink",
    wash: "bg-missing-wash",
  },
};

export function ProofIcon({ proof, className }: { proof: Proof; className?: string }) {
  const { icon: Icon, text } = PROOF[proof];
  return <Icon aria-hidden className={cn("size-4 shrink-0", text, className)} />;
}

export function Problem({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex items-start gap-2.5 rounded-lg border bg-removed-wash px-3.5 py-3 text-removed-ink",
        className,
      )}
    >
      <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 break-words">{children}</div>
    </div>
  );
}

export const Spinner = ({ className }: { className?: string }) => (
  <Loader2 aria-hidden className={cn("size-4 shrink-0 animate-spin text-brand", className)} />
);

/** Nothing here yet: what will be, and how to get there. */
export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-dashed px-6 py-10">
      <h2 className="font-medium">{title}</h2>
      <p className="mt-1 max-w-[60ch] text-muted-foreground">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export const message = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong.";
