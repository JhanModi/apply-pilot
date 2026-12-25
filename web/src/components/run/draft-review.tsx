"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronRight, Copy, Plus, RotateCcw, TriangleAlert, X } from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import { Heading, Panel, Problem, Spinner, message } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useRefresh } from "@/hooks/use-data";
import { api, type Draft, type Run, type RunResult } from "@/lib/api";
import { plural } from "@/lib/format";
import { fileName, mentions, proofOf, sourceOf } from "@/lib/skills";

type Edits = { title: string; draft: Draft };
const place = (id: number) => `applypilot:draft:${id}`;
export const forgetEdits = (id: number) => localStorage.removeItem(place(id));

/** What you had typed before you left the page, or the draft as it was written. */
function firstEdits(run: Run, result: RunResult): Edits {
  const fresh = { title: run.title, draft: result.draft };
  if (run.application_id) return fresh;
  try {
    const kept = JSON.parse(localStorage.getItem(place(run.id)) ?? "null") as Edits | null;
    return kept && Array.isArray(kept.draft?.bullets) ? kept : fresh;
  } catch {
    return fresh;
  }
}

export const asText = (draft: Draft) =>
  [...draft.bullets.map((b) => `- ${b.text}`), "", draft.cover_note].join("\n").trim();

export async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Copied.");
  } catch {
    toast.error("Your browser didn't allow copying.");
  }
}

/** Edit the draft, see what backs each sentence, and save it if you agree with it. */
export function DraftReview({ run, result }: { run: Run; result: RunResult }) {
  const refresh = useRefresh();
  const [{ title, draft }, setEdits] = useState(() => firstEdits(run, result));
  const [doubtful, setDoubtful] = useState<string[] | "failed" | null>(null);
  const [saving, setSaving] = useState(false);
  const saved = run.application_id !== null;
  const changed = JSON.stringify(draft) !== JSON.stringify(result.draft) || title !== run.title;

  function edit(changes: Partial<Edits>) {
    const next = { title, draft, ...changes };
    setEdits(next);
    localStorage.setItem(place(run.id), JSON.stringify(next));
  }
  const setBullet = (at: number, text: string) =>
    edit({
      draft: { ...draft, bullets: draft.bullets.map((b, i) => (i === at ? { ...b, text } : b)) },
    });

  // The same check the first draft got, on every change: ApplyPilot's own code decides what is
  // doubtful, so the app and the command line never disagree.
  useEffect(() => {
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const found = await api.checkDraft(run.id, draft);
        if (current) setDoubtful(found.doubtful);
      } catch {
        if (current) setDoubtful("failed"); // say so, instead of "all fine"
      }
    }, 400);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [run.id, draft]);

  async function save() {
    setSaving(true);
    try {
      await api.approve(run.id, title, draft);
      forgetEdits(run.id);
      await refresh("run", "runs", "applications");
    } catch (error) {
      toast.error(message(error));
    } finally {
      setSaving(false);
    }
  }

  const empty = !asText(draft);
  const flagged = saved || !Array.isArray(doubtful) ? [] : doubtful;
  const proofs = new Map(result.report.matches.map((m) => [m.requirement.skill, proofOf(m)]));
  // Everything the draft check doesn't already say, live, in the panel.
  const notes = result.warnings.filter(
    (warning) => !/^(Your profile never names|The draft mentions|This draft is about the made-up)/.test(warning),
  );
  return (
    <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <fieldset disabled={saved} className="min-w-0 space-y-8">
        <section>
          <Heading about="Each one is based on a part of your resume. Open it to compare.">
            Resume bullets
          </Heading>
          <div className="space-y-3">
            {draft.bullets.map((bullet, at) => (
              <Bullet
                key={at}
                at={at}
                text={bullet.text}
                source={sourceOf(result, bullet.source_chunk_id)}
                doubtful={mentions(bullet.text, flagged)}
                onChange={(text) => setBullet(at, text)}
                onRemove={() =>
                  edit({ draft: { ...draft, bullets: draft.bullets.filter((_, i) => i !== at) } })
                }
              />
            ))}
            {draft.bullets.length === 0 && (
              <p className="text-muted-foreground">There are no bullets in this draft.</p>
            )}
            {!saved && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() =>
                  edit({
                    draft: {
                      ...draft,
                      bullets: [...draft.bullets, { text: "", source_chunk_id: null }],
                    },
                  })
                }
              >
                <Plus aria-hidden />
                Add a bullet
              </Button>
            )}
          </div>
        </section>
        <section>
          <label htmlFor="cover-note" className="mb-3 block font-medium">
            Cover note
          </label>
          <Textarea
            id="cover-note"
            value={draft.cover_note}
            onChange={(event) => edit({ draft: { ...draft, cover_note: event.target.value } })}
            className={cn(
              "field-sizing-content min-h-40 resize-none bg-card px-4 py-3 text-[0.9375rem] leading-7 shadow-none disabled:opacity-100",
              mentions(draft.cover_note, flagged).length > 0 && "border-unproven",
            )}
          />
          <p className="mt-2 text-muted-foreground">
            {plural(draft.cover_note.split(/\s+/).filter(Boolean).length, "word")}
          </p>
        </section>
      </fieldset>

      <Panel className="space-y-5 p-4 lg:sticky lg:top-6" aria-label="Before you save">
        {saved ? (
          <>
            <div>
              <h2 className="font-medium">Saved to your tracker</h2>
              <p className="mt-1 text-muted-foreground">
                Copy the text into the company&apos;s form, then mark it as applied in the tracker.
                ApplyPilot never sends anything for you.
              </p>
            </div>
            <div className="flex flex-col gap-2">
              <Button size="sm" onClick={() => copy(asText(draft))}>
                <Copy aria-hidden />
                Copy the draft
              </Button>
              <Button asChild size="sm" variant="outline" className="shadow-none">
                <Link href={`/tracker/?id=${run.application_id}`}>Open in tracker</Link>
              </Button>
            </div>
          </>
        ) : (
          <>
            <div>
              <h2 className="font-medium">Before you save</h2>
              <div aria-live="polite" className="mt-2 space-y-2">
                {doubtful === null ? (
                  <p className="text-muted-foreground">Checking the draft against your resume.</p>
                ) : doubtful === "failed" ? (
                  <p className="text-unproven-ink">
                    This draft could not be checked against your resume. Is ApplyPilot still
                    running?
                  </p>
                ) : doubtful.length === 0 ? (
                  <p className="text-muted-foreground">
                    The draft mentions no skill that your resume lacks.
                  </p>
                ) : (
                  <>
                    <p>This draft mentions skills your resume doesn&apos;t back up:</p>
                    <ul className="space-y-1.5">
                      {doubtful.map((skill) => (
                        <li key={skill} className="flex items-start gap-2">
                          <TriangleAlert
                            aria-hidden
                            className="mt-0.5 size-4 shrink-0 text-unproven-ink"
                          />
                          <span>
                            <span className="font-medium">{skill}</span>
                            <span className="text-muted-foreground">
                              {proofs.get(skill) === "missing" ? " is missing" : " is never named"}
                            </span>
                          </span>
                        </li>
                      ))}
                    </ul>
                    <p className="text-muted-foreground">
                      Reword those sentences, unless they are true.
                    </p>
                  </>
                )}
                {result.warnings.some((note) => /^This draft is about the made-up/.test(note)) && (
                  <Problem className="px-3 py-2">
                    This draft is about a made-up student, not about you.{" "}
                    <Link href="/settings/#resume" className="font-medium underline">
                      Add your resume
                    </Link>
                    , then analyze the posting again.
                  </Problem>
                )}
                {notes.map((note) => (
                  <Problem key={note} className="px-3 py-2">
                    {note}
                  </Problem>
                ))}
              </div>
            </div>
            <div>
              <label htmlFor="title" className="mb-1.5 block font-medium">
                Save as
              </label>
              <Input
                id="title"
                value={title}
                maxLength={120}
                onChange={(event) => edit({ title: event.target.value })}
                className="shadow-none"
              />
            </div>
            <div className="flex flex-col gap-2">
              <Button onClick={save} disabled={saving || empty}>
                {saving && <Spinner className="text-current" />}
                Approve and save
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="shadow-none"
                disabled={empty}
                onClick={() => copy(asText(draft))}
              >
                <Copy aria-hidden />
                Copy the draft
              </Button>
              {changed && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    forgetEdits(run.id);
                    setEdits({ title: run.title, draft: result.draft });
                  }}
                >
                  <RotateCcw aria-hidden />
                  Undo all my edits
                </Button>
              )}
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}

function Bullet({
  at,
  text,
  source,
  doubtful,
  onChange,
  onRemove,
}: {
  at: number;
  text: string;
  source: { source: string; text: string } | null;
  doubtful: string[];
  onChange: (text: string) => void;
  onRemove: () => void;
}) {
  return (
    <Panel className={cn("group", doubtful.length > 0 && "border-unproven")}>
      <div className="flex items-start gap-1 p-1.5">
        <Textarea
          value={text}
          rows={2}
          aria-label={`Bullet ${at + 1}`}
          onChange={(event) => onChange(event.target.value)}
          className="field-sizing-content min-h-0 flex-1 resize-none border-transparent bg-transparent px-2.5 py-1.5 text-[0.9375rem] leading-6 shadow-none disabled:cursor-text disabled:opacity-100 dark:bg-transparent"
        />
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          onClick={onRemove}
          aria-label={`Remove bullet ${at + 1}`}
          className="text-muted-foreground disabled:hidden"
        >
          <X />
        </Button>
      </div>
      {doubtful.length > 0 && (
        <p className="flex items-center gap-2 px-4 pb-2 text-unproven-ink">
          <TriangleAlert aria-hidden className="size-4 shrink-0" />
          Your resume doesn&apos;t back up {doubtful.join(", ")}.
        </p>
      )}
      <div className="border-t px-4 py-2 text-[0.8125rem]">
        {source ? (
          <Collapsible>
            {/* Not disabled with the fields: comparing is still useful after saving. */}
            <CollapsibleTrigger asChild>
              <span
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    event.currentTarget.click();
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-sm text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none [&[data-state=open]>svg]:rotate-90"
              >
                <ChevronRight aria-hidden className="size-3.5 transition-transform" />
                Based on {fileName(source.source)}
              </span>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <p className="mt-1.5 mb-1 ml-5 leading-5 whitespace-pre-line">{source.text}</p>
            </CollapsibleContent>
          </Collapsible>
        ) : (
          <span className="text-muted-foreground">
            {text.trim() ? "Not linked to a part of your resume" : "Your own words"}
          </span>
        )}
      </div>
    </Panel>
  );
}
