"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight, ShieldAlert } from "lucide-react";
import { cn } from "cn";
import { PROOF, Panel, Problem, ProofIcon } from "@/components/bits";
import { Button } from "@/components/ui/button";
import type { Run, RunResult, SkillMatch } from "@/lib/api";
import { plural } from "@/lib/format";
import { fileName, findQuote, markPosting, proofOf, type Proof } from "@/lib/skills";

const GROUPS: { proof: Proof; title: string; about: string }[] = [
  {
    proof: "unproven",
    title: "Check these",
    about: "Your resume suggests them but never names them.",
  },
  { proof: "missing", title: "Missing", about: "Your resume doesn't show them." },
  { proof: "shown", title: "Shown", about: "Your resume names them." },
];

/** The posting with every skill marked, next to what your resume says about each. */
export function Analysis({
  run,
  result,
  onDraft,
}: {
  run: Run;
  result: RunResult;
  onDraft: () => void;
}) {
  const { matches } = result.report;
  const lines = useMemo(() => markPosting(result.posting, matches), [result.posting, matches]);
  const [selected, setSelected] = useState<number | null>(null);
  const posting = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);

  function select(skill: number, from: "list" | "posting") {
    setSelected(skill === selected && from === "list" ? null : skill);
    const other = from === "list" ? posting : list;
    // After React has opened the row, so its new height counts.
    requestAnimationFrame(() =>
      other.current
        ?.querySelector(`[data-skill="${skill}"]`)
        ?.scrollIntoView({ block: "center", behavior: "smooth" }),
    );
  }

  const number = (proof: Proof) => matches.filter((m) => proofOf(m) === proof).length;
  const removed = result.posting.filter((line) => line.removed).length;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-base">
          {matches.length === 0 ? (
            "No skills were found. Is this really a single job posting?"
          ) : (
            <>
              Your resume shows{" "}
              <strong className="font-semibold">
                {number("shown")} of {plural(matches.length, "skill")}
              </strong>
              {number("unproven") > 0 && <>, {number("unproven")} need a check</>}
              {number("missing") > 0 && <>, {number("missing")} are missing</>}.
            </>
          )}
        </p>
        <Button size="sm" onClick={onDraft}>
          {run.application_id ? "See the draft" : "Review the draft"}
          <ChevronRight aria-hidden />
        </Button>
      </div>
      {result.stop_reason !== "finished" && <Problem>{result.warnings[0]}</Problem>}
      {removed > 0 && (
        <div className="flex items-start gap-2.5 rounded-lg border bg-removed-wash px-3.5 py-3 text-removed-ink">
          <ShieldAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          <p>
            {plural(removed, "line")} in this posting looked like orders to an AI, so ApplyPilot
            left {removed === 1 ? "it" : "them"} out. {removed === 1 ? "It is" : "They are"} crossed
            out below. If that is a normal part of the job ad, read it yourself.
          </p>
        </div>
      )}
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <Panel
          ref={list}
          aria-label="Skills"
          className="overflow-y-auto lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)]"
        >
          {GROUPS.map(({ proof, title, about }) => {
            const rows = matches.map((m, i) => [m, i] as const).filter(([m]) => proofOf(m) === proof);
            if (!rows.length) return null;
            return (
              <div key={proof} className="border-b py-2 last:border-b-0">
                <div className="px-3.5 pt-1 pb-1.5">
                  <h2 className="font-medium">
                    {title} <span className="font-normal text-muted-foreground">{rows.length}</span>
                  </h2>
                  <p className="text-xs text-muted-foreground">{about}</p>
                </div>
                <ul className="px-1.5">
                  {rows.map(([match, i]) => (
                    <SkillRow
                      key={i}
                      at={i}
                      match={match}
                      open={selected === i}
                      onSelect={() => select(i, "list")}
                    />
                  ))}
                </ul>
              </div>
            );
          })}
        </Panel>
        <Panel ref={posting} aria-label="Posting" className="px-5 py-5 sm:px-7 sm:py-6">
          <div className="max-w-[74ch] text-[0.9375rem] leading-7">
            {lines.map((line, at) => {
              const text = line.pieces.map((piece) => piece.text).join("");
              if (!text.trim()) return <div key={at} className="h-3" />;
              if (line.removed)
                return (
                  <p key={at} className="rounded-sm bg-removed-wash px-2 text-removed-ink">
                    <span className="sr-only">Left out: </span>
                    <s>{text}</s>
                  </p>
                );
              const bullet = /^\s*[-*•]\s+/.exec(text);
              return (
                <p key={at} className={cn(bullet && "relative pl-5")}>
                  {bullet && (
                    <span
                      aria-hidden
                      className="absolute top-[0.8rem] left-1.5 size-1 rounded-full bg-muted-foreground"
                    />
                  )}
                  {line.pieces.map((piece, i) => {
                    const shown =
                      i === 0 && bullet ? piece.text.replace(/^\s*[-*•]\s+/, "") : piece.text;
                    return piece.skill === undefined ? (
                      <span key={i}>{shown}</span>
                    ) : (
                      <Mark
                        key={i}
                        at={piece.skill}
                        match={matches[piece.skill]}
                        selected={selected === piece.skill}
                        onSelect={() => select(piece.skill as number, "posting")}
                      >
                        {shown}
                      </Mark>
                    );
                  })}
                  {line.notes.map((skill) => (
                    <span key={skill} className="ml-1.5 inline-block text-xs leading-5">
                      <Mark
                        at={skill}
                        match={matches[skill]}
                        selected={selected === skill}
                        onSelect={() => select(skill, "posting")}
                      >
                        {matches[skill].requirement.skill}
                      </Mark>
                    </span>
                  ))}
                </p>
              );
            })}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function Mark({
  at,
  match,
  selected,
  onSelect,
  children,
}: {
  at: number;
  match: SkillMatch;
  selected: boolean;
  onSelect: () => void;
  children: React.ReactNode;
}) {
  const { mark, label } = PROOF[proofOf(match)];
  return (
    <button
      type="button"
      data-skill={at}
      onClick={onSelect}
      aria-pressed={selected}
      title={`${match.requirement.skill}: ${label.toLowerCase()}`}
      className={cn(
        "mark-skill inline text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        mark,
        selected && "ring-2 ring-brand",
      )}
    >
      {children}
    </button>
  );
}

function SkillRow({
  at,
  match,
  open,
  onSelect,
}: {
  at: number;
  match: SkillMatch;
  open: boolean;
  onSelect: () => void;
}) {
  const proof = proofOf(match);
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (open) row.current?.scrollIntoView({ block: "nearest" });
  }, [open]);
  return (
    <li ref={row} data-skill={at} className={cn("rounded-md", open && "bg-accent/70")}>
      <button
        type="button"
        aria-expanded={open}
        onClick={onSelect}
        className="flex min-h-8 w-full items-center gap-2.5 rounded-md px-2 py-1 text-left hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        <ProofIcon proof={proof} />
        <span className="min-w-0 flex-1 break-words">{match.requirement.skill}</span>
        <ChevronRight
          aria-hidden
          className={cn(
            "size-3.5 shrink-0 text-muted-foreground transition-transform",
            open && "rotate-90",
          )}
        />
      </button>
      {open && <Evidence match={match} proof={proof} />}
    </li>
  );
}

/** The line in the posting, and the line in your resume that answers it. */
function Evidence({ match, proof }: { match: SkillMatch; proof: Proof }) {
  const { quote, skill } = match.requirement;
  const [evidence] = match.evidence;
  const words = match.indirect_quote ?? match.quote;
  return (
    <div className="space-y-3 px-2 pt-1 pb-3 pl-[2.125rem] text-[0.8125rem] leading-5">
      {quote && (
        <div>
          <p className="text-muted-foreground">The posting asks</p>
          <p className="break-words">{quote.replace(/^[-*•]\s+/, "")}</p>
        </div>
      )}
      {proof === "missing" ? (
        <p>
          {match.checked
            ? `Nothing in your resume shows ${skill}. If you do have it, add it to your resume.`
            : "This one could not be checked, so it counts as missing."}
        </p>
      ) : (
        <div>
          <p className="text-muted-foreground">
            {proof === "unproven" ? "The closest line in " : "From "}
            {evidence ? fileName(evidence.chunk.source) : "your resume"}
          </p>
          <p className="break-words">
            <Highlighted text={evidence?.chunk.text ?? ""} words={words} proof={proof} />
          </p>
          {proof === "unproven" && (
            <p className="mt-2 text-unproven-ink">
              It never says {skill}. Keep it in your draft only if it is true.
            </p>
          )}
        </div>
      )}
      {match.reason && match.checked && (
        <div>
          <p className="text-muted-foreground">Why the model decided this</p>
          <p className="break-words">{match.reason}</p>
        </div>
      )}
    </div>
  );
}

const AROUND = 60; // characters of context on each side of the quote

function Highlighted({ text, words, proof }: { text: string; words: string | null; proof: Proof }) {
  const place = findQuote(text, words);
  if (!place) return <>{words || (text.length > 240 ? `${text.slice(0, 240)}…` : text)}</>;
  const [start, end] = place;
  const from = Math.max(0, start - AROUND);
  const to = Math.min(text.length, end + AROUND);
  return (
    <>
      <span className="text-muted-foreground">
        {from > 0 && "…"}
        {text.slice(from, start)}
      </span>
      <span className={cn("mark-skill", PROOF[proof].mark)}>{text.slice(start, end)}</span>
      <span className="text-muted-foreground">
        {text.slice(end, to)}
        {to < text.length && "…"}
      </span>
    </>
  );
}
