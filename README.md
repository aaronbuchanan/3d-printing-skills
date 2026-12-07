# 3D Printing Skills

Two Codex skills for designing printable parts and preparing Bambu Studio projects. Install either skill on its own or use both.

| Skill | When to use it |
| --- | --- |
| [Fusion 360 for 3D Printing](skills/fusion-360-printing/SKILL.md) | Model a part in Autodesk Fusion with named dimensions, adjustable clearances, and editable feature history. |
| [Artwork to Bambu 3MF](skills/artwork-to-bambu-3mf/SKILL.md) | Turn vector artwork into a sign, badge, or plate. Includes Python tools for inspecting artwork, arranging build plates, and checking the 3MF package. |

## Install in Codex

Clone the repository and copy either or both folders from `skills/` into `~/.agents/skills/`. Start a new Codex session and invoke a skill by name.

## Example prompts

- `$fusion-360-printing` Model a spacer for a 25 mm tube. Make the wall thickness and fit clearance adjustable so I can tune them after a test print.
- `$artwork-to-bambu-3mf` Turn this SVG into a two-color bike nameplate for a Bambu P1S. Use a raised design and preserve the mounting-hole spacing from the artwork.

Fusion modeling requires access to Autodesk Fusion. For multi-plate Bambu projects, supply a working 3MF from the target printer profile and verify the final slice in Bambu Studio.
