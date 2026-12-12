"""Écrit le JSON Schema du ruleset : `python -m nuzlol.engine.schema [fichier]`."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from nuzlol.engine.ruleset import ruleset_json_schema


def render() -> str:
    return json.dumps(ruleset_json_schema(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> None:
    if len(argv) > 1:
        Path(argv[1]).write_text(render(), encoding="utf-8")
    else:
        sys.stdout.write(render())


if __name__ == "__main__":
    main(sys.argv)
