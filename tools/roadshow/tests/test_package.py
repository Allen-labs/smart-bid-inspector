from __future__ import annotations

import shutil

import pytest
from freeze_roadshow import seal_package
from qa_roadshow import verify_package
from roadshow_evidence import EvidenceError


def _stage(built, tmp_path):
    package = tmp_path / "test-fixture-package"
    (package / "02-主路演").mkdir(parents=True)
    (package / "03-技术附录").mkdir(parents=True)
    (package / "05-证据与实测").mkdir(parents=True)
    shutil.copyfile(built["main"], package / "02-主路演" / "慧眼识标-主路演.pptx")
    (package / "02-主路演" / "慧眼识标-主路演.pdf").write_bytes(b"TEST FIXTURE PDF PLACEHOLDER FOR HASH QA ONLY")
    shutil.copyfile(built["appendix"], package / "03-技术附录" / "慧眼识标-技术证据附录.pptx")
    shutil.copytree(built["root"] / "test-fixture-docs", package / "01-路演文档")
    (package / "README.md").write_text("# TEST FIXTURE PACKAGE\n\nNot for delivery.\n", encoding="utf-8")
    (package / "05-证据与实测" / "performance.json").write_text(
        '{"test_fixture": true, "note": "TEST FIXTURE performance placeholder"}\n', encoding="utf-8"
    )
    return package


def test_manifest_sha256_relative_links_and_whitelist(built, evidence, tmp_path):
    package = _stage(built, tmp_path)
    seal_package(package, evidence["snapshot"], allow_test_fixture=True)
    report = verify_package(package, allow_test_fixture=True)
    assert report.ok, report.checks
    assert (package / "manifest.json").is_file()
    assert (package / "SHA256SUMS").is_file()
    (package / "01-路演文档" / "04-QA.md").write_text("tampered fixture", encoding="utf-8")
    assert not verify_package(package, allow_test_fixture=True).ok


def test_formal_package_rejects_fixture(built, evidence, tmp_path):
    package = _stage(built, tmp_path)
    seal_package(package, evidence["snapshot"], allow_test_fixture=True)
    report = verify_package(package)
    assert not report.ok
    with pytest.raises(EvidenceError, match="测试夹具|正式封包"):
        seal_package(package, evidence["snapshot"])
