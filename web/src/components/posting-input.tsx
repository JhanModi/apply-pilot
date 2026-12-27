"use client";

import { FileText, Link2 } from "lucide-react";
import { cn } from "cn";
import { Textarea } from "@/components/ui/textarea";
import { useSamples } from "@/hooks/use-data";
import { needsLogin, plural, readPosting, sourceLabel } from "@/lib/format";

/** One field for a link or the whole text. It says which of the two it sees. */
export function PostingInput({
  value,
  onChange,
  rows = 8,
  grow = true,
  autoFocus,
}: {
  value: string;
  onChange: (value: string) => void;
  rows?: number;
  /** Get taller with the text, up to half the screen. */
  grow?: boolean;
  autoFocus?: boolean;
}) {
  const { data: samples } = useSamples();
  const posting = readPosting(value);
  const login = needsLogin(value);
  return (
    <div>
      <label htmlFor="posting" className="mb-2 block font-medium">
        Job posting
      </label>
      <Textarea
        id="posting"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="Paste a link, or the whole text of the posting"
        aria-describedby="posting-hint"
        autoFocus={autoFocus}
        style={{ [grow ? "minHeight" : "height"]: `${rows * 1.5 + 1}rem` }}
        className={cn(grow && "max-h-[50vh]", "resize-y bg-card text-sm leading-6 shadow-none")}
      />
      <p id="posting-hint" className="mt-2 flex min-h-5 items-start gap-2 text-muted-foreground">
        {login ? (
          <span className="text-unproven-ink">
            {login} shows postings only after a login, so the link won&apos;t work. Copy the
            posting&apos;s text and paste that instead.
          </span>
        ) : posting && "url" in posting ? (
          <>
            <Link2 aria-hidden className="mt-0.5 size-4 shrink-0" />A link to{" "}
            {sourceLabel(posting.url)}.
          </>
        ) : posting ? (
          <>
            <FileText aria-hidden className="mt-0.5 size-4 shrink-0" />
            {plural(posting.text.split(/\s+/).length, "word")} of text.
          </>
        ) : value.trim() ? (
          "That's short for a posting. Paste a full link or all of its text."
        ) : (
          "Links from Greenhouse, Lever, Ashby, Workday and most company sites work."
        )}
      </p>
      {samples && samples.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="w-full text-muted-foreground sm:w-auto">Or try a made-up one:</span>
          {samples.map((sample) => (
            <button
              key={sample.name}
              type="button"
              onClick={() => onChange(sample.text)}
              className="rounded-md border bg-card px-2.5 py-1 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              {sample.title.split(/[,|(]/)[0].trim()}
              {sample.name.includes("injected") && " (with a hidden attack)"}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
