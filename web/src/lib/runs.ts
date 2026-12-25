import type { Run, RunStep } from "@/lib/api";
import { type Proof, proofOf } from "@/lib/skills";

/** The pipeline's steps in your words. An agent's are its turns and its tool calls. */
export const STEP_NAMES: Record<string, string> = {
  fetch: "Open the posting",
  parse: "Read its text",
  guard: "Look for hidden instructions",
  extract: "Find the skills it asks for",
  match: "Check your resume for each skill",
  write: "Write the draft",
  think: "Decide what to do next",
  check_skill: "Check a skill",
  write_draft: "Hand in the draft",
  unknown_tool: "Ask for a tool that doesn't exist",
};

export const PIPELINE = ["fetch", "parse", "guard", "extract", "match", "write"];

export const count = (step: RunStep, name: string) => Number(step.attributes[name] ?? 0);

export const tokensOf = (step: RunStep) =>
  count(step, "input_tokens") + count(step, "output_tokens");

export type Totals = { seconds: number; tokens: number; calls: number };

export function totals(steps: RunStep[]): Totals {
  return {
    seconds: steps.reduce((sum, step) => sum + step.duration_ms, 0) / 1000,
    tokens: steps.reduce((sum, step) => sum + tokensOf(step), 0),
    calls: steps.reduce((sum, step) => sum + count(step, "llm_calls"), 0),
  };
}

export type Bar = { step: RunStep; name: string; start: number; length: number; calls: number };

/** The steps on a time line, in milliseconds. The many quick turns of an agent stay apart. */
export function timeline(steps: RunStep[]): Bar[] {
  let start = 0;
  return steps.map((step) => {
    const bar = {
      step,
      name: STEP_NAMES[step.name] ?? step.name,
      start,
      length: step.duration_ms,
      calls: count(step, "llm_calls"),
    };
    start += step.duration_ms;
    return bar;
  });
}

/** Where two or more finished runs disagree about a skill. */
export type SkillRow = { skill: string; proofs: (Proof | null)[] };

export function compareSkills(runs: Run[]): SkillRow[] {
  const rows = new Map<string, SkillRow>();
  runs.forEach((run, at) => {
    for (const match of run.result?.report.matches ?? []) {
      const { skill } = match.requirement;
      const key = skill.toLowerCase().replace(/[\s-]+/g, "").replace(/s$/, "");
      const row = rows.get(key) ?? { skill, proofs: runs.map(() => null) };
      row.proofs[at] ??= proofOf(match);
      rows.set(key, row);
    }
  });
  return [...rows.values()];
}
