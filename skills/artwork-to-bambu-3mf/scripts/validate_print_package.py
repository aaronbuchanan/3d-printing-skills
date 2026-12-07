#!/usr/bin/env python3
"""Validate a project spec, native Bambu 3MF, STL directory, and ZIP package."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
NS = {"m": CORE}


def parse_transform(raw: str | None) -> tuple[float, ...]:
    if not raw:
        return (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
    values = tuple(float(value) for value in raw.split())
    if len(values) != 12:
        raise ValueError(f"Expected 12 transform values, found {len(values)}")
    return values


def apply_transform(point: tuple[float, float, float], matrix: tuple[float, ...]):
    x, y, z = point
    return (
        x * matrix[0] + y * matrix[3] + z * matrix[6] + matrix[9],
        x * matrix[1] + y * matrix[4] + z * matrix[7] + matrix[10],
        x * matrix[2] + y * matrix[5] + z * matrix[8] + matrix[11],
    )


def metadata_value(parent: ET.Element, key: str) -> str | None:
    for node in parent.findall("metadata"):
        if node.get("key") == key:
            return node.get("value")
    return None


def positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def validate_spec(spec: dict, allow_unlocked: bool, errors: list[str], warnings: list[str]):
    if spec.get("schema_version") != 1:
        errors.append("project-spec schema_version must be 1")
    project = spec.get("project", {})
    if not str(project.get("name", "")).strip() or project.get("name") == "REPLACE_ME":
        errors.append("project.name is not set")
    if project.get("units") != "mm":
        errors.append("project.units must be mm")

    approvals = spec.get("approvals", {})
    if not allow_unlocked and not approvals.get("manufacturing_spec_locked"):
        errors.append("manufacturing_spec_locked is false")

    geometry = spec.get("geometry", {})
    for key, value in geometry.items():
        if key == "authoritative_dimension" or value is None:
            continue
        if not positive(value):
            errors.append(f"geometry.{key} must be positive when set")
    authority = geometry.get("authoritative_dimension")
    if authority == "overall_size":
        for key in ("overall_width", "overall_height"):
            if not positive(geometry.get(key)):
                errors.append(f"geometry.{key} is required by overall_size authority")
    elif authority == "hole_center_spacing" and not positive(
        geometry.get("hole_center_spacing")
    ):
        errors.append("geometry.hole_center_spacing is required by its authority")

    assembly_mode = spec.get("assembly", {}).get("mode")
    if assembly_mode not in {"keyed_parts", "layer_change", "fused", "mixed"}:
        errors.append(f"Unsupported assembly.mode: {assembly_mode!r}")

    printing = spec.get("printing", {})
    for key in ("bed_width", "bed_height", "nozzle_diameter", "layer_height"):
        if not positive(printing.get(key)):
            errors.append(f"printing.{key} must be positive")
    for change in printing.get("color_changes", []):
        z_mm = change.get("z_mm")
        if not positive(z_mm):
            errors.append("Every color change requires positive z_mm")
    for pause in printing.get("hardware_pauses", []):
        if not positive(pause.get("nominal_z_mm")):
            errors.append("Every hardware pause requires positive nominal_z_mm")
        if not pause.get("slice_verified", False):
            warnings.append("A hardware pause has not been slice-verified")

    mounting = spec.get("mounting", {})
    if mounting.get("mode") == "embedded_magnet":
        magnets = mounting.get("magnets", {})
        required = (
            "diameter",
            "depth",
            "diameter_clearance",
            "depth_clearance",
            "printed_floor",
            "printed_roof",
        )
        for key in required:
            value = magnets.get(key)
            if key.endswith("clearance"):
                if not isinstance(value, (int, float)) or value < 0:
                    errors.append(f"mounting.magnets.{key} must be nonnegative")
            elif not positive(value):
                errors.append(f"mounting.magnets.{key} must be positive")
        positions = magnets.get("positions", [])
        if not positions:
            errors.append("Embedded magnets require positions")
        if all(isinstance(magnets.get(key), (int, float)) for key in required):
            cavity_height = magnets["depth"] + magnets["depth_clearance"]
            required_thickness = (
                magnets["printed_floor"] + cavity_height + magnets["printed_roof"]
            )
            plate_thickness = geometry.get("main_plate_thickness")
            if positive(plate_thickness) and required_thickness > plate_thickness + 1e-6:
                errors.append("Embedded magnet floor+cavity+roof exceeds main plate thickness")
            radius = (magnets["diameter"] + magnets["diameter_clearance"]) / 2
            width = geometry.get("overall_width")
            height = geometry.get("overall_height")
            parsed_positions = []
            for position in positions:
                try:
                    x, y = float(position[0]), float(position[1])
                    parsed_positions.append((x, y))
                except (TypeError, ValueError, IndexError):
                    errors.append(f"Invalid magnet position: {position!r}")
                    continue
                if positive(width) and abs(x) + radius >= width / 2:
                    errors.append(f"Magnet at {(x, y)} crosses the side edge")
                if positive(height) and abs(y) + radius >= height / 2:
                    errors.append(f"Magnet at {(x, y)} crosses the top/bottom edge")
            diameter = radius * 2
            for index, first in enumerate(parsed_positions):
                for second in parsed_positions[index + 1 :]:
                    wall = math.dist(first, second) - diameter
                    if wall <= 0:
                        errors.append(f"Magnet cavities overlap: {first} and {second}")


def validate_zip(path: Path, label: str, errors: list[str], report: dict):
    if not path.is_file():
        errors.append(f"{label} not found: {path}")
        return
    try:
        with zipfile.ZipFile(path) as archive:
            broken = archive.testzip()
            if broken:
                errors.append(f"{label} has corrupt member: {broken}")
            report[f"{label}_members"] = len(archive.namelist())
    except zipfile.BadZipFile as error:
        errors.append(f"{label} is not a valid ZIP: {error}")


def submodel_bounds(archive: zipfile.ZipFile, path: str):
    root = ET.fromstring(archive.read(path.lstrip("/")))
    points = []
    for vertex in root.findall(".//m:vertex", NS):
        points.append(
            (
                float(vertex.get("x", "0")),
                float(vertex.get("y", "0")),
                float(vertex.get("z", "0")),
            )
        )
    if not points:
        raise ValueError(f"No vertices in {path}")
    xs, ys, zs = zip(*points)
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def transformed_bounds(local_bounds, matrix):
    x0, x1, y0, y1, z0, z1 = local_bounds
    corners = [
        apply_transform((x, y, z), matrix)
        for x in (x0, x1)
        for y in (y0, y1)
        for z in (z0, z1)
    ]
    xs, ys, zs = zip(*corners)
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def validate_bambu(
    path: Path, spec: dict, errors: list[str], warnings: list[str], report: dict
):
    required = {
        "3D/3dmodel.model",
        "3D/_rels/3dmodel.model.rels",
        "Metadata/model_settings.config",
        "Metadata/project_settings.config",
    }
    with zipfile.ZipFile(path) as archive:
        broken = archive.testzip()
        if broken:
            errors.append(f"Bambu 3MF has corrupt member: {broken}")
        names = set(archive.namelist())
        missing = sorted(required - names)
        if missing:
            errors.append(f"Bambu 3MF is missing: {missing}")
            return
        main = ET.fromstring(archive.read("3D/3dmodel.model"))
        if main.get("unit") != "millimeter":
            errors.append("Bambu main model unit is not millimeter")
        settings = ET.fromstring(archive.read("Metadata/model_settings.config"))
        object_entries = settings.findall("object")
        object_names = {
            entry.get("id", ""): metadata_value(entry, "name") or ""
            for entry in object_entries
        }
        plates = []
        assigned_ids = []
        object_plate_offsets: dict[str, float] = {}
        for plate in settings.findall("plate"):
            ids = []
            for instance in plate.findall("model_instance"):
                object_id = metadata_value(instance, "object_id")
                if object_id:
                    ids.append(object_id)
            assigned_ids.extend(ids)
            origin_x_raw = metadata_value(plate, "codex_plate_origin_x")
            origin_x = float(origin_x_raw) if origin_x_raw is not None else 0.0
            for object_id in ids:
                object_plate_offsets[object_id] = origin_x
            plates.append(
                {
                    "id": metadata_value(plate, "plater_id"),
                    "name": metadata_value(plate, "plater_name"),
                    "object_ids": ids,
                    "object_names": [object_names.get(value, "") for value in ids],
                    "origin_x": origin_x,
                }
            )
        if len(assigned_ids) != len(set(assigned_ids)):
            errors.append("At least one Bambu object belongs to multiple plates")
        if set(assigned_ids) != set(object_names):
            missing_ids = sorted(set(object_names) - set(assigned_ids))
            extra_ids = sorted(set(assigned_ids) - set(object_names))
            errors.append(
                f"Bambu plate membership mismatch; unassigned={missing_ids}, unknown={extra_ids}"
            )
        report["bambu_plates"] = plates
        report["bambu_object_count"] = len(object_names)
        if len(plates) > 1:
            try:
                project_settings = json.loads(
                    archive.read("Metadata/project_settings.config").decode("utf-8")
                )
            except (UnicodeDecodeError, json.JSONDecodeError):
                project_settings = None
            if not isinstance(project_settings, dict) or not project_settings:
                errors.append(
                    "Multi-plate Bambu project lacks a populated target-printer "
                    "project_settings.config"
                )
            for plate in settings.findall("plate"):
                plate_id = metadata_value(plate, "plater_id") or "?"
                for key in (
                    "thumbnail_file",
                    "thumbnail_no_light_file",
                    "top_file",
                    "pick_file",
                ):
                    member = metadata_value(plate, key)
                    if not member or member not in names:
                        errors.append(
                            f"Bambu plate {plate_id} lacks required preview member {key}"
                        )

        expected = spec.get("printing", {}).get("plate_assignments", [])
        if expected:
            if len(expected) != len(plates):
                errors.append(
                    f"Expected {len(expected)} Bambu plates from spec, found {len(plates)}"
                )
            for index, expectation in enumerate(expected):
                if index >= len(plates):
                    break
                plate = plates[index]
                expected_count = expectation.get("expected_count")
                if expected_count is not None and len(plate["object_ids"]) != expected_count:
                    errors.append(
                        f"Plate {index + 1} expected {expected_count} objects, "
                        f"found {len(plate['object_ids'])}"
                    )
                for pattern in expectation.get("required_name_patterns", []):
                    if not any(
                        re.search(pattern, name, re.IGNORECASE)
                        for name in plate["object_names"]
                    ):
                        errors.append(
                            f"Plate {index + 1} lacks object matching {pattern!r}"
                        )

        resources = main.find("m:resources", NS)
        build = main.find("m:build", NS)
        if resources is None or build is None:
            errors.append("Bambu main model lacks resources or build")
            return
        wrappers = {
            obj.get("id", ""): obj for obj in resources.findall("m:object", NS)
        }
        build_transforms = {
            item.get("objectid", ""): parse_transform(item.get("transform"))
            for item in build.findall("m:item", NS)
        }
        bed_width = float(spec.get("printing", {}).get("bed_width", 0))
        bed_height = float(spec.get("printing", {}).get("bed_height", 0))
        object_bounds = {}
        for object_id, wrapper in wrappers.items():
            component = wrapper.find("./m:components/m:component", NS)
            if component is None:
                errors.append(f"Bambu wrapper {object_id} lacks a component")
                continue
            path_attr = f"{{{PRODUCTION}}}path"
            subpath = component.get(path_attr)
            if not subpath or subpath.lstrip("/") not in names:
                errors.append(f"Bambu wrapper {object_id} has missing submodel {subpath!r}")
                continue
            local = submodel_bounds(archive, subpath)
            matrix = build_transforms.get(object_id)
            if matrix is None:
                errors.append(f"Bambu wrapper {object_id} is absent from build")
                continue
            global_bounds = transformed_bounds(local, matrix)
            origin_x = object_plate_offsets.get(object_id, 0.0)
            x0, x1, y0, y1, z0, z1 = global_bounds
            local_bounds = (x0 - origin_x, x1 - origin_x, y0, y1, z0, z1)
            object_bounds[object_names.get(object_id, object_id)] = local_bounds
            x0, x1, y0, y1, z0, _z1 = local_bounds
            if abs(z0) > 0.001:
                errors.append(
                    f"Object {object_names.get(object_id, object_id)!r} has min Z {z0:.6f}"
                )
            if min(x0, y0) < -0.001 or x1 > bed_width + 0.001 or y1 > bed_height + 0.001:
                errors.append(
                    f"Object {object_names.get(object_id, object_id)!r} exceeds bed bounds"
                )
        report["bambu_object_bounds"] = object_bounds
        if "Metadata/slice_info.config" not in names:
            warnings.append("Bambu project has no slice_info.config")


def validate_stls(
    directory: Path,
    require_tooling: bool,
    errors: list[str],
    warnings: list[str],
    report: dict,
):
    stls = sorted(directory.glob("*.stl"))
    if not stls:
        errors.append(f"No STL files found in {directory}")
        return
    try:
        import trimesh  # type: ignore
    except ImportError:
        message = "trimesh is unavailable; STL manifold checks were not run"
        (errors if require_tooling else warnings).append(message)
        return
    details = []

    def component_count(mesh) -> int:
        """Count face-connected components without optional graph packages."""
        face_total = len(mesh.faces)
        parents = list(range(face_total))

        def find(value: int) -> int:
            while parents[value] != value:
                parents[value] = parents[parents[value]]
                value = parents[value]
            return value

        def union(first: int, second: int) -> None:
            root_first = find(first)
            root_second = find(second)
            if root_first != root_second:
                parents[root_second] = root_first

        edge_owner: dict[tuple[int, int], int] = {}
        for face_index, face in enumerate(mesh.faces):
            for start, end in ((face[0], face[1]), (face[1], face[2]), (face[2], face[0])):
                edge = tuple(sorted((int(start), int(end))))
                previous = edge_owner.setdefault(edge, face_index)
                union(face_index, previous)
        return len({find(index) for index in range(face_total)})

    for path in stls:
        loaded = trimesh.load_mesh(path, process=True)
        if not isinstance(loaded, trimesh.Trimesh):
            errors.append(f"STL {path.name} did not load as one Trimesh")
            continue
        # STL stores triangles independently and commonly duplicates every
        # shared vertex. Merge those representation-level duplicates before
        # connectivity or watertightness checks.
        loaded.merge_vertices()
        loaded.remove_unreferenced_vertices()
        components = component_count(loaded)
        item = {
            "name": path.name,
            "watertight": bool(loaded.is_watertight),
            "winding_consistent": bool(loaded.is_winding_consistent),
            "components": components,
            "volume": float(loaded.volume),
            "min_z": float(loaded.bounds[0][2]),
        }
        details.append(item)
        if not item["watertight"]:
            errors.append(f"STL {path.name} is not watertight")
        if not item["winding_consistent"]:
            errors.append(f"STL {path.name} has inconsistent winding")
        if item["components"] != 1:
            errors.append(f"STL {path.name} has {item['components']} components")
        if item["volume"] <= 0:
            errors.append(f"STL {path.name} has nonpositive volume")
        if abs(item["min_z"]) > 0.001:
            errors.append(f"STL {path.name} has min Z {item['min_z']:.6f}")
    report["stls"] = details


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--bambu", type=Path)
    parser.add_argument("--stl-dir", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--allow-unlocked-spec", action="store_true")
    parser.add_argument("--require-mesh-tooling", action="store_true")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    report: dict = {}
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"Unable to read spec: {error}")
    validate_spec(spec, args.allow_unlocked_spec, errors, warnings)

    if args.bambu:
        if not args.bambu.is_file():
            errors.append(f"Bambu project not found: {args.bambu}")
        else:
            try:
                validate_bambu(args.bambu, spec, errors, warnings, report)
            except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError) as error:
                errors.append(f"Bambu validation failed: {error}")
    if args.stl_dir:
        validate_stls(
            args.stl_dir,
            args.require_mesh_tooling,
            errors,
            warnings,
            report,
        )
    if args.archive:
        validate_zip(args.archive, "archive", errors, report)

    report["ok"] = not errors
    report["errors"] = errors
    report["warnings"] = warnings
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding="utf-8")
    print(payload, end="")
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
