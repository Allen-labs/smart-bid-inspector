"""融合决策表：规则强度 × 模型结论 × 证据校验 → 最终处理。

每一行对应设计文档 04《智能体 Harness 与规则智能融合设计》5.3 的一行，键名与表里的顺序一致，
便于逐行单测。三条硬规则在这里落地：

1. 模型不能凭空升级等级：规则未命中时，模型的发现只能进“待人工确认”。
2. 模型不能凭空降级强规则：强规则被模型反对只降一级并留痕，不会不报。
3. 证据不通过一律不采用：摘录找不到原文，模型结论丢弃。
"""

from __future__ import annotations

from dataclasses import dataclass

STRONG = "strong"  # 确定性命中且有明确法条：单独即可定级
WEAK = "weak"  # 统计信号或需要结合项目特点：需要模型或证据支持
NONE = "none"  # 规则未命中（知识库召回的待研判条款）

AGREE = "agree"  # 模型同意规则结论 / 模型自己发现了风险
OPPOSE = "oppose"  # 模型认为不构成风险
UNSURE = "unsure"  # 模型不足以判断
ABSENT = "absent"  # 模型没有参与

CHANNEL_FINDING = "finding"
CHANNEL_EXCLUDED = "excluded"
CHANNEL_NEEDS_HUMAN = "needs_human"
CHANNEL_DROPPED = "dropped"  # 不出线索也不进排除日志（规则未命中且模型没发现）

HIGH_CONFIDENCE = 0.7  # 弱规则 + 模型同意：达到这个置信度才不需要人工确认
MIN_CONFIDENCE = 0.5  # 低于这个置信度的模型结论不能直接采信


@dataclass(frozen=True)
class Fusion:
    """一行决策的结果。"""

    decision: str  # 决策行的键
    grade: str | None  # 最终等级；None 表示不报
    channel: str
    note: str  # 给人看的说明，进线索的“融合决策”
    flagged: bool = False  # 线索成立，但需要人工确认（等级不变）


def _downgrade(grade: str) -> str:
    """降一级。招标文件审查只有两档，最低档保持不变。"""
    return "疑似风险" if grade == "重点关注" else grade


def fuse(
    *,
    rule_strength: str,
    rule_grade: str,
    stance: str,
    confidence: float,
    citation_passed: bool,
) -> Fusion:
    """按决策表给出最终处理。rule_strength 取 strong / weak / none。"""
    # 证据不通过：模型结论一律不采用（硬规则 3）
    if stance != ABSENT and not citation_passed:
        if rule_strength == STRONG:
            return Fusion(
                "citation_failed_strong",
                rule_grade,
                CHANNEL_FINDING,
                "模型摘录未通过逐字校验，模型结论已丢弃，按强规则定级",
            )
        return Fusion(
            "citation_failed",
            None,
            CHANNEL_NEEDS_HUMAN,
            "模型摘录未通过逐字校验，模型结论已丢弃；弱规则单独不足以定级，转人工确认",
            flagged=True,
        )

    # 模型没有参与：只有强规则能单独定级
    if stance == ABSENT:
        if rule_strength == STRONG:
            return Fusion("rule_only_strong", rule_grade, CHANNEL_FINDING, "强规则命中，未启用模型研判，按规则定级")
        if rule_strength == WEAK:
            return Fusion(
                "rule_only_weak", rule_grade, CHANNEL_FINDING, "弱规则命中，未启用模型研判，按规则定级并待人工确认", True
            )
        return Fusion("no_rule_no_model", None, CHANNEL_DROPPED, "规则未命中，模型也没有参与，不出线索")

    # 置信度过低：降级并标需人工确认
    if confidence < MIN_CONFIDENCE:
        if rule_strength == NONE:
            return Fusion(
                "low_confidence_model_only", None, CHANNEL_DROPPED, "模型发现但置信度低于下限，不作为线索"
            )
        return Fusion(
            "low_confidence_downgrade",
            _downgrade(rule_grade),
            CHANNEL_FINDING,
            f"模型置信度 {confidence:.2f} 低于 {MIN_CONFIDENCE}，降一级并需人工确认",
            flagged=True,
        )

    if rule_strength == NONE:
        if stance == AGREE:
            return Fusion(
                "model_only_needs_human",
                "疑似风险",
                CHANNEL_NEEDS_HUMAN,
                "规则未命中，由模型发现；不自动升级，进待人工确认",
                flagged=True,
            )
        return Fusion("model_only_dropped", None, CHANNEL_DROPPED, "规则未命中，模型也不认为构成风险，不出线索")

    if rule_strength == STRONG:
        if stance == AGREE:
            return Fusion("strong_agree", rule_grade, CHANNEL_FINDING, "强规则命中 + 模型同意 → 采用规则默认等级")
        if stance == OPPOSE:
            # 硬规则 2：只降一级并留痕，不能直接不报
            return Fusion(
                "strong_oppose_downgrade",
                _downgrade(rule_grade),
                CHANNEL_FINDING,
                "强规则命中 + 模型认为另有合理解释 → 降一级并进人工抽样",
                flagged=True,
            )
        return Fusion("strong_unsure", rule_grade, CHANNEL_FINDING, "强规则命中 + 模型不足以判断 → 保持规则等级")

    # 弱规则
    if stance == AGREE:
        if confidence >= HIGH_CONFIDENCE:
            return Fusion("weak_agree", rule_grade, CHANNEL_FINDING, "弱规则命中 + 模型同意（置信度达标）→ 疑似风险")
        return Fusion(
            "weak_agree_low_confidence",
            rule_grade,
            CHANNEL_FINDING,
            f"弱规则命中 + 模型同意但置信度 {confidence:.2f} 低于 {HIGH_CONFIDENCE} → 疑似风险，需人工确认",
            flagged=True,
        )
    if stance == OPPOSE:
        return Fusion("weak_oppose_excluded", None, CHANNEL_EXCLUDED, "弱规则命中 + 模型反对 → 不报，记入排除日志")
    return Fusion(
        "weak_unsure",
        rule_grade,
        CHANNEL_FINDING,
        "弱规则命中 + 模型不足以判断 → 保持规则等级，需人工确认",
        flagged=True,
    )
