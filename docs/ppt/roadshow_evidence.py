"""Shared, fail-closed evidence contract for the roadshow tool chain.

The canonical snapshot contains only allow-listed, non-secret metadata.  Raw bid
files and export artifacts are hashed, never copied into the snapshot.  Screenshots
are copied to content-addressed paths by prepare_evidence.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

PPT_DIR = Path(__file__).resolve().parent
REPO = Path(__file__).resolve().parents[2]
MASTER = REPO.parent.parent / "竞赛前提示事项.pptx"
BASELINE = PPT_DIR / "master_baseline.json"
SNAPSHOT = PPT_DIR / "evidence_snapshot.json"
CLAIMS = PPT_DIR / "claims_register.json"
SCHEMA_VERSION = "1.0"
FIXTURE_CLASS = "TEST_FIXTURE_NOT_FOR_DELIVERY"
REAL_CLASS = "OFFLINE_VERIFIED"
STATES = {"current", "dependency", "planned"}
STATE_LABELS = {
    "current": "当前已验证",
    "dependency": "依赖条件",
    "planned": "规划（未实现）",
}
TERMINAL_RUN_STATUSES = {"succeeded", "completed", "success", "done"}
REQUIRED_SCREENSHOTS = ("overview", "knowledge", "analysis", "comparison", "login", "report")
MAIN_ORDER = tuple(f"S{i:02d}" for i in range(1, 13))
APPENDIX_ORDER = tuple(f"A{i:02d}" for i in range(11))


class EvidenceError(RuntimeError):
    """Raised when evidence is absent, inconsistent, unverified, or unsafe."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise EvidenceError(f"缺少文件：{path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"无法读取 JSON：{path}: {exc}") from exc


def atomic_write_json(path: Path, value: Any, *, replace: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists() and not replace:
        if path.read_text(encoding="utf-8") == payload:
            return
        raise EvidenceError(f"拒绝覆盖已有证据文件：{path}；如确需重建，显式使用 --replace")
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def evidence_id(snapshot: dict[str, Any]) -> str:
    body = {k: v for k, v in snapshot.items() if k != "evidence_id"}
    return sha256_bytes(canonical_json(body))


def claims_sha256(claims: list[dict[str, Any]]) -> str:
    return sha256_bytes(canonical_json(claims))


def parse_time(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EvidenceError(f"{field} 缺少 ISO 时间")
    try:
        datetime.fromisoformat(value)
    except ValueError as exc:
        raise EvidenceError(f"{field} 不是有效 ISO 时间：{value!r}") from exc
    return value


_SENSITIVE_KEYS = {
    "account", "accounts", "username", "user_account", "login_account", "login_username", "password", "passwd",
    "password_hash", "token", "access_token", "refresh_token", "api_key", "apikey",
    "secret", "secret_enc", "credentials", "credential", "private_key", "demo_accounts",
}
_SENSITIVE_TEXT = re.compile(
    r"(?i)-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"(?:password|passwd|api[_-]?key|access[_-]?token|secret|username|密码|口令|登录账号)\s*[:=]"
)


def assert_public_safe(value: Any, path: str = "snapshot") -> None:
    """Reject credentials/accounts instead of serializing or redacting them silently."""
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).strip().lower().replace("-", "_")
            if normalized in _SENSITIVE_KEYS:
                raise EvidenceError(f"证据含禁止字段 {path}.{key}；密钥和账号不得写入")
            assert_public_safe(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            assert_public_safe(child, f"{path}[{index}]")
    elif isinstance(value, str) and _SENSITIVE_TEXT.search(value):
        raise EvidenceError(f"证据文本含疑似密钥或账号：{path}")


def safe_relative(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise EvidenceError(f"证据路径必须是相对路径：{relative!r}")
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise EvidenceError(f"证据路径越界：{relative}") from exc
    return candidate


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def _hash_ref(ref: Any, field: str) -> None:
    _require(isinstance(ref, dict), f"{field} 必须是对象")
    _require(isinstance(ref.get("path"), str) and bool(ref["path"]), f"{field}.path 缺失")
    _require(re.fullmatch(r"[0-9a-f]{64}", str(ref.get("sha256", ""))) is not None, f"{field}.sha256 无效")


def _validate_stateful(items: Any, field: str) -> None:
    _require(isinstance(items, list) and bool(items), f"{field} 不能为空")
    for index, item in enumerate(items):
        _require(isinstance(item, dict), f"{field}[{index}] 必须是对象")
        state = item.get("state")
        _require(state in STATES, f"{field}[{index}].state 必须是 current/dependency/planned")
        if state == "current":
            _require(item.get("verified") is True, f"{field}[{index}] 标为当前但 verified != true")
            _require(bool(item.get("claim_ids")), f"{field}[{index}] 标为当前但缺 claims 映射")
        if state == "planned":
            _require(item.get("verified") is False, f"{field}[{index}] 规划项不得伪装成已验证")


def validate_snapshot(snapshot: dict[str, Any], *, allow_test_fixture: bool = False) -> None:
    _require(isinstance(snapshot, dict), "证据快照必须是 JSON 对象")
    _require(snapshot.get("schema_version") == SCHEMA_VERSION, "证据快照 schema_version 不支持")
    fixture = snapshot.get("test_fixture") is True
    expected_class = FIXTURE_CLASS if fixture else REAL_CLASS
    _require(snapshot.get("data_classification") == expected_class, "数据分类与 test_fixture 不一致")
    _require(allow_test_fixture or not fixture, "测试夹具只能用于自测，禁止构建交付成稿")
    _require(snapshot.get("verification", {}).get("status") == "verified", "证据状态未验证，拒绝构建")
    parse_time(snapshot["verification"].get("verified_at"), "verification.verified_at")
    parse_time(snapshot.get("generated_at"), "generated_at")
    _require(snapshot.get("evidence_id") == evidence_id(snapshot), "evidence_id 与快照内容不一致")

    template = snapshot.get("template", {})
    _require(template.get("filename") == MASTER.name, "模板名不是仓库上两级的竞赛前提示事项.pptx")
    _require(re.fullmatch(r"[0-9a-f]{64}", str(template.get("sha256", ""))) is not None, "模板 SHA256 缺失")
    product = snapshot.get("product", {})
    for key in ("name", "subtitle", "organization", "presentation_date", "version"):
        _require(isinstance(product.get(key), str) and bool(product[key].strip()), f"product.{key} 缺失")

    cases = snapshot.get("cases")
    _require(isinstance(cases, list) and len(cases) == 4, "批准方案要求四个离线案例，数量或证据不符")
    case_ids = [case.get("case_id") for case in cases if isinstance(case, dict)]
    run_ids = [case.get("run_id") for case in cases if isinstance(case, dict)]
    _require(len(set(case_ids)) == 4 and all(case_ids), "case_id 缺失或不唯一")
    _require(len(set(run_ids)) == 4 and all(run_ids), "run_id 缺失或不唯一")
    primary_id = snapshot.get("primary_case_id")
    _require(primary_id in case_ids, "primary_case_id 不存在")

    for case in cases:
        cid = case.get("case_id", "<missing>")
        _require(case.get("run_status") in TERMINAL_RUN_STATUSES, f"{cid} run 未成功完成")
        for key in ("bidder_count", "finding_count", "association_group_count", "pending_review_count", "unanalysed_count"):
            _require(type(case.get(key)) is int and case[key] >= 0, f"{cid}.{key} 缺证据或不是非负整数")
        _require(isinstance(case.get("rating"), str) and bool(case["rating"]), f"{cid} 缺评级证据")
        _require(isinstance(case.get("feature_counts"), list), f"{cid} 缺特征分布证据")
        _require(isinstance(case.get("input_files"), list) and bool(case["input_files"]), f"{cid} 缺输入文件 hash")
        for input_index, item in enumerate(case["input_files"]):
            _hash_ref(item, f"{cid}.input_files[{input_index}]")
        for kind in ("run", "report", "trace", "export"):
            _hash_ref(case.get("source_files", {}).get(kind), f"{cid}.source_files.{kind}")
        _require(isinstance(case.get("key_findings"), list), f"{cid}.key_findings 缺失")
        if case["finding_count"] == 0:
            _require(not case["key_findings"], f"{cid} 零线索案例不得伪造 key finding")
        for finding in case["key_findings"]:
            fid = finding.get("finding_id", "<missing>")
            _require(finding.get("run_id") == case["run_id"], f"{cid}/{fid} 与 run 不匹配")
            for key in ("rule_id", "title", "grade", "review_status", "fusion_decision"):
                _require(isinstance(finding.get(key), str) and bool(finding[key]), f"{cid}/{fid} 缺 {key}")
            _require(isinstance(finding.get("evidence"), list) and bool(finding["evidence"]), f"{cid}/{fid} 缺原文证据")
            for ev in finding["evidence"]:
                _require(type(ev.get("page")) is int and ev["page"] >= 0, f"{cid}/{fid} 缺有效页码或文档属性标识")
        if cid == primary_id:
            _require(bool(case["key_findings"]), "主案例缺 key finding，拒绝构建")
            finding = case["key_findings"][0]
            _require(isinstance(finding.get("model_opinion"), str) and bool(finding["model_opinion"]), "主 finding 缺模型意见")
            _require(type(finding.get("model_confidence")) in (int, float), "主 finding 缺模型置信度")
            _require(finding.get("citation_passed") is True, "主 finding 引文未逐字校验通过")

    screenshots = snapshot.get("screenshots")
    _require(isinstance(screenshots, dict), "screenshots 缺失")
    for key in REQUIRED_SCREENSHOTS:
        shot = screenshots.get(key)
        _require(isinstance(shot, dict), f"缺截图：{key}")
        _hash_ref(shot, f"screenshots.{key}")
        _require(shot.get("status") == "verified", f"截图 {key} 未验证")
        _require(isinstance(shot.get("page"), str) and bool(shot["page"]), f"截图 {key} 缺页面标识")
        parse_time(shot.get("captured_at"), f"screenshots.{key}.captured_at")
        _require(type(shot.get("width")) is int and type(shot.get("height")) is int, f"截图 {key} 缺尺寸")
        _require(shot["width"] >= 1024 and shot["height"] >= 576, f"截图 {key} 分辨率不足")
        _require(isinstance(shot.get("slide_ids"), list) and bool(shot["slide_ids"]), f"截图 {key} 缺 slide 映射")

    _validate_stateful(snapshot.get("capabilities"), "capabilities")
    _require(len(snapshot["capabilities"]) == 6, "批准方案的六项能力证据不完整")
    _validate_stateful(snapshot.get("deployment"), "deployment")
    _validate_stateful(snapshot.get("security"), "security")
    _validate_stateful(snapshot.get("comparison"), "comparison")
    _validate_stateful(snapshot.get("pipeline"), "pipeline")
    _validate_stateful(snapshot.get("conflict_policy"), "conflict_policy")
    _require(isinstance(snapshot.get("fusion_matrix"), list) and bool(snapshot["fusion_matrix"]), "缺融合矩阵")
    _require(isinstance(snapshot.get("rules"), dict) and type(snapshot["rules"].get("total")) is int, "缺规则库计数")
    _require(snapshot["rules"]["total"] == snapshot["rules"].get("pre", -1) + snapshot["rules"].get("mid", -1), "规则前后阶段计数不一致")
    _require(isinstance(snapshot.get("formats"), dict) and bool(snapshot["formats"].get("items")), "缺格式清单")
    _require(isinstance(snapshot.get("knowledge"), dict), "缺法规知识库证据")
    _require(type(snapshot["knowledge"].get("regulations")) is int and type(snapshot["knowledge"].get("articles")) is int, "法规与条文计数缺失")
    _require(isinstance(snapshot.get("trace_links"), list) and len(snapshot["trace_links"]) == 6, "六环追踪证据不完整")
    _require(isinstance(snapshot.get("run_steps"), list) and bool(snapshot["run_steps"]), "RunStep 证据缺失")
    for step in snapshot["run_steps"]:
        _require(step.get("status") not in (None, "pending", "running", "unknown", "unverified"), "RunStep 含未验证状态")
    _require(isinstance(snapshot.get("performance"), dict), "performance 缺失")
    _require(snapshot["performance"].get("state") in STATES, "performance.state 无效")
    _require(isinstance(snapshot["performance"].get("conditions"), dict) and bool(snapshot["performance"]["conditions"]), "性能条件缺失")
    if snapshot["performance"]["state"] == "current":
        _require(snapshot["performance"].get("verified") is True and snapshot["performance"].get("claim_ids"), "当前性能结论缺验证或 claims")

    claims = snapshot.get("claims")
    _require(isinstance(claims, list) and bool(claims), "claims register 为空")
    claim_ids = [claim.get("claim_id") for claim in claims if isinstance(claim, dict)]
    _require(len(claim_ids) == len(set(claim_ids)) and all(claim_ids), "claim_id 缺失或不唯一")
    _require(snapshot.get("claims_sha256") == claims_sha256(claims), "claims_sha256 不一致")
    for claim in claims:
        _require(claim.get("state") in STATES, f"claim {claim.get('claim_id')} 状态无效")
        _require(isinstance(claim.get("slide_ids"), list) and bool(claim["slide_ids"]), f"claim {claim.get('claim_id')} 缺 slide 映射")
        _require(set(claim["slide_ids"]) <= set(MAIN_ORDER + APPENDIX_ORDER), f"claim {claim.get('claim_id')} slide 映射越界")
        for field in ("case_id", "run_id", "finding_id", "input_sha256", "screenshot_sha256", "pages", "observed_at", "source_refs"):
            _require(field in claim, f"claim {claim.get('claim_id')} 缺字段 {field}")
        if claim["state"] == "current":
            _require(bool(claim["source_refs"]), f"当前 claim {claim['claim_id']} 缺来源")
            parse_time(claim["observed_at"], f"claim {claim['claim_id']}.observed_at")
        for ref in claim["source_refs"]:
            _hash_ref(ref, f"claim {claim['claim_id']} source_ref")
    assert_public_safe(snapshot)


def load_snapshot(path: Path = SNAPSHOT, *, allow_test_fixture: bool = False, check_assets: bool = True) -> dict[str, Any]:
    snapshot = read_json(path)
    validate_snapshot(snapshot, allow_test_fixture=allow_test_fixture)
    if check_assets:
        for key, shot in snapshot["screenshots"].items():
            asset = safe_relative(path.parent, shot["path"])
            _require(asset.is_file(), f"截图文件不存在：{key} {asset}")
            _require(sha256_file(asset) == shot["sha256"], f"截图 hash 已变化：{key}")
    register_path = path.with_name("claims_register.json")
    if register_path.exists():
        register = read_json(register_path)
        _require(register.get("evidence_id") == snapshot["evidence_id"], "claims register 与 snapshot evidence_id 不一致")
        _require(register.get("claims_sha256") == snapshot["claims_sha256"], "claims register 与 snapshot hash 不一致")
        _require(register.get("claims") == snapshot["claims"], "claims register 内容与 snapshot 不一致")
    elif not snapshot.get("test_fixture"):
        raise EvidenceError(f"缺少 claims register：{register_path}")
    return snapshot


def load_master_baseline(path: Path = BASELINE) -> dict[str, Any]:
    baseline = read_json(path)
    _require(baseline.get("filename") == MASTER.name, "母版基线文件名不符")
    _require(re.fullmatch(r"[0-9a-f]{64}", str(baseline.get("sha256", ""))) is not None, "母版基线 SHA256 无效")
    _require(isinstance(baseline.get("cover_image_sha256"), list) and baseline["cover_image_sha256"], "母版基线缺 INESA 图片 hash")
    return baseline


def verify_master(snapshot: dict[str, Any], master: Path = MASTER, baseline_path: Path = BASELINE) -> dict[str, Any]:
    baseline = load_master_baseline(baseline_path)
    _require(master.is_file(), f"母版不存在：{master}")
    actual = sha256_file(master)
    _require(actual == baseline["sha256"], "母版 hash 与批准基线不一致，拒绝构建")
    _require(actual == snapshot["template"]["sha256"], "母版与证据快照记录不一致，拒绝使用旧证据")
    return baseline
