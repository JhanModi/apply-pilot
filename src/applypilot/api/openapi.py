"""Writes the API's description, from which the web app's TypeScript types are made:

uv run python -m applypilot.api.openapi        ->  web/openapi.json
"""

import json
from pathlib import Path

from applypilot.api.main import create_app
from applypilot.config import Settings

OPENAPI = Path("web/openapi.json")


def describe() -> str:
    # Its own settings, so the file doesn't depend on your .env.
    app = create_app(Settings(_env_file=None, web_dir=Path("no-pages")))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OPENAPI.write_text(describe(), encoding="utf-8", newline="\n")
