"""验收脚本：按真实使用流程跑一遍，再对照标准答案算指标。

流程与人工操作完全一致（不是绕过接口直连数据库）：
1. 登录（未初始化时先建管理员）；
2. 建项目；
3. 上传招标文件与各家投标文件；
4. 发起招标文件审查和投标文件审查；
5. 轮询到完成；
6. 拉取审查发现，与 testdata/answers.yaml 逐条比对；
7. 复核一条线索（验证复核留痕）；
8. 导出三种格式；
9. 输出指标并写 JSON。

指标口径（见设计文档 10）：
- 检出率 = 命中的应报项 / 应报项总数
- 误报数 = 出现负样本片段的线索数
- 引文可回查率 = 摘录能在对应文件原文里逐字找到的比例
- 页码正确率 = 证据页码落在文件有效页范围内的比例
- 一致性 = 同一输入重跑时结论集合的 Jaccard（`--repeat 2` 才跑）

用法：
    python backend/scripts/acceptance.py                     # 用内置演示数据
    python backend/scripts/acceptance.py --keep              # 保留项目，便于在界面里看
    python backend/scripts/acceptance.py --repeat 2          # 额外跑一轮算一致性
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

import httpx
import yaml

REPO = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().parents[1]
# 脚本从工程根目录运行时 sys.path[0] 是 backend/scripts，导入不了 app 包
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
TESTDATA = REPO / "testdata"
FILES = TESTDATA / "files"
ANSWERS = TESTDATA / "answers.yaml"

# 样本与投标人的对应关系（与 testdata/build_testdata.py 一致）
BIDDER_FILES = {
    "A": "bid_A.docx",
    "B": "bid_B.docx",
    "C": "bid_C.docx",
    "D": "bid_D.docx",
    "E": "bid_E.docx",
}


class Failure(Exception):
    """验收不通过：带可读原因。"""


async def _login(client: httpx.AsyncClient) -> None:
    state = (await client.get("/api/auth/state")).json()
    if state.get("initialized"):
        response = await client.post("/api/auth/login", json={"username": "acceptance", "password": "Acceptance@2026"})
        if response.status_code == 401:
            # 用管理员建一个验收专用账号，不动演示账号
            response = await client.post("/api/auth/login", json={"username": "admin", "password": "Inspector@2026"})
            if response.status_code != 200:
                raise Failure("登录失败：请先设置管理员，或确认 admin 账号的密码")
            created = await client.post(
                "/api/users", json={"username": "acceptance", "display_name": "验收", "password": "Acceptance@2026", "role": "owner"}
            )
            if created.status_code not in (200, 201, 409):
                created = await client.post(
                    "/api/users",
                    json={"username": "acceptance", "display_name": "验收", "password": "Acceptance@2026", "role": "admin"},
                )
            await client.post("/api/auth/logout")
            response = await client.post("/api/auth/login", json={"username": "acceptance", "password": "Acceptance@2026"})
    else:
        response = await client.post(
            "/api/auth/setup", json={"username": "acceptance", "display_name": "验收", "password": "Acceptance@2026"}
        )
        if response.status_code == 201:
            return
        response = await client.post("/api/auth/login", json={"username": "acceptance", "password": "Acceptance@2026"})
    if response.status_code != 200:
        raise Failure(f"登录失败（{response.status_code}）：{response.text[:200]}")


async def _create_project(client: httpx.AsyncClient, name: str) -> str:
    response = await client.post(
        "/api/projects", json={"name": name, "procurement_mode": "公开招标", "jurisdiction": "construction"}
    )
    if response.status_code != 201:
        raise Failure(f"建项目失败（{response.status_code}）：{response.text[:200]}")
    return response.json()["id"]


async def _upload(client: httpx.AsyncClient, project_id: str, path: Path, role: str, bidder_id: str | None = None) -> dict:
    data = {"role": role}
    if bidder_id:
        data["bidder_id"] = bidder_id
    with path.open("rb") as handle:
        response = await client.post(
            f"/api/projects/{project_id}/documents",
            files={"file": (path.name, handle, "application/octet-stream")},
            data=data,
        )
    if response.status_code != 201:
        raise Failure(f"上传 {path.name} 失败（{response.status_code}）：{response.text[:200]}")
    return response.json()


async def _add_bidder(client: httpx.AsyncClient, project_id: str, name: str) -> str:
    response = await client.post(f"/api/projects/{project_id}/bidders", json={"name": name})
    if response.status_code != 201:
        raise Failure(f"建投标人 {name} 失败（{response.status_code}）：{response.text[:200]}")
    return response.json()["id"]


async def _run_stage(client: httpx.AsyncClient, project_id: str, stage: str, timeout_s: float = 600) -> dict:
    started = await client.post(f"/api/projects/{project_id}/runs", json={"stage": stage})
    if started.status_code not in (200, 201):
        raise Failure(f"发起{stage}审查失败（{started.status_code}）：{started.text[:300]}")
    run_id = started.json()["id"]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        detail = (await client.get(f"/api/runs/{run_id}")).json()
        if detail["status"] in {"succeeded", "failed"}:
            if detail["status"] == "failed":
                raise Failure(f"{stage}审查失败：{detail.get('error') or '未给原因'}")
            return detail
        await asyncio.sleep(1.5)
    raise Failure(f"{stage}审查超时（{timeout_s:.0f} 秒）")


def _quote_of(finding: dict) -> str:
    for item in finding.get("evidence") or []:
        quote = (item.get("quote") or "").strip()
        if quote:
            return quote
    return ""


def _judge_pre(findings: list[dict], answers: dict) -> dict:
    expected = answers.get("pre") or []
    negatives = answers.get("pre_negatives") or []
    def text_of(finding: dict) -> str:
        return " ".join(str(finding.get(key) or "") for key in ("title", "fact", "reason", "other_explanations"))

    hit, missed = [], []
    for item in expected:
        needle = (item.get("quote_contains") or "").strip()
        matched = [f for f in findings if needle and needle in " ".join(str(e.get("quote") or "") for e in (f.get("evidence") or []))]
        if not matched:
            matched = [f for f in findings if needle and needle in text_of(f)]
        (hit if matched else missed).append(item["id"])
    false_positives = []
    for finding in findings:
        body = text_of(finding)
        for needle in negatives:
            if needle and needle in body:
                false_positives.append({"id": finding.get("rule_id"), "negative": needle, "title": finding.get("title")})
                break
    return {"expected": len(expected), "hit": hit, "missed": missed, "false_positives": false_positives}


def _judge_mid(findings: list[dict], answers: dict, letters: dict[str, str]) -> dict:
    expected = answers.get("mid") or []
    hit, missed = [], []
    for item in expected:
        rule = item.get("rule")
        matched = [f for f in findings if f.get("rule_id") == rule]
        if matched:
            hit.append(item["id"])
        else:
            missed.append({"id": item["id"], "rule": rule, "note": item.get("note")})
    return {"expected": len(expected), "hit": hit, "missed": missed}


_TEXT_CACHE: dict[str, str | None] = {}


def _normalize(value: str) -> str:
    """归一化：去掉所有空白字符，只留文字，避免换行与空格差异造成假失败。"""
    return "".join(ch for ch in value if not ch.isspace())


async def _document_text(client: httpx.AsyncClient, document_id: str | None) -> str | None:
    """取一个文档的全文用于逐字校验。

    走 /api/documents/{id}/file 下载原始上传件，再用工程里同一个解析器抽文本——
    这样校验的是“用户实际上传的那份文件”，不依赖服务端是否另有全文接口。
    """
    if not document_id:
        return None
    if document_id in _TEXT_CACHE:
        return _TEXT_CACHE[document_id]

    text: str | None = None
    response = await client.get(f"/api/documents/{document_id}/file")
    if response.status_code == 200:
        from app.pipeline.parsing import parse  # 与审查用的是同一个解析器

        suffix = ".pdf"
        disposition = response.headers.get("content-disposition", "")
        for candidate in (".pdf", ".docx", ".xlsx", ".csv"):
            if candidate in disposition.lower():
                suffix = candidate
                break
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
            handle.write(response.content)
            temp_path = Path(handle.name)
        try:
            parsed = parse(temp_path)
            text = "\n".join(block.text for block in parsed.blocks)
        finally:
            temp_path.unlink(missing_ok=True)
    _TEXT_CACHE[document_id] = text
    return text


async def _check_citations(client: httpx.AsyncClient, run: dict, project_id: str) -> dict:
    """引文可回查：摘录要能在所属文件原文里逐字找到；页码要落在文件页数范围内。"""
    documents = {d["id"]: d for d in (await client.get(f"/api/projects/{project_id}/documents")).json()["items"]}
    total = verified = page_ok = with_quote = 0
    failures: list[dict] = []
    for finding in run.get("findings") or []:
        for evidence in finding.get("evidence") or []:
            quote = (evidence.get("quote") or "").strip()
            if not quote:
                continue
            with_quote += 1
            total += 1
            document_id = evidence.get("document_id") or finding.get("document_id")
            page_no = evidence.get("page_no")
            document = documents.get(document_id or "")
            if document and isinstance(page_no, int):
                pages = document.get("page_count") or 0
                if pages == 0 or 1 <= page_no <= pages:
                    page_ok += 1
            # 用后端解析出的块文本做逐字比对：摘录归一化后必须能在所属文件里找到
            text = await _document_text(client, document_id)
            if text is None:
                # 拿不到原文时如实标注为“未能核验”，不计入可回查
                failures.append({"finding": finding.get("id"), "quote": quote[:60], "reason": "取不到原文"})
                continue
            if _normalize(quote) in _normalize(text):
                verified += 1
            else:
                failures.append({"finding": finding.get("id"), "quote": quote[:60], "reason": "原文中找不到"})
    return {
        "with_quote": with_quote,
        "verified": verified,
        "page_ok": page_ok,
        "total": total,
        "rate": round(verified / total, 4) if total else 1.0,
        "page_rate": round(page_ok / total, 4) if total else 1.0,
        "failures": failures[:10],
    }


async def _review_once(client: httpx.AsyncClient, run: dict) -> dict:
    findings = run.get("findings") or []
    if not findings:
        return {"skipped": True, "reason": "没有审查发现可复核"}
    first = findings[0]
    accepted = await client.post(
        f"/api/findings/{first['id']}/review", json={"action": "accept", "note": "验收脚本：采纳"}
    )
    if accepted.status_code != 200:
        raise Failure(f"复核失败（{accepted.status_code}）：{accepted.text[:200]}")
    history = (accepted.json().get("review_history") or [])
    if not history:
        raise Failure("复核后没有留痕：review_history 为空")
    return {"finding": first["id"], "review_status": accepted.json().get("review_status"), "history": len(history)}


async def _export(client: httpx.AsyncClient, run_id: str) -> dict:
    result = {}
    for fmt in ("docx", "xlsx", "json"):
        response = await client.get(f"/api/runs/{run_id}/report?format={fmt}")
        if response.status_code != 200:
            raise Failure(f"导出 {fmt} 失败（{response.status_code}）：{response.text[:200]}")
        result[fmt] = len(response.content)
    return result


async def _run_once(client: httpx.AsyncClient, name: str, answers: dict) -> dict:
    project_id = await _create_project(client, name)
    tender = FILES / "tender_test.docx"
    if not tender.exists():
        raise Failure("找不到演示样本，请先运行 python testdata/build_testdata.py")
    await _upload(client, project_id, tender, "tender")

    letters = {}
    for letter, filename in BIDDER_FILES.items():
        path = FILES / filename
        if not path.exists():
            continue
        bidder_name = (answers.get("bidders") or {}).get(letter) or f"投标人{letter}"
        bidder_id = await _add_bidder(client, project_id, bidder_name)
        letters[letter] = bidder_id
        await _upload(client, project_id, path, "bid", bidder_id)

    for extra in ("platform_opening_5.xlsx", "evaluation_scores.xlsx"):
        path = FILES / extra
        if path.exists():
            await _upload(client, project_id, path, "platform" if "platform" in extra else "evaluation")

    pre = await _run_stage(client, project_id, "pre")
    mid = await _run_stage(client, project_id, "mid")

    pre_findings = pre.get("findings") or []
    mid_findings = mid.get("findings") or []

    return {
        "project_id": project_id,
        "pre": {
            "run_id": pre["id"],
            "mode": pre.get("mode"),
            "findings": len(pre_findings),
            "grades": _grade_counts(pre_findings),
            "match": _judge_pre(pre_findings, answers),
            "citation": await _check_citations(client, pre, project_id),
        },
        "mid": {
            "run_id": mid["id"],
            "mode": mid.get("mode"),
            "findings": len(mid_findings),
            "rating": (mid.get("summary") or {}).get("rating"),
            "expected_rating": "重点核查",
            "match": _judge_mid(mid_findings, answers, letters),
            "graph": len((await client.get(f"/api/runs/{mid['id']}/graph")).json().get("edges") or []),
        },
        "review": await _review_once(client, pre),
        "export": await _export(client, pre["id"]),
    }


def _grade_counts(findings: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for finding in findings:
        grade = finding.get("grade") or "未分级"
        counts[grade] = counts.get(grade, 0) + 1
    return counts


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return round(len(a & b) / len(a | b), 4)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--keep", action="store_true", help="跑完不删项目")
    parser.add_argument("--repeat", type=int, default=1, help="跑几轮算一致性（至少 2 才有意义）")
    parser.add_argument("--out", default="", help="指标 JSON 的输出路径")
    args = parser.parse_args()

    if not ANSWERS.exists():
        print(f"找不到答案表：{ANSWERS}", file=sys.stderr)
        return 2
    answers = yaml.safe_load(ANSWERS.read_text(encoding="utf-8"))

    stamp = time.strftime("%m%d-%H%M%S")
    async with httpx.AsyncClient(base_url=args.base_url, timeout=600.0) as client:
        try:
            await _login(client)
        except Failure as exc:
            print(f"[失败] {exc}", file=sys.stderr)
            return 1

        rounds = []
        for index in range(max(1, args.repeat)):
            name = f"验收-{stamp}-{index + 1}"
            print(f"第 {index + 1} 轮：{name}")
            try:
                result = await _run_once(client, name, answers)
            except Failure as exc:
                print(f"[失败] {exc}", file=sys.stderr)
                return 1
            rounds.append(result)
            print(
                f"  招标文件审查 {result['pre']['findings']} 条 / 应报 {result['pre']['match']['expected']} 条，"
                f"命中 {len(result['pre']['match']['hit'])}，误报 {len(result['pre']['match']['false_positives'])}"
            )
            print(
                f"  投标文件审查 {result['mid']['findings']} 条 / 应报 {result['mid']['match']['expected']} 条，"
                f"命中 {len(result['mid']['match']['hit'])}，项目评级 {result['mid']['rating']}"
            )
            if not args.keep:
                await client.delete(f"/api/projects/{result['project_id']}")

    summary = {
        "base_url": args.base_url,
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "rounds": len(rounds),
        "pre": {
            "expected": rounds[0]["pre"]["match"]["expected"],
            "hit": len(rounds[0]["pre"]["match"]["hit"]),
            "missed": rounds[0]["pre"]["match"]["missed"],
            "false_positives": rounds[0]["pre"]["match"]["false_positives"],
            "citation_rate": rounds[0]["pre"]["citation"]["rate"],
            "page_rate": rounds[0]["pre"]["citation"]["page_rate"],
            "mode": rounds[0]["pre"]["mode"],
        },
        "mid": {
            "expected": rounds[0]["mid"]["match"]["expected"],
            "hit": len(rounds[0]["mid"]["match"]["hit"]),
            "missed": rounds[0]["mid"]["match"]["missed"],
            "rating": rounds[0]["mid"]["rating"],
            "expected_rating": rounds[0]["mid"]["expected_rating"],
            "graph_edges": rounds[0]["mid"]["graph"],
            "mode": rounds[0]["mid"]["mode"],
        },
        "review": rounds[0]["review"],
        "export_bytes": rounds[0]["export"],
    }
    if len(rounds) > 1:
        summary["consistency"] = _jaccard(
            {x for x in rounds[0]["pre"]["match"]["hit"]},
            {x for x in rounds[1]["pre"]["match"]["hit"]},
        )

    print("\n===== 指标 =====")
    print(f"招标文件审查：命中 {summary['pre']['hit']}/{summary['pre']['expected']}，"
          f"误报 {len(summary['pre']['false_positives'])}，引文可回查 {summary['pre']['citation_rate']:.1%}，"
          f"页码正确 {summary['pre']['page_rate']:.1%}")
    print(f"投标文件审查：命中 {summary['mid']['hit']}/{summary['mid']['expected']}，"
          f"项目评级 {summary['mid']['rating']}（应为 {summary['mid']['expected_rating']}），"
          f"图谱边 {summary['mid']['graph_edges']}")
    print(f"复核留痕：{summary['review']}")
    print(f"导出：{summary['export_bytes']}")
    if "consistency" in summary:
        print(f"两轮一致性（按命中集合的 Jaccard）：{summary['consistency']}")

    out = Path(args.out) if args.out else Path(__file__).resolve().parents[2] / "data" / "acceptance.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n指标已写入 {out}")

    failed = (
        summary["pre"]["hit"] < summary["pre"]["expected"]
        or summary["pre"]["false_positives"]
        or summary["mid"]["hit"] < summary["mid"]["expected"]
        or summary["mid"]["rating"] != summary["mid"]["expected_rating"]
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
