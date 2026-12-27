"use client";

import { useEffect, useState } from "react";
import { Check, Circle, X } from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import { Panel, Spinner, message } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { useRefresh } from "@/hooks/use-data";
import { api, type Run, type RunStep } from "@/lib/api";
import { plural, seconds } from "@/lib/format";
import { PIPELINE, STEP_NAMES, count } from "@/lib/runs";

/** A run while it happens: what is done, what is going on, what is still to come. */
export function Progress({ run }: { run: Run }) {
  const [stopping, setStopping] = useState(false);
  const refresh = useRefresh();
  async function stop() {
    setStopping(true);
    try {
      await api.cancelRun(run.id);
      await refresh("run", "runs");
    } catch (error) {
      toast.error(message(error));
      setStopping(false);
    }
  }
  const isAgent = run.steps.some((step) => step.name === "think");
  const coming = isAgent
    ? []
    : PIPELINE.filter((name) => !run.steps.some((step) => step.name === name));
  return (
    <Panel className="max-w-2xl" aria-label="Progress">
      <div className="flex items-center justify-between gap-4 border-b px-4 py-3">
        <p role="status">
          {run.state === "queued"
            ? "Waiting for the run before this one to finish."
            : "Usually takes less than two minutes. You can leave this page."}
        </p>
        <Button variant="outline" size="sm" className="shadow-none" onClick={stop} disabled={stopping}>
          {stopping ? "Stopping" : "Stop"}
        </Button>
      </div>
      <ol className="px-4 py-2">
        {run.steps.map((step, at) => (
          <li key={at} className="flex items-start gap-3 py-2">
            {!step.done ? (
              <Spinner className="mt-0.5" />
            ) : step.status === "error" ? (
              <X aria-label="Failed" className="mt-0.5 size-4 text-removed-ink" />
            ) : (
              <Check aria-label="Done" className="mt-0.5 size-4 text-shown-ink" />
            )}
            <span className={cn("flex-1", !step.done && "font-medium")}>
              {STEP_NAMES[step.name] ?? step.name}
              <Detail step={step} steps={run.steps} />
            </span>
            <span className="text-muted-foreground tabular-nums">
              {step.done ? seconds(step.duration_ms / 1000) : <Clock since={step.started_at} />}
            </span>
          </li>
        ))}
        {run.state === "running" &&
          coming.map((name) => (
            <li key={name} className="flex items-center gap-3 py-2 text-muted-foreground">
              <Circle aria-label="Not yet" className="size-4 text-missing" />
              {STEP_NAMES[name]}
            </li>
          ))}
      </ol>
    </Panel>
  );
}

/** What a step found, or how far it is. */
function Detail({ step, steps }: { step: RunStep; steps: RunStep[] }) {
  let text = "";
  let part: number | null = null;
  if (step.name === "guard" && count(step, "dropped_lines"))
    text = `Removed ${plural(count(step, "dropped_lines"), "line")} written to control an AI`;
  if (step.name === "extract" && step.done) text = plural(count(step, "skills"), "skill");
  if (step.name === "match") {
    const all = steps.reduce((sum, s) => sum + (s.name === "extract" ? count(s, "skills") : 0), 0);
    const checked = count(step, "checked");
    if (step.done) text = `${count(step, "covered")} shown, ${count(step, "gaps")} missing`;
    else if (all) {
      text = `${checked} of ${all}`;
      part = checked / all;
    }
  }
  if (!text) return null;
  return (
    <span className="mt-0.5 block font-normal text-muted-foreground">
      {text}
      {part !== null && (
        <span aria-hidden className="mt-1.5 block h-1 max-w-64 rounded-full bg-muted">
          <span
            className="block h-full rounded-full bg-brand transition-[width] duration-500"
            style={{ width: `${part * 100}%` }}
          />
        </span>
      )}
    </span>
  );
}

function Clock({ since }: { since: string }) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const timer = setInterval(tick, 1000);
    const first = setTimeout(tick, 0);
    return () => {
      clearInterval(timer);
      clearTimeout(first);
    };
  }, []);
  if (now === null) return null;
  return <>{seconds(Math.max(1, Math.floor((now - Date.parse(since)) / 1000)))}</>;
}
