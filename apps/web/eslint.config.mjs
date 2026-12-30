import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTypescript,
  // Evidence is private to the session, so the image optimizer could not fetch it.
  { rules: { "@next/next/no-img-element": "off" } },
  globalIgnores([".next/**", ".next-test/**", "next-env.d.ts", "lib/api-types.ts"]),
]);
