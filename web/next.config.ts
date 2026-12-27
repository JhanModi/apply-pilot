import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const API = process.env.APPLYPILOT_API ?? "http://127.0.0.1:8000";

export default function config(phase: string): NextConfig {
  const shared: NextConfig = {
    trailingSlash: true, // makes /tracker/index.html, which any file server can serve
    turbopack: {
      root: __dirname,
      rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
    },
  };
  if (phase === PHASE_DEVELOPMENT_SERVER) {
    // `npm run dev` has its own server, so it passes API calls on to FastAPI.
    return {
      ...shared,
      skipTrailingSlashRedirect: true,
      rewrites: async () => [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
    };
  }
  // `npm run build` makes plain files in out/, and FastAPI serves them next to the API.
  return { ...shared, output: "export" };
}
