"""外部数据源配置、离线快照导入、人工核验任务与存证。

第一版不抓取任何网站：这里没有出网调用，实时接口一律不可用。
"""

from __future__ import annotations

import hashlib
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import guard_project, guard_verification
from app.core import db
from app.core.config import get_settings
from app.core.errors import AppError, invalid, not_found
from app.models import Project
from app.providers import registry
from app.providers.models import STATUS_PENDING, STATUSES, ProviderConfig, VerificationTask
from app.providers.schemas import (
    ProviderOut,
    ProviderQuery,
    ProviderUpdate,
    SnapshotOut,
    VerificationCreate,
    VerificationOut,
)
from app.schemas.material import Page

router = APIRouter(tags=["providers"])

MAX_SNAPSHOT_BYTES = 50 * 1024 * 1024  # 单份快照 50 MB
MAX_EVIDENCE_BYTES = 100 * 1024 * 1024  # 单份存证 100 MB
UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _out(config: ProviderConfig) -> ProviderOut:
    return ProviderOut(
        name=config.name,
        label=registry.label_of(config),
        kind=config.kind,
        kind_label=registry.kind_label(config.kind),
        mode=config.mode,
        enabled=config.enabled,
        rate_limit_rpm=config.rate_limit_rpm,
        cache_ttl_s=config.cache_ttl_s,
        description=config.description,
        fallback=config.fallback,
        last_error=config.last_error or None,
        snapshot_count=len(registry.list_snapshots(config.name)),
    )


def _require(name: str) -> ProviderConfig:
    config = registry.get_provider(name)
    if config is None:
        raise not_found("数据源", name)
    return config


async def _read_limited(upload: UploadFile, limit: int, label: str) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := await upload.read(1 << 20):
        size += len(chunk)
        if size > limit:
            raise AppError("SYS_INVALID_INPUT", f"{label}超过 {limit // (1024 * 1024)} MB，请拆分后再上传")
        chunks.append(chunk)
    if size == 0:
        raise invalid(f"{label}是空的")
    return b"".join(chunks)


# ---------- 数据源配置 ----------


@router.get("/providers", response_model=list[ProviderOut])
async def list_providers() -> list[ProviderOut]:
    return [_out(config) for config in registry.load_providers()]


@router.put("/providers/{name}", response_model=ProviderOut)
async def update_provider(name: str, body: ProviderUpdate) -> ProviderOut:
    _require(name)
    try:
        config = registry.update_provider(
            name,
            mode=body.mode,
            enabled=body.enabled,
            rate_limit_rpm=body.rate_limit_rpm,
            cache_ttl_s=body.cache_ttl_s,
            fallback=body.fallback,
        )
    except ValueError as exc:
        raise invalid(str(exc)) from None
    except KeyError:
        raise not_found("数据源", name) from None
    return _out(config)


@router.post("/providers/{name}/query")
async def query_provider(name: str, body: ProviderQuery) -> dict:
    """按这个数据源当前的配置取一条外部事实。不做任何网络请求：
    快照模式读本地快照，模拟模式返回带“演示数据”标记的内容，人工模式返回核验事项。"""
    _require(name)
    try:
        fact = registry.query_fact(name, body.subject.strip(), body.snapshot_date)
    except KeyError:
        raise not_found("数据源", name) from None
    except registry.SnapshotError as exc:
        raise invalid(f"取数失败：{exc}") from None
    return {**fact.as_dict(), "label": registry.LABELS.get(name, name)}


@router.get("/providers/{name}/snapshots", response_model=list[SnapshotOut])
async def list_snapshots(name: str) -> list[SnapshotOut]:
    _require(name)
    return [
        SnapshotOut(snapshot_date=info.snapshot_date, count=info.count, created_at=info.created_at)
        for info in registry.list_snapshots(name)
    ]


@router.post("/providers/{name}/snapshots", response_model=SnapshotOut, status_code=201)
async def import_snapshot(
    name: str,
    file: UploadFile = File(...),
    snapshot_date: str = Form(...),
) -> SnapshotOut:
    """导入一份离线快照（JSON 或 CSV），存到 data/snapshots/{name}/{日期}.json。"""
    _require(name)
    file_name = Path(file.filename or "").name[:255]
    data = await _read_limited(file, MAX_SNAPSHOT_BYTES, "快照文件")
    try:
        date = registry.validate_snapshot_date(snapshot_date)
        records = registry.parse_snapshot(file_name, data)
    except registry.SnapshotError as exc:
        raise invalid(str(exc)) from None
    info = registry.write_snapshot(name, date, records, source_file=file_name)
    return SnapshotOut(snapshot_date=info.snapshot_date, count=info.count, created_at=info.created_at)


# ---------- 人工核验 ----------


@router.get(
    "/projects/{project_id}/verifications",
    response_model=Page[VerificationOut],
    dependencies=[Depends(registry.ensure_schema)],
)
async def list_verifications(
    project: Project = Depends(guard_project), session: AsyncSession = Depends(db.get_session)
) -> Page[VerificationOut]:
    project_id = project.id
    rows = list(
        (
            await session.execute(
                select(VerificationTask)
                .where(VerificationTask.project_id == project_id)
                .order_by(VerificationTask.created_at, VerificationTask.id)
            )
        ).scalars()
    )
    return Page(items=[VerificationOut.model_validate(row, from_attributes=True) for row in rows], total=len(rows))


@router.post(
    "/projects/{project_id}/verifications",
    response_model=VerificationOut,
    status_code=201,
    dependencies=[Depends(registry.ensure_schema)],
)
async def create_verification(
    body: VerificationCreate,
    project: Project = Depends(guard_project),
    session: AsyncSession = Depends(db.get_session),
) -> VerificationOut:
    project_id = project.id
    if await session.get(Project, project_id) is None:
        raise not_found("项目", project_id)
    official_source = body.official_source.strip()
    if not official_source.startswith(("http://", "https://")):
        raise invalid(
            "核验入口必须是官方查询入口的链接",
            detail="例如国家企业信用信息公示系统 https://www.gsxt.gov.cn/ ；本系统不会去抓取该链接",
        )
    task = VerificationTask(
        project_id=project_id,
        subject=body.subject.strip(),
        item=body.item.strip(),
        official_source=official_source,
    )
    session.add(task)
    await session.commit()
    return VerificationOut.model_validate(task, from_attributes=True)


def _evidence_dir(task_id: str) -> Path:
    # 编号是服务端生成的十六进制串；不含路径分隔符，不会被拼到目录外面
    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
        raise not_found("核验任务", task_id)
    return Path(get_settings().data_dir) / "verifications" / task_id


@router.get("/verifications/{task_id}/evidence")
async def download_evidence(
    task: VerificationTask = Depends(guard_verification), session: AsyncSession = Depends(db.get_session)
) -> FileResponse:
    """查看或下载存证文件。图片与 PDF 直接在浏览器里打开，其余格式下载。"""
    task_id = task.id
    if task is None or not task.evidence_name:
        raise not_found("存证文件", task_id)
    target = (_evidence_dir(task_id) / task.evidence_name).resolve()
    if not target.is_file() or _evidence_dir(task_id).resolve() not in target.parents:
        raise not_found("存证文件", task_id)
    inline = target.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
    return FileResponse(target, filename=task.evidence_name, content_disposition_type="inline" if inline else "attachment")


@router.delete("/verifications/{task_id}", status_code=204)
async def delete_verification(
    task: VerificationTask = Depends(guard_verification), session: AsyncSession = Depends(db.get_session)
) -> None:
    """删除一条核验任务，存证文件一并清掉。"""
    task_id = task.id
    if task is None:
        raise not_found("核验任务", task_id)
    await session.delete(task)
    await session.commit()
    if re.fullmatch(r"[0-9a-f]{32}", task_id):
        shutil.rmtree(_evidence_dir(task_id), ignore_errors=True)


@router.put(
    "/verifications/{task_id}",
    response_model=VerificationOut,
    dependencies=[Depends(registry.ensure_schema)],
)
async def update_verification(
    task: VerificationTask = Depends(guard_verification),
    evidence: UploadFile | None = File(None),
    status: str | None = Form(None),
    conclusion: str | None = Form(None),
    verifier: str | None = Form(None),
    session: AsyncSession = Depends(db.get_session),
) -> VerificationOut:
    """登记核验结论，可选上传存证文件（存到 data/verifications/{id}/）。"""
    task_id = task.id

    if status is not None:
        if status not in STATUSES:
            raise invalid(f"状态只能是 {'、'.join(STATUSES)}")
        task.status = status
        task.verified_at = None if status == STATUS_PENDING else datetime.now(UTC)
    if conclusion is not None:
        task.conclusion = conclusion.strip()[:2000]
    if verifier is not None:
        task.verifier = verifier.strip()[:50] or None
    if evidence is not None:
        task.evidence_name = await _store_evidence(task_id, evidence)

    await session.commit()
    return VerificationOut.model_validate(task, from_attributes=True)


async def _store_evidence(task_id: str, upload: UploadFile) -> str:
    """把存证文件落到 data/verifications/{id}/。同名文件不覆盖，追加序号。"""
    original = Path(upload.filename or "").name[:200] or "evidence"
    safe = UNSAFE_NAME.sub("_", original).strip(" .") or "evidence"
    directory = Path(get_settings().data_dir) / "verifications" / task_id
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / safe
    index = 1
    while target.exists():
        target = directory / f"{Path(safe).stem}-{index}{Path(safe).suffix}"
        index += 1

    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as handle:
            while chunk := await upload.read(1 << 20):
                size += len(chunk)
                if size > MAX_EVIDENCE_BYTES:
                    raise AppError("SYS_INVALID_INPUT", "存证文件超过 100 MB，请压缩后再上传")
                digest.update(chunk)
                handle.write(chunk)
        if size == 0:
            raise invalid("存证文件是空的")
    except BaseException:
        target.unlink(missing_ok=True)  # 失败不留半个文件
        raise
    return target.name
