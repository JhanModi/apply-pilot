"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ExternalLink, MoreHorizontal, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Analysis } from "@/components/run/analysis";
import { DraftReview, forgetEdits } from "@/components/run/draft-review";
import { Progress } from "@/components/run/progress";
import { Empty, PageHeader, Problem, message } from "@/components/bits";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { isActive, useRefresh, useRun } from "@/hooks/use-data";
import { ApiError, api, type Run } from "@/lib/api";
import { seconds, sourceLabel, webLink } from "@/lib/format";
import { totals } from "@/lib/runs";

export default function RunPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64" />}>
      <OneRun />
    </Suspense>
  );
}

function OneRun() {
  const params = useSearchParams();
  const router = useRouter();
  const id = Number(params.get("id")) || null;
  const { data: run, error } = useRun(id);

  if (id === null || (error instanceof ApiError && error.status === 404))
    return (
      <Empty
        title="There is no such draft"
        action={
          <Button asChild size="sm">
            <Link href="/new/">New application</Link>
          </Button>
        }
      >
        It may have been deleted.
      </Empty>
    );
  if (!run)
    return error ? <Problem>{message(error)}</Problem> : <Skeleton className="h-64" />;

  const tab = params.get("tab") === "draft" ? "draft" : "analysis";
  const show = (next: string) =>
    router.replace(`/run/?id=${id}${next === "draft" ? "&tab=draft" : ""}`, { scroll: false });
  return (
    <>
      <RunHeader run={run} />
      {isActive(run) ? (
        <Progress run={run} />
      ) : run.result ? (
        <Tabs value={tab} onValueChange={show} className="gap-6">
          <TabsList variant="line" className="w-full justify-start border-b px-0">
            <TabsTrigger value="analysis" className="flex-none px-1 mr-4">
              Analysis
            </TabsTrigger>
            <TabsTrigger value="draft" className="flex-none px-1">
              Draft
            </TabsTrigger>
          </TabsList>
          <TabsContent value="analysis">
            <Analysis run={run} result={run.result} onDraft={() => show("draft")} />
          </TabsContent>
          <TabsContent value="draft">
            <DraftReview key={run.id} run={run} result={run.result} />
          </TabsContent>
        </Tabs>
      ) : (
        <Stopped run={run} />
      )}
    </>
  );
}

function RunHeader({ run }: { run: Run }) {
  const router = useRouter();
  const refresh = useRefresh();
  const link = webLink(run.source);
  const { seconds: time } = totals(run.steps);
  async function remove() {
    try {
      await api.deleteRun(run.id);
      forgetEdits(run.id);
      await refresh("runs");
      toast.success(run.application_id ? "Analysis deleted." : "Draft deleted.");
      router.push("/");
    } catch (error) {
      toast.error(message(error));
    }
  }
  return (
    <PageHeader
      title={run.title}
      about={
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          {link ? (
            <a
              href={link}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1 text-brand-ink hover:underline"
            >
              {sourceLabel(run.source)}
              <ExternalLink aria-hidden className="size-3.5" />
            </a>
          ) : (
            <span>{sourceLabel(run.source)}</span>
          )}
          {run.state === "done" && <span>Analyzed in {seconds(time)}</span>}
        </span>
      }
    >
      {!isActive(run) && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label="More actions">
              <MoreHorizontal />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onSelect={remove} variant="destructive">
              <Trash2 />
              {run.application_id ? "Delete this analysis" : "Delete this draft"}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </PageHeader>
  );
}

function Stopped({ run }: { run: Run }) {
  const router = useRouter();
  const refresh = useRefresh();
  // Pasted text is only known here as a file, so only a link can simply be tried again.
  const link = webLink(run.source);
  async function again() {
    try {
      const next = await api.startRun({ url: run.source });
      void refresh("runs");
      router.push(`/run/?id=${next.id}`);
    } catch (error) {
      toast.error(message(error));
    }
  }
  return (
    <div className="max-w-2xl space-y-4">
      {run.state === "cancelled" ? (
        <p className="text-muted-foreground">You stopped this one, so there is no draft.</p>
      ) : (
        <Problem>{run.error}</Problem>
      )}
      {link ? (
        <Button size="sm" onClick={again}>
          <RotateCcw aria-hidden />
          Try again
        </Button>
      ) : (
        <Button asChild size="sm">
          <Link href="/new/">New application</Link>
        </Button>
      )}
    </div>
  );
}
