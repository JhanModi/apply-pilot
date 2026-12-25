"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Copy, ExternalLink, Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import { Empty, PageHeader, Panel, Problem, message } from "@/components/bits";
import { asText, copy } from "@/components/run/draft-review";
import { STAGES, STAGE_ORDER, StageIcon, StageMenu } from "@/components/stages";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useApplications, useRefresh } from "@/hooks/use-data";
import { api, type Application, type Stage } from "@/lib/api";
import { day, number, plural, sourceLabel, webLink } from "@/lib/format";

export default function TrackerPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64" />}>
      <Tracker />
    </Suspense>
  );
}

function Tracker() {
  const params = useSearchParams();
  const router = useRouter();
  const { data: applications, error } = useApplications();
  const [words, setWords] = useState("");
  const stage = STAGE_ORDER.find((s) => s === params.get("stage")) ?? null;
  const open = applications?.find((a) => String(a.id) === params.get("id")) ?? null;
  const here = (next: { stage?: Stage | null; id?: number | null }) => {
    const query = new URLSearchParams();
    const nextStage = next.stage === undefined ? stage : next.stage;
    if (nextStage) query.set("stage", nextStage);
    if (next.id) query.set("id", String(next.id));
    return `/tracker/${query.size ? `?${query}` : ""}`;
  };

  const found = (applications ?? []).filter((a) =>
    [a.title, a.posting_source, ...a.skills].join(" ").toLowerCase().includes(words.trim().toLowerCase()),
  );
  const shownStages = STAGE_ORDER.filter(
    (s) => (!stage || s === stage) && found.some((a) => a.stage === s),
  );
  return (
    <>
      <PageHeader
        title="Tracker"
        about="Applications you approved. ApplyPilot never applies for you, so move each one along as you hear back."
      />
      {error && <Problem className="mb-6">{message(error)}</Problem>}
      {!applications && !error && <Skeleton className="h-64" />}
      {applications?.length === 0 && (
        <Empty
          title="No applications yet"
          action={
            <Button asChild size="sm">
              <Link href="/new/">New application</Link>
            </Button>
          }
        >
          Analyze a posting, check the draft, and save it. It shows up here, with its bullets and
          cover note, ready to copy.
        </Empty>
      )}
      {applications && applications.length > 0 && (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div role="group" aria-label="Stage" className="flex flex-wrap gap-1">
              {[null, ...STAGE_ORDER].map((s) => {
                const count = s ? found.filter((a) => a.stage === s).length : found.length;
                if (s && !count && s !== stage) return null;
                return (
                  <button
                    key={s ?? "all"}
                    type="button"
                    aria-pressed={s === stage}
                    onClick={() => router.replace(here({ stage: s }), { scroll: false })}
                    className={cn(
                      "h-8 rounded-md px-2.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                      s === stage && "bg-accent font-medium text-foreground",
                    )}
                  >
                    {s ? STAGES[s].label : "All"}{" "}
                    <span className="font-normal text-muted-foreground tabular-nums">{count}</span>
                  </button>
                );
              })}
            </div>
            <div className="relative w-full sm:w-64">
              <Search
                aria-hidden
                className="absolute top-2 left-2.5 size-4 text-muted-foreground"
              />
              <Input
                type="search"
                value={words}
                onChange={(event) => setWords(event.target.value)}
                placeholder="Job, company or skill"
                aria-label="Find an application"
                className="h-8 bg-card pl-8 shadow-none"
              />
            </div>
          </div>
          {shownStages.length === 0 && (
            <p className="py-8 text-muted-foreground">
              {words ? `Nothing matches "${words}".` : "Nothing at this stage."}
            </p>
          )}
          <div className="space-y-6">
            {shownStages.map((s) => (
              <section key={s}>
                <h2 className="mb-2 flex items-center gap-2 font-medium">
                  <StageIcon stage={s} />
                  {STAGES[s].label}
                </h2>
                <Panel className="divide-y">
                  {found
                    .filter((a) => a.stage === s)
                    .map((a) => (
                      <Row key={a.id} application={a} href={here({ id: a.id })} />
                    ))}
                </Panel>
              </section>
            ))}
          </div>
        </>
      )}
      <Sheet
        open={open !== null}
        onOpenChange={(isOpen) => !isOpen && router.replace(here({ id: null }), { scroll: false })}
      >
        <SheetContent className="w-full gap-0 overflow-y-auto sm:max-w-xl">
          {open && (
            <Details
              application={open}
              onDeleted={() => router.replace(here({ id: null }), { scroll: false })}
            />
          )}
        </SheetContent>
      </Sheet>
    </>
  );
}

function Row({ application: a, href }: { application: Application; href: string }) {
  return (
    <div className="relative flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 first:rounded-t-lg last:rounded-b-lg hover:bg-accent/60">
      <div className="min-w-0 flex-1 basis-60">
        <Link
          href={href}
          scroll={false}
          className="block truncate font-medium after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-ring"
        >
          {a.title || a.posting_source}
        </Link>
        <p className="truncate text-muted-foreground">
          {sourceLabel(a.posting_source)}, {number(a.gaps.length)} of{" "}
          {plural(a.skills.length, "skill")} missing
        </p>
      </div>
      <span className="text-muted-foreground">{day(a.history[a.history.length - 1].at)}</span>
      <div className="relative z-10">
        <StageMenu application={a} />
      </div>
    </div>
  );
}

function Details({ application: a, onDeleted }: { application: Application; onDeleted: () => void }) {
  const refresh = useRefresh();
  const link = webLink(a.posting_source);
  async function remove() {
    try {
      await api.deleteApplication(a.id);
      onDeleted();
      await refresh("applications", "runs", "run");
      toast.success("Application deleted.");
    } catch (error) {
      toast.error(message(error));
    }
  }
  return (
    <>
      <SheetHeader className="border-b p-5 pr-12">
        <SheetTitle className="text-base leading-snug text-balance">
          {a.title || a.posting_source}
        </SheetTitle>
        <SheetDescription asChild>
          <div>
            {link ? (
              <a
                href={link}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1 text-brand-ink hover:underline"
              >
                {sourceLabel(link)}
                <ExternalLink aria-hidden className="size-3.5" />
              </a>
            ) : (
              sourceLabel(a.posting_source)
            )}
          </div>
        </SheetDescription>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <StageMenu application={a} />
          <Button
            variant="outline"
            size="sm"
            className="shadow-none"
            onClick={() => copy(asText(a.draft))}
          >
            <Copy aria-hidden />
            Copy the draft
          </Button>
        </div>
      </SheetHeader>
      <div className="space-y-6 p-5">
        {a.draft.bullets.length > 0 && (
          <section>
            <h3 className="mb-2 font-medium">Resume bullets</h3>
            <ul className="list-disc space-y-2 pl-5 leading-6 marker:text-muted-foreground">
              {a.draft.bullets.map((bullet, i) => (
                <li key={i}>{bullet.text}</li>
              ))}
            </ul>
          </section>
        )}
        {a.draft.cover_note && (
          <section>
            <h3 className="mb-2 font-medium">Cover note</h3>
            <p className="leading-6 whitespace-pre-line">{a.draft.cover_note}</p>
          </section>
        )}
        {a.gaps.length > 0 && (
          <section>
            <h3 className="mb-1 font-medium">Be ready to talk about</h3>
            <p className="text-muted-foreground">
              Your resume didn&apos;t show these, so an interviewer may ask: {a.gaps.join(", ")}.
            </p>
          </section>
        )}
        <section>
          <h3 className="mb-2 font-medium">History</h3>
          <ol className="space-y-2">
            {[...a.history].reverse().map((change) => (
              <li key={change.at} className="flex items-center gap-2.5">
                <StageIcon stage={change.stage} />
                <span className="flex-1">{STAGES[change.stage].label}</span>
                <span className="text-muted-foreground">{day(change.at)}</span>
              </li>
            ))}
          </ol>
        </section>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="ghost" size="sm" className="-ml-2.5 text-destructive">
              <Trash2 aria-hidden />
              Delete application
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Delete this application?</AlertDialogTitle>
              <AlertDialogDescription>
                Its bullets, cover note and history are deleted from this computer. This can&apos;t
                be undone.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep it</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={remove}>
                Delete application
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
    </>
  );
}
