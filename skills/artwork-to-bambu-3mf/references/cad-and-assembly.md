# Parametric CAD and assembly

## Geometry invariants

- Scale related imported faces about one shared origin; scaling each face about itself destroys registration.
- Normalize face orientation before positive extrusion.
- Repair invalid faces, then rebuild surfaces from the outer wire plus meaningful inner wires. Microscopic inner contours can break triangulation; inspect before filtering and record the threshold used.
- Ground every independently printable object by translating `-bounding_box.min.Z` after final booleans.
- Give every export a stable semantic name and preserve that name in STL, STEP, 3MF, manifest, and Bambu plate membership.
- Treat a CAD kernel's wrapper/compsolid as distinct from a single solid. Normalize only when the result truly contains one intended solid.

## Assembly patterns

For keyed multicolor artwork, consider:

- Main-plate pockets enlarged by a process-specific clearance.
- Colored caps with matching pocket clearance.
- Contrasting inserts with a hidden carrier.
- A concealed cap skin so counters in letters such as A, P, or R remain connected.
- Concealed locator pins through the skin so disconnected artwork stays registered.

Verify that each intended printable part round-trips as one connected mesh. Do not accept extra solids merely because the assembled appearance looks correct.

For a single layer-change tile, make the backing a fresh planar face when imported compound-path metadata produces a depression or floating substrate. Unite the exact-vector relief above the declared change plane and verify the backing has broad bed contact.

## Mounting and embedded hardware

Parameterize screw holes, counterbores, magnet pockets, and sealed cavities. For embedded magnets validate:

- Actual cavity diameter/depth including clearance.
- Positive printed floor and roof.
- Side and inter-cavity walls.
- Symmetry and edge clearances.
- Magnet polarity/orientation and safe handling in the guide.
- The sliced last open layer and first roof layer. Do not derive the pause solely from nominal layer arithmetic.

Preserve a previously accepted mounting variant when introducing a stronger alternative. A two-magnet and four-magnet version are distinct manufacturing deliverables.

## Efficient iteration

Export a one-module coupon when fit or color-boundary behavior is unproven. For a narrow relief or thickness change, regenerate from the spec and compare unaffected solids. Avoid full STEP/STL/3MF/archive production until geometry validation passes.

