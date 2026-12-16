"""Prepare the single canonical evidence snapshot and claims register.

Input is an offline manifest directory, never a live service or credential file:

  prepare_evidence.py --input-dir <offline-metadata-dir> [--replace]

Required manifest.json fields:
  product, verified_at, primary_case_id, inventory, screenshots, cases.
Each case names run/report/trace/export JSON files plus original input files.
Every screenshot has page, captured_at and slide_ids.  Inventory entries use the
explicit state current/dependency/planned; current entries must identify a
source_case_id and source_kind (run/report/trace/export).

No network calls are made.  Raw documents and export artifacts are only hashed.
Only screenshots are copied, to evidence/assets/<sha256>.<ext>.  Login names,
account fields, tokens and private keys are rejected from all emitted data.
"""
from __future__ import annotations

import argparse
import copy
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image
from roadshow_evidence import (
    BASELINE,
    CLAIMS,
    FIXTURE_CLASS,
    MASTER,
    REAL_CLASS,
    SNAPSHOT,
    EvidenceError,
    assert_public_safe,
    atomic_write_json,
    claims_sha256,
    evidence_id,
    load_master_baseline,
    parse_time,
    read_json,
    safe_relative,
    sha256_file,
    validate_snapshot,
)

DEFAULT_SLIDES = {
    "capabilities": ["S07", "A08"],
    "pipeline": ["S08", "A01"],
    "conflict_policy": ["S08", "A02"],
    "deployment": ["A06"],
    "security": ["A06"],
    "comparison": ["S04", "A08"],
    "boundaries": ["S10"],
    "planned_items": ["S10", "A06"],
    "report_outputs": ["S09", "A05"],
    "environment": ["A06"],
    "fusion_matrix": ["A02"],
}
SUCCESS = {"succeeded", "completed", "success", "done"}


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _text(value: Any, field: str, *, empty: bool = False) -> str:
    _need(isinstance(value, str) and (empty or bool(value.strip())), f"{field} 缺失或不是字符串")
    return value


def _integer(value: Any, field: str) -> int:
    _need(type(value) is int and value >= 0, f"{field} 必须是非负整数")
    return value


def _file_ref(root: Path, relative: Any, kind: str) -> tuple[Path, dict[str, str]]:
    path = safe_relative(root, _text(relative, f"{kind}.path"))
    _need(path.is_file(), f"{kind} 文件不存在：{relative}")
    return path, {"kind": kind, "path": relative.replace("\\", "/"), "sha256": sha256_file(path)}


def _load_metadata(root: Path, relative: Any, kind: str) -> tuple[dict[str, Any], dict[str, str]]:
    path, ref = _file_ref(root, relative, kind)
    value = read_json(path)
    _need(isinstance(value, dict), f"{kind} 元数据必须是 JSON 对象")
    return value, ref


def _source_ref(case: dict[str, Any], kind: str) -> dict[str, str]:
    _need(kind in {"run", "report", "trace", "export"}, f"未知来源类型 {kind}")
    return copy.deepcopy(case["source_files"][kind])


def _pages(finding: dict[str, Any]) -> list[int]:
    return sorted({item["page"] for item in finding.get("evidence", []) if type(item.get("page")) is int})


def _finding(raw: dict[str, Any], trace_clue: dict[str, Any] | None, run_id: str) -> dict[str, Any]:
    merged = dict(raw)
    if trace_clue:
        merged.update({key: value for key, value in trace_clue.items() if value is not None})
    fid = _text(merged.get("id") or merged.get("finding_id"), "finding.id")
    evidence = []
    for item in merged.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        page = item.get("page", item.get("page_no", item.get("page_start")))
        quote = item.get("quote", item.get("text", item.get("content", "")))
        document = item.get("document_name", item.get("document_title", item.get("document_id", "")))
        if type(page) is int and page >= 0:
            evidence.append({"page": page, "quote": str(quote or ""), "document": str(document or "")})
    confidence = merged.get("model_confidence", merged.get("confidence"))
    return {
        "finding_id": fid,
        "run_id": run_id,
        "rule_id": _text(merged.get("rule_id"), f"finding {fid} rule_id"),
        "category": str(merged.get("category_name") or merged.get("category") or ""),
        "title": _text(merged.get("title"), f"finding {fid} title"),
        "grade": _text(merged.get("grade"), f"finding {fid} grade"),
        "model_opinion": merged.get("model_opinion") or merged.get("model_grade"),
        "model_confidence": confidence,
        "model_reason": str(merged.get("model_reason") or ""),
        "citation_passed": merged.get("citation_passed"),
        "fusion_decision": str(merged.get("fusion_decision") or ""),
        "review_status": str(merged.get("review_status") or ""),
        "fact": str(merged.get("fact") or ""),
        "basis": str(merged.get("basis") or ""),
        "evidence": evidence,
    }


def _new_claim(
    claim_id: str,
    kind: str,
    state: str,
    slide_ids: list[str],
    source_refs: list[dict[str, str]],
    observed_at: str | None,
    *,
    case_id: str | None = None,
    run_id: str | None = None,
    finding_id: str | None = None,
    input_sha256: list[str] | None = None,
    screenshot_sha256: list[str] | None = None,
    pages: list[Any] | None = None,
    value: Any = None,
) -> dict[str, Any]:
    return {
        "claim_id": claim_id,
        "kind": kind,
        "state": state,
        "case_id": case_id,
        "run_id": run_id,
        "finding_id": finding_id,
        "input_sha256": input_sha256 or [],
        "screenshot_sha256": screenshot_sha256 or [],
        "pages": pages or [],
        "observed_at": observed_at,
        "slide_ids": slide_ids,
        "source_refs": source_refs,
        "value": value,
    }


def _stateful(
    items: Any,
    category: str,
    cases: dict[str, dict[str, Any]],
    primary_case_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    _need(isinstance(items, list) and bool(items), f"inventory.{category} 不能为空")
    output, claims = [], []
    for index, original in enumerate(items):
        _need(isinstance(original, dict), f"inventory.{category}[{index}] 必须是对象")
        item = copy.deepcopy(original)
        state = item.get("state")
        _need(state in {"current", "dependency", "planned"}, f"{category}[{index}] 缺三态标识")
        source_case_id = item.pop("source_case_id", primary_case_id)
        source_kind = item.pop("source_kind", "export")
        _need(source_case_id in cases, f"{category}[{index}] source_case_id 不存在")
        case = cases[source_case_id]
        claim_id = f"{category}:{item.get('key') or item.get('name') or item.get('dimension') or index + 1}"
        slide_ids = item.pop("slide_ids", None) or DEFAULT_SLIDES[category]
        refs = [] if state == "planned" else [_source_ref(case, source_kind)]
        observed = None if state == "planned" else case["finished_at"]
        item["verified"] = state == "current"
        item["claim_ids"] = [claim_id]
        output.append(item)
        claims.append(_new_claim(
            claim_id, category, state, list(slide_ids), refs, observed,
            case_id=source_case_id, run_id=case["run_id"],
            input_sha256=[x["sha256"] for x in case["input_files"]] if state != "planned" else [],
            value={k: v for k, v in item.items() if k not in {"claim_ids", "verified"}},
        ))
    return output, claims


def _stateful_object(
    original: Any,
    category: str,
    slide_ids: list[str],
    cases: dict[str, dict[str, Any]],
    primary_case_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    _need(isinstance(original, dict), f"inventory.{category} 必须是对象")
    item = copy.deepcopy(original)
    state = item.get("state", "current")
    _need(state in {"current", "dependency", "planned"}, f"{category} 三态无效")
    source_case_id = item.pop("source_case_id", primary_case_id)
    source_kind = item.pop("source_kind", "export")
    _need(source_case_id in cases, f"{category} source_case_id 不存在")
    case = cases[source_case_id]
    claim_id = f"{category}:summary"
    refs = [] if state == "planned" else [_source_ref(case, source_kind)]
    item["verified"] = state == "current"
    item["claim_ids"] = [claim_id]
    claim = _new_claim(
        claim_id, category, state, slide_ids, refs,
        None if state == "planned" else case["finished_at"],
        case_id=source_case_id, run_id=case["run_id"],
        input_sha256=[x["sha256"] for x in case["input_files"]] if state != "planned" else [],
        value={k: v for k, v in item.items() if k not in {"claim_ids", "verified"}},
    )
    return item, [claim]


def _prepare_case(root: Path, spec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cid = _text(spec.get("case_id"), "case.case_id")
    run, run_ref = _load_metadata(root, spec.get("run"), f"{cid}.run")
    report, report_ref = _load_metadata(root, spec.get("report"), f"{cid}.report")
    trace, trace_ref = _load_metadata(root, spec.get("trace"), f"{cid}.trace")
    export, export_ref = _load_metadata(root, spec.get("export"), f"{cid}.export")
    run_id = _text(run.get("id") or run.get("run_id"), f"{cid}.run.id")
    _need(run.get("status") in SUCCESS, f"{cid} run 未成功完成")
    for label, data in (("report", report), ("trace", trace), ("export", export)):
        _need(data.get("run_id") == run_id, f"{cid} {label}.run_id 与 run 不一致")
    _need(report.get("status", "verified") in SUCCESS | {"verified"}, f"{cid} report 未验证")
    _need(trace.get("status") in SUCCESS, f"{cid} trace 未成功完成")
    _need(export.get("status", "verified") in SUCCESS | {"verified"}, f"{cid} export 未验证")

    raw_findings = run.get("findings")
    _need(isinstance(raw_findings, list), f"{cid} run.findings 缺失")
    trace_clues = {str(item.get("id")): item for item in trace.get("clues", []) if isinstance(item, dict) and item.get("id")}
    findings = [_finding(item, trace_clues.get(str(item.get("id"))), run_id) for item in raw_findings]
    finding_ids = [item["finding_id"] for item in findings]
    _need(len(finding_ids) == len(set(finding_ids)), f"{cid} finding_id 不唯一")
    finding_count = _integer(run.get("finding_count"), f"{cid}.run.finding_count")
    _need(finding_count == len(findings), f"{cid} finding_count 与 findings 数量不一致")
    _need(report.get("finding_count") == finding_count, f"{cid} report 与 run 线索数不一致")

    summary = run.get("summary") or {}
    bidder_count = _integer(report.get("bidder_count"), f"{cid}.report.bidder_count")
    if type(summary.get("bidders")) is int:
        _need(summary["bidders"] == bidder_count, f"{cid} run/report 投标人数不一致")
    elif isinstance(summary.get("bidders"), list):
        _need(len(summary["bidders"]) == bidder_count, f"{cid} run/report 投标人数不一致")
    else:
        raise EvidenceError(f"{cid} run.summary.bidders 缺证据")
    rating = _text(summary.get("rating"), f"{cid}.run.summary.rating")
    _need(report.get("rating") == rating, f"{cid} report 与 run 评级不一致")
    started_at = parse_time(run.get("started_at"), f"{cid}.started_at")
    finished_at = parse_time(run.get("finished_at"), f"{cid}.finished_at")

    input_files = []
    for index, input_spec in enumerate(spec.get("inputs") or []):
        _need(isinstance(input_spec, dict), f"{cid}.inputs[{index}] 必须是对象")
        path, ref = _file_ref(root, input_spec.get("path"), f"{cid}.input")
        input_files.append({"name": path.name, "role": _text(input_spec.get("role"), f"{cid}.input.role"), **ref})
    _need(input_files, f"{cid} 缺原始输入 hash")

    artifacts = []
    for index, artifact in enumerate(export.get("artifacts") or []):
        _need(isinstance(artifact, dict), f"{cid}.export.artifacts[{index}] 必须是对象")
        _, ref = _file_ref(root, artifact.get("path"), f"{cid}.export.artifact")
        if "sha256" in artifact:
            _need(str(artifact["sha256"]).lower() == ref["sha256"], f"{cid} export artifact hash 不一致")
        artifacts.append({**ref, "artifact_type": str(artifact.get("artifact_type") or "other")})
    _need(artifacts, f"{cid} 缺 export artifact 元数据")

    unanalysed_raw = report.get("unanalysed")
    _need(isinstance(unanalysed_raw, list), f"{cid}.report.unanalysed 缺失")
    unanalysed = [str(item.get("name") or item.get("title")) if isinstance(item, dict) else str(item) for item in unanalysed_raw]
    unanalysed_count = _integer(report.get("unanalysed_count"), f"{cid}.report.unanalysed_count")
    _need(unanalysed_count == len(unanalysed), f"{cid} 未分析计数不一致")
    features_raw = report.get("feature_counts")
    _need(isinstance(features_raw, dict), f"{cid}.report.feature_counts 缺失")
    feature_counts = [
        {"name": str(name), "count": _integer(count, f"{cid}.feature_counts.{name}")}
        for name, count in sorted(features_raw.items(), key=lambda pair: (-pair[1], str(pair[0])))
    ]
    key_ids = spec.get("key_finding_ids")
    _need(isinstance(key_ids, list), f"{cid}.key_finding_ids 必须显式给出；零线索案例为空数组")
    _need(set(key_ids) <= set(finding_ids), f"{cid} key_finding_ids 引用了不存在的 finding")
    if finding_count:
        _need(bool(key_ids), f"{cid} 非零线索案例缺 key finding")
    else:
        _need(not key_ids, f"{cid} 零线索案例不得配置 key finding")
    selected = [next(item for item in findings if item["finding_id"] == fid) for fid in key_ids]

    case = {
        "case_id": cid,
        "name": _text(spec.get("name") or report.get("project_name"), f"{cid}.name"),
        "stage": _text(run.get("stage"), f"{cid}.stage"),
        "run_id": run_id,
        "run_status": run["status"],
        "run_mode": str(run.get("mode") or summary.get("mode") or ""),
        "rating": rating,
        "rating_reason": str(summary.get("rating_reason") or report.get("rating_reason") or ""),
        "bidder_count": bidder_count,
        "finding_count": finding_count,
        "association_group_count": _integer(report.get("association_group_count"), f"{cid}.association_group_count"),
        "pending_review_count": _integer(report.get("pending_review_count"), f"{cid}.pending_review_count"),
        "unanalysed_count": unanalysed_count,
        "unanalysed": unanalysed,
        "feature_counts": feature_counts,
        "finding_ids": finding_ids,
        "findings": findings,
        "key_findings": selected,
        "input_files": input_files,
        "export_artifacts": artifacts,
        "source_files": {"run": run_ref, "report": report_ref, "trace": trace_ref, "export": export_ref},
        "started_at": started_at,
        "finished_at": finished_at,
        "trace_links": trace.get("links"),
        "run_steps": trace.get("steps"),
    }
    source_refs = [run_ref, report_ref, trace_ref, export_ref]
    input_hashes = [item["sha256"] for item in input_files]
    summary_claim = _new_claim(
        f"case:{cid}:summary", "case_summary", "current", ["S11", "A03", "A04"], source_refs, finished_at,
        case_id=cid, run_id=run_id, input_sha256=input_hashes,
        pages=sorted({page for finding in selected for page in _pages(finding)}),
        value={key: case[key] for key in ("rating", "bidder_count", "finding_count", "association_group_count", "pending_review_count", "unanalysed_count", "feature_counts")},
    )
    claims = [summary_claim]
    for finding in findings:
        fid = finding["finding_id"]
        slides = ["A03", "A04"]
        if fid in key_ids:
            slides.append("A09")
        claims.append(_new_claim(
            f"finding:{cid}:{fid}", "finding", "current", slides, [run_ref, trace_ref], finished_at,
            case_id=cid, run_id=run_id, finding_id=fid, input_sha256=input_hashes,
            pages=_pages(finding), value={k: finding[k] for k in ("rule_id", "title", "grade", "model_opinion", "model_confidence", "citation_passed", "fusion_decision", "review_status")},
        ))
    return case, claims


def _prepare_screenshots(root: Path, output_dir: Path, specs: Any, cases: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    _need(isinstance(specs, dict), "screenshots 必须是对象")
    screenshots, claims = {}, []
    for key, spec in specs.items():
        _need(isinstance(spec, dict), f"screenshot {key} 必须是对象")
        source = safe_relative(root, _text(spec.get("path"), f"screenshot {key}.path"))
        _need(source.is_file(), f"缺截图：{source}")
        _need(source.stat().st_size <= 25 * 1024 * 1024, f"截图过大：{key}")
        try:
            with Image.open(source) as image:
                image.verify()
            with Image.open(source) as image:
                width, height = image.size
                suffix = ".png" if image.format == "PNG" else ".jpg" if image.format == "JPEG" else ""
        except Exception as exc:
            raise EvidenceError(f"截图不是有效 PNG/JPEG：{key}: {exc}") from exc
        _need(bool(suffix), f"截图只接受 PNG/JPEG：{key}")
        _need(width >= 1024 and height >= 576 and width * height <= 40_000_000, f"截图尺寸不符合要求：{key}")
        digest = sha256_file(source)
        relative = f"evidence/assets/{digest}{suffix}"
        target = safe_relative(output_dir, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            _need(sha256_file(target) == digest, f"截图内容寻址冲突：{target}")
        else:
            shutil.copyfile(source, target)
        cid = spec.get("case_id")
        run_id = spec.get("run_id")
        if cid is not None:
            _need(cid in cases, f"截图 {key} case_id 不存在")
            if run_id is not None:
                _need(run_id == cases[cid]["run_id"], f"截图 {key} run_id 不匹配")
            run_id = run_id or cases[cid]["run_id"]
        captured_at = parse_time(spec.get("captured_at"), f"screenshot {key}.captured_at")
        shot = {
            "key": key,
            "path": relative,
            "sha256": digest,
            "width": width,
            "height": height,
            "status": "verified",
            "page": _text(spec.get("page"), f"screenshot {key}.page"),
            "captured_at": captured_at,
            "case_id": cid,
            "run_id": run_id,
            "slide_ids": list(spec.get("slide_ids") or []),
        }
        screenshots[key] = shot
        case = cases.get(cid) if cid else None
        claims.append(_new_claim(
            f"screenshot:{key}", "screenshot", "current", shot["slide_ids"],
            [{"kind": "screenshot", "path": relative, "sha256": digest}], captured_at,
            case_id=cid, run_id=run_id,
            input_sha256=[x["sha256"] for x in case["input_files"]] if case else [],
            screenshot_sha256=[digest], pages=[shot["page"]], value={"page": shot["page"], "width": width, "height": height},
        ))
    return screenshots, claims


def prepare(
    input_dir: Path,
    output_dir: Path = SNAPSHOT.parent,
    *,
    replace: bool = False,
    allow_test_fixture: bool = False,
    generated_at: str | None = None,
    master: Path = MASTER,
) -> tuple[Path, Path]:
    input_dir = input_dir.resolve()
    output_dir = output_dir.resolve()
    snapshot_path, claims_path = output_dir / SNAPSHOT.name, output_dir / CLAIMS.name
    if not replace and (snapshot_path.exists() or claims_path.exists()):
        raise EvidenceError("唯一 evidence_snapshot/claims_register 已存在；拒绝隐式覆盖，需显式 --replace")
    manifest = read_json(input_dir / "manifest.json")
    _need(isinstance(manifest, dict), "manifest.json 必须是对象")
    assert_public_safe(manifest, "manifest")
    fixture = manifest.get("test_fixture") is True
    _need(not fixture or allow_test_fixture, "测试夹具必须显式使用 --allow-test-fixture，且输出不会进入交付包")
    baseline = load_master_baseline(BASELINE)
    _need(master.is_file() and sha256_file(master) == baseline["sha256"], "母版不存在或 hash 与批准基线不一致")

    cases_list, claims = [], []
    for spec in manifest.get("cases") or []:
        case, case_claims = _prepare_case(input_dir, spec)
        cases_list.append(case)
        claims.extend(case_claims)
    _need(len(cases_list) == 4, "必须提供四个案例的 run/report/trace/export")
    primary_id = _text(manifest.get("primary_case_id"), "primary_case_id")
    cases = {case["case_id"]: case for case in cases_list}
    _need(primary_id in cases, "primary_case_id 不存在")
    primary = cases[primary_id]
    # The main measured slide needs a fully reviewable finding, not an arbitrary old number.
    _need(bool(primary["key_findings"]), "主案例缺 key finding")
    main_finding = primary["key_findings"][0]
    _need(main_finding["citation_passed"] is True, "主案例 key finding 引文未校验通过")
    _need(type(main_finding["model_confidence"]) in (int, float), "主案例 key finding 缺模型置信度")
    _need(bool(main_finding["model_opinion"]), "主案例 key finding 缺模型意见")
    _need(bool(main_finding["fusion_decision"]) and bool(main_finding["review_status"]), "主案例 key finding 缺融合或复核状态")
    _need(bool(main_finding["evidence"]), "主案例 key finding 缺页码与原文")
    primary_summary_claim = next(claim for claim in claims if claim["claim_id"] == f"case:{primary_id}:summary")
    primary_summary_claim["slide_ids"] = sorted(set(primary_summary_claim["slide_ids"] + ["S05"]))
    for claim in claims:
        if claim.get("case_id") == primary_id and claim.get("finding_id") == main_finding["finding_id"]:
            claim["slide_ids"] = sorted(set(claim["slide_ids"] + ["S06"]))

    screenshots, screenshot_claims = _prepare_screenshots(input_dir, output_dir, manifest.get("screenshots"), cases)
    claims.extend(screenshot_claims)
    inventory = manifest.get("inventory")
    _need(isinstance(inventory, dict), "inventory 缺失")
    snapshot: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": parse_time(generated_at or datetime.now(UTC).isoformat(), "generated_at"),
        "test_fixture": fixture,
        "data_classification": FIXTURE_CLASS if fixture else REAL_CLASS,
        "verification": {"status": "verified", "verified_at": parse_time(manifest.get("verified_at"), "verified_at"), "mode": "offline"},
        "template": {"filename": MASTER.name, "sha256": baseline["sha256"]},
        "product": copy.deepcopy(manifest.get("product")),
        "primary_case_id": primary_id,
        "cases": cases_list,
        "screenshots": screenshots,
        "trace_links": primary["trace_links"],
        "run_steps": primary["run_steps"],
        "claims": claims,
    }
    for category in DEFAULT_SLIDES:
        if category == "fusion_matrix":
            continue
        values, new_claims = _stateful(inventory.get(category), category, cases, primary_id)
        snapshot[category] = values
        claims.extend(new_claims)
    values, new_claims = _stateful(inventory.get("fusion_matrix"), "fusion_matrix", cases, primary_id)
    snapshot["fusion_matrix"] = values
    claims.extend(new_claims)
    for category, slides in (("rules", ["S03", "A05"]), ("formats", ["S03", "A05"]), ("knowledge", ["S03", "A05"]), ("performance", ["A07"])):
        value, new_claims = _stateful_object(inventory.get(category), category, slides, cases, primary_id)
        snapshot[category] = value
        claims.extend(new_claims)
    snapshot["claims"] = claims
    snapshot["claims_sha256"] = claims_sha256(claims)
    snapshot["evidence_id"] = evidence_id(snapshot)
    validate_snapshot(snapshot, allow_test_fixture=fixture)
    register = {
        "schema_version": "1.0",
        "evidence_id": snapshot["evidence_id"],
        "claims_sha256": snapshot["claims_sha256"],
        "claims": claims,
    }
    assert_public_safe(register, "claims_register")
    atomic_write_json(claims_path, register, replace=replace)
    atomic_write_json(snapshot_path, snapshot, replace=replace)
    return snapshot_path, claims_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, required=True, help="离线 manifest/run/report/trace/export 所在目录")
    parser.add_argument("--output-dir", type=Path, default=SNAPSHOT.parent, help="默认且交付时只能使用 tools/roadshow")
    parser.add_argument("--replace", action="store_true", help="显式替换已有唯一快照；不会读取旧数字补齐")
    parser.add_argument("--allow-test-fixture", action="store_true", help="仅用于 tools/roadshow/tests 的明确测试夹具")
    args = parser.parse_args(argv)
    try:
        snapshot, claims = prepare(args.input_dir, args.output_dir, replace=args.replace, allow_test_fixture=args.allow_test_fixture)
    except (EvidenceError, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"prepared {snapshot}")
    print(f"registered {claims}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
