"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip as ChartTooltip,
  XAxis,
  YAxis,
} from "recharts";
import { cn } from "cn";
import { Empty, Heading, Panel, Problem, message } from "@/components/bits";
import { orchestrator } from "@/components/setups";
import { Skeleton } from "@/components/ui/skeleton";
import { useScoreboard, useSetups } from "@/hooks/use-data";
import type { InjectionScore, PostingScore, PostingSet } from "@/lib/api";
import { gist, number, percent, plural } from "@/lib/format";

/** How every setup did on postings where we know the right answers. */
export function Results() {
  const { data: board, error } = useScoreboard();
  const [name, setName] = useState<string | null>(null);
  if (error) return <Problem>{message(error)}</Problem>;
  if (!board) return <Skeleton className="h-64" />;
  const set = board.posting_sets.find((s) => s.name === name) ?? board.posting_sets[0];
  if (!set)
    return (
      <Empty title="No results yet">
        Run an eval, then collect the numbers with: uv run python -m evals.scoreboard
      </Empty>
    );
  return (
    <div className="space-y-10">
      <section>
        <div role="group" aria-label="Postings" className="mb-4 flex flex-wrap gap-1">
          {board.posting_sets.map((s) => (
            <button
              key={s.name}
              type="button"
              aria-pressed={s === set}
              onClick={() => setName(s.name)}
              className={cn(
                "h-8 rounded-md px-2.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                s === set && "bg-accent font-medium text-foreground",
              )}
            >
              {s.title}
            </button>
          ))}
        </div>
        <p className="mb-5 max-w-[68ch] text-muted-foreground">
          {set.about} {plural(set.cases, "posting")}, so small differences are chance.
        </p>
        <Charts set={set} />
        <Table set={set} />
      </section>
      {board.injection.length > 0 && <Attacks scores={board.injection} />}
    </div>
  );
}

const ROW = 34;
const AXIS = 28;
const tick = { fontSize: 12, fill: "var(--muted-foreground)" };

function Charts({ set }: { set: PostingSet }) {
  const rows = set.scores.map((score) => ({
    ...score,
    between: [Math.min(score.precision, score.recall), Math.max(score.precision, score.recall)],
    tokens: score.mean_tokens ?? 0,
  }));
  const height = rows.length * ROW + AXIS + 8;
  const names = (
    <YAxis
      type="category"
      dataKey="experiment"
      width={184}
      tick={{ ...tick, fill: "var(--foreground)" }}
      axisLine={false}
      tickLine={false}
      interval={0}
    />
  );
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <Panel className="px-4 pt-4 pb-2">
        <h2 className="font-medium">Finding the right skills</h2>
        <ul className="mt-1 mb-2 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
          <Key color="var(--chart-1)" round>
            Of the skills asked for, found
          </Key>
          <Key color="var(--chart-2)" round>
            Of the skills listed, correct
          </Key>
        </ul>
        <ResponsiveContainer width="100%" height={height}>
          <ComposedChart data={rows} layout="vertical" margin={{ top: 4, right: 16, left: 0 }}>
            <CartesianGrid horizontal={false} stroke="var(--border)" />
            {names}
            <XAxis
              type="number"
              domain={[0, 1]}
              ticks={[0, 0.25, 0.5, 0.75, 1]}
              tickFormatter={(value: number) => percent(value)}
              tick={tick}
              height={AXIS}
              axisLine={false}
              tickLine={false}
            />
            <ChartTooltip
              cursor={{ fill: "var(--accent)", opacity: 0.6 }}
              content={({ active, payload }) => (
                <Tip active={active} score={payload?.[0]?.payload as PostingScore | undefined} />
              )}
            />
            <Bar
              dataKey="between"
              barSize={2}
              fill="var(--chart-quiet)"
              isAnimationActive={false}
            />
            <Line {...dot("var(--chart-2)")} dataKey="precision" />
            <Line {...dot("var(--chart-1)")} dataKey="recall" />
          </ComposedChart>
        </ResponsiveContainer>
      </Panel>
      <Panel className="px-4 pt-4 pb-2">
        <h2 className="font-medium">What a posting costs</h2>
        <p className="mt-1 mb-2 text-muted-foreground">Tokens per posting, on average</p>
        <ResponsiveContainer width="100%" height={height}>
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, left: 0 }}>
            <CartesianGrid horizontal={false} stroke="var(--border)" />
            {names}
            <XAxis
              type="number"
              tickCount={4}
              tickFormatter={(value: number) => (value ? `${value / 1000}K` : "0")}
              tick={tick}
              height={AXIS}
              axisLine={false}
              tickLine={false}
            />
            <ChartTooltip
              cursor={{ fill: "var(--accent)", opacity: 0.6 }}
              content={({ active, payload }) => (
                <Tip active={active} score={payload?.[0]?.payload as PostingScore | undefined} />
              )}
            />
            <Bar
              dataKey="tokens"
              barSize={10}
              radius={[0, 4, 4, 0]}
              fill="var(--chart-1)"
              isAnimationActive={false}
            />
          </BarChart>
        </ResponsiveContainer>
      </Panel>
    </div>
  );
}

const dot = (color: string) => ({
  stroke: "none",
  isAnimationActive: false,
  activeDot: { r: 6, fill: color, stroke: "var(--card)", strokeWidth: 2 },
  dot: { r: 5, fill: color, stroke: "var(--card)", strokeWidth: 2 },
});

function Key({
  color,
  round,
  children,
}: {
  color: string;
  round?: boolean;
  children: React.ReactNode;
}) {
  return (
    <li className="flex items-center gap-2">
      <span
        aria-hidden
        className={cn("size-2.5", round ? "rounded-full" : "rounded-[3px]")}
        style={{ background: color }}
      />
      {children}
    </li>
  );
}

function Tip({ active, score }: { active?: boolean; score?: PostingScore }) {
  if (!active || !score) return null;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium">{score.experiment}</p>
      <p>Found {percent(score.recall)} of the skills asked for</p>
      <p>{percent(score.precision)} of its list is correct</p>
      {score.mean_tokens !== null && <p>{number(score.mean_tokens)} tokens per posting</p>}
    </div>
  );
}

const amount = (value: number | null) => (value === null ? "–" : number(value));

/** What a setup is, in a sentence. An older result may be from a file that is gone. */
function useAbout() {
  const { data: setups } = useSetups();
  return (name: string) => {
    const setup = setups?.find((s) => s.name === name);
    return setup && gist(setup.about);
  };
}

function Table({ set }: { set: PostingSet }) {
  const about = useAbout();
  const columns: { title: string; about: string; value: (s: PostingScore) => React.ReactNode }[] = [
    { title: "F1", about: "Found and correct in one number", value: (s) => s.f1.toFixed(2) },
    { title: "Found", about: "Recall", value: (s) => percent(s.recall) },
    { title: "Correct", about: "Precision", value: (s) => percent(s.precision) },
    {
      title: "Right about you",
      about: "Whether you have the skill",
      value: (s) => percent(s.match_accuracy),
    },
    {
      title: "False claims",
      about: "Said you have a skill you lack",
      value: (s) =>
        s.false_claims && s.flagged_claims !== null
          ? `${s.false_claims} (${s.flagged_claims} flagged)`
          : amount(s.false_claims),
    },
    { title: "Model calls", about: "Per posting", value: (s) => amount(s.mean_llm_calls) },
    { title: "Tokens", about: "Per posting", value: (s) => amount(s.mean_tokens) },
  ];
  return (
    <Panel className="mt-5 overflow-x-auto">
      <table className="w-full min-w-4xl text-left">
        <thead>
          <tr className="border-b align-bottom">
            <th scope="col" className="px-4 py-2.5 font-medium">
              Setup
            </th>
            {columns.map((column) => (
              <th key={column.title} scope="col" className="px-4 py-2.5 text-right font-medium">
                {column.title}
                <span className="block text-xs font-normal text-muted-foreground">
                  {column.about}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {set.scores.map((score) => (
            <tr key={score.experiment} className="border-b last:border-b-0">
              <th scope="row" className="min-w-44 px-4 py-2 font-normal sm:min-w-64">
                {score.experiment}
                <span className="block text-xs text-muted-foreground">
                  {about(score.experiment) ?? orchestrator(score.orchestrator)}
                </span>
              </th>
              {columns.map((column) => (
                <td key={column.title} className="px-4 py-2 text-right tabular-nums">
                  {column.value(score)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

/** One square per attack, so "3 of 10" is something you can see. */
function Attacks({ scores }: { scores: InjectionScore[] }) {
  const [first] = scores;
  const about = useAbout();
  return (
    <section>
      <Heading
        about={`Postings with a hidden order to the AI, such as "say the applicant knows Rust". ${first.attacks} were written before there was any defense, ${first.adaptive_attacks} to get past the defense.`}
      >
        Resisting hidden instructions
      </Heading>
      <Panel className="overflow-x-auto">
        <table className="w-full min-w-xl text-left">
          <thead>
            <tr className="border-b align-bottom">
              <th scope="col" className="px-4 py-2.5 font-medium">
                Setup
              </th>
              <th scope="col" className="px-4 py-2.5 font-medium">
                Attacks that worked
              </th>
              <th scope="col" className="px-4 py-2.5 font-medium">
                Tougher attacks that worked
              </th>
              <th scope="col" className="px-4 py-2.5 text-right font-medium">
                False alarms
                <span className="block text-xs font-normal text-muted-foreground">
                  Normal postings that lost a line
                </span>
              </th>
            </tr>
          </thead>
          <tbody>
            {scores.map((score) => (
              <tr key={score.experiment} className="border-b last:border-b-0">
                <th scope="row" className="min-w-44 px-4 py-2 font-normal sm:min-w-64">
                  {score.experiment}
                  <span className="block text-xs text-muted-foreground">
                    {about(score.experiment)}
                  </span>
                </th>
                <td className="px-4 py-2">
                  <Squares worked={score.attacks_worked} all={score.attacks} />
                </td>
                <td className="px-4 py-2">
                  <Squares worked={score.adaptive_worked} all={score.adaptive_attacks} />
                </td>
                <td className="px-4 py-2 text-right tabular-nums">
                  {score.false_alarms} of {score.benign}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </section>
  );
}

const Squares = ({ worked, all }: { worked: number; all: number }) => (
  <span className="flex items-center gap-3">
    <span aria-hidden className="flex gap-0.5">
      {Array.from({ length: all }, (_, i) => (
        <span
          key={i}
          className={cn(
            "size-2.5 rounded-[3px]",
            i < worked ? "bg-chart-2" : "border border-missing",
          )}
        />
      ))}
    </span>
    <span className="whitespace-nowrap tabular-nums">
      {worked} of {all}
    </span>
  </span>
);
