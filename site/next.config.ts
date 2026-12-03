import path from "node:path";
import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

/** Where the program is while the site runs by itself with `npm run dev`. */
const PROGRAM = process.env.BUILDBERRY_PROGRAM ?? "http://127.0.0.1:8790";

export default (phase: string): NextConfig => ({
  // The program serves the built site from its own address, so there's no server here.
  output: phase === PHASE_DEVELOPMENT_SERVER ? undefined : "export",
  transpilePackages: ["@buildberry/contracts"],
  turbopack: { root: path.join(import.meta.dirname, "..") },
  devIndicators: false,
  agentRules: false,
  experimental: { agentUpgrade: false },
  reactStrictMode: true,
  // `scripts/check` runs the typecheck by itself.
  typescript: { ignoreBuildErrors: true },
  ...(phase === PHASE_DEVELOPMENT_SERVER && {
    rewrites: async () => [{ source: "/api/:path*", destination: `${PROGRAM}/api/:path*` }],
  }),
});
