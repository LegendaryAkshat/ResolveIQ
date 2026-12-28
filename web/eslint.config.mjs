import { fixupConfigRules } from "@eslint/compat";
import next from "eslint-config-next/core-web-vitals";
import typescript from "eslint-config-next/typescript";

const config = [
  // Next's React, import and accessibility plugins still use ESLint 9 APIs.
  ...fixupConfigRules([...next, ...typescript]),
  {
    ignores: [
      "**/.next/**",
      "**/out/**",
      "**/next-env.d.ts",
      "**/test-results/**",
    ],
  },
];
export default config;
