"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { PageHeader } from "@/components/bits";
import { Compare } from "@/components/playground/compare";
import { Results } from "@/components/playground/results";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function PlaygroundPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64" />}>
      <Playground />
    </Suspense>
  );
}

function Playground() {
  const params = useSearchParams();
  const router = useRouter();
  const tab = params.get("tab") === "results" ? "results" : "compare";
  return (
    <>
      <PageHeader
        title="Playground"
        about="See what happens inside a run, and which way of building ApplyPilot works best."
      />
      <Tabs
        value={tab}
        onValueChange={(next) =>
          router.replace(`/playground/${next === "results" ? "?tab=results" : ""}`, {
            scroll: false,
          })
        }
        className="gap-6"
      >
        <TabsList variant="line" className="w-full justify-start border-b px-0">
          <TabsTrigger value="compare" className="mr-4 flex-none px-1">
            Compare runs
          </TabsTrigger>
          <TabsTrigger value="results" className="flex-none px-1">
            Test results
          </TabsTrigger>
        </TabsList>
        <TabsContent value="compare">
          <Compare />
        </TabsContent>
        <TabsContent value="results">
          <Results />
        </TabsContent>
      </Tabs>
    </>
  );
}
