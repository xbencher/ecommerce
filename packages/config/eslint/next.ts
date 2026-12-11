import nextPlugin from "@next/eslint-plugin-next";
import type { Linter } from "eslint";
import { defineConfig } from "eslint/config";
import jsxA11y from "eslint-plugin-jsx-a11y";
import react from "eslint-plugin-react";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";

import { baseConfig } from "./base.ts";

/** Base rules plus React, hooks, strict accessibility and Next.js Core Web Vitals rules. */
export function nextConfig(tsconfigRootDir: string): Linter.Config[] {
  return defineConfig(
    baseConfig(tsconfigRootDir),
    react.configs.flat["recommended"] ?? {},
    react.configs.flat["jsx-runtime"] ?? {},
    reactHooks.configs.flat["recommended-latest"],
    jsxA11y.flatConfigs.strict,
    {
      plugins: { "@next/next": nextPlugin },
      rules: {
        ...nextPlugin.configs.recommended.rules,
        ...nextPlugin.configs["core-web-vitals"].rules,
      },
    },
    {
      languageOptions: { globals: { ...globals.browser } },
      settings: { react: { version: "detect" } },
      rules: {
        "react/no-danger": "error",
        "react/jsx-no-target-blank": "error",
        "react/no-unknown-property": "error",
      },
    },
  );
}
