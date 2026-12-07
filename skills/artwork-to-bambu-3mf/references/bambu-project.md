# Native Bambu Studio projects

A generic multi-object 3MF is not automatically a native multi-plate Bambu project. Bambu Studio may collapse objects onto one plate when the archive lacks native external-object relationships, per-object build transforms, and plate membership in `Metadata/model_settings.config`.

## Package programmatically

Create a direct-mesh multi-object source 3MF, then define a layout JSON. Start from `assets/bambu-layout.json` and use regexes that assign every object exactly once.

```bash
python3 scripts/package_bambu_3mf.py \
  source-layout.3mf \
  final-bambu-project.3mf \
  --layout bambu-layout.json \
  --project-settings-template known-good-local-project.3mf
```

The packager supports `center`, `pack`, and `preserve` layout modes. Prefer `center` for one large base and `pack` for many independent parts. `preserve` is appropriate only when the source coordinates are already inside the declared bed. Native Bambu plates occupy separate global canvas regions; `plate_stride` defaults to 1.2 times the bed width and must remain consistent with validation.

A settings template is required for multi-plate output. It supplies populated target-printer/project settings plus the preview members Bambu uses when restoring multiple plates. Create or save a clean project in the installed Bambu Studio version for the intended printer/profile, then pass that `.3mf` as the template. Treat the native archive format as compatibility-sensitive; do not hardcode a Bambu version as proof of current compatibility.

The packager refuses template-free multi-plate output. This is an intentional waste-prevention gate: plate membership metadata alone can look correct in an archive inspection while Bambu Studio still restores one bed with out-of-bounds objects.

## Final acceptance in Bambu Studio

After programmatic validation, open the generated project and verify:

- Expected numbered plate tabs appear separately.
- Each plate has the intended named objects and no duplicates.
- Objects sit on the bed and remain inside the printable region.
- Printer, nozzle, build plate, process, and filament profiles are intentional.
- Slice preview shows the intended backing/relief boundary.
- Manual color changes, pauses, or embedded-hardware insertions occur at the sliced transition, not merely a nominal Z calculation.
- No unexpected repairs, floating parts, reversed surfaces, or one-layer gaps appear.

GUI acceptance is evidence for the inspected local Bambu version and profile, not a promise that every machine/profile combination will slice identically.
