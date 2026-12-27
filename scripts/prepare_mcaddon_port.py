#!/usr/bin/env python3
"""Create a Java project variant with Bedrock resource-pack assets imported."""

from __future__ import annotations

import argparse
import io
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath


def resolve_texture(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return next((path for item in value if (path := resolve_texture(item))), None)
    if isinstance(value, dict):
        for key in ("path", "textures", "variations"):
            if key in value and (path := resolve_texture(value[key])):
                return path
    return None


def safe_resource_path(value: str) -> PurePosixPath | None:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        return None
    return path


def copy_bedrock_assets(pack: zipfile.ZipFile, project: Path) -> tuple[int, int, int, int]:
    names = set(pack.namelist())
    native_texture_root = project / "src/main/resources/assets/phys/textures"
    mapped_blocks = 0
    mapped_items = 0

    for texture_type, catalog_path in (
        ("block", "textures/terrain_texture.json"),
        ("item", "textures/item_texture.json"),
    ):
        if catalog_path not in names:
            raise ValueError(f"Resource pack is missing {catalog_path}")
        catalog = json.loads(pack.read(catalog_path))
        texture_data = catalog.get("texture_data", {})
        native_dir = native_texture_root / texture_type
        for target in native_dir.glob("*.png"):
            entry = texture_data.get(f"phys_{target.stem}")
            source = resolve_texture(entry.get("textures")) if isinstance(entry, dict) else None
            source_path = safe_resource_path(f"{source}.png") if source else None
            if source_path and str(source_path) in names:
                target.write_bytes(pack.read(str(source_path)))
                if texture_type == "block":
                    mapped_blocks += 1
                else:
                    mapped_items += 1

    copied_textures = 0
    for name in sorted(names):
        path = safe_resource_path(name)
        if not path or not name.startswith("textures/") or not name.lower().endswith(".png"):
            continue
        target = native_texture_root / "mcaddon" / Path(*path.parts[1:])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pack.read(name))
        copied_textures += 1

    copied_sounds = 0
    for name in sorted(names):
        path = safe_resource_path(name)
        if not path or not name.startswith("sounds/") or not name.lower().endswith(".ogg"):
            continue
        target = project / "src/main/resources/assets/phys/sounds/mcaddon" / Path(*path.parts[1:])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pack.read(name))
        copied_sounds += 1

    return mapped_blocks, mapped_items, copied_textures, copied_sounds


def verify_content_coverage(behavior_pack: zipfile.ZipFile, project: Path) -> tuple[int, int]:
    java_content = project / "src/main/resources/phys_content.tsv"
    if not java_content.is_file():
        raise ValueError(f"Java project is missing {java_content}")
    java_blocks: set[str] = set()
    java_items: set[str] = set()
    for line in java_content.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if fields[0] == "block":
            java_blocks.add(fields[1])
        elif fields[0] == "item":
            java_items.add(fields[1])

    bedrock_blocks = {
        PurePosixPath(name).stem
        for name in behavior_pack.namelist()
        if name.startswith("blocks/") and name.endswith(".json")
    }
    bedrock_items = {
        PurePosixPath(name).stem
        for name in behavior_pack.namelist()
        if name.startswith("items/") and name.endswith(".json")
    }
    missing_blocks = bedrock_blocks - java_blocks
    missing_items = bedrock_items - java_items
    if missing_blocks or missing_items:
        raise ValueError(
            f"Java registry is missing Bedrock content: blocks={sorted(missing_blocks)}, "
            f"items={sorted(missing_items)}"
        )
    return len(bedrock_blocks), len(bedrock_items)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True, help="Unpacked Java project")
    parser.add_argument("--output", type=Path, required=True, help="Output Java port project")
    parser.add_argument("--mcaddon", type=Path, required=True)
    args = parser.parse_args()

    if args.output.exists():
        raise FileExistsError(f"Output directory already exists: {args.output}")
    shutil.copytree(args.project, args.output)

    with zipfile.ZipFile(args.mcaddon) as addon:
        behavior_bytes = addon.read("Physics_BP.mcpack")
        resource_bytes = addon.read("Physics_RP.mcpack")
    with zipfile.ZipFile(io.BytesIO(behavior_bytes)) as behavior_pack:
        blocks, items = verify_content_coverage(behavior_pack, args.project)
    with zipfile.ZipFile(io.BytesIO(resource_bytes)) as resource_pack:
        mapped_blocks, mapped_items, textures, sounds = copy_bedrock_assets(resource_pack, args.output)

    note = (
        "Physics Realism Bedrock-to-Java resource import\n"
        f"Java project registry covers Bedrock block IDs: {blocks}\n"
        f"Java project registry covers Bedrock item IDs: {items}\n"
        f"Mapped Bedrock textures onto Java block assets: {mapped_blocks}\n"
        f"Mapped Bedrock textures onto Java item assets: {mapped_items}\n"
        f"Copied additional Bedrock textures: {textures}\n"
        f"Copied Bedrock audio files: {sounds}\n"
        "Gameplay code is the Java ZIP project. Bedrock JavaScript behavior is not included.\n"
    )
    metadata = args.output / "src/main/resources/assets/phys/mcaddon-port.txt"
    metadata.parent.mkdir(parents=True, exist_ok=True)
    metadata.write_text(note, encoding="utf-8")
    print(note, end="")


if __name__ == "__main__":
    main()
