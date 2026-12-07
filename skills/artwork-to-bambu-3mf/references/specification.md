# Canonical manufacturing specification

Use `assets/project-spec.json` as the single source of intent. Keep generated geometry and slicer metadata downstream from it.

## Vocabulary

- **Main plate:** the large substrate carrying pockets, rim, mounting, or artwork.
- **Tile backing:** the lower printable body of a standalone tile.
- **Symbol relief:** artwork rising above a tile backing or cap.
- **Cap:** a colored panel seated in a main-plate pocket.
- **Insert:** contrasting artwork registered to a cap, often with a hidden carrier.
- **Pocket:** a locating recess in the main plate.
- **Concealed skin:** a thin hidden membrane keeping counters or islands connected.
- **Hardware cavity:** a screw, magnet, nut, or insert volume and its required floor/roof/walls.

Use these names in the spec, commentary, CLI flags, manifests, and guides. If the user says “make the base 2 mm,” state which named part will become 2 mm before regenerating.

## Resolve before full generation

Record:

- Exact source artwork and whether manufacturing must preserve it exactly.
- Overall dimensions and the dimension that has authority when scaling, such as hole-center spacing.
- Main-plate, tile-backing, cap, insert, skin, pocket, and relief dimensions that apply.
- Assembly mode: fused, layer-change tile, keyed caps/inserts, or another explicit construction.
- Fit assumptions: process, material, nozzle, and per-side clearances. Treat example clearances from prior jobs as starting hypotheses, not universal values.
- Mounting mode and hardware dimensions, tolerances, positions, polarity/orientation, insertion stage, and safety notes.
- Printer, usable bed, plate surface, nozzle, layer height, first layer, materials, colors, build-plate membership, and desired settings template.
- Deliverables and whether an existing accepted variant must remain untouched.

Ask only for unresolved information that changes geometry, fit, safety, or packaging. Otherwise use explicit, editable defaults and label them as assumptions.

## Change discipline

- Update the spec first, then regenerate. Do not patch derived meshes.
- For a narrow change, compare geometry hashes or bounding boxes and prove unaffected parts stayed unchanged.
- Keep one generator. Put project-specific values in the spec or a small adapter, not duplicated `v2`, `v3`, and `final-final` scripts.
- Use named variants for structurally different mounting or assembly approaches. Include a `supersedes` or `derived_from` note in the manifest.
- Generate a section view or test coupon before a full package when clearances, pause insertion, thin skins, or material behavior are uncertain.

## Approval fields

`visual_direction_locked` means any concept exploration has selected a direction. It does not approve dimensions.

`manufacturing_spec_locked` means critical dimensions, assembly, mounting, printer, and plate organization are resolved enough to generate. It does not prove manufacturability.

`final_package_accepted` is set only after programmatic validation and Bambu Studio acceptance. The user retains the decision to physically print.

