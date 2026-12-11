import js from "@eslint/js";
import type { Linter } from "eslint";
import { defineConfig } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

/**
 * Zero-tolerance TypeScript lint baseline shared by every workspace package.
 * Inline `eslint-disable` comments are rejected (noInlineConfig), so rules
 * cannot be silenced locally — the type has to be modelled properly instead.
 */
export function baseConfig(tsconfigRootDir: string): Linter.Config[] {
  return defineConfig(
    {
      ignores: [
        "**/node_modules/**",
        "**/.next/**",
        "**/.turbo/**",
        "**/coverage/**",
        "**/dist/**",
      ],
    },
    {
      linterOptions: {
        noInlineConfig: true,
        reportUnusedDisableDirectives: "error",
        reportUnusedInlineConfigs: "error",
      },
    },
    js.configs.recommended,
    tseslint.configs.strictTypeChecked,
    tseslint.configs.stylisticTypeChecked,
    {
      languageOptions: {
        globals: { ...globals.node },
        parserOptions: { projectService: true, tsconfigRootDir },
      },
      rules: {
        "@typescript-eslint/no-explicit-any": ["error", { fixToUnknown: false }],
        "@typescript-eslint/no-unsafe-argument": "error",
        "@typescript-eslint/no-unsafe-assignment": "error",
        "@typescript-eslint/no-unsafe-call": "error",
        "@typescript-eslint/no-unsafe-member-access": "error",
        "@typescript-eslint/no-unsafe-return": "error",
        "@typescript-eslint/no-unsafe-type-assertion": "error",
        "@typescript-eslint/no-non-null-assertion": "error",
        // "never" bans every `x as T` / `<T>x`; const assertions (`as const`) remain allowed.
        "@typescript-eslint/consistent-type-assertions": ["error", { assertionStyle: "never" }],
        "@typescript-eslint/ban-ts-comment": [
          "error",
          { "ts-check": false, "ts-expect-error": true, "ts-ignore": true, "ts-nocheck": true },
        ],
        "@typescript-eslint/consistent-type-imports": "error",
        "@typescript-eslint/switch-exhaustiveness-check": "error",
        "@typescript-eslint/strict-boolean-expressions": "error",
        "@typescript-eslint/explicit-module-boundary-types": "error",
        "@typescript-eslint/no-floating-promises": "error",
        "@typescript-eslint/require-await": "error",
        eqeqeq: ["error", "always"],
        "no-console": "error",
        "no-eval": "error",
        "no-implied-eval": "error",
        "no-new-func": "error",
      },
    },
  );
}
