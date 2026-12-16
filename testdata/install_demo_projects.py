"""把 testdata/roadshow 下的代表性项目装进运行中的环境，并跑出分析结果。

用法（先登录拿到 Cookie，或给用户名密码）：

    python testdata/install_demo_projects.py --base http://127.0.0.1:8765 \
        --user demo-admin --password '…'

    # 线上（只在服务器本机执行，避免把管理员密码放到命令行历史里）
    docker compose -f docker-compose.prod.yml exec -T app \
        python testdata/install_demo_projects.py --base http://127.0.0.1:8765 \
        --user admin --password-file /run/secrets/admin

动作：读每个项目的 project.yaml → 建项目 → 建投标人 → 上传招标/投标/开标/评标/快照
     → 跑标前体检（pre）→ 跑标中审查（mid）→ 等分析结束 → 汇总结果。

幂等：同名项目已存在时先跳过（加 --replace 则先删后建）。
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

DEMO_DIR = Path(__file__).resolve().parent / "roadshow"
TERMINAL = {"succeeded", "failed", "cancelled"}


def _request(
    base: str,
    method: str,
    path: str,
    *,
    cookie: str = "",
    body: dict | None = None,
    files: dict[str, tuple[str, bytes, str]] | None = None,
    form: dict[str, str] | None = None,
) -> tuple[int, dict]:
    """发一个请求。files/form 走 multipart，否则走 JSON。"""
    url = base.rstrip("/") + path
    headers: dict[str, str] = {}
    if cookie:
        headers["Cookie"] = cookie

    if files or form:
        boundary = "----sbi" + str(int(time.time() * 1000))
        chunks: list[bytes] = []
        for key, value in (form or {}).items():
            chunks.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            )
        for key, (filename, content, mime) in (files or {}).items():
            chunks.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'
                f"Content-Type: {mime}\r\n\r\n".encode()
            )
            chunks.append(content)
            chunks.append(b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())
        payload = b"".join(chunks)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode()
        headers["Content-Type"] = "application/json; charset=utf-8"
    else:
        payload = b""

    request = urllib.request.Request(url, data=payload or None, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw.decode("utf-8", "replace")[:300]}


def login(base: str, user: str, password: str) -> str:
    status, data = _request(base, "POST", "/api/auth/login", body={"username": user, "password": password})
    if status != 200:
        raise SystemExit(f"登录失败：{status} {data}")
    # 从响应里拿不到 Set-Cookie，改用 /api/auth/login 的简单会话：这里直接再登一次拿头
    request = urllib.request.Request(
        base.rstrip("/") + "/api/auth/login",
        data=json.dumps({"username": user, "password": password}).encode(),
        method="POST",
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        for header, value in response.headers.items():
            if header.lower() == "set-cookie":
                return value.split(";", 1)[0]
    raise SystemExit("登录成功但没拿到会话 Cookie")


def wait_run(base: str, cookie: str, run_id: str, *, timeout: int = 900) -> dict:
    """等一次分析结束。分析是后台任务，轮询详情直到终态。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, data = _request(base, "GET", f"/api/runs/{run_id}", cookie=cookie)
        if status == 200 and data.get("status") in TERMINAL:
            return data
        time.sleep(3)
    return {"status": "timeout", "error": f"{timeout} 秒内没有结束"}


def load_snapshot(base: str, cookie: str, project_id: str, bidder_ids: dict[str, str], path: Path) -> str:
    """把企业信息快照导入核验源，再对这个项目跑一次核验，生成可供实体服务使用的 ExternalFact。"""
    verifier = "qcc-open"
    # 1) 导入快照（核验源必须先在注册表里存在；qcc-open 是工商与关联数据那一类）
    status, data = _request(
        base,
        "POST",
        f"/api/verifiers/{verifier}/snapshots",
        cookie=cookie,
        files={"file": (path.name, path.read_bytes(), "text/csv")},
        form={"snapshot_date": "2026-12-01"},
    )
    if status not in (200, 201):
        print(f"    快照导入失败：{status} {str(data)[:160]}")
        return ""
    # 2) 该核验源切到 snapshot 模式后，才会用这份离线数据而不是去连官方接口
    status, data = _request(
        base, "PUT", f"/api/verifiers/{verifier}", cookie=cookie, body={"enabled": True, "mode": "snapshot"}
    )
    if status not in (200, 201):
        print(f"    核验源切快照模式失败：{status} {str(data)[:160]}")
        return ""
    # 3) 一键核验：结果写进 ExternalFact
    status, job = _request(
        base,
        "POST",
        "/api/verifications",
        cookie=cookie,
        body={"project_id": project_id, "bidder_ids": list(bidder_ids.values()), "verifier_ids": [verifier], "dry_run": False},
    )
    if status not in (200, 201, 202):
        print(f"    核验任务发起失败：{status} {str(job)[:160]}")
        return ""
    job_id = job.get("job_id") or job.get("id")
    deadline = time.monotonic() + 300
    while job_id and time.monotonic() < deadline:
        status, detail = _request(base, "GET", f"/api/jobs/{job_id}", cookie=cookie)
        if status == 200 and detail.get("status") in TERMINAL:
            break
        time.sleep(2)
    return f"快照已导入，核验任务 {job_id}"


def install_one(base: str, cookie: str, folder: Path, *, replace: bool) -> dict:
    manifest = yaml.safe_load((folder / "project.yaml").read_text(encoding="utf-8"))
    name = manifest["name"]
    files = manifest["files"]

    # 已有同名项目：按需替换
    _, listing = _request(base, "GET", "/api/projects?page=1&size=100", cookie=cookie)
    existing = next((item for item in listing.get("items", []) if item["name"] == name), None)
    if existing and not replace:
        print(f"  - 已存在，跳过（加 --replace 可覆盖）：{name}")
        return {"name": name, "skipped": True, "project_id": existing["id"]}
    if existing:
        _request(base, "DELETE", f"/api/projects/{existing['id']}", cookie=cookie)

    status, project = _request(
        base,
        "POST",
        "/api/projects",
        cookie=cookie,
        body={
            "name": name,
            "procurement_mode": manifest.get("procurement_mode", "公开招标"),
            "jurisdiction": manifest.get("jurisdiction", "common"),
            # 行业与归口分组：列表按它们展示，不填就显示“通用/未分组”
            "industry": manifest.get("industry"),
            "group_name": manifest.get("group_name", "集团采购评审"),
        },
    )
    if status not in (200, 201):
        raise SystemExit(f"建项目失败：{status} {project}")
    project_id = project["id"]

    # 把当前登录用户设为项目负责人：列表里的“经办人”取项目成员表的 owner，
    # 不设就永远显示“未指定”，真实项目不该这样。
    # /api/auth/me 直接返回用户对象（没有再包一层 user）
    _, me = _request(base, "GET", "/api/auth/me", cookie=cookie)
    user_id = me.get("id") or (me.get("user") or {}).get("id")
    if user_id:
        _request(
            base,
            "POST",
            f"/api/projects/{project_id}/members",
            cookie=cookie,
            body={"user_id": user_id, "role_in_project": "owner"},
        )

    # 投标人
    bidder_ids: dict[str, str] = {}
    for bidder_name in manifest["bidders"]:
        status, row = _request(
            base,
            "POST",
            f"/api/projects/{project_id}/bidders",
            cookie=cookie,
            body={"name": bidder_name, "note": "演示数据"},
        )
        if status in (200, 201):
            bidder_ids[bidder_name] = row["id"]

    def upload(path: Path, role: str, *, bidder: str | None = None, title: str | None = None) -> bool:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        form = {"role": role}
        if bidder:
            form["bidder_id"] = bidder_ids[bidder]
        if title:
            form["title"] = title
        status, data = _request(
            base,
            "POST",
            f"/api/projects/{project_id}/documents",
            cookie=cookie,
            files={"file": (path.name, path.read_bytes(), mime)},
            form=form,
        )
        if status not in (200, 201):
            print(f"    上传失败 {path.name}：{status} {str(data)[:160]}")
            return False
        return True

    upload(folder / files["tender"], "tender", title="招标文件")
    for bidder_name, filename in files["bids"].items():
        upload(folder / filename, "bid", bidder=bidder_name, title=f"{bidder_name} 投标文件")
    if files.get("platform"):
        upload(folder / files["platform"], "platform", title="开标一览表")
    if files.get("evaluation"):
        upload(folder / files["evaluation"], "evaluation", title="评标打分表")

    # 企业信息快照走正规链路：导入核验源的离线快照 → 该源切到 snapshot → 一键核验 → 生成外部事实
    # 直接把它当材料上传，实体服务读不到（它只读 ExternalFact），关系图会是空的
    snapshot_note = ""
    if files.get("snapshot"):
        snapshot_note = load_snapshot(base, cookie, project_id, bidder_ids, folder / files["snapshot"])

    # 跑两个阶段的审查
    runs: dict[str, dict] = {}
    for stage in ("pre", "mid"):
        status, run = _request(base, "POST", f"/api/projects/{project_id}/runs", cookie=cookie, body={"stage": stage})
        if status not in (200, 201):
            print(f"    发起 {stage} 失败：{status} {str(run)[:160]}")
            continue
        print(f"    分析中（{stage}）…")
        runs[stage] = wait_run(base, cookie, run["id"])

    # 有外部事实的项目再重建一次实体关系图（分析链路不负责建图）
    entity_note = ""
    if snapshot_note:
        status, rebuilt = _request(base, "POST", f"/api/projects/{project_id}/entities/rebuild", cookie=cookie)
        if status in (200, 201):
            status, clues = _request(base, "GET", f"/api/projects/{project_id}/entities/clues", cookie=cookie)
            entity_note = f"实体 {rebuilt.get('entities')} 个、关系 {rebuilt.get('relations')} 条、" \
                          f"关系线索 {len((clues or {}).get('items') or [])} 条"

    # 汇总：等级、线索数、命中的规则
    _, detail = _request(base, "GET", f"/api/runs/{runs['mid']['id']}", cookie=cookie) if "mid" in runs else (0, {})
    findings = detail.get("findings") or []
    hit_rules = sorted({item.get("rule_id") for item in findings if item.get("rule_id")})
    grade = None
    for item in findings:
        if item.get("grade") == "重点核查":
            grade = "重点核查"
            break
    if grade is None and findings:
        grade = "疑似异常" if any(item.get("grade") == "疑似异常" for item in findings) else "一般关注"

    return {
        "name": name,
        "project_id": project_id,
        "slug": manifest["slug"],
        "grade": grade or "未发现异常",
        "clue_count": len(findings),
        "rules": hit_rules,
        "pre_status": runs.get("pre", {}).get("status"),
        "mid_status": runs.get("mid", {}).get("status"),
        "snapshot": snapshot_note,
        "entities": entity_note,
        "expect": manifest.get("expect", {}),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8765")
    parser.add_argument("--user", default="demo-admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--password-file", default="")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--only", default="", help="只装某个 slug，例如 01-lighting-collusion")
    args = parser.parse_args()

    password = args.password
    if args.password_file:
        password = Path(args.password_file).read_text(encoding="utf-8").strip()
    if not password:
        raise SystemExit("需要 --password 或 --password-file")

    cookie = login(args.base, args.user, password)
    folders = sorted(path.parent for path in DEMO_DIR.glob("*/project.yaml"))
    if args.only:
        folders = [folder for folder in folders if folder.name == args.only]

    results = []
    for folder in folders:
        print(f"安装：{folder.name}")
        try:
            results.append(install_one(args.base, cookie, folder, replace=args.replace))
        except SystemExit as exc:
            print(f"  失败：{exc}")

    print("\n=== 结果 ===")
    for row in results:
        if row.get("skipped"):
            print(f"- {row['name']}：已存在，跳过")
            continue
        print(
            f"- {row['name']}（{row['slug']}）\n"
            f"    结论 {row['grade']}｜线索 {row['clue_count']} 条｜规则 {', '.join(row['rules']) or '无'}\n"
            f"    pre={row['pre_status']} mid={row['mid_status']}"
            + (f"\n    {row['snapshot']}" if row.get("snapshot") else "")
            + (f"\n    {row['entities']}" if row.get("entities") else "")
        )
    print("\n=== 与预期对照 ===")
    for row in results:
        if row.get("skipped"):
            continue
        expect = row.get("expect") or {}
        want = expect.get("mid_grade") or expect.get("entity_clue") or "—"
        print(f"- {row['slug']}：预期 {want}｜实际 {row['grade']}")

    # 报告写到可写位置：生产容器的根文件系统是只读的，演示数据目录写不进去。
    # 优先数据目录（挂载卷），再退回演示目录；两处都失败也不该让安装本身报错。
    candidates = []
    data_dir = os.environ.get("INSPECTOR_DATA_DIR")
    if data_dir:
        candidates.append(Path(data_dir) / "demo-install-report.json")
    candidates.append(DEMO_DIR / "install-report.json")
    for target in candidates:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"\n明细已写入 {target}")
            break
        except OSError as exc:
            print(f"\n报告写入 {target} 失败：{exc}")


if __name__ == "__main__":
    main()
    sys.exit(0)
