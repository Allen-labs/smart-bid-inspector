"""Seal an already-built frozen roadshow directory with a whitelist and hashes.

This script does not build PPT/PDF or documents.  It copies the canonical real
snapshot/register/screenshots into 04-证据, writes manifest.json and SHA256SUMS,
then verifies the entire payload.  Tests use an explicit fixture-only mode.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from qa_roadshow import REQUIRED_PAYLOAD, verify_package
from roadshow_evidence import (
    REPO,
    SNAPSHOT,
    EvidenceError,
    load_snapshot,
    safe_relative,
    sha256_file,
)

PACKAGE_DIR = REPO / "release" / "2026-12-16"


def _atomic_text(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def seal_package(package_dir: Path = PACKAGE_DIR, snapshot_path: Path = SNAPSHOT, *, allow_test_fixture: bool = False) -> Path:
    snapshot = load_snapshot(snapshot_path, allow_test_fixture=allow_test_fixture)
    package_dir = package_dir.resolve()
    if allow_test_fixture and "test-fixture" not in package_dir.name.lower():
        raise EvidenceError("自测封包目录名必须含 test-fixture")
    if not allow_test_fixture and package_dir != PACKAGE_DIR.resolve():
        raise EvidenceError("正式封包只能写 release/2026-12-16")
    evidence_dir = package_dir / "04-证据"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(snapshot_path, evidence_dir / "evidence_snapshot.json")
    shutil.copyfile(snapshot_path.with_name("claims_register.json"), evidence_dir / "claims_register.json")
    for shot in snapshot["screenshots"].values():
        source = safe_relative(snapshot_path.parent, shot["path"])
        target = safe_relative(evidence_dir, shot["path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    files = sorted(path for path in package_dir.rglob("*") if path.is_file() and path.name not in {"manifest.json", "SHA256SUMS"})
    payload = [path.relative_to(package_dir).as_posix() for path in files]
    missing = sorted(REQUIRED_PAYLOAD - set(payload))
    if missing:
        raise EvidenceError(f"封包前缺已构建/已 QA 文件：{missing}")
    entries = [{"path": name, "sha256": sha256_file(package_dir / name), "size": (package_dir / name).stat().st_size} for name in payload]
    manifest = {"schema_version": "1.0", "evidence_id": snapshot["evidence_id"], "files": entries}
    _atomic_text(package_dir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    sums = "".join(f"{sha256_file(package_dir / name)}  {name}\n" for name in [*payload, "manifest.json"])
    _atomic_text(package_dir / "SHA256SUMS", sums)
    verify_package(package_dir, allow_test_fixture=allow_test_fixture).raise_if_failed()
    return package_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", type=Path, default=PACKAGE_DIR)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--allow-test-fixture", action="store_true")
    args = parser.parse_args(argv)
    try:
        path = seal_package(args.package_dir, args.snapshot, allow_test_fixture=args.allow_test_fixture)
    except (EvidenceError, OSError, ValueError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"sealed {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
