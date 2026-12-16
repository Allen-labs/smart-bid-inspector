"""冒烟测试：对一个已经启动的后端跑一遍材料管理链路（不跑审查）。

验证五件事：健康检查、建项目、建投标人、上传招标资料与投标文件并分开列出、删除项目。
跑完会把它建的项目删掉，不留数据。

用法：
    python backend/scripts/smoke.py --samples <样本目录>            # 默认后端 http://127.0.0.1:8765
    python backend/scripts/smoke.py --samples <样本目录> --keep     # 跑完不删，留着在界面上看

装了登录体系后所有 /api 接口都要带 Cookie：脚本先用演示管理员登录（系统尚未初始化时先 setup），
账号密码可以用 --username / --password 覆盖。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

import httpx

ROLES = {"tender": "招标资料", "bid": "投标文件", "platform": "平台数据", "evaluation": "评标资料"}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", required=True, help="样本目录，里面要有招标文件 PDF 和投标文件 DOCX")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--keep", action="store_true", help="跑完不删除项目")
    parser.add_argument("--username", default="demo-admin", help="登录用户名，默认演示管理员")
    parser.add_argument("--password", default=None, help="登录密码；也可用 SBI_DEMO_PASSWORD 环境变量")
    args = parser.parse_args()
    args.password = args.password or os.environ.get("SBI_DEMO_PASSWORD")
    if not args.password:
        sys.exit("请用 --password 或 SBI_DEMO_PASSWORD 提供本机验收账号密码；不要把密码写进脚本")

    samples = Path(args.samples)
    pdfs = sorted(samples.glob("招标文件/*.pdf")) + sorted(samples.glob("*.pdf"))
    docx = sorted(samples.glob("*.docx"))
    if not pdfs or not docx:
        sys.exit(f"样本目录里没有找到 PDF 或 DOCX：{samples}")

    base = args.base_url.rstrip("/")
    steps: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        steps.append((name, ok, detail))
        print(f"  {'通过' if ok else '未通过'}  {name}  {detail}")

    async with httpx.AsyncClient(base_url=base, timeout=120, trust_env=False) as client:
        started = time.perf_counter()

        # 先登录：未初始化时用同一个账号初始化管理员；Cookie 由 AsyncClient 自动保存
        state = (await client.get("/api/auth/state")).json()
        initialized = bool(state.get("initialized"))
        if initialized:
            response = await client.post(
                "/api/auth/login", json={"username": args.username, "password": args.password}
            )
            action = "登录"
        else:
            response = await client.post(
                "/api/auth/setup",
                json={"username": args.username, "display_name": "系统管理员", "password": args.password},
            )
            action = "初始化管理员并登录"
        record(action, response.status_code in (200, 201), f"{args.username}：{response.status_code}")
        if response.status_code not in (200, 201):
            sys.exit(
                f"{action}失败（{response.status_code}）：{response.text}\n"
                "请确认账号密码（--username/--password），或先通过「载入示例项目」创建演示账号"
            )

        health = (await client.get("/api/health", params={"probe": "true"})).json()
        record(
            "健康检查",
            health["checks"]["database"]["status"] == "ok",
            f"整体 {health['status']}，模型：{health['checks']['llm']['detail']}",
        )

        project = (
            await client.post(
                "/api/projects", json={"name": "冒烟测试项目", "procurement_mode": "公开招标", "jurisdiction": "gov"}
            )
        ).json()
        project_id = project["id"]
        record("建项目", bool(project_id), project_id)

        bidder = (await client.post(f"/api/projects/{project_id}/bidders", json={"name": "冒烟测试投标人"})).json()
        record("建投标人档案", bool(bidder.get("id")), bidder.get("name", ""))

        with pdfs[0].open("rb") as fh:
            response = await client.post(
                f"/api/projects/{project_id}/documents",
                files={"file": (pdfs[0].name, fh, "application/pdf")},
                data={"role": "tender", "title": "招标文件"},
            )
        tender = response.json()
        record(
            "上传招标资料（PDF）",
            response.status_code == 201 and tender["page_count"] > 0,
            f"{tender.get('file_name')}，{tender.get('page_count')} 页，{tender.get('size', 0) // 1024} KB",
        )

        with docx[0].open("rb") as fh:
            response = await client.post(
                f"/api/projects/{project_id}/documents",
                files={"file": (docx[0].name, fh, "application/octet-stream")},
                data={"role": "bid", "bidder_id": bidder["id"], "title": "技术标"},
            )
        bid = response.json()
        record(
            "上传投标文件（DOCX，挂到投标人名下）",
            response.status_code == 201 and bid.get("bidder_name") == "冒烟测试投标人",
            f"{bid.get('title')}，归属 {bid.get('bidder_name')}",
        )

        rejected = await client.post(
            f"/api/projects/{project_id}/documents",
            files={"file": ("x.pdf", b"%PDF-1.4", "application/pdf")},
            data={"role": "bid"},
        )
        record("投标文件不指定投标人时被拒绝", rejected.status_code == 422, rejected.json().get("code", ""))

        for role in ("tender", "bid"):
            page = (await client.get(f"/api/projects/{project_id}/documents", params={"role": role})).json()
            owners = {item["bidder_name"] for item in page["items"]}
            record(
                f"按角色列出：{ROLES[role]}",
                page["total"] == 1 and (None in owners) == (role == "tender"),
                f"{page['total']} 份，归属 {owners}",
            )

        file_response = await client.get(f"/api/documents/{tender['id']}/file")
        record("取回原文件", file_response.status_code == 200 and len(file_response.content) == tender["size"])

        if not args.keep:
            removed = await client.delete(f"/api/projects/{project_id}")
            gone = await client.get(f"/api/projects/{project_id}")
            record("删除项目", removed.status_code == 204 and gone.status_code == 404)
        else:
            print(f"\n项目保留，可在界面上查看：{project_id}")

    failed = [name for name, ok, _ in steps if not ok]
    print(f"\n{len(steps) - len(failed)}/{len(steps)} 步通过，耗时 {time.perf_counter() - started:.1f} 秒")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
