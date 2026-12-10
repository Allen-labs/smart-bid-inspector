"""过程记录：把每一步写进 run_steps 表，前端据此展示时间线。

每一步里的模型调用、工具调用、知识检索也留痕（event）：挂在当前步骤上，随步骤一起落库。
全链路追踪靠它回答“这个结论是怎么来的”——只记动作与摘要，不记原文全文、密钥与完整报文。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import RunStep

MAX_EVENTS_PER_STEP = 60  # 一个步骤里最多留多少条事件；超出只留前面的，避免把步骤写成一个日志文件
EVENT_FIELDS = ("kind", "title", "summary", "duration_ms", "status", "model", "tool", "attempts", "paused")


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
        self._events: list[dict] = []

    async def check(self) -> None:
        """在长步骤的循环里调用：用户取消时及时停下，不必等整个步骤跑完。"""
        if self._should_cancel is not None and self._should_cancel(self._run_id):
            raise RunCancelled(self._run_id)

    async def event(self, payload: dict) -> None:
        """一次模型调用、工具调用或知识检索的留痕。只留摘要字段，入参与结果全文不留。"""
        row = {key: payload[key] for key in EVENT_FIELDS if payload.get(key) not in (None, "")}
        row["at"] = datetime.now(UTC).isoformat(timespec="seconds")
        row["summary"] = str(row.get("summary") or "")[:200]
        self._events.append(row)

    async def start(self, key: str, name: str) -> int:
        await self.check()
        self._seq += 1
        self._events = []
        async with self._factory() as session:
            step = RunStep(run_id=self._run_id, seq=self._seq, key=key, name=name, status="running")
            session.add(step)
            await session.commit()
            self._current = step.id
            return step.id

    async def finish(self, step_id: int, detail: dict | None = None, status: str = "done") -> None:
        if step_id == self._current and self._events:
            # 这一步里发生过的调用跟着步骤一起落库
            detail = {**(detail or {}), "events": self._events[:MAX_EVENTS_PER_STEP]}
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
