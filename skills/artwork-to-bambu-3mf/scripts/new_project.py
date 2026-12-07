#!/usr/bin/env python3
"""Initialize a project-spec-driven artwork-to-Bambu workspace."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("project_directory", type=Path)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    root = args.project_directory.resolve()
    spec_path = root / "project-spec.json"
    if spec_path.exists():
        raise SystemExit(f"Refusing to overwrite existing spec: {spec_path}")

    template_path = Path(__file__).resolve().parent.parent / "assets" / "project-spec.json"
    spec = json.loads(template_path.read_text(encoding="utf-8"))
    spec["project"]["name"] = args.name

    root.mkdir(parents=True, exist_ok=True)
    for name in ("inputs", "work", "outputs"):
        (root / name).mkdir(exist_ok=True)
    spec_path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    print(spec_path)


if __name__ == "__main__":
    main()

