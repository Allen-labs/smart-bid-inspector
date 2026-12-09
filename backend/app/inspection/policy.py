"""分析策略：决定一次分析里哪些线索送模型、最多送几条、判断的稳定程度。

策略只有一份（id=global），存在 analysis_policy 表里。没有配置过时用这里的默认值：
只送不确定的线索（开）、法定情形一律复核（开）、单次最多 12 条、温度 0.1。

“法定情形一律复核”打开意味着：命中法定“视为串通”的强规则即使规则等级已经是最高档，
也要让模型再判一次，看有没有别的合理解释。这是默认行为——宁可多一次调用，也不让
误报直接进报告。

三个策略项各自的作用点：
- low_confidence_only：打开时，规则已经能定的强证据线索不送模型；关掉则所有线索都送。
- statutory_always：打开时，命中法定“视为串通”的强规则必须送模型再判一次。
- max_per_run：单次分析最多研判多少条，超出的只保留规则结论（过程明细里写明超了几条）。
- temperature：模型研判的稳定程度，越低越一致。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AnalysisPolicy


@dataclass(frozen=True)
class Policy:
    low_confidence_only: bool = True
    statutory_always: bool = True
    max_per_run: int = 12
    temperature: float = 0.1

    def clamp(self) -> Policy:
        return Policy(
            low_confidence_only=self.low_confidence_only,
            statutory_always=self.statutory_always,
            max_per_run=max(1, min(int(self.max_per_run), 200)),
            temperature=max(0.0, min(float(self.temperature), 2.0)),
        )


DEFAULT = Policy()


async def load(session: AsyncSession) -> Policy:
    row = await session.get(AnalysisPolicy, "global")
    if row is None:
        return DEFAULT
    return Policy(
        low_confidence_only=bool(row.low_confidence_only),
        statutory_always=bool(row.statutory_always),
        max_per_run=int(row.max_per_run),
        temperature=float(row.temperature),
    ).clamp()


async def save(session: AsyncSession, policy: Policy, user: str | None = None) -> Policy:
    value = policy.clamp()
    row = await session.get(AnalysisPolicy, "global")
    if row is None:
        row = AnalysisPolicy(id="global")
        session.add(row)
    row.low_confidence_only = value.low_confidence_only
    row.statutory_always = value.statutory_always
    row.max_per_run = value.max_per_run
    row.temperature = value.temperature
    row.updated_by = user
    await session.flush()
    return value
