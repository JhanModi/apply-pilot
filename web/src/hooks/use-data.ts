"use client";

import useSWR, { useSWRConfig } from "swr";
import { api, type RunSummary } from "@/lib/api";

export const isActive = (run: Pick<RunSummary, "state">) =>
  run.state === "queued" || run.state === "running";

/** Every run, newest first. Asked for more often while one is going on. */
export const useRuns = () =>
  useSWR("runs", api.runs, {
    refreshInterval: (runs) => (runs?.some(isActive) ? 1500 : 15_000),
  });

/** One run, followed live until it ends. */
export const useRun = (id: number | null) =>
  useSWR(id === null ? null : ["run", id], () => api.run(id as number), {
    refreshInterval: (run) => (run && isActive(run) ? 700 : 0),
  });

export const useApplications = () => useSWR("applications", api.applications);
export const useProfile = () => useSWR("profile", api.profile);
export const useSetups = () => useSWR("setups", api.setups, { revalidateOnFocus: false });
export const useSamples = () => useSWR("samples", api.samples, { revalidateOnFocus: false });
export const useScoreboard = () => useSWR("scoreboard", api.scoreboard);
export const useSettings = () => useSWR("settings", api.settings);
export const useStatus = () => useSWR("status", api.status, { refreshInterval: 30_000 });

/** Ask again for everything whose key starts with one of these. */
export function useRefresh() {
  const { mutate } = useSWRConfig();
  return (...names: string[]) =>
    mutate((key) => names.includes(Array.isArray(key) ? key[0] : (key as string)));
}
