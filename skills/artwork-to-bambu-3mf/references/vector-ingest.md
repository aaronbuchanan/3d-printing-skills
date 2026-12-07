# Vector artwork ingest

## Inspect before converting

Run:

```bash
python3 scripts/inspect_artwork.py <source>
```

For SVG, inspect dimensions, viewBox, element counts, live text, and linked/embedded images. For AI/PDF, first confirm the container with `file`; use PyMuPDF only for PDF-compatible input. Legacy Illustrator/EPS needs an appropriate converter and must not be treated as PDF by extension alone.

## PDF-compatible Illustrator

When the source is a one-page vector-only PDF-compatible AI file and PyMuPDF is available:

```bash
python3 scripts/inspect_artwork.py artwork.ai --export-svg normalized.svg
```

The helper uses `page.get_svg_image(matrix=Matrix(1, 1), text_as_path=True)`. For multi-page input, require an explicit `--page` selection.

Validate the result:

- XML parses successfully.
- Width, height, and viewBox preserve the intended artboard.
- No unexpected `<image>` or `<text>` elements were introduced.
- Shapes and colors render equivalently at the same pixel dimensions.
- Names remain source-derived and stable.

Path counts are diagnostics, not a universal fidelity criterion. Appearance, dimensions, topology, and absence of unwanted rasterization matter more.

## Production boundary

Concept images may guide thickness, color, finish, and composition. They do not alter vector outlines unless the user explicitly approves a redesigned artwork source. Save normalized vectors separately from previews and cite which vector file drove CAD.

