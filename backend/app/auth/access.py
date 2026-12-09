"""数据范围：谁能看哪些项目。

契约 §2.2：
- operator、reviewer 只能看自己是成员的项目；
- guest 只看示例项目（projects.is_sample 为真）；
- owner、legal、leader、rule_maintainer、admin 看全部。

“成员”= project_members 里有他，另外两种情况也算：他是这个项目的负责人（projects.owner_id）
或被指定为复核人（projects.reviewer_id）——否则指定了复核人却看不到项目，流程就断了。

这两个函数由协调者合入项目、材料、运行等路由；不在范围内时抛 403 AUTH_FORBIDDEN。
"""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import ProjectMember
from app.auth.permissions import MEMBER_SCOPED_ROLES, SAMPLE_SCOPED_ROLES
from app.auth.service import CurrentUser
from app.core.errors import AppError
from app.models import Project


def _forbidden() -> AppError:
    # 不说“这个项目存在但你没权限”，避免把项目编号当成探测工具
    return AppError("AUTH_FORBIDDEN", "没有权限访问该项目", status=403)


def sees_all_projects(user: CurrentUser | None) -> bool:
    """没有登录体系（user 为 None）时按“能看全部”处理，测试与单用户本机形态不受影响。"""
    if user is None:
        return True
    return user.role not in MEMBER_SCOPED_ROLES and user.role not in SAMPLE_SCOPED_ROLES


async def project_ids_for(session: AsyncSession, user: CurrentUser | None) -> list[str] | None:
    """用户能看的项目编号；None 表示“全部”，调用方不用再拼条件。"""
    if sees_all_projects(user):
        return None
    assert user is not None
    if user.role in SAMPLE_SCOPED_ROLES:
        rows = (await session.execute(select(Project.id).where(Project.is_sample.is_(True)))).scalars()
        return list(rows)
    members = (
        await session.execute(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id))
    ).scalars()
    ids = set(members)
    owned = (
        await session.execute(
            select(Project.id).where(or_(Project.owner_id == user.id, Project.reviewer_id == user.id))
        )
    ).scalars()
    ids.update(owned)
    return sorted(ids)


async def ensure_project_access(session: AsyncSession, user: CurrentUser | None, project_id: str) -> Project | None:
    """在数据范围内则返回项目（不存在时返回 None，由调用方决定要不要 404）；不在范围内抛 403。"""
    if not project_id:
        raise _forbidden()
    if sees_all_projects(user):
        return await session.get(Project, project_id)
    assert user is not None
    if user.role in SAMPLE_SCOPED_ROLES:
        project = await session.get(Project, project_id)
        if project is None or not project.is_sample:
            raise _forbidden()
        return project
    membership = (
        await session.execute(
            select(ProjectMember.project_id).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == user.id
            )
        )
    ).scalars().first()
    if membership is not None:
        return await session.get(Project, project_id)
    project = await session.get(Project, project_id)
    if project is not None and user.id in {project.owner_id, project.reviewer_id}:
        return project
    raise _forbidden()


async def ensure_run_access(session: AsyncSession, user: CurrentUser | None, run_id: str) -> None:
    """按运行所属的项目判断数据范围；供运行、线索、报告相关路由用。"""
    from app.models import Run  # 局部导入：避免与协调者的模型改动互相影响导入顺序

    run = await session.get(Run, run_id)
    if run is None:
        return  # 不存在交给调用方报 404
    await ensure_project_access(session, user, run.project_id)
