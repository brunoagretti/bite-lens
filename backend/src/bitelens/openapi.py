"""Regenerate the checked-in OpenAPI contract from the application."""

import json
from pathlib import Path

from bitelens.api.app import create_app
from bitelens.settings import Settings

CONTRACT_PATH = Path(__file__).resolve().parents[3] / "contracts" / "openapi.json"


def render_openapi() -> str:
    # The checked-in contract includes the gated local-development routes.
    app = create_app(Settings(environment="development"))
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> None:
    CONTRACT_PATH.write_text(render_openapi(), encoding="utf-8")


if __name__ == "__main__":
    main()
