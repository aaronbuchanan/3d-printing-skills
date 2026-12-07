# Manufacturing validation and delivery

## Required evidence

Select checks relevant to the chosen outputs; do not substitute one layer for another.

### Artwork

- Container and page/artboard classification.
- Parseable normalized SVG with preserved dimensions/viewBox.
- No unexpected text/raster elements.
- Same-size render comparison and visual inspection.

### CAD

- Exact authoritative dimensions and hole-center spacing.
- Named thicknesses and relief heights match the spec.
- Pockets, skins, pins, floors, roofs, and clearances remain positive.
- Hardware edge/inter-cavity clearances are reported.
- Expected solid count after STEP round-trip.
- Narrow changes leave unrelated solids unchanged.

### Meshes

- Every independently printable part has `min Z = 0` within tolerance.
- Closed, watertight, consistently wound manifold meshes.
- Expected connected-component count and nonzero volume.
- No bed collisions or out-of-bounds parts.

### 3MF and Bambu

- ZIP integrity and required model/settings members.
- Stable object names, unique IDs, millimeter units, and valid transforms.
- Every object belongs to exactly one expected plate.
- Expected plate names and object counts.
- Programmatic bounds fit the declared bed.
- Bambu Studio opens the project with distinct plates and intentional profiles.
- Slice preview confirms color-change/pause and embedded-hardware transitions.

Run the packaged validator:

```bash
python3 scripts/validate_print_package.py \
  --spec project-spec.json \
  --bambu final-project.3mf \
  --stl-dir outputs/modules \
  --archive outputs/complete-package.zip
```

The script performs spec, archive, Bambu structure, bounds, and optional `trimesh` checks. Missing mesh tooling is a warning unless `--require-mesh-tooling` is passed; final print-ready claims still require equivalent mesh evidence from another trusted tool.

## Package contract

An accepted archive normally contains:

- `project-spec.json`
- normalized source SVG
- canonical generator and dependency lock/pin
- editable STEP
- named STLs
- native Bambu 3MF
- object/plate manifest
- validation report
- concise print, assembly, color-change, pause, polarity, and test-fit instructions that actually apply

Test the archive with a ZIP integrity check and verify every linked filename before delivery. Prefer one package link plus a few primary direct artifacts; do not make the user navigate a forest of superseded versions.

