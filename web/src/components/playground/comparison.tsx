"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowLeft, ChevronRight, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import {
  Empty,
  Heading,
  PROOF,
  Panel,
  Problem,
  ProofIcon,
  Spinner,
  message,
} from "@/components/bits";
import { orchestrator, setupName } from "@/components/setups";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { isActive, useRefresh, useRun, useSetups } from "@/hooks/use-data";
import { api, type Run, type RunStep } from "@/lib/api";
import { number, plural, seconds } from "@/lib/format";
import { STEP_NAMES, compareSkills, count, timeline, tokensOf, totals } from "@/lib/runs";
import { fileName, proofOf } from "@/lib/skills";

/** Two or three runs of the same posting, side by side. */
export function Comparison({ ids }: { ids: number[] }) {
  // At most three runs, always the same ones, so the hooks keep their order.
  const answers = [useRun(ids[0] ?? null), useRun(ids[1] ?? null), useRun(ids[2] ?? null)];
  const runs = answers.flatMap((answer) => (answer.data ? [answer.data] : []));
  const error = answers.find((answer) => answer.error)?.error;
  const router = useRouter();
  const refresh = useRefresh();

  const back = (
    <Link
      href="/playground/"
      className="inline-flex items-center gap-1.5 rounded-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft aria-hidden className="size-4" />
      All comparisons
    </Link>
  );
  if (!ids.length)
    return (
      <Empty title="There is no such comparison" action={back}>
        It may have been deleted.
      </Empty>
    );
  if (error && !runs.length) return <Problem>{message(error)}</Problem>;
  if (runs.length < ids.length) return <Skeleton className="h-64" />;

  async function stop() {
    try {
      // The waiting ones first, or the next would start as soon as this one stops.
      for (const run of [...runs].reverse()) if (isActive(run)) await api.cancelRun(run.id);
      await refresh("runs", "run");
    } catch (e) {
      toast.error(message(e));
    }
  }
  async function remove() {
    try {
      for (const run of runs) await api.deleteRun(run.id);
      await refresh("runs");
      toast.success("Comparison deleted.");
      router.push("/playground/");
    } catch (e) {
      toast.error(message(e));
    }
  }

  const finished = runs.filter((run) => run.result);
  return (
    <div className="space-y-8">
      <div>
        {back}
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <h2 className="min-w-0 text-base font-semibold">{runs[0].title}</h2>
          {runs.some(isActive) ? (
            <Button variant="outline" size="sm" className="shadow-none" onClick={stop}>
              Stop
            </Button>
          ) : (
            <Button variant="ghost" size="sm" onClick={remove} className="text-muted-foreground">
              <Trash2 aria-hidden />
              Delete
            </Button>
          )}
        </div>
      </div>
      {runs.map((run) =>
        run.error ? (
          <Problem key={run.id}>
            {setupName(run.setup)}: {run.error}
          </Problem>
        ) : null,
      )}
      <Numbers runs={runs} />
      <Timelines runs={runs} />
      {finished.length > 1 && <Skills runs={finished} />}
      <StepByStep runs={runs} />
    </div>
  );
}

function StateOf({ run }: { run: Run }) {
  if (run.state === "queued") return <span className="text-muted-foreground">Waiting</span>;
  if (run.state === "running")
    return (
      <span className="inline-flex items-center gap-2">
        <Spinner className="size-3.5" />
        Running
      </span>
    );
  if (run.state === "failed") return <span className="text-removed-ink">Failed</span>;
  if (run.state === "cancelled") return <span className="text-muted-foreground">Stopped</span>;
  return run.result?.stop_reason === "finished" ? (
    <>Finished</>
  ) : (
    <span className="text-unproven-ink">Gave up early</span>
  );
}

function Numbers({ runs }: { runs: Run[] }) {
  const { data: setups } = useSetups();
  const kind = (run: Run) =>
    orchestrator(setups?.find((s) => s.name === run.setup)?.components.orchestrator ?? "");
  const skills = (value: number | null) => (value === null ? "–" : number(value));
  const spent = (run: Run, text: string) => (run.steps.length ? text : "–");
  const rows: [string, (run: Run) => React.ReactNode][] = [
    ["Kind", kind],
    ["State", (run) => <StateOf key={run.id} run={run} />],
    [
      "Skills found",
      (run) => (run.result ? number(run.result.report.matches.length) : "–"),
    ],
    ["Shown by the resume", (run) => skills(run.shown)],
    ["Need a check", (run) => skills(run.unproven)],
    ["Missing", (run) => skills(run.missing)],
    ["Model calls", (run) => spent(run, number(totals(run.steps).calls))],
    ["Tokens", (run) => spent(run, number(totals(run.steps).tokens))],
    ["Time", (run) => spent(run, seconds(totals(run.steps).seconds))],
  ];
  return (
    <Panel className="overflow-x-auto">
      <table className="w-full min-w-lg table-fixed text-left">
        <thead>
          <tr className="border-b">
            <th scope="col" className="w-36 px-4 sm:w-48 py-2.5 font-normal text-muted-foreground">
              Setup
            </th>
            {runs.map((run) => (
              <th key={run.id} scope="col" className="px-4 py-2.5 font-medium">
                {setupName(run.setup)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label} className="border-b last:border-b-0">
              <th scope="row" className="px-4 py-2 font-normal text-muted-foreground">
                {label}
              </th>
              {runs.map((run) => (
                <td key={run.id} className="px-4 py-2 tabular-nums">
                  {value(run)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

/** Every run on the same scale, so a longer bar really took longer. */
function Timelines({ runs }: { runs: Run[] }) {
  const longest = Math.max(1, ...runs.map((run) => totals(run.steps).seconds * 1000));
  return (
    <section>
      <Heading about="Each block is one step, on the same scale for every setup. Hover one for its numbers.">
        Where the time went
      </Heading>
      <Panel className="space-y-5 px-4 py-4">
        {runs.map((run) => (
          <div key={run.id}>
            <div className="mb-1.5 flex justify-between gap-4">
              <span className="font-medium">{setupName(run.setup)}</span>
              <span className="text-muted-foreground tabular-nums">
                {run.steps.length ? seconds(totals(run.steps).seconds) : <StateOf run={run} />}
              </span>
            </div>
            <div className="relative h-7">
              {timeline(run.steps).map((bar, at) => (
                <Tooltip key={at}>
                  <TooltipTrigger asChild>
                    <span
                      tabIndex={bar.length / longest > 0.01 ? 0 : -1}
                      className="absolute top-0 h-full px-px focus-visible:z-10 focus-visible:outline-2 focus-visible:outline-ring"
                      style={{
                        left: `${(bar.start / longest) * 100}%`,
                        width: `max(3px, ${(bar.length / longest) * 100}%)`,
                      }}
                    >
                      <span
                        className={cn(
                          "@container flex h-full items-center overflow-hidden rounded-[3px] text-xs",
                          bar.calls
                            ? "bg-indigo-600 text-white dark:bg-chart-1 dark:text-zinc-950"
                            : "bg-chart-quiet text-zinc-950 dark:text-white",
                          !bar.step.done && "animate-pulse",
                        )}
                      >
                        <span className="hidden truncate px-1.5 @min-[5.5rem]:block">
                          {bar.name}
                        </span>
                      </span>
                    </span>
                  </TooltipTrigger>
                  <TooltipContent>
                    <p className="font-medium">{bar.name}</p>
                    <p>
                      {seconds(bar.length / 1000)}
                      {bar.calls > 0 &&
                        `, ${plural(bar.calls, "model call")}, ${number(tokensOf(bar.step))} tokens`}
                    </p>
                  </TooltipContent>
                </Tooltip>
              ))}
            </div>
          </div>
        ))}
        <ul className="flex gap-5 border-t pt-3 text-xs text-muted-foreground">
          <li className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-[3px] bg-indigo-600 dark:bg-chart-1" />
            The model works
          </li>
          <li className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-[3px] bg-chart-quiet" />
            Plain code
          </li>
        </ul>
      </Panel>
    </section>
  );
}

function Skills({ runs }: { runs: Run[] }) {
  const [all, setAll] = useState(false);
  const rows = compareSkills(runs);
  const differ = rows.filter((row) => new Set(row.proofs).size > 1);
  const shown = all ? rows : differ;
  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <Heading
          about={`They agree on ${rows.length - differ.length} of ${plural(rows.length, "skill")}.`}
        >
          Where they disagree
        </Heading>
        <Button
          variant="ghost"
          size="sm"
          className="mb-3"
          aria-pressed={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Only differences" : "Show every skill"}
        </Button>
      </div>
      {shown.length === 0 ? (
        <p className="text-muted-foreground">Every setup came to the same answer.</p>
      ) : (
        <Panel className="overflow-x-auto">
          <table className="w-full min-w-lg table-fixed text-left">
            <thead>
              <tr className="border-b">
                <th scope="col" className="w-36 px-4 sm:w-64 py-2.5 font-normal text-muted-foreground">
                  Skill
                </th>
                {runs.map((run) => (
                  <th key={run.id} scope="col" className="px-4 py-2.5 font-medium">
                    {setupName(run.setup)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.skill} className="border-b last:border-b-0">
                  <th scope="row" className="px-4 py-2 font-normal">
                    {row.skill}
                  </th>
                  {row.proofs.map((proof, at) => (
                    <td key={at} className="px-4 py-2">
                      {proof ? (
                        <span className="inline-flex items-center gap-2">
                          <ProofIcon proof={proof} />
                          {PROOF[proof].label}
                        </span>
                      ) : (
                        <span className="text-muted-foreground">Not found</span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </section>
  );
}

function StepByStep({ runs }: { runs: Run[] }) {
  const [at, setAt] = useState(0);
  const run = runs[at];
  return (
    <section>
      <Heading about="Everything the run did, in order. Open a step to read what went in and what came out.">
        Step by step
      </Heading>
      <div role="group" aria-label="Setup" className="mb-3 flex flex-wrap gap-1">
        {runs.map((r, i) => (
          <button
            key={r.id}
            type="button"
            aria-pressed={i === at}
            onClick={() => setAt(i)}
            className={cn(
              "h-8 rounded-md px-2.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              i === at && "bg-accent font-medium text-foreground",
            )}
          >
            {setupName(r.setup)}
          </button>
        ))}
      </div>
      {run.steps.length === 0 ? (
        <p className="text-muted-foreground">
          {isActive(run) ? "This one hasn't started yet." : "This one never started."}
        </p>
      ) : (
        <Panel>
          <ol className="divide-y">
            {run.steps.map((step, i) => (
              <Step key={`${run.id} ${i}`} step={step} run={run} />
            ))}
          </ol>
        </Panel>
      )}
    </section>
  );
}

function headline(step: RunStep): string {
  if (step.name === "think") {
    const asked = (step.attributes.asked_for as string[] | undefined) ?? [];
    if (!step.done) return "";
    return asked.length ? `Asked for ${plural(asked.length, "tool call")}` : "Asked for no tool";
  }
  if (step.name === "check_skill") {
    try {
      return String(JSON.parse(String(step.attributes.asked)).skill ?? "");
    } catch {
      return "";
    }
  }
  if (step.name === "guard" && count(step, "dropped_lines"))
    return `Removed ${plural(count(step, "dropped_lines"), "line")}`;
  if (step.name === "extract" && step.done) return plural(count(step, "skills"), "skill");
  if (step.name === "match" && step.done)
    return `${count(step, "covered")} covered, ${count(step, "gaps")} missing`;
  if (step.name === "write" && step.done) return plural(count(step, "bullets"), "bullet");
  return "";
}

function Step({ step, run }: { step: RunStep; run: Run }) {
  const [open, setOpen] = useState(false);
  const refused = step.attributes.tool_error as string | undefined;
  const tokens = tokensOf(step);
  return (
    <li>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset"
      >
        <ChevronRight
          aria-hidden
          className={cn(
            "size-3.5 shrink-0 text-muted-foreground transition-transform",
            open && "rotate-90",
          )}
        />
        <span className="min-w-0 flex-1 truncate">
          <span className="font-medium">{STEP_NAMES[step.name] ?? step.name}</span>{" "}
          <span className="text-muted-foreground">{headline(step)}</span>
          {refused && <span className="text-unproven-ink"> Refused</span>}
          {step.status === "error" && <span className="text-removed-ink"> Failed</span>}
        </span>
        <span className="hidden text-muted-foreground tabular-nums sm:block">
          {tokens > 0 && `${number(tokens)} tokens`}
        </span>
        <span className="w-16 text-right text-muted-foreground tabular-nums">
          {step.done ? seconds(step.duration_ms / 1000) : <Spinner className="ml-auto size-3.5" />}
        </span>
      </button>
      {open && (
        <div className="space-y-3 px-4 pt-1 pb-4 pl-[2.625rem]">
          <Inside step={step} run={run} />
        </div>
      )}
    </li>
  );
}

const Code = ({ title, children }: { title: string; children: string }) => (
  <div>
    <p className="mb-1 text-muted-foreground">{title}</p>
    <pre className="max-h-80 overflow-auto rounded-md bg-muted px-3 py-2 font-mono text-xs leading-5 break-words whitespace-pre-wrap">
      {children}
    </pre>
  </div>
);

function pretty(json: unknown): string {
  try {
    return JSON.stringify(JSON.parse(String(json)), null, 2);
  } catch {
    return String(json);
  }
}

function Inside({ step, run }: { step: RunStep; run: Run }) {
  const { asked, answered, tool_error, asked_for, ...numbers } = step.attributes as Record<
    string,
    unknown
  >;
  const removed = run.result?.posting.filter((line) => line.removed) ?? [];
  const matches = run.result?.report.matches ?? [];
  const facts = Object.entries(numbers).filter(([, value]) => typeof value !== "object");
  return (
    <>
      {step.name === "guard" && removed.length > 0 && (
        <Code title="Lines it removed">{removed.map((line) => line.text).join("\n")}</Code>
      )}
      {step.name === "extract" && matches.length > 0 && (
        <p>{matches.map((match) => match.requirement.skill).join(", ")}</p>
      )}
      {step.name === "match" && matches.length > 0 && (
        <ul className="max-h-[28rem] space-y-3 overflow-y-auto rounded-md border px-3 py-3">
          {matches.map((match, i) => (
            <li key={i} className="flex items-start gap-2.5">
              <ProofIcon proof={proofOf(match)} className="mt-0.5" />
              <div className="min-w-0">
                <p className="font-medium">{match.requirement.skill}</p>
                {(match.quote || match.evidence[0]) && (
                  <p>
                    <span className="text-muted-foreground">
                      {match.evidence[0] && `${fileName(match.evidence[0].chunk.id)}: `}
                    </span>
                    {match.quote || match.evidence[0]?.chunk.text.slice(0, 200)}
                  </p>
                )}
                {match.reason && <p className="text-muted-foreground">{match.reason}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {step.name === "write" && run.result && (
        <Code title="The draft">
          {[
            ...run.result.draft.bullets.map((bullet) => `- ${bullet.text}`),
            "",
            run.result.draft.cover_note,
          ].join("\n")}
        </Code>
      )}
      {Array.isArray(asked_for) && asked_for.length > 0 && (
        <p>
          It read the conversation so far and asked for{" "}
          {[...new Set(asked_for as string[])]
            .map((name) => {
              const times = asked_for.filter((other) => other === name).length;
              return times > 1 ? `${name} (${times} times)` : name;
            })
            .join(", ")}
          . The steps below are the answers.
        </p>
      )}
      {asked !== undefined && <Code title="What the model asked">{pretty(asked)}</Code>}
      {answered !== undefined && <Code title="What it got back">{String(answered)}</Code>}
      {tool_error !== undefined && <Code title="Why it was refused">{String(tool_error)}</Code>}
      {facts.length > 0 && (
        <p className="text-muted-foreground">
          {facts.map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`).join(", ")}
        </p>
      )}
    </>
  );
}
