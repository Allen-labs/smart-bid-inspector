"""一键载入示例：一个示例项目、五家投标人、四类材料与四个演示账号。

素材来自 testdata/files，标准答案在 testdata/answers.yaml。示例项目与演示账号都可以反复载入：
同名示例项目先删后建，账号已存在时复用并重置密码与启用状态，载入两次的结果一致。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import yaml
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.models import ProjectMember
from app.auth.permissions import ROLE_ADMIN, ROLE_LEADER, ROLE_OPERATOR, ROLE_REVIEWER, role_name
from app.core.config import REPO_DIR, get_settings
from app.models import Bidder, Document, Project
from app.schemas.material import DocumentRole

SAMPLE_PROJECT_NAME = "2026 年浦东新区路灯养护项目"

SAMPLE_DIR = REPO_DIR / "testdata" / "files"
ANSWERS_FILE = REPO_DIR / "testdata" / "answers.yaml"

# 演示账号口令：仅用于本机演示环境（INSPECTOR_DEMO_MODE=true）。
# 必须满足 passwords.password_problem 的强度要求——演示账号不该是唯一能绕过策略的入口。
DEMO_PASSWORD = "Sbi@Show2026"

# 四个演示账号：角色代码取自 app/auth/permissions.py
# 显示名不带“演示”两个字：它们会出现在项目的经办人、报告的编制人这些位置，界面上不出现这类字样
DEMO_ACCOUNTS: tuple[tuple[str, str, str], ...] = (
    ("demo-admin", "系统管理员", ROLE_ADMIN),
    ("demo-operator", "经办人员", ROLE_OPERATOR),
    ("demo-reviewer", "复核人员", ROLE_REVIEWER),
    ("demo-leader", "查看账号", ROLE_LEADER),
)

# 投标人代号顺序；answers.yaml 只有 A–C，D/E 取自 testdata/build_testdata.py 的同一组虚构名称
BIDDER_LETTERS: tuple[str, ...] = ("A", "B", "C", "D", "E")
EXTRA_BIDDERS: dict[str, str] = {
    "D": "上海丁亥市政养护有限公司",
    "E": "上海戊子照明设备有限公司",
}
# 与 testdata/build_testdata.py 的 CREDIT_CODES 一致；平台表里的统一社会信用代码同源
CREDIT_CODES: dict[str, str] = {
    "A": "91310115MA1K3A01X1",
    "B": "91310115MA1K3B02X2",
    "C": "91310115MA1K3C03X3",
    "D": "91310115MA1K3D04X4",
    "E": "91310115MA1K3E05X5",
}

# 扩展名 → MIME，与 app/api/documents.py 的 ALLOWED 保持一致
MIME_OF = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
}


async def load_sample(session: AsyncSession) -> dict:
    """载入示例项目与演示账号；可重复执行。返回项目、投标人与演示账号。"""
    await service.seed_builtin_roles(session)

    # 同名示例项目先删后建：数据库级联清掉投标人、材料、运行、线索等，上传目录一并清掉
    await _remove_existing_sample(session)

    accounts = await _ensure_demo_accounts(session)
    by_role = {account["role"]: account for account in accounts}

    project = Project(
        name=SAMPLE_PROJECT_NAME,
        procurement_mode="公开招标",
        jurisdiction="gov",
        stage="draft",
        is_sample=True,
        owner_id=by_role[ROLE_OPERATOR]["id"],
        reviewer_id=by_role[ROLE_REVIEWER]["id"],
        created_by=by_role[ROLE_ADMIN]["username"],
    )
    session.add(project)
    await session.flush()
    await _add_members(session, project.id, by_role)

    await _attach(session, project.id, None, DocumentRole.tender, "招标文件", "tender_test.docx")

    roster = _bidder_roster()
    bidders: list[dict] = []
    for letter, name, credit_code in roster:
        bidder = Bidder(project_id=project.id, name=name, credit_code=credit_code, note=f"投标人 {letter}")
        session.add(bidder)
        await session.flush()
        await _attach(session, project.id, bidder.id, DocumentRole.bid, "投标文件", f"bid_{letter}.docx")
        bidders.append({"id": bidder.id, "letter": letter, "name": name, "credit_code": credit_code})

    # 平台与评标：开标一览表用五家都在的版本（platform_opening_5.xlsx）
    await _attach(session, project.id, None, DocumentRole.platform, "平台数据（开标一览表）", "platform_opening_5.xlsx")
    await _attach(session, project.id, None, DocumentRole.evaluation, "评标资料（评标打分表）", "evaluation_scores.xlsx")
    # 外部数据快照没有独立的角色常量，按平台数据归档
    await _attach(session, project.id, None, DocumentRole.platform, "外部数据快照", "external_company_snapshot.csv")

    await session.commit()
    return {
        "project_id": project.id,
        "bidders": bidders,
        "demo_accounts": [
            {
                "username": account["username"],
                "display_name": account["display_name"],
                "role": account["role"],
                "role_name": role_name(account["role"]),
            }
            for account in accounts
        ],
        "documents": await _document_count(session, project.id),
    }


async def _remove_existing_sample(session: AsyncSession) -> None:
    ids = list(
        (await session.execute(select(Project.id).where(Project.name == SAMPLE_PROJECT_NAME))).scalars()
    )
    if not ids:
        return
    await session.execute(delete(Project).where(Project.id.in_(ids)))
    await session.commit()
    uploads = Path(get_settings().data_dir) / "uploads"
    for project_id in ids:
        shutil.rmtree(uploads / project_id, ignore_errors=True)


async def _ensure_demo_accounts(session: AsyncSession) -> list[dict]:
    """建四个演示账号；已存在时复用，并重置密码、角色与启用状态。"""
    accounts: list[dict] = []
    for username, display_name, role in DEMO_ACCOUNTS:
        user = await service.create_user(session, username, display_name, DEMO_PASSWORD, role, demo=True)
        user.display_name = display_name
        user.role = role
        user.disabled = False
        user.demo = True
        await service.set_password(session, user, DEMO_PASSWORD)
        await service.revoke_sessions(session, user.id)
        accounts.append({"id": user.id, "username": user.username, "display_name": display_name, "role": role})
    await session.flush()
    return accounts


async def _add_members(session: AsyncSession, project_id: str, by_role: dict[str, dict]) -> None:
    """经办人、复核人是“只看自己参与的项目”的角色，把示例项目加进他们的成员范围。"""
    session.add_all(
        [
            ProjectMember(project_id=project_id, user_id=by_role[ROLE_OPERATOR]["id"], role_in_project="member"),
            ProjectMember(project_id=project_id, user_id=by_role[ROLE_REVIEWER]["id"], role_in_project="reviewer"),
        ]
    )
    await session.flush()


def _bidder_roster() -> list[tuple[str, str, str]]:
    answers = yaml.safe_load(ANSWERS_FILE.read_text(encoding="utf-8")) or {}
    names: dict[str, str] = answers.get("bidders") or {}
    roster: list[tuple[str, str, str]] = []
    for letter in BIDDER_LETTERS:
        name = names.get(letter) or EXTRA_BIDDERS.get(letter)
        if not name:
            continue
        roster.append((letter, name, CREDIT_CODES[letter]))
    if len(roster) < len(BIDDER_LETTERS):
        raise RuntimeError(f"答案文件里的投标人不足 {len(BIDDER_LETTERS)} 家：{ANSWERS_FILE}")
    return roster


async def _attach(
    session: AsyncSession,
    project_id: str,
    bidder_id: str | None,
    role: DocumentRole,
    title: str,
    file_name: str,
) -> Document:
    """把 testdata 素材复制进数据目录并按上传接口的约定入库。"""
    source = SAMPLE_DIR / file_name
    if not source.is_file():
        raise FileNotFoundError(f"示例素材缺失：{source}")
    data = source.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    ext = source.suffix.lower()

    rel = Path("uploads") / project_id / role.value / (bidder_id or "-") / sha256[:2] / f"{sha256}{ext}"
    target = Path(get_settings().data_dir) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    document = Document(
        project_id=project_id,
        bidder_id=bidder_id,
        role=role.value,
        title=title,
        file_name=file_name,
        storage_path=rel.as_posix(),
        sha256=sha256,
        mime=MIME_OF.get(ext, "application/octet-stream"),
        size=len(data),
        page_count=_page_count(source, ext),
    )
    session.add(document)
    await session.flush()
    return document


def _page_count(path: Path, ext: str) -> int:
    """页数与上传接口一致：PDF 取真实页数，Excel 取工作表数，Word 与 CSV 记 1。"""
    if ext == ".pdf":
        import pymupdf

        with pymupdf.open(str(path)) as doc:
            return doc.page_count
    if ext == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        try:
            return max(1, len(book.sheetnames))
        finally:
            book.close()
    return 1


async def _document_count(session: AsyncSession, project_id: str) -> int:
    from sqlalchemy import func

    return int(
        (
            await session.execute(
                select(func.count()).select_from(Document).where(Document.project_id == project_id)
            )
        ).scalar_one()
    )
