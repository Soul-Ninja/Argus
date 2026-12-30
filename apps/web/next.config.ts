import type { NextConfig } from "next";

const config: NextConfig = {
  // Tests build elsewhere, so they never replace the files of a running dashboard.
  distDir: process.env.ARGUS_WEB_DIST ?? ".next",
  // The repository keeps its own AGENTS.md, so `next dev` must not write one here.
  agentRules: false,
  experimental: { agentUpgrade: false },
  // Compression would hold back live events until its buffer fills.
  compress: false,
  poweredByHeader: false,
};

export default config;
