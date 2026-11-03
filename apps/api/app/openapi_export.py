"""Write the API's OpenAPI schema for the web client (`python -m app.openapi_export`).

`pnpm gen:api` in apps/web runs this, then generates `lib/api/schema.d.ts` from the file.
"""

import json
from pathlib import Path

from app.core.settings import Settings
from app.main import create_app

OUT = Path(__file__).resolve().parents[2] / "web" / "lib" / "api" / "openapi.json"


def main() -> None:
    # No .env and local storage: the schema must not depend on the machine it runs on.
    app = create_app(Settings(_env_file=None, storage_backend="local"))
    OUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
