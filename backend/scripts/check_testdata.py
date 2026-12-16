"""用带标准答案的测试样本跑一遍审查，逐条对照答案：命中、漏报、误报。

用法（后端已启动）：
    python backend/scripts/check_testdata.py [--base-url http://127.0.0.1:8765] [--keep]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx
import yaml

REPO = Path(__file__).resolve().parents[2]
FILES = REPO / "testdata" / "files"
ANSWERS = yaml.safe_load((REPO / "testdata" / "answers.yaml").read_text(encoding="utf-8"))
PROJECT_NAME = "测试样本（自动生成）"


def upload(
    client: httpx.Client, project_id: str, name: str, role: str, title: str, bidder_id: str | None = None
) -> dict:
    data = {"role": role, "title": title}
    if bidder_id:
        data["bidder_id"] = bidder_id
    with (FILES / name).open("rb") as handle:
        response = client.post(
            f"/api/projects/{project_id}/documents", files={"file": (name, handle)}, data=data, timeout=300
        )
    response.raise_for_status()
    return response.json()


def wait_run(client: httpx.Client, run_id: str, limit: float = 900) -> dict:
    began = time.monotonic()
    last = ""
    while time.monotonic() - began < limit:
        run = client.get(f"/api/runs/{run_id}").json()
        status = f"{run['status']} " + " ".join(f"{s['name']}:{s['status']}" for s in run["steps"])
        if status != last:
            print(f"    [{time.monotonic() - began:5.0f}s] {status}", flush=True)
            last = status
        if run["status"] in {"succeeded", "failed"}:
            return run
        time.sleep(1.5)
    raise TimeoutError("审查运行超时")


def quotes(finding: dict) -> str:
    return " ".join((item.get("quote") or "") for item in finding.get("evidence") or [])


def bidders_of(finding: dict) -> set[str]:
    return {(item.get("bidder_name") or "") for item in finding.get("evidence") or [] if item.get("bidder_name")}


def check_pre(run: dict) -> tuple[int, int, int]:
    findings = run["findings"]
    hits = misses = 0
    print("\n标前：植入问题是否查出")
    for expected in ANSWERS["pre"]:
        found = next(
            (f for f in findings if f["rule_id"] == expected["rule"] and expected["quote_contains"] in quotes(f)), None
        )
        if found:
            hits += 1
            flag = "" if found["grade"] == expected["grade"] else f"  ← 等级 {found['grade']}，答案 {expected['grade']}"
            print(f"  命中  {expected['id']}  {expected['rule']}  [{found['grade']}]  {found['judged_by']}{flag}")
        else:
            misses += 1
            print(f"  漏报  {expected['id']}  {expected['rule']}  期望片段：{expected['quote_contains']}")

    false_positives = 0
    print("\n标前：不应报出的条款")
    for fragment in ANSWERS["pre_negatives"]:
        hit = next((f for f in findings if fragment in quotes(f)), None)
        if hit:
            false_positives += 1
            print(f"  误报  “{fragment}”  被 {hit['rule_id']} 报出：{hit['title']}")
    if not false_positives:
        print(f"  全部 {len(ANSWERS['pre_negatives'])} 条对照条款均未误报")

    matched = {
        id(f)
        for f in findings
        if any(e["quote_contains"] in quotes(f) and e["rule"] == f["rule_id"] for e in ANSWERS["pre"])
    }
    extra = [f for f in findings if id(f) not in matched]
    if extra:
        print("\n标前：答案之外的线索（需人工判断是否合理）")
        for finding in extra:
            print(f"  ?  {finding['rule_id']}  [{finding['grade']}]  {finding['title']}  证据：{quotes(finding)[:60]}")
    return hits, misses, false_positives


def check_mid(run: dict) -> tuple[int, int, int]:
    findings = run["findings"]
    names = ANSWERS["bidders"]
    hits = misses = 0
    print("\n标中：植入问题是否查出")
    for expected in ANSWERS["mid"]:
        wanted = {names[code] for code in expected["bidders"]}
        found = next((f for f in findings if f["rule_id"] == expected["rule"] and wanted <= bidders_of(f)), None)
        if found:
            hits += 1
            print(f"  命中  {expected['id']}  {expected['rule']}  [{found['grade']}]  {expected['note']}")
        else:
            misses += 1
            print(f"  漏报  {expected['id']}  {expected['rule']}  {expected['note']}")

    false_positives = 0
    print("\n标中：不应出现的线索")
    for expected in ANSWERS["mid_negatives"]:
        wanted = {names[code] for code in expected["bidders"]}
        hit = next((f for f in findings if f["rule_id"] == expected["rule"] and wanted <= bidders_of(f)), None)
        if hit:
            false_positives += 1
            print(f"  误报  {expected['rule']}  {'、'.join(sorted(wanted))}  {expected['note']}")
    if not false_positives:
        print(f"  {len(ANSWERS['mid_negatives'])} 条对照均未误报")

    rating = (run.get("summary") or {}).get("rating")
    ok_rating = rating == ANSWERS["mid_rating"]
    print(f"\n标中：项目等级 {rating}（答案 {ANSWERS['mid_rating']}）{'✓' if ok_rating else '✗'}")
    if not ok_rating:
        false_positives += 1
    return hits, misses, false_positives


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--keep", action="store_true", help="跑完保留项目，便于在界面上看")
    args = parser.parse_args()

    with httpx.Client(base_url=args.base_url, trust_env=False, timeout=60) as client:
        for item in client.get("/api/projects", params={"q": PROJECT_NAME}).json()["items"]:
            client.delete(f"/api/projects/{item['id']}")

        project = client.post(
            "/api/projects", json={"name": PROJECT_NAME, "procurement_mode": "公开招标", "jurisdiction": "construction"}
        ).json()
        project_id = project["id"]
        bidder_ids = {}
        for code, name in ANSWERS["bidders"].items():
            bidder_ids[code] = client.post(f"/api/projects/{project_id}/bidders", json={"name": name}).json()["id"]
        upload(client, project_id, "tender_test.docx", "tender", "招标文件（测试样本）")
        for code, name in (("A", "bid_A.docx"), ("B", "bid_B.docx"), ("C", "bid_C.docx")):
            upload(client, project_id, name, "bid", "技术标", bidder_ids[code])
        upload(client, project_id, "platform_opening.csv", "platform", "开标记录")
        print(f"项目 {project_id}：招标资料 1 份、投标文件 3 份、平台数据 1 份")

        print("\n开始标前审查")
        pre_run = wait_run(client, client.post(f"/api/projects/{project_id}/runs", json={"stage": "pre"}).json()["id"])
        if pre_run["status"] == "failed":
            print(f"标前运行失败：{pre_run['error']}")
            return 2
        print(f"  汇总：{pre_run['summary']}")
        pre_hits, pre_misses, pre_fp = check_pre(pre_run)

        print("\n开始标中分析")
        mid_run = wait_run(client, client.post(f"/api/projects/{project_id}/runs", json={"stage": "mid"}).json()["id"])
        if mid_run["status"] == "failed":
            print(f"标中运行失败：{mid_run['error']}")
            return 2
        print(f"  汇总：{mid_run['summary']}")
        mid_hits, mid_misses, mid_fp = check_mid(mid_run)

        for fmt in ("docx", "xlsx", "json"):
            response = client.get(f"/api/runs/{pre_run['id']}/report", params={"format": fmt})
            print(f"导出 {fmt}：HTTP {response.status_code}，{len(response.content) // 1024} KB")

        if not args.keep:
            client.delete(f"/api/projects/{project_id}")

    total_expected = len(ANSWERS["pre"]) + len(ANSWERS["mid"])
    total_hits = pre_hits + mid_hits
    print(f"\n合计：命中 {total_hits}/{total_expected}，漏报 {pre_misses + mid_misses}，误报 {pre_fp + mid_fp}")
    return 0 if total_hits == total_expected and pre_fp + mid_fp == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
