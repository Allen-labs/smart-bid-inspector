"""过程记录：把每一步写进 run_steps 表，前端据此展示时间线。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import RunStep


class RunCancelled(Exception):
    """用户取消了这次运行：在最近的检查点停下，已经写库的步骤保留。"""


class Recorder:
    """一个运行对应一个记录器。步骤按开始顺序编号。"""

    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        run_id: str,
        should_cancel: Callable[[str], bool] | None = None,
    ) -> None:
        self._factory = factory
        self._run_id = run_id
        self._seq = 0
        self._current: int | None = None
        self._should_cancel = should_cancel

    async def check(self) -> None:
        """在长步骤的循环里调用：用户取消时及时停下，不必等整个步骤跑完。"""
        if self._should_cancel is not None and self._should_cancel(self._run_id):
            raise RunCancelled(self._run_id)

    async def start(self, key: str, name: str) -> int:
        await self.check()
        self._seq += 1
        async with self._factory() as session:
            step = RunStep(run_id=self._run_id, seq=self._seq, key=key, name=name, status="running")
            session.add(step)
            await session.commit()
            self._current = step.id
            return step.id

    async def finish(self, step_id: int, detail: dict | None = None, status: str = "done") -> None:
        async with self._factory() as session:
            step = await session.get(RunStep, step_id)
            if step is None:
                return
            step.status = status
            step.detail = detail or {}
            step.finished_at = datetime.now(UTC)
            await session.commit()
        if step_id == self._current:
            self._current = None

    async def abort(self, note: str) -> None:
        """运行被取消或失败时收尾：还挂着的步骤标成跳过，界面不留“进行中”。"""
        if self._current is None:
            return
        step_id, self._current = self._current, None
        async with self._factory() as session:
            step = await session.get(RunStep, step_id)
            if step is None or step.status != "running":
                return
            step.status = "skipped"
            step.detail = {"说明": note}
            step.finished_at = datetime.now(UTC)
            await session.commit()
