from __future__ import annotations

import json

import pytest
from conftest import make_fixture
from prepare_evidence import prepare
from roadshow_evidence import FIXTURE_CLASS, EvidenceError, load_snapshot


def test_prepare_unique_snapshot_and_claims(evidence):
    snapshot = load_snapshot(evidence["snapshot"], allow_test_fixture=True)
    assert snapshot["data_classification"] == FIXTURE_CLASS
    assert snapshot["verification"]["status"] == "verified"
    assert len(snapshot["cases"]) == 4
    assert len(snapshot["screenshots"]) == 6
    assert snapshot["primary_case_id"] == "FIXTURE-CASE-A"
    assert snapshot["cases"][0]["finding_count"] == 2
    assert snapshot["cases"][3]["finding_count"] == 0
    assert all(claim["slide_ids"] for claim in snapshot["claims"])
    assert all("input_sha256" in claim and "pages" in claim for claim in snapshot["claims"])
    register = json.loads(evidence["claims"].read_text(encoding="utf-8"))
    assert register["claims"] == snapshot["claims"]
    serialized = json.dumps(snapshot, ensure_ascii=False)
    assert "password" not in serialized.lower()
    assert "demo_accounts" not in serialized.lower()


def test_refuses_implicit_overwrite(evidence):
    with pytest.raises(EvidenceError, match="拒绝|已存在"):
        prepare(evidence["input"], evidence["snapshot"].parent, allow_test_fixture=True)


def test_refuses_missing_screenshot(tmp_path):
    source, out = make_fixture(tmp_path, omit_screenshot="comparison")
    with pytest.raises(EvidenceError, match="缺截图"):
        prepare(source, out, allow_test_fixture=True)


def test_refuses_unsuccessful_run(tmp_path):
    source, out = make_fixture(tmp_path, bad_run=True)
    with pytest.raises(EvidenceError, match="未成功完成"):
        prepare(source, out, allow_test_fixture=True)


def test_real_builder_refuses_fixture(evidence, tmp_path):
    from build_deck_final import build

    with pytest.raises(EvidenceError, match="测试夹具"):
        build(evidence["snapshot"], tmp_path / "test-fixture-refused.pptx")
