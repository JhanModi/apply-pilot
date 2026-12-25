"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ChevronRight, Plus, X } from "lucide-react";
import { Comparison } from "@/components/playground/comparison";
import { Heading, Panel, Problem, Spinner, message } from "@/components/bits";
import { PostingInput } from "@/components/posting-input";
import { SetupSelect, orchestrator, setupName } from "@/components/setups";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { isActive, useRefresh, useRuns, useSetups } from "@/hooks/use-data";
import { api, type RunSummary } from "@/lib/api";
import { ago, gist, readPosting } from "@/lib/format";

/** Start a comparison, or look at one. */
export function Compare() {
  const group = useSearchParams().get("group");
  const { data: runs } = useRuns();
  if (group) {
    const ids = (runs ?? [])
      .filter((run) => run.group === group)
      .map((run) => run.id)
      .sort((a, b) => a - b);
    if (!runs) return <Skeleton className="h-64" />;
    return <Comparison ids={ids} />;
  }
  return (
    <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <Start />
      <Earlier runs={runs ?? []} />
    </div>
  );
}

const FIRST = ["default", "agent-2-coverage"];

function Start() {
  const router = useRouter();
  const refresh = useRefresh();
  const { data: setups, error } = useSetups();
  const [input, setInput] = useState("");
  const [picked, setPicked] = useState(FIRST);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const posting = readPosting(input);
  if (error) return <Problem>{message(error)}</Problem>;
  if (!setups) return <Skeleton className="h-64" />;

  async function start() {
    if (!posting || starting) return;
    setStarting(true);
    setProblem(null);
    try {
      const [run] = await api.compare(posting, picked);
      await refresh("runs");
      router.push(`/playground/?group=${run.group}`);
    } catch (e) {
      setProblem(message(e));
      setStarting(false);
    }
  }

  const free = setups.find((s) => !picked.includes(s.name) && !s.problem);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void start();
      }}
      className="space-y-7"
    >
      <PostingInput value={input} onChange={setInput} rows={6} grow={false} />
      <div>
        <Heading about="Each one gets the same posting and the same resume. They run one after the other, so expect up to two minutes for each.">
          Setups to compare
        </Heading>
        <div className="space-y-4">
          {picked.map((name, at) => {
            const setup = setups.find((s) => s.name === name);
            return (
              <div key={at}>
                <div className="flex items-center gap-2">
                  <label htmlFor={`setup-${at}`} className="sr-only">
                    Setup {at + 1}
                  </label>
                  <SetupSelect
                    id={`setup-${at}`}
                    setups={setups}
                    value={name}
                    taken={picked}
                    onChange={(next) => setPicked(picked.map((p, i) => (i === at ? next : p)))}
                  />
                  {picked.length > 2 && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove setup ${at + 1}`}
                      onClick={() => setPicked(picked.filter((_, i) => i !== at))}
                    >
                      <X />
                    </Button>
                  )}
                </div>
                {setup && (
                  <p className="mt-1.5 max-w-[68ch] text-muted-foreground">
                    <span className="text-foreground">
                      {orchestrator(setup.components.orchestrator)}.
                    </span>{" "}
                    {gist(setup.about)}
                  </p>
                )}
              </div>
            );
          })}
        </div>
        {picked.length < 3 && free && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="mt-3 -ml-2.5"
            onClick={() => setPicked([...picked, free.name])}
          >
            <Plus aria-hidden />
            Add a third
          </Button>
        )}
      </div>
      {problem && <Problem>{problem}</Problem>}
      <Button type="submit" disabled={!posting || starting}>
        {starting && <Spinner className="text-current" />}
        Run comparison
      </Button>
      {!setups.some((s) => s.components.orchestrator.startsWith("multi")) && (
        <p className="max-w-[68ch] border-t pt-5 text-muted-foreground">
          The multi-agent version isn&apos;t built yet. Once it has a file in configs/experiments,
          it appears in these lists by itself.
        </p>
      )}
    </form>
  );
}

function Earlier({ runs }: { runs: RunSummary[] }) {
  const groups = new Map<string, RunSummary[]>();
  for (const run of runs)
    if (run.kind === "comparison" && run.group)
      groups.set(run.group, [run, ...(groups.get(run.group) ?? [])]);
  if (!groups.size) return null;
  return (
    <section>
      <Heading>Earlier comparisons</Heading>
      <Panel className="divide-y">
        {[...groups.entries()].map(([group, members]) => (
          <Link
            key={group}
            href={`/playground/?group=${group}`}
            className="flex items-center gap-3 px-4 py-3 first:rounded-t-lg last:rounded-b-lg hover:bg-accent/60"
          >
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{members[0].title}</span>
              <span className="block truncate text-muted-foreground">
                {members.map((run) => setupName(run.setup)).join(" and ")}
              </span>
              <span className="text-muted-foreground">{ago(members[0].created_at)}</span>
            </span>
            {members.some(isActive) ? (
              <Spinner />
            ) : (
              <ChevronRight aria-hidden className="size-4 text-muted-foreground" />
            )}
          </Link>
        ))}
      </Panel>
    </section>
  );
}
