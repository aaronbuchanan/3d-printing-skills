#!/usr/bin/env python3
"""Convert a direct-mesh multi-object 3MF into a native multi-plate Bambu project."""

from __future__ import annotations

import argparse
import copy
import json
import re
import tempfile
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
NS = {"m": CORE}
ET.register_namespace("", CORE)
ET.register_namespace("p", PRODUCTION)


@dataclass
class MeshObject:
    name: str
    mesh: ET.Element
    source_center: tuple[float, float]
    size: tuple[float, float, float]
    plate_index: int = -1
    placement: tuple[float, float, float] = (0.0, 0.0, 0.0)


def clean_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_. -]+", "_", value).strip() or "unnamed_part"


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


def vertices(mesh: ET.Element) -> list[ET.Element]:
    result = mesh.findall("./m:mesh/m:vertices/m:vertex", NS)
    if not result:
        raise ValueError(f"Object {mesh.get('id')} has no direct mesh vertices")
    return result


def bounds(mesh: ET.Element) -> tuple[float, float, float, float, float, float]:
    points = [
        (
            float(vertex.get("x", "0")),
            float(vertex.get("y", "0")),
            float(vertex.get("z", "0")),
        )
        for vertex in vertices(mesh)
    ]
    xs, ys, zs = zip(*points)
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def triangle_count(mesh: ET.Element) -> int:
    return len(mesh.findall("./m:mesh/m:triangles/m:triangle", NS))


def load_direct_meshes(source: Path) -> tuple[list[MeshObject], bytes]:
    with zipfile.ZipFile(source) as archive:
        model_bytes = archive.read("3D/3dmodel.model")
    model = ET.fromstring(model_bytes)
    resources = model.find("m:resources", NS)
    build = model.find("m:build", NS)
    if resources is None or build is None:
        raise ValueError("Source 3MF is missing resources or build data")
    resource_objects = {
        obj.get("id", ""): obj for obj in resources.findall("m:object", NS)
    }
    result: list[MeshObject] = []
    for index, item in enumerate(build.findall("m:item", NS), start=1):
        object_id = item.get("objectid", "")
        source_object = resource_objects.get(object_id)
        if source_object is None or source_object.find("m:mesh", NS) is None:
            raise ValueError(
                "Source must contain direct mesh build objects; component-only input "
                f"is unsupported (object {object_id})"
            )
        mesh = copy.deepcopy(source_object)
        matrix = parse_transform(item.get("transform"))
        for vertex in vertices(mesh):
            point = apply_transform(
                (
                    float(vertex.get("x", "0")),
                    float(vertex.get("y", "0")),
                    float(vertex.get("z", "0")),
                ),
                matrix,
            )
            vertex.set("x", f"{point[0]:.6f}")
            vertex.set("y", f"{point[1]:.6f}")
            vertex.set("z", f"{point[2]:.6f}")
        x0, x1, y0, y1, z0, z1 = bounds(mesh)
        name = clean_name(mesh.get("name", f"object_{index}"))
        mesh.set("name", name)
        result.append(
            MeshObject(
                name=name,
                mesh=mesh,
                source_center=((x0 + x1) / 2, (y0 + y1) / 2),
                size=(x1 - x0, y1 - y0, z1 - z0),
            )
        )
    if not result:
        raise ValueError("Source 3MF has no build objects")
    return result, model_bytes


def load_layout(path: Path) -> dict:
    layout = json.loads(path.read_text(encoding="utf-8"))
    for key in ("bed_width", "bed_height", "plates"):
        if key not in layout:
            raise ValueError(f"Layout is missing {key}")
    if not layout["plates"]:
        raise ValueError("Layout must define at least one plate")
    return layout


def assign_plates(objects: list[MeshObject], layout: dict) -> list[list[MeshObject]]:
    plates: list[list[MeshObject]] = [[] for _ in layout["plates"]]
    for obj in objects:
        matches = []
        for index, plate in enumerate(layout["plates"]):
            patterns = plate.get("match", [])
            if any(re.search(pattern, obj.name, re.IGNORECASE) for pattern in patterns):
                matches.append(index)
        if not matches:
            raise ValueError(f"No plate rule matches object {obj.name!r}")
        obj.plate_index = matches[0]
        plates[matches[0]].append(obj)
    for index, (spec, members) in enumerate(zip(layout["plates"], plates), start=1):
        expected = spec.get("expected_count")
        if expected is not None and len(members) != int(expected):
            raise ValueError(
                f"Plate {index} expected {expected} objects, found {len(members)}"
            )
        if not members:
            raise ValueError(f"Plate {index} has no assigned objects")
    return plates


def place_objects(plates: list[list[MeshObject]], layout: dict) -> None:
    bed_width = float(layout["bed_width"])
    bed_height = float(layout["bed_height"])
    margin = float(layout.get("margin", 8.0))
    gap = float(layout.get("gap", 5.0))
    plate_stride = float(layout.get("plate_stride", bed_width * 1.2))
    for index, objects in enumerate(plates):
        mode = layout["plates"][index].get("layout", "pack")
        if mode == "center":
            if len(objects) != 1:
                raise ValueError("center layout requires exactly one object")
            obj = objects[0]
            obj.placement = (bed_width / 2, bed_height / 2, 0.0)
        elif mode == "preserve":
            for obj in objects:
                obj.placement = (*obj.source_center, 0.0)
        elif mode == "pack":
            cursor_x = margin
            cursor_y = margin
            row_height = 0.0
            for obj in sorted(objects, key=lambda item: item.size[0] * item.size[1], reverse=True):
                width, height, _ = obj.size
                if width > bed_width - 2 * margin or height > bed_height - 2 * margin:
                    raise ValueError(f"Object {obj.name!r} is too large for the declared bed")
                if cursor_x > margin and cursor_x + width > bed_width - margin:
                    cursor_x = margin
                    cursor_y += row_height + gap
                    row_height = 0.0
                if cursor_y + height > bed_height - margin:
                    raise ValueError(f"Objects do not fit on plate {index + 1}")
                obj.placement = (cursor_x + width / 2, cursor_y + height / 2, 0.0)
                cursor_x += width + gap
                row_height = max(row_height, height)
        else:
            raise ValueError(f"Unknown layout mode: {mode}")

        for obj in objects:
            cx, cy, cz = obj.placement
            width, height, _ = obj.size
            if (
                cx - width / 2 < -0.001
                or cy - height / 2 < -0.001
                or cx + width / 2 > bed_width + 0.001
                or cy + height / 2 > bed_height + 0.001
                or abs(cz) > 0.001
            ):
                raise ValueError(f"Object {obj.name!r} is outside plate {index + 1}")
            # Bambu's native multi-plate loader uses both model_settings plate
            # membership and a separate global canvas region for each plate.
            # Keep local bed placement intact, then shift the build transform.
            obj.placement = (cx + index * plate_stride, cy, cz)


def normalize_mesh(obj: MeshObject) -> None:
    x0, x1, y0, y1, z0, _ = bounds(obj.mesh)
    center_x = (x0 + x1) / 2
    center_y = (y0 + y1) / 2
    for vertex in vertices(obj.mesh):
        vertex.set("x", f"{float(vertex.get('x', '0')) - center_x:.6f}")
        vertex.set("y", f"{float(vertex.get('y', '0')) - center_y:.6f}")
        vertex.set("z", f"{float(vertex.get('z', '0')) - z0:.6f}")


def placement_transform(obj: MeshObject) -> str:
    x, y, z = obj.placement
    return f"1 0 0 0 1 0 0 0 1 {x:.6f} {y:.6f} {z:.6f}"


def metadata(parent: ET.Element, key: str, value: str) -> None:
    ET.SubElement(parent, "metadata", {"key": key, "value": value})


def build_native_models(
    objects: list[MeshObject], application: str
) -> tuple[bytes, dict[str, bytes], bytes, list[tuple[str, str, MeshObject]]]:
    main = ET.Element(
        f"{{{CORE}}}model",
        {
            "unit": "millimeter",
            "{http://www.w3.org/XML/1998/namespace}lang": "en-US",
            "requiredextensions": "p",
        },
    )
    main.set("xmlns:BambuStudio", "http://schemas.bambulab.com/package/2021")
    ET.SubElement(main, f"{{{CORE}}}metadata", {"name": "Application"}).text = application
    ET.SubElement(
        main, f"{{{CORE}}}metadata", {"name": "BambuStudio:3mfVersion"}
    ).text = "1"
    resources = ET.SubElement(main, f"{{{CORE}}}resources")
    build = ET.SubElement(
        main, f"{{{CORE}}}build", {f"{{{PRODUCTION}}}UUID": str(uuid.uuid4())}
    )

    submodels: dict[str, bytes] = {}
    relationships = []
    entries: list[tuple[str, str, MeshObject]] = []
    for index, obj in enumerate(objects, start=1):
        normalize_mesh(obj)
        part_id = str(index * 2 - 1)
        root_id = str(index * 2)
        filename = f"3D/Objects/object_{index}.model"
        mesh = obj.mesh
        mesh.set("id", part_id)
        mesh.set("type", "model")
        mesh.set(f"{{{PRODUCTION}}}UUID", str(uuid.uuid4()))
        mesh.attrib.pop("pid", None)
        mesh.attrib.pop("pindex", None)

        wrapper = ET.SubElement(
            resources,
            f"{{{CORE}}}object",
            {"id": root_id, "type": "model", f"{{{PRODUCTION}}}UUID": str(uuid.uuid4())},
        )
        components = ET.SubElement(wrapper, f"{{{CORE}}}components")
        ET.SubElement(
            components,
            f"{{{CORE}}}component",
            {
                "objectid": part_id,
                f"{{{PRODUCTION}}}path": f"/{filename}",
                f"{{{PRODUCTION}}}UUID": str(uuid.uuid4()),
                "transform": "1 0 0 0 1 0 0 0 1 0 0 0",
            },
        )
        ET.SubElement(
            build,
            f"{{{CORE}}}item",
            {
                "objectid": root_id,
                f"{{{PRODUCTION}}}UUID": str(uuid.uuid4()),
                "transform": placement_transform(obj),
                "printable": "1",
            },
        )

        submodel = ET.Element(
            f"{{{CORE}}}model",
            {
                "unit": "millimeter",
                "{http://www.w3.org/XML/1998/namespace}lang": "en-US",
                "requiredextensions": "p",
            },
        )
        submodel.set("xmlns:BambuStudio", "http://schemas.bambulab.com/package/2021")
        ET.SubElement(
            submodel, f"{{{CORE}}}metadata", {"name": "BambuStudio:3mfVersion"}
        ).text = "1"
        sub_resources = ET.SubElement(submodel, f"{{{CORE}}}resources")
        sub_resources.append(mesh)
        ET.SubElement(submodel, f"{{{CORE}}}build")
        ET.indent(submodel, space=" ")
        submodels[filename] = ET.tostring(
            submodel, encoding="utf-8", xml_declaration=True
        )
        relationships.append(
            f' <Relationship Target="/{filename}" Id="rel-{index}" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        )
        entries.append((root_id, part_id, obj))

    ET.indent(main, space=" ")
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        + "\n".join(relationships)
        + "\n</Relationships>\n"
    ).encode("utf-8")
    return ET.tostring(main, encoding="utf-8", xml_declaration=True), submodels, rels, entries


def model_settings(
    entries: list[tuple[str, str, MeshObject]],
    layout: dict,
    include_plate_previews: bool,
) -> bytes:
    config = ET.Element("config")
    for root_id, part_id, obj in entries:
        faces = str(triangle_count(obj.mesh))
        entry = ET.SubElement(config, "object", {"id": root_id})
        metadata(entry, "name", obj.name)
        metadata(entry, "extruder", "1")
        ET.SubElement(entry, "metadata", {"face_count": faces})
        part = ET.SubElement(entry, "part", {"id": part_id, "subtype": "normal_part"})
        metadata(part, "name", obj.name)
        metadata(part, "matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")
        metadata(part, "source_file", "generated-native-project.3mf")
        ET.SubElement(part, "mesh_stat", {"face_count": faces})

    identify_id = 1000
    for plate_index, plate_spec in enumerate(layout["plates"]):
        plate = ET.SubElement(config, "plate")
        metadata(plate, "plater_id", str(plate_index + 1))
        metadata(plate, "plater_name", str(plate_spec["name"]))
        metadata(plate, "locked", "false")
        plate_stride = float(layout.get("plate_stride", float(layout["bed_width"]) * 1.2))
        metadata(plate, "codex_plate_origin_x", f"{plate_index * plate_stride:.6f}")
        plate_entries = [entry for entry in entries if entry[2].plate_index == plate_index]
        metadata(plate, "filament_map_mode", "Auto For Flush")
        metadata(plate, "filament_maps", " ".join("1" for _ in plate_entries))
        metadata(plate, "filament_volume_maps", " ".join("0" for _ in plate_entries))
        if include_plate_previews:
            plate_id = plate_index + 1
            metadata(plate, "thumbnail_file", f"Metadata/plate_{plate_id}.png")
            metadata(
                plate,
                "thumbnail_no_light_file",
                f"Metadata/plate_no_light_{plate_id}.png",
            )
            metadata(plate, "top_file", f"Metadata/top_{plate_id}.png")
            metadata(plate, "pick_file", f"Metadata/pick_{plate_id}.png")
        for root_id, _part_id, _obj in plate_entries:
            identify_id += 1
            instance = ET.SubElement(plate, "model_instance")
            metadata(instance, "object_id", root_id)
            metadata(instance, "instance_id", "0")
            metadata(instance, "identify_id", str(identify_id))

    assemble = ET.SubElement(config, "assemble")
    for root_id, _part_id, obj in entries:
        ET.SubElement(
            assemble,
            "assemble_item",
            {
                "object_id": root_id,
                "instance_id": "0",
                "transform": placement_transform(obj),
                "offset": "0 0 0",
            },
        )
    ET.indent(config, space="  ")
    return ET.tostring(config, encoding="utf-8", xml_declaration=True)


def template_assets(template: Path | None, plate_count: int):
    project_settings = b"{}\n"
    slice_info = b"<?xml version='1.0' encoding='UTF-8'?><config/>"
    images: dict[str, bytes] = {}
    application = "BambuStudio"
    if template is None:
        return project_settings, slice_info, images, application
    with zipfile.ZipFile(template) as archive:
        names = set(archive.namelist())
        if "Metadata/project_settings.config" in names:
            project_settings = archive.read("Metadata/project_settings.config")
        if "Metadata/slice_info.config" in names:
            slice_info = archive.read("Metadata/slice_info.config")
        if "3D/3dmodel.model" in names:
            root = ET.fromstring(archive.read("3D/3dmodel.model"))
            for node in root.findall("m:metadata", NS):
                if node.get("name") == "Application" and node.text:
                    application = node.text
        for prefix in ("plate", "plate_no_light", "top", "pick"):
            source_name = f"Metadata/{prefix}_1.png"
            if source_name in names:
                payload = archive.read(source_name)
                for plate_id in range(1, plate_count + 1):
                    images[f"Metadata/{prefix}_{plate_id}.png"] = payload
    return project_settings, slice_info, images, application


def package(source: Path, destination: Path, layout_path: Path, template: Path | None):
    layout = load_layout(layout_path)
    objects, _ = load_direct_meshes(source)
    plates = assign_plates(objects, layout)
    if len(plates) > 1 and template is None:
        raise ValueError(
            "Multi-plate Bambu output requires --project-settings-template "
            "pointing to a target-printer Bambu Studio .3mf project. This avoids "
            "creating an archive that declares plates but opens as one bed."
        )
    place_objects(plates, layout)
    project_settings, slice_info, images, application = template_assets(
        template, len(plates)
    )
    main_model, submodels, relationships, entries = build_native_models(
        objects, application
    )
    settings = model_settings(entries, layout, include_plate_previews=bool(images))

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, suffix=".3mf", delete=False
    ) as handle:
        temp_path = Path(handle.name)
    try:
        with zipfile.ZipFile(source) as source_archive, zipfile.ZipFile(
            temp_path, "w", zipfile.ZIP_DEFLATED
        ) as output:
            for item in source_archive.infolist():
                name = item.filename
                if (
                    name == "3D/3dmodel.model"
                    or name == "3D/_rels/3dmodel.model.rels"
                    or name.startswith("3D/Objects/")
                    or name.startswith("Metadata/")
                ):
                    continue
                output.writestr(copy.copy(item), source_archive.read(name))
            output.writestr("3D/3dmodel.model", main_model)
            output.writestr("3D/_rels/3dmodel.model.rels", relationships)
            for name, payload in submodels.items():
                output.writestr(name, payload)
            output.writestr("Metadata/model_settings.config", settings)
            output.writestr("Metadata/project_settings.config", project_settings)
            output.writestr("Metadata/slice_info.config", slice_info)
            for name, payload in images.items():
                output.writestr(name, payload)
        with zipfile.ZipFile(temp_path) as archive:
            broken = archive.testzip()
            if broken:
                raise RuntimeError(f"Corrupt archive member: {broken}")
        temp_path.replace(destination)
    finally:
        temp_path.unlink(missing_ok=True)

    counts = [len(plate) for plate in plates]
    print(json.dumps({"destination": str(destination), "plate_counts": counts}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--layout", type=Path, required=True)
    parser.add_argument(
        "--project-settings-template",
        type=Path,
        help=(
            "Known-good Bambu .3mf for the target printer/profile; required "
            "for multi-plate output"
        ),
    )
    args = parser.parse_args()
    package(
        args.source.resolve(),
        args.destination.resolve(),
        args.layout.resolve(),
        args.project_settings_template.resolve()
        if args.project_settings_template
        else None,
    )


if __name__ == "__main__":
    main()
