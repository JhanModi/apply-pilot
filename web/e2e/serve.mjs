// ApplyPilot for the browser tests: the real server and pages, with a new, empty data folder and
// the setup that needs no model. Your own resume, tracker and settings are never touched.
import { spawn } from "node:child_process";
import { cp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const root = join(import.meta.dirname, "..", "..");
const data = join(tmpdir(), "applypilot-e2e");
await rm(data, { recursive: true, force: true }); // what the last run left
await cp(join(root, "data", "samples"), join(data, "samples"), { recursive: true });
const example = "example_resume.md";
await cp(join(root, "data", "profile", example), join(data, "profile", example));
await writeFile(join(data, "web_settings.json"), JSON.stringify({ setup: "skeleton" }));

const server = spawn("uv", ["run", "applypilot", "web", "--port", "8099"], {
  cwd: root,
  stdio: "inherit",
  env: {
    ...process.env,
    APPLYPILOT_DATA_DIR: data,
    APPLYPILOT_PROFILE_DIR: join(data, "profile"),
    APPLYPILOT_DB_PATH: join(data, "applypilot.db"),
    APPLYPILOT_WEB_SETTINGS_PATH: join(data, "web_settings.json"),
    // Nothing listens there, so these tests act the same with and without Ollama.
    APPLYPILOT_LLM__BASE_URL: "http://127.0.0.1:9/v1",
    APPLYPILOT_EMBEDDING__BASE_URL: "http://127.0.0.1:9/v1",
  },
});
server.on("exit", (code) => process.exit(code ?? 0));
