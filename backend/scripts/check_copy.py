"""用语守卫：按《21-全面整改计划》第 9 章拦截禁用词、同一个概念的其他叫法、内部信息。

扫前端源码、夹具、后端源码、配置与领域包里给人看的中文。注释行不查（注释是给开发看的）。
一行里写 copy-ok 可以豁免，只给“必须逐字保留”的内容用：法规与政策的原文引用。豁免会单独列出来，
用了多少处一眼能看到。

用法：python backend/scripts/check_copy.py [--dist]
  --dist  另外扫一遍构建产物（frontend/dist）里的中文字符串

退出码：有失败为 1，否则为 0。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# 禁用词：任何情况下都不该出现
BANNED: dict[str, str] = {
    "演示": "去掉，或者按“内置”的说法改写",
    "示例": "去掉",
    "样例": "去掉",
    "降级": "写出具体发生了什么",
    "集团内部": "部署范围内",
    "集团共用": "通用",
    "使用分配的账号": "管理员创建的账号",
    "SmartBidInspector": "不显示英文名",
}

# 同一个概念的其他叫法 → 统一用词（先扣掉“允许的固定搭配”再查）
SYNONYMS: dict[str, str] = {
    "审查意见书": "风险分析报告",
    "审查发现": "线索",
    "审查": "分析",
    "核查": "分析",
    "检查": "分析",
    "核验": "检索",
    "巡检": "分析",
    "审核": "复核",
    "研判": "模型意见（栏目名“研判记录”除外）",
    "疑点": "线索",
    "外部数据源": "检索源",
    "外部数据": "检索平台",
    "核验中心": "检索平台",
    "核验源": "检索源",
    "投标单位": "投标人",
    "供应商": "投标人",
    "未核验": "未分析",
    "未核查": "未分析",
    "未核": "未分析",
    "关系组": "关联组",
    "项目评级": "风险等级",
    "评级": "风险等级（“暂无法评级”除外）",
    "工作台": "总览",
    "意见书": "风险分析报告",
}

# 允许的固定搭配：等级名、功能名、报告的段名。查之前先从行里扣掉。
ALLOW = (
    "重点核查",
    "暂无法评级",
    "招标文件体检",
    "研判记录",
    "研判统计",
    # 分析流程里的步骤名与功能名（与状态词“规则初筛 + 智能研判”一致）；单独的“研判”仍然要写成模型意见
    "智能研判",
    "项目级研判",
    "检查摘要",
    "人工查询登记",
    "检查连通",
    "检查服务",
    "智能体工作台",
    "模型服务",
)

# 书名号里的法规、政策、文件名逐字保留
QUOTED_TITLE = re.compile(r"《[^》]*》")

# 内部团队分工名称：绝不允许出现在界面文案里
TEAM_NAMES = ("数据组", "平台组", "引擎组", "知识组", "样例组", "运维组", "证据组", "流程组", "管理组", "设计组", "协调者", "开发组")

# 英文技术词：只在前端模板与字符串里查
ENGLISH_TERMS = ("bbox", "page_no", "runId", "harness", "embedding", "pgvector")

# 裸规则编号（如 B1-01）：规则库里可以显示编号，其他页面显示特征名
RULE_ID = re.compile(r"(?<![A-Za-z0-9])[AB]\d-\d{2}(?![0-9])")
RULE_ID_ALLOWED = ("frontend/src/views/RulesView.vue", "frontend/src/components/rules/", "frontend/src/fixtures/rules.ts", "frontend/src/fixtures/tenderChecks.ts")

WAIVER = "copy-ok"

SCAN_DIRS = ("frontend/src", "backend/app", "config", "packs")
SUFFIXES = {".vue", ".ts", ".py", ".yaml", ".yml", ".json"}
SKIP_PARTS = {"node_modules", "dist", "__pycache__", "data", "backups", ".venv", "venv"}

# 只报提示、不算失败的范围：这一轮没重写的旧文件，以及后端与规则包（阶段五清场时清）
WARN_ONLY = (
    "frontend/src/views/WorkbenchView.vue",
    "frontend/src/views/RunsView.vue",
    "frontend/src/views/SystemView.vue",
    "frontend/src/views/external/",
    "frontend/src/views/project/CompareTab.vue",
    "frontend/src/views/project/FindingsTab.vue",
    "frontend/src/views/project/IssuesTab.vue",
    "frontend/src/views/project/MembersTab.vue",
    "frontend/src/views/project/ProcessTab.vue",
    "frontend/src/views/project/RequirementsTab.vue",
    "frontend/src/views/project/RiggingTab.vue",
    "frontend/src/views/project/SettingsTab.vue",
    "frontend/src/components/run/",
    "frontend/src/components/ds/",
    "frontend/src/components/external/",
    "frontend/src/lib/format.ts",
    "backend/app/",
    "config/",
    "packs/",
)


def is_comment(line: str, suffix: str) -> bool:
    text = line.strip()
    if suffix == ".py":
        return text.startswith("#") or text.startswith('"""') or text.startswith("'''")
    if suffix in {".ts", ".vue"}:
        return text.startswith("//") or text.startswith("*") or text.startswith("/*") or text.startswith("/**") or text.startswith("<!--")
    return text.startswith("#")


def in_template(text: str, line_no: int) -> bool:
    """这一行是否在前端模板里（<template> 之后）。"""
    head = "\n".join(text.split("\n")[:line_no])
    return head.rfind("<template") > head.rfind("</template>")


def strip_allowed(line: str) -> str:
    text = QUOTED_TITLE.sub("", line)
    for phrase in ALLOW:
        text = text.replace(phrase, "")
    return text


def scan(path: Path) -> tuple[list[tuple[int, str, str]], int]:
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8", errors="ignore")
    rel = path.relative_to(REPO).as_posix()
    findings: list[tuple[int, str, str]] = []
    waivers = 0
    waiver_until = 0
    lines = text.split("\n")
    for number, raw in enumerate(lines, start=1):
        # 豁免标记本身是一行注释，要先识别，再跳过注释
        if WAIVER in raw:
            waivers += 1
            waiver_until = number + 12
            continue
        if is_comment(raw, suffix):
            continue
        # 模板里写不了行尾注释：copy-ok 注释覆盖它后面的 12 行（一个元素的范围）
        if number <= waiver_until:
            continue
        line = strip_allowed(raw)
        for term, replacement in BANNED.items():
            if term in line:
                findings.append((number, term, replacement))
        for term, replacement in SYNONYMS.items():
            if term in line:
                findings.append((number, term, replacement))
        if suffix == ".vue" and in_template(text, number):
            if RULE_ID.search(line) and not rel.startswith(RULE_ID_ALLOWED):
                findings.append((number, "裸规则编号", "规则库以外显示特征名"))
            for term in TEAM_NAMES:
                if term in line:
                    findings.append((number, term, "内部团队名称不出现在界面"))
            for term in ENGLISH_TERMS:
                # 跳过 a.page_no 这类属性访问：那是代码，不是给人看的文字
                for match in re.finditer(rf"(?<![A-Za-z_.]){re.escape(term)}(?![A-Za-z_])", line):
                    if match.start() > 0 and line[match.start() - 1] == ".":
                        continue
                    findings.append((number, term, "换成中文说法"))
                    break
    return findings, waivers


def scan_dist() -> int:
    """构建产物里的中文字符串逐条过一遍禁用词。"""
    assets = REPO / "frontend" / "dist" / "assets"
    if not assets.exists():
        print("没有找到 frontend/dist，跳过构建产物扫描")
        return 0
    failures = 0
    pattern = re.compile(r"[\u4e00-\u9fff][\u4e00-\u9fff，。、；：（）“”·0-9A-Za-z%\-— ]{0,60}")
    for path in sorted(assets.glob("*.js")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for phrase in pattern.findall(text):
            for term, replacement in BANNED.items():
                if term in phrase:
                    print(f"[失败] dist/assets/{path.name}  “{phrase.strip()}”  {term} → {replacement}")
                    failures += 1
    return failures


def main() -> int:
    failures = warnings = waivers = 0
    for directory in SCAN_DIRS:
        root = REPO / directory
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUFFIXES or SKIP_PARTS & set(path.parts):
                continue
            rel = path.relative_to(REPO).as_posix()
            # 接口类型文件里是字段名与枚举值，不是给人看的文案
            if "/types/" in rel:
                continue
            warn_only = any(rel == item or rel.startswith(item) for item in WARN_ONLY)
            found, waived = scan(path)
            waivers += waived
            for number, term, replacement in found:
                mark = "提示" if warn_only else "失败"
                print(f"[{mark}] {rel}:{number}  {term} → {replacement}")
                if mark == "失败":
                    failures += 1
                else:
                    warnings += 1
    if "--dist" in sys.argv:
        failures += scan_dist()
    print(f"用语守卫：失败 {failures} 处，过渡期提示 {warnings} 处，copy-ok 豁免 {waivers} 处")
    if failures:
        print("按《21-全面整改计划》第 9 章的用语表修改后再提交。")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
