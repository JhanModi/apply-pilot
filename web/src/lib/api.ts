import createClient from "openapi-fetch";
import type { components, paths } from "@/lib/api-types";

type Schemas = components["schemas"];

/** The API leaves nothing out of an answer: a field with a default is always there. */
type Complete<T> = T extends (infer Item)[]
  ? Complete<Item>[]
  : T extends object
    ? { [K in keyof T]-?: Complete<Exclude<T[K], undefined>> }
    : T;

export type Application = Complete<Schemas["ApplicationRecord"]>;
export type Choices = Complete<Schemas["Choices"]>;
export type Draft = Complete<Schemas["Draft"]>;
export type InjectionScore = Complete<Schemas["InjectionScore"]>;
export type ModelStatus = Complete<Schemas["ModelStatus"]>;
export type Posting = Schemas["Posting"];
export type PostingLine = Complete<Schemas["PostingLine"]>;
export type PostingScore = Complete<Schemas["PostingScore"]>;
export type PostingSet = Complete<Schemas["PostingSet"]>;
export type Profile = Complete<Schemas["Profile"]>;
export type Run = Complete<Schemas["Run"]>;
export type RunResult = Complete<Schemas["RunResult"]>;
export type RunStep = Complete<Schemas["RunStep"]>;
export type RunSummary = Complete<Schemas["RunSummary"]>;
export type Sample = Complete<Schemas["Sample"]>;
export type Scoreboard = Complete<Schemas["Scoreboard"]>;
export type SettingsView = Complete<Schemas["SettingsView"]>;
export type Setup = Complete<Schemas["Setup"]>;
export type SkillMatch = Complete<Schemas["SkillMatch"]>;
export type Stage = Application["stage"];

const client = createClient<paths>({ baseUrl: "" });

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const NOT_RUNNING =
  "ApplyPilot isn't answering. Is it still running? Start it with: uv run applypilot web";

/** FastAPI explains itself in `detail`: a sentence of ours, or a list of invalid fields. */
function explain(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return status >= 500 ? NOT_RUNNING : `ApplyPilot answered with error ${status}.`;
}

type Answer = { data?: unknown; error?: unknown; response: Response };

async function answer<T>(request: Promise<Answer>): Promise<T> {
  let reply: Answer;
  try {
    reply = await request;
  } catch {
    throw new ApiError(NOT_RUNNING, 0);
  }
  if (!reply.response.ok)
    throw new ApiError(explain(reply.error, reply.response.status), reply.response.status);
  return reply.data as T;
}

const byId = (key: "run_id" | "application_id", id: number) =>
  ({ params: { path: { [key]: id } } }) as never;

export const api = {
  runs: () => answer<RunSummary[]>(client.GET("/api/runs")),
  run: (id: number) => answer<Run>(client.GET("/api/runs/{run_id}", byId("run_id", id))),
  startRun: (posting: Posting) =>
    answer<RunSummary>(client.POST("/api/runs", { body: { posting } })),
  compare: (posting: Posting, setups: string[]) =>
    answer<RunSummary[]>(client.POST("/api/comparisons", { body: { posting, setups } })),
  cancelRun: (id: number) =>
    answer<RunSummary>(client.POST("/api/runs/{run_id}/cancel", byId("run_id", id))),
  deleteRun: (id: number) =>
    answer<void>(client.DELETE("/api/runs/{run_id}", byId("run_id", id))),
  checkDraft: (id: number, draft: Draft) =>
    answer<{ doubtful: string[] }>(
      client.POST("/api/runs/{run_id}/check", {
        params: { path: { run_id: id } },
        body: draft,
      }),
    ),
  approve: (id: number, title: string, draft: Draft) =>
    answer<{ id: number; is_new: boolean }>(
      client.POST("/api/runs/{run_id}/approve", {
        params: { path: { run_id: id } },
        body: { title, draft },
      }),
    ),

  applications: () =>
    answer<Application[]>(
      client.GET("/api/applications", { params: { query: { limit: 500 } } }),
    ),
  setStage: (id: number, stage: Stage) =>
    answer<Application>(
      client.PATCH("/api/applications/{application_id}", {
        params: { path: { application_id: id } },
        body: { stage },
      }),
    ),
  deleteApplication: (id: number) =>
    answer<void>(
      client.DELETE("/api/applications/{application_id}", byId("application_id", id)),
    ),

  profile: () => answer<Profile>(client.GET("/api/profile")),
  addFile: async (file: File): Promise<Profile> => {
    const address = `/api/profile/files/${encodeURIComponent(file.name)}`;
    const request = fetch(address, { method: "PUT", body: file }).then(async (response) => {
      const body: unknown = await response.json().catch(() => undefined);
      return { data: body, error: body, response };
    });
    return answer<Profile>(request);
  },
  removeFile: (name: string) =>
    answer<Profile>(
      client.DELETE("/api/profile/files/{name}", { params: { path: { name } } }),
    ),

  setups: () => answer<Setup[]>(client.GET("/api/setups")),
  samples: () => answer<Sample[]>(client.GET("/api/samples")),
  scoreboard: () => answer<Scoreboard>(client.GET("/api/scoreboard")),
  settings: () => answer<SettingsView>(client.GET("/api/settings")),
  saveSettings: (choices: Choices) =>
    answer<SettingsView>(client.PUT("/api/settings", { body: choices })),
  status: () => answer<ModelStatus>(client.GET("/api/status")),
};
