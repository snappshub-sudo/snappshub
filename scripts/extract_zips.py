#!/usr/bin/env python3
"""Safely extract ZIP files from uploads/ into matching extracted/ folders."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

MAX_MEMBERS = 10_000
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024


def _validated_members(archive: zipfile.ZipFile):
    infos = archive.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ValueError(f"Archive has more than {MAX_MEMBERS} entries")

    members = []
    seen = set()
    total_size = 0
    for info in infos:
        name = info.filename
        if not name or "\x00" in name or "\\" in name or name.startswith("/"):
            raise ValueError(f"Unsafe ZIP entry path: {name!r}")

        parts = name.rstrip("/").split("/")
        if any(part in ("", ".", "..") for part in parts) or ":" in parts[0]:
            raise ValueError(f"Unsafe ZIP entry path: {name!r}")
        relative = PurePosixPath(*parts)
        if relative in seen:
            raise ValueError(f"Duplicate ZIP entry path: {name!r}")
        seen.add(relative)

        mode = info.external_attr >> 16
        kind = stat.S_IFMT(mode)
        if stat.S_ISLNK(mode) or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ValueError(f"Unsupported ZIP entry type: {name!r}")

        is_directory = info.is_dir()
        if info.file_size < 0 or info.file_size > MAX_FILE_BYTES:
            raise ValueError(f"ZIP entry exceeds the per-file size limit: {name!r}")
        total_size += info.file_size
        if total_size > MAX_TOTAL_BYTES:
            raise ValueError("Archive exceeds the total uncompressed size limit")
        members.append((info, relative, is_directory))
    return members


def extract_archive(archive_path: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        members = _validated_members(archive)
        destination.mkdir(parents=True, exist_ok=True)
        for info, relative, is_directory in members:
            target = destination.joinpath(*relative.parts)
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError(f"ZIP entry escapes extraction directory: {info.filename!r}")
            if is_directory:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)


def _destination_for(archive_path: Path, input_root: Path, output_root: Path) -> Path:
    relative = archive_path.relative_to(input_root).with_suffix("")
    destination = output_root / relative
    if not destination.resolve().is_relative_to(output_root.resolve()):
        raise ValueError(f"ZIP path escapes output directory: {archive_path}")
    if destination.is_symlink():
        raise ValueError(f"Refusing to replace symlink: {destination}")
    return destination


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    input_root = root / "uploads"
    output_root = root / "extracted"
    if not input_root.is_dir():
        print("No uploads/ directory; nothing to extract.")
        return
    if output_root.is_symlink():
        raise ValueError("Refusing to use extracted/ because it is a symlink")

    archives = sorted(path for path in input_root.rglob("*") if path.suffix.lower() == ".zip")
    if not archives:
        print("No ZIP files found in uploads/.")
        return
    if any(path.is_symlink() or not path.is_file() for path in archives):
        raise ValueError("ZIP inputs must be regular files, not symlinks")

    output_root.mkdir(parents=True, exist_ok=True)
    planned = [(_destination_for(path, input_root, output_root), path) for path in archives]
    destinations = [destination for destination, _ in planned]
    for index, destination in enumerate(destinations):
        if any(other != destination and destination in other.parents for other in destinations):
            raise ValueError("ZIP paths produce overlapping extraction directories")

    for destination, archive_path in planned:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_root = Path(tempfile.mkdtemp(prefix=".zip-extract-", dir=destination.parent))
        payload = temporary_root / "payload"
        try:
            extract_archive(archive_path, payload)
            if destination.exists():
                if not destination.is_dir() or destination.is_symlink():
                    raise ValueError(f"Refusing to replace non-directory output: {destination}")
                shutil.rmtree(destination)
            os.replace(payload, destination)
            print(f"Extracted {archive_path.relative_to(root)} -> {destination.relative_to(root)}")
        finally:
            shutil.rmtree(temporary_root, ignore_errors=True)


if __name__ == "__main__":
    main()
