"use client";

import Link from "next/link";
import { Check, ChevronRight, Circle, FileText, Plus } from "lucide-react";
import { cn } from "cn";
import { Heading, PageHeader, Panel, Problem, Spinner, message } from "@/components/bits";
import { openRuns } from "@/components/shell";
import { STAGES, STAGE_ORDER, StageIcon } from "@/components/stages";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { isActive, useApplications, useProfile, useRuns, useStatus } from "@/hooks/use-data";
import type { Application, RunSummary } from "@/lib/api";
import { ago, plural } from "@/lib/format";
import { commonGaps } from "@/lib/skills";

export default function Overview() {
  const { data: applications, error } = useApplications();
  const { data: runs } = useRuns();
  const drafts = openRuns(runs);
  const loading = !error && (!applications || !runs);
  return (
    <>
      <PageHeader title="Overview">
        <Button asChild size="sm" className="lg:hidden">
          <Link href="/new/">
            <Plus aria-hidden />
            New application
          </Link>
        </Button>
      </PageHeader>
      {error && <Problem className="mb-6">{message(error)}</Problem>}
      {loading ? (
        <div className="space-y-4">
          <Skeleton className="h-28" />
          <Skeleton className="h-56" />
        </div>
      ) : (
        <div className="space-y-8">
          <GetStarted runs={runs ?? []} />
          {drafts.length > 0 && <Drafts drafts={drafts} />}
          {applications && applications.length > 0 && (
            <>
              <Stages applications={applications} />
              <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
                <Gaps applications={applications} />
                <Activity applications={applications} />
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}

/** The three things ApplyPilot needs. Gone once they are done. */
function GetStarted({ runs }: { runs: RunSummary[] }) {
  const { data: status } = useStatus();
  const { data: profile } = useProfile();
  if (!status || !profile) return null;
  const ownResume = profile.files.some((file) => file.used && !file.example);
  const steps = [
    {
      done: status.ready,
      title: "Get the model ready",
      about: status.ready ? "The model answers." : status.message,
      href: "/settings/",
      action: "See the model",
    },
    {
      done: ownResume,
      title: "Add your resume",
      about: ownResume
        ? "Drafts are based on your own resume."
        : "Until you do, drafts are about a made-up student.",
      href: "/settings/#resume",
      action: "Add a file",
    },
    {
      done: runs.some((run) => run.state === "done"),
      title: "Try your first posting",
      about: "Paste a link or the text of a job you like, or use one of the samples.",
      href: "/new/",
      action: "Start",
    },
  ];
  if (steps.every((step) => step.done)) return null;
  return (
    <section>
      <Heading>Get started</Heading>
      <Panel>
        <ol className="divide-y">
          {steps.map((step) => (
            <li key={step.title} className="flex items-center gap-3 px-4 py-3">
              {step.done ? (
                <Check className="size-4 shrink-0 text-shown-ink" aria-label="Done" />
              ) : (
                <Circle className="size-4 shrink-0 text-missing" aria-label="To do" />
              )}
              <div className="min-w-0 flex-1">
                <p className={cn("font-medium", step.done && "text-muted-foreground")}>
                  {step.title}
                </p>
                <p className="text-muted-foreground">{step.about}</p>
              </div>
              {!step.done && (
                <Button asChild variant="outline" size="sm" className="shadow-none">
                  <Link href={step.href}>{step.action}</Link>
                </Button>
              )}
            </li>
          ))}
        </ol>
      </Panel>
    </section>
  );
}

function Drafts({ drafts }: { drafts: RunSummary[] }) {
  return (
    <section>
      <Heading>Waiting for you</Heading>
      <Panel className="divide-y">
        {drafts.map((run) => (
          <Link
            key={run.id}
            href={`/run/?id=${run.id}`}
            className="flex items-center gap-3 px-4 py-3 first:rounded-t-lg last:rounded-b-lg hover:bg-accent/60"
          >
            {isActive(run) ? (
              <Spinner />
            ) : (
              <FileText aria-hidden className="size-4 shrink-0 text-muted-foreground" />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{run.title}</span>
              <span className="text-muted-foreground">
                {isActive(run)
                  ? run.state === "queued"
                    ? "Waiting for its turn"
                    : "Being drafted"
                  : draftState(run)}
              </span>
            </span>
            <span className="hidden text-muted-foreground sm:block">{ago(run.created_at)}</span>
            <ChevronRight aria-hidden className="size-4 text-muted-foreground" />
          </Link>
        ))}
      </Panel>
    </section>
  );
}

function draftState(run: RunSummary) {
  const all = (run.shown ?? 0) + (run.unproven ?? 0) + (run.missing ?? 0);
  const known = `You show ${run.shown} of ${plural(all, "skill")}`;
  return run.unproven ? `${known}, and ${run.unproven} need a check` : known;
}

function Stages({ applications }: { applications: Application[] }) {
  return (
    <section>
      <Heading>{plural(applications.length, "application")}</Heading>
      <Panel className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6">
        {STAGE_ORDER.map((stage) => {
          const count = applications.filter((a) => a.stage === stage).length;
          return (
            <Link
              key={stage}
              href={`/tracker/?stage=${stage}`}
              className="flex flex-col gap-1 rounded-lg px-4 py-3 hover:bg-accent/60"
            >
              <span className="flex items-center gap-2 text-muted-foreground">
                <StageIcon stage={stage} />
                {STAGES[stage].label}
              </span>
              <span
                className={cn(
                  "text-2xl font-semibold tabular-nums tracking-tight",
                  !count && "text-muted-foreground/60",
                )}
              >
                {count}
              </span>
            </Link>
          );
        })}
      </Panel>
    </section>
  );
}

/** What to learn, or to add to your resume, next. */
function Gaps({ applications }: { applications: Application[] }) {
  const postings = new Set(applications.map((a) => a.posting_source)).size;
  const gaps = commonGaps(applications).slice(0, 8);
  return (
    <section>
      <Heading about="From the postings you saved. Worth learning, or worth adding if you do have it.">
        Skills your resume doesn&apos;t show
      </Heading>
      <Panel className="px-4 py-3">
        {gaps.length ? (
          <ul className="space-y-2.5 py-1">
            {gaps.map(({ skill, count }) => (
              <li key={skill} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3">
                <span className="truncate" title={skill}>
                  {skill}
                </span>
                <span aria-hidden className="h-2">
                  <span
                    className="block h-full rounded-r-[4px] bg-brand"
                    style={{ width: `${(count / postings) * 100}%` }}
                  />
                </span>
                <span className="text-muted-foreground tabular-nums">
                  {count} of {postings}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="py-1 text-muted-foreground">
            Your resume shows every skill these postings ask for.
          </p>
        )}
      </Panel>
    </section>
  );
}

function Activity({ applications }: { applications: Application[] }) {
  const events = applications
    .flatMap((a) => a.history.map((change) => ({ ...change, application: a })))
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 8);
  return (
    <section>
      <Heading about="What you saved and moved, newest first.">Recent activity</Heading>
      <Panel className="divide-y">
        {events.map(({ stage, at, application }) => (
          <Link
            key={`${application.id} ${stage} ${at}`}
            href={`/tracker/?id=${application.id}`}
            className="flex items-center gap-3 px-4 py-2.5 first:rounded-t-lg last:rounded-b-lg hover:bg-accent/60"
          >
            <StageIcon stage={stage} />
            <span className="min-w-0 flex-1 truncate">
              <span className="text-muted-foreground">{STAGES[stage].label}: </span>
              {application.title || application.posting_source}
            </span>
            <span className="shrink-0 text-muted-foreground">{ago(at)}</span>
          </Link>
        ))}
      </Panel>
    </section>
  );
}
