#!/usr/bin/env python3
"""Inspect SVG or PDF-compatible AI/PDF artwork and optionally export SVG."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET


NUMBER = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))([A-Za-z%]*)\s*$")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def dimension(value: str | None) -> dict[str, object] | None:
    if value is None:
        return None
    match = NUMBER.match(value)
    if not match:
        return {"raw": value, "value": None, "unit": None}
    return {"raw": value, "value": float(match.group(1)), "unit": match.group(2)}


def inspect_svg(path: Path) -> dict[str, object]:
    root = ET.parse(path).getroot()
    counts = Counter(local_name(node.tag) for node in root.iter())
    hrefs = []
    for node in root.iter():
        if local_name(node.tag) == "image":
            hrefs.append(
                node.get("href")
                or node.get("{http://www.w3.org/1999/xlink}href")
                or ""
            )
    return {
        "kind": "svg",
        "width": dimension(root.get("width")),
        "height": dimension(root.get("height")),
        "view_box": root.get("viewBox"),
        "elements": dict(sorted(counts.items())),
        "has_live_text": counts["text"] > 0,
        "image_count": counts["image"],
        "image_hrefs": hrefs,
    }


def file_description(path: Path) -> str:
    result = subprocess.run(
        ["file", "-b", str(path)], check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def load_fitz():
    try:
        import fitz  # type: ignore

        return fitz
    except ImportError as error:
        raise RuntimeError(
            "PyMuPDF is required for PDF-compatible AI/PDF inspection. "
            "Check bundled workspace dependencies before installing it."
        ) from error


def inspect_pdf(
    path: Path, page_number: int | None, export_svg: Path | None
) -> dict[str, object]:
    fitz = load_fitz()
    document = fitz.open(path)
    try:
        page_summaries = []
        for index, page in enumerate(document):
            page_summaries.append(
                {
                    "page": index + 1,
                    "width": page.rect.width,
                    "height": page.rect.height,
                    "drawings": len(page.get_drawings()),
                    "images": len(page.get_images(full=True)),
                    "text_characters": len(page.get_text("text")),
                }
            )
        report: dict[str, object] = {
            "kind": "pdf-compatible-artwork",
            "pages": len(document),
            "page_summaries": page_summaries,
        }
        if export_svg is not None:
            if len(document) != 1 and page_number is None:
                raise ValueError("Multi-page input requires an explicit --page for SVG export")
            selected = page_number or 1
            if selected < 1 or selected > len(document):
                raise ValueError(f"Page {selected} is outside 1..{len(document)}")
            page = document[selected - 1]
            svg = page.get_svg_image(matrix=fitz.Matrix(1, 1), text_as_path=True)
            export_svg.parent.mkdir(parents=True, exist_ok=True)
            export_svg.write_text(svg, encoding="utf-8")
            report["exported_svg"] = str(export_svg.resolve())
            report["exported_svg_inspection"] = inspect_svg(export_svg)
        return report
    finally:
        document.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--page", type=int)
    parser.add_argument("--export-svg", type=Path)
    args = parser.parse_args()

    source = args.source.resolve()
    if not source.is_file():
        raise SystemExit(f"Artwork not found: {source}")
    description = file_description(source)
    suffix = source.suffix.lower()
    if suffix == ".svg" or "SVG Scalable Vector Graphics" in description:
        report = inspect_svg(source)
        if args.export_svg:
            raise SystemExit("--export-svg is only for PDF-compatible AI/PDF input")
    elif "PDF document" in description:
        report = inspect_pdf(
            source, args.page, args.export_svg.resolve() if args.export_svg else None
        )
    else:
        raise SystemExit(
            "Unsupported artwork container. Legacy Illustrator/EPS and raster artwork "
            f"require an explicit conversion decision. file(1): {description}"
        )
    report["source"] = str(source)
    report["file_description"] = description
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
