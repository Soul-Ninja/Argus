import { defineConfig } from "@playwright/test";

const baseURL = process.env.ARGUS_BASE_URL ?? "http://127.0.0.1:8000";
if (new URL(baseURL).hostname !== "127.0.0.1") {
  throw new Error("Generated specs run only against loopback fixtures");
}

export default defineConfig({
  testDir: process.env.ARGUS_SPEC_DIR ?? "../../../artifacts",
  outputDir: "../../../test-results",
  workers: 1,
  retries: 0,
  timeout: 20_000,
  globalTimeout: 40_000,
  use: {
    baseURL,
    browserName: "chromium",
    launchOptions: { args: ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"] },
  },
});
