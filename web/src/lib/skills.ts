import type { PostingLine, RunResult, SkillMatch } from "@/lib/api";

/**
 * What your resume says about a skill:
 * - `shown`: it names the skill
 * - `unproven`: a line in it suggests the skill, without naming it, so you decide
 * - `missing`: nothing in it shows the skill
 */
export type Proof = "shown" | "unproven" | "missing";

export function proofOf(match: SkillMatch): Proof {
  if (!match.covered) return "missing";
  return match.indirect_quote ? "unproven" : "shown";
}

/** Finds a skill's name as whole words: "Java" is not in "JavaScript", "C" is not in "C++". */
export function skillPattern(skill: string): RegExp {
  const words = skill.trim().split(/[\s-]+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return new RegExp(`(?<![\\w+#])${words.join("[\\s-]*")}s?(?![\\w+#])`, "i");
}

export type Piece = { text: string; skill?: number };
export type MarkedLine = {
  pieces: Piece[];
  removed: boolean;
  /** Skills this line asks for in other words, to note next to it. */
  notes: number[];
};

/**
 * The posting with every skill marked where it is asked for. `skill` and `notes` are
 * positions in `matches`.
 */
export function markPosting(lines: PostingLine[], matches: SkillMatch[]): MarkedLine[] {
  const skillsOfLine = new Map<number, number[]>();
  matches.forEach((match, skill) => {
    const quote = match.requirement.quote?.trim();
    if (!quote) return;
    const at = lines.findIndex((line) => !line.removed && line.text.trim() === quote);
    if (at >= 0) skillsOfLine.set(at, [...(skillsOfLine.get(at) ?? []), skill]);
  });
  return lines.map((line, at) => {
    const found: { start: number; end: number; skill: number }[] = [];
    const notes: number[] = [];
    // Longest first, so "machine learning" is marked before "learning" can claim half of it.
    const skills = [...(skillsOfLine.get(at) ?? [])].sort(
      (a, b) => matches[b].requirement.skill.length - matches[a].requirement.skill.length,
    );
    for (const skill of skills) {
      const hit = skillPattern(matches[skill].requirement.skill).exec(line.text);
      const free =
        hit && found.every((f) => hit.index + hit[0].length <= f.start || hit.index >= f.end);
      if (free) found.push({ start: hit.index, end: hit.index + hit[0].length, skill });
      else notes.push(skill);
    }
    found.sort((a, b) => a.start - b.start);
    const pieces: Piece[] = [];
    let end = 0;
    for (const mark of found) {
      if (mark.start > end) pieces.push({ text: line.text.slice(end, mark.start) });
      pieces.push({ text: line.text.slice(mark.start, mark.end), skill: mark.skill });
      end = mark.end;
    }
    if (end < line.text.length) pieces.push({ text: line.text.slice(end) });
    return { pieces, removed: line.removed, notes: notes.sort((a, b) => a - b) };
  });
}

/** The words of a quote inside the text it came from, whatever the line breaks. */
export function findQuote(text: string, quote: string | null): [number, number] | null {
  const words = (quote ?? "").split(/\.{3}|…/)[0].split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const pattern = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
  const hit = new RegExp(pattern, "i").exec(text);
  return hit ? [hit.index, hit.index + hit[0].length] : null;
}

/** The profile excerpt a bullet was written from. */
export function sourceOf(result: RunResult, chunkId: string | null) {
  if (!chunkId) return null;
  for (const match of result.report.matches)
    for (const evidence of match.evidence)
      if (evidence.chunk.id === chunkId) return evidence.chunk;
  return null;
}

export const fileName = (path: string) => path.split(/[\\/]/).pop() ?? path;

/** What the draft claims without proof, among the skills the check found doubtful. */
export const mentions = (text: string, skills: string[]) =>
  skills.filter((skill) => skillPattern(skill).test(text));

/** Skills saved applications asked for that your resume didn't show, most wanted first. */
export function commonGaps(applications: { posting_source: string; gaps: string[] }[]) {
  const wanted = new Map<string, { skill: string; postings: Set<string> }>();
  for (const { posting_source, gaps } of applications)
    for (const skill of gaps) {
      const key = skill.toLowerCase().replace(/s$/, "");
      const entry = wanted.get(key) ?? { skill, postings: new Set<string>() };
      entry.postings.add(posting_source);
      wanted.set(key, entry);
    }
  return [...wanted.values()]
    .map(({ skill, postings }) => ({ skill, count: postings.size }))
    .sort((a, b) => b.count - a.count || a.skill.localeCompare(b.skill));
}
