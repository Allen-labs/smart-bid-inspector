"""导入规则包：上传一个 YAML（或 zip 里的一组 YAML），校验结构后写进 packs/ 成为领域包。

规则包长这样（单文件导入的最小形态）：

    id: my-rules
    name: 本单位补充规则
    stage: mid_bid            # mid_bid（投标文件）或 pre_tender（招标文件体检）
    version: 2026-12-09
    rules:
      - id: B1-90
        category: B1
        category_name: 同人编制
        name: 两家投标文件在同一分钟内创建
        grade: 疑似异常
        basis: 《招标投标法实施条例》第四十条
        patterns: ["创建时间相差不超过 60 秒"]
        strength: weak        # 只有 mid_bid 用
        statutory: false
        model_review: true

导入只做“落盘 + 校验”，不改运行中的进程：下一次分析读规则包时自然生效。
校验不通过的行整条跳过并写清原因，不会写半条规则进去。
"""

from __future__ import annotations

import io
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.core.config import PACKS_DIR, REPO_DIR
from app.core.errors import invalid

MAX_BYTES = 20 * 1024 * 1024
STAGES = ("mid_bid", "pre_tender")
GRADES = ("重点核查", "疑似异常", "一般关注", "暂无法评级", "未发现发现", "未发现异常")
CATEGORY_RE = re.compile(r"^(B\d+|A\d+)$")
PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")

IMPORTED_ROOT = PACKS_DIR / "_imported"


@dataclass
class Imported:
    pack_id: str
    name: str
    stage: str
    rule_count: int
    version: str | None = None
    skipped: list[dict[str, str]] = field(default_factory=list)
    written: list[str] = field(default_factory=list)


def _read_upload(name: str, data: bytes) -> dict[str, Any] | None:
    """把上传内容读成一个规则包结构；zip 时取包里第一个含 rules 的 YAML。"""
    suffix = Path(name).suffix.lower()
    if suffix == ".zip":
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise invalid("这不是有效的 zip 包", detail="请重新打包后上传") from exc
        for entry in archive.namelist():
            if entry.endswith(("/", "\\")) or not entry.lower().endswith((".yaml", ".yml")):
                continue
            try:
                parsed = yaml.safe_load(archive.read(entry))
            except yaml.YAMLError:
                continue
            if isinstance(parsed, dict) and "rules" in parsed:
                return parsed
        raise invalid("zip 里没有找到含 rules 的 YAML", detail="包根目录放一个 pack.yaml，或一份带 rules 的 YAML")
    if suffix in (".yaml", ".yml"):
        try:
            return yaml.safe_load(data)
        except yaml.YAMLError as exc:
            raise invalid("YAML 解析失败", detail=str(exc)[:200]) from exc
    raise invalid("只支持 .yaml / .yml / .zip", detail="规则包是一份 YAML，或含 YAML 的 zip")


def _normalize(raw: Any, index: int) -> tuple[dict[str, Any] | None, str]:
    """校验并规整一条规则；返回 (规则, 跳过原因)。"""
    if not isinstance(raw, dict):
        return None, f"第 {index + 1} 条不是对象"
    rule_id = str(raw.get("id") or "").strip()
    if not rule_id:
        return None, f"第 {index + 1} 条缺少 id"
    category = str(raw.get("category") or "").strip().upper()
    if not CATEGORY_RE.match(category):
        return None, f"{rule_id}：category 要写成 B1…B10 或 A1…A7"
    name = str(raw.get("name") or "").strip()
    if not name:
        return None, f"{rule_id}：缺少规则名称"
    grade = str(raw.get("grade") or "").strip()
    if not grade:
        return None, f"{rule_id}：缺少规则等级"
    patterns = raw.get("patterns")
    if patterns is not None and not isinstance(patterns, list):
        return None, f"{rule_id}：patterns 要写成列表"
    rule = {
        "id": rule_id,
        "category": category,
        "category_name": str(raw.get("category_name") or "").strip(),
        "name": name,
        "grade": grade,
        "basis": str(raw.get("basis") or "").strip(),
        "patterns": [str(item) for item in (patterns or [])],
        "exclude": [str(item) for item in (raw.get("exclude") or [])],
    }
    # 投标文件规则的附加字段
    for key in ("strength", "kind", "needs", "note"):
        if raw.get(key) is not None:
            rule[key] = str(raw[key]).strip()
    for key in ("statutory", "model_review"):
        if raw.get(key) is not None:
            rule[key] = bool(raw[key])
    numeric = raw.get("numeric")
    if isinstance(numeric, dict) and numeric:
        rule["numeric"] = {key: numeric[key] for key in ("group", "max") if key in numeric}
    return rule, ""


def import_pack(file_name: str, data: bytes, *, pack_id: str | None = None, name: str | None = None) -> Imported:
    """校验并写盘。返回写了几条、跳过了哪些、落在哪个包。"""
    if not data:
        raise invalid("文件是空的")
    if len(data) > MAX_BYTES:
        raise invalid("规则包超过 20 MB", detail="请拆分后再导入")
    parsed = _read_upload(file_name, data)
    if not isinstance(parsed, dict):
        raise invalid("规则包结构不对", detail="顶层要是一个对象，带 rules 列表")
    rules_raw = parsed.get("rules")
    if not isinstance(rules_raw, list) or not rules_raw:
        raise invalid("规则包里没有 rules", detail="rules 要写成非空列表")

    stage = str(parsed.get("stage") or "mid_bid")
    if stage not in STAGES:
        raise invalid(f"stage 只能是 {' / '.join(STAGES)}", detail="mid_bid 是投标文件规则，pre_tender 是招标文件体检规则")

    raw_id = (pack_id or parsed.get("id") or "").strip() or "imported"
    normalized_id = re.sub(r"[^a-z0-9-]", "-", raw_id.lower()).strip("-")[:41] or "imported"
    if not PACK_ID_RE.match(normalized_id):
        normalized_id = f"imported-{normalized_id}"[:41]
    pack_name = (name or parsed.get("name") or normalized_id).strip()[:60]
    version = str(parsed.get("version") or "").strip() or None

    rules: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(rules_raw):
        rule, reason = _normalize(raw, index)
        if rule is None:
            skipped.append({"reason": reason})
            continue
        if rule["id"] in seen:
            skipped.append({"reason": f"{rule['id']}：编号重复，只保留第一条"})
            continue
        seen.add(rule["id"])
        rules.append(rule)
    if not rules:
        raise invalid("没有一条规则通过校验", detail="；".join(item["reason"] for item in skipped[:5]) or "检查 rules 的内容")

    target = IMPORTED_ROOT / normalized_id
    if target.exists():
        # 同名包再次导入按“整包替换”处理：先清掉旧规则文件，避免新旧混在一起
        shutil.rmtree(target, ignore_errors=True)
    (target / "rules").mkdir(parents=True, exist_ok=True)
    rule_file = target / "rules" / f"{stage}.yaml"
    payload = {"version": version or "导入", "stage": stage, "rules": rules}
    rule_file.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    manifest = {
        "id": normalized_id,
        "name": pack_name,
        "enabled": True,
        "rules": {stage: f"rules/{stage}.yaml"},
        "imported_at": __import__("datetime").datetime.now(__import__("datetime").UTC).isoformat(),
        "imported_from": Path(file_name).name[:120],
    }
    (target / "pack.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")

    return Imported(
        pack_id=normalized_id,
        name=pack_name,
        stage=stage,
        rule_count=len(rules),
        version=version,
        skipped=skipped,
        written=[str(rule_file.relative_to(REPO_DIR))] if rule_file.is_relative_to(REPO_DIR) else [str(rule_file)],
    )
