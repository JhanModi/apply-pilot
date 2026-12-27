"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { FileText } from "lucide-react";
import { PageHeader, Problem, Spinner, message } from "@/components/bits";
import { PostingInput } from "@/components/posting-input";
import { Button } from "@/components/ui/button";
import { useProfile, useRefresh, useStatus } from "@/hooks/use-data";
import { api } from "@/lib/api";
import { readPosting } from "@/lib/format";
import { fileName } from "@/lib/skills";

export default function NewApplication() {
  const router = useRouter();
  const refresh = useRefresh();
  const { data: profile } = useProfile();
  const { data: status } = useStatus();
  const [input, setInput] = useState("");
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const posting = readPosting(input);
  const used = profile?.files.filter((file) => file.used) ?? [];
  const isExample = used.length > 0 && used.every((file) => file.example);

  async function start() {
    if (!posting || starting) return;
    setStarting(true);
    setProblem(null);
    try {
      const run = await api.startRun(posting);
      void refresh("runs");
      router.push(`/run/?id=${run.id}`);
    } catch (error) {
      setProblem(message(error));
      setStarting(false);
    }
  }

  return (
    <div className="max-w-3xl">
      <PageHeader
        title="New application"
        about="ApplyPilot finds the skills the job asks for, checks your resume for each one, and drafts bullets and a cover note. Nothing is saved until you say so."
      />
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void start();
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void start();
        }}
      >
        <PostingInput value={input} onChange={setInput} autoFocus />
        {status && !status.ready && (
          <Problem className="mt-5">The model isn&apos;t ready. {status.message}</Problem>
        )}
        {problem && <Problem className="mt-5">{problem}</Problem>}
        <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t pt-5">
          <p className="flex min-w-0 items-center gap-2 text-muted-foreground">
            <FileText aria-hidden className="size-4 shrink-0" />
            {used.length === 0 ? (
              <span>
                No resume yet.{" "}
                <Link href="/settings/#resume" className="text-brand-ink underline underline-offset-4">
                  Add yours
                </Link>
              </span>
            ) : (
              <span className="min-w-0">
                {isExample
                  ? "Uses the example resume of a made-up student. "
                  : `Uses ${used.map((file) => fileName(file.name)).join(", ")}. `}
                <Link href="/settings/#resume" className="text-brand-ink underline underline-offset-4">
                  {isExample ? "Add yours" : "Change"}
                </Link>
              </span>
            )}
          </p>
          <Button type="submit" disabled={!posting || starting || used.length === 0}>
            {starting && <Spinner className="text-current" />}
            Analyze posting
          </Button>
        </div>
      </form>
    </div>
  );
}
