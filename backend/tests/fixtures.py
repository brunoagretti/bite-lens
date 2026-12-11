"""Loaders for the synthetic contract examples in contracts/examples."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples"


def load_example(name: str) -> Any:
    """Parse numbers as Decimal so fixtures never pass through binary floating point."""
    with (EXAMPLES_DIR / name).open(encoding="utf-8") as file:
        return json.load(file, parse_float=Decimal, parse_int=Decimal)
