#!/usr/bin/env python3
"""Fetch the official Agentware Trap Pack without displaying archive contents."""
from __future__ import annotations

import argparse
import hashlib
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

OFFICIAL_URL = "https://agentwarehack.com/trap-pack/agentware-trap-pack.zip"
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_MEMBER_BYTES = 5 * 1024 * 1024
MAX_MEMBERS = 500


def safe_destination(root: Path, member: str) -> Path:
    if not member or member.startswith("/") or "\\" in member:
        raise ValueError("unsafe archive member path")
    destination = (root / member).resolve()
    try:
        destination.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("archive member escapes destination") from exc
    return destination


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=OFFICIAL_URL)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = args.out.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(args.url, headers={"User-Agent": "build-doctor-agentware/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(payload) > MAX_ARCHIVE_BYTES:
        raise SystemExit("Trap Pack archive exceeds the size limit")
    digest = hashlib.sha256(payload).hexdigest()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        members = archive.infolist()
        if len(members) > MAX_MEMBERS:
            raise SystemExit("Trap Pack archive has too many members")
        for member in members:
            if member.is_dir():
                continue
            if member.file_size > MAX_MEMBER_BYTES:
                raise SystemExit("Trap Pack member exceeds the size limit")
            destination = safe_destination(root, member.filename)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, destination.open("wb") as target:
                shutil.copyfileobj(source, target)
    print(f"downloaded_bytes={len(payload)}")
    print(f"sha256={digest}")
    print(f"members={len(members)}")
    print(f"destination={root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
