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


def copy_bedrock_assets(pack: zipfile.ZipFile, project: Path) -> tuple[int, int, int]:
    names = set(pack.namelist())
    catalog_path = "textures/terrain_texture.json"
    if catalog_path not in names:
        raise ValueError(f"Resource pack is missing {catalog_path}")

    catalog = json.loads(pack.read(catalog_path))
    texture_data = catalog.get("texture_data", {})
    native_texture_root = project / "src/main/resources/assets/phys/textures"
    mapped = 0

    for texture_type in ("block", "item"):
        native_dir = native_texture_root / texture_type
        for target in native_dir.glob("*.png"):
            key = f"phys_{target.stem}"
            entry = texture_data.get(key)
            source = resolve_texture(entry.get("textures")) if isinstance(entry, dict) else None
            source_path = safe_resource_path(f"{source}.png") if source else None
            if source_path and str(source_path) in names:
                target.write_bytes(pack.read(str(source_path)))
                mapped += 1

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

    return mapped, copied_textures, copied_sounds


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
        resource_bytes = addon.read("Physics_RP.mcpack")
    with zipfile.ZipFile(io.BytesIO(resource_bytes)) as resource_pack:
        mapped, textures, sounds = copy_bedrock_assets(resource_pack, args.output)

    note = (
        "Physics Realism Bedrock resource import\n"
        f"Mapped Bedrock textures onto Java block/item assets: {mapped}\n"
        f"Copied additional Bedrock textures: {textures}\n"
        f"Copied Bedrock audio files: {sounds}\n"
        "Gameplay code is the Java project; Bedrock JavaScript behavior is not included.\n"
    )
    metadata = args.output / "src/main/resources/assets/phys/mcaddon-port.txt"
    metadata.parent.mkdir(parents=True, exist_ok=True)
    metadata.write_text(note, encoding="utf-8")
    print(note, end="")


if __name__ == "__main__":
    main()
