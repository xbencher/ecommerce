import { nextConfig } from "@repo/config/eslint/next";

export default [
  ...nextConfig(import.meta.dirname),
  { ignores: ["next-env.d.ts", "postcss.config.mjs"] },
];
