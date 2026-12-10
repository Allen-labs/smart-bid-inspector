"""规则库与引擎的衔接：规则库里停用或调过强度的规则，分析时照此执行。"""

from __future__ import annotations

from dataclasses import replace

from app.inspection.common import Draft
from app.inspection.rules import STRONG, WEAK, Rule

RuleStates = dict[str, "RuleState"]


class RuleState:
    """规则库里一条规则现在的状态。strength 为 None 表示沿用它自己的强度。"""

    __slots__ = ("enabled", "strength")

    def __init__(self, enabled: bool = True, strength: str | None = None) -> None:
        self.enabled = enabled
        self.strength = strength

    def __repr__(self) -> str:  # 测试失败时看得懂
        return f"RuleState(enabled={self.enabled}, strength={self.strength!r})"


def load(raw: dict[str, dict] | None) -> RuleStates:
    """把接口层给的状态整理成引擎用的样子；不认识的强度一律不采用。"""
    states: RuleStates = {}
    for code, entry in (raw or {}).items():
        strength = (entry or {}).get("strength")
        states[str(code)] = RuleState(enabled=bool((entry or {}).get("enabled", True)), strength=strength if strength in (STRONG, WEAK) else None)
    return states


def _follows(code: str, current: str, state: RuleState | None) -> str:
    return state.strength if state is not None and state.strength else current


def apply_pre(rules: list[Rule], states: RuleStates) -> tuple[list[Rule], dict]:
    """招标文件的规则：停用的不参与匹配，强度按规则库。"""
    kept: list[Rule] = []
    applied: dict = {"disabled": [], "strength": {}}
    for rule in rules:
        state = states.get(rule.id)
        if state is not None and not state.enabled:
            applied["disabled"].append(rule.id)
            continue
        strength = _follows(rule.id, rule.strength, state)
        if strength != rule.strength:
            applied["strength"][rule.id] = strength
        kept.append(rule if strength == rule.strength else replace(rule, strength=strength))
    return kept, applied


def apply_mid(drafts: list[Draft], states: RuleStates) -> tuple[list[Draft], dict]:
    """投标文件的线索：停用的规则不出线索，强度按规则库（评级与模型意见都看这个强度）。"""
    kept: list[Draft] = []
    applied: dict = {"disabled": [], "strength": {}}
    for draft in drafts:
        state = states.get(draft.rule_id)
        if state is not None and not state.enabled:
            applied["disabled"].append(draft.rule_id)
            continue
        strength = _follows(draft.rule_id, draft.rule_strength, state)
        if strength != draft.rule_strength:
            applied["strength"][draft.rule_id] = strength
            draft.rule_strength = strength
        kept.append(draft)
    applied["disabled"] = sorted(set(applied["disabled"]))
    return kept, applied


def note(applied: dict | None) -> str | None:
    """这一次分析按规则库做了哪些调整；没有调整就不出声。"""
    if not applied:
        return None
    disabled = list(applied.get("disabled") or [])
    strength = dict(applied.get("strength") or {})
    parts = []
    if disabled:
        parts.append(f"规则库里停用了 {len(disabled)} 条规则（{'、'.join(disabled)}），本次不参与分析")
    if strength:
        parts.append(f"按规则库调整强度的 {len(strength)} 条（{'、'.join(strength)}）")
    return "；".join(parts) + "。" if parts else None
