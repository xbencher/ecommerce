import { writeFileSync } from "node:fs";
import path from "node:path";

import { renderTokensCss, TOKENS_CSS_PATH } from "../src/lib/tokens-css.ts";

const target = path.join(import.meta.dirname, "..", TOKENS_CSS_PATH);
writeFileSync(target, renderTokensCss(), "utf8");
process.stdout.write(`Wrote ${target}\n`);
