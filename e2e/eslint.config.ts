import { baseConfig } from "@repo/config/eslint/base";

export default [...baseConfig(import.meta.dirname), { ignores: ["test-results/**", "report/**"] }];
