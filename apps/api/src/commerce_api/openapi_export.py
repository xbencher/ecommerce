"""Write the OpenAPI document consumed by `packages/api-client` (run via `pnpm gen:api`)."""

import json
import sys
from pathlib import Path

from commerce_api.main import build_app


def render_openapi() -> str:
    schema = build_app(expose_docs=True).openapi()
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        sys.stderr.write("usage: python -m commerce_api.openapi_export <output.json>\n")
        return 2
    Path(argv[0]).write_text(render_openapi(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
