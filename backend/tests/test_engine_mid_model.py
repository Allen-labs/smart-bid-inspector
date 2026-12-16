"""投标文件审查的智能研判与融合定级。

模型只回答“是否另有合理解释”：支持则保持等级（弱信号且模型很确定时抬一档），
认为另有合理解释则降一档，不足以判断则保持规则等级；模型从不把线索抬到最高档。
"""

from __future__ import annotations

import json

import pytest

from app.inspection import mid, pair_judge
from app.inspection.common import Draft, Evidence
from app.llm.client import ChatResult


def draft(rule_id: str = "B3-01", grade: str = "疑似异常") -> Draft:
    return Draft(
        rule_id=rule_id,
        category=rule_id.split("-")[0],
        category_name="文件异常一致",
        title="自主章节文本高度相似（甲、乙）",
        grade=grade,
        basis="依据",
        reason="两家投标文件有多段文字高度相似。",
        evidence=[Evidence("d1", "甲.docx", "b1", "甲", 3, None, "本项目拟投入的养护人员共 12 人，均具备相应资格。")],
        rule_strength="strong" if rule_id in mid.STRONG_RULES else "weak",
    )


class Recorder:
    """只记录步骤的假记录器。"""

    def __init__(self) -> None:
        self.steps: list[tuple[str, str, str]] = []

    async def check(self) -> None:
        return None

    async def start(self, key: str, name: str) -> int:
        self.steps.append((key, name, "running"))
        return len(self.steps)

    async def finish(self, step: int, detail: dict, status: str = "done") -> None:
        key, name, _ = self.steps[step - 1]
        self.steps[step - 1] = (key, name, status)
        self.detail = detail


VALID_CITATIONS = [{"evidence_index": 1, "quote": "本项目拟投入的养护人员共 12 人，均具备相应资格。"}]


def reply(
    stance: str,
    confidence: float,
    reason: str = "理由",
    other: str = "无",
    citations: list[dict] | None = None,
) -> ChatResult:
    content = json.dumps(
        {
            "stance": stance,
            "confidence": confidence,
            "reason": reason,
            "other_explanations": other,
            "suggestion": "核对原件",
            "citations": VALID_CITATIONS if citations is None else citations,
        },
        ensure_ascii=False,
    )
    return ChatResult(ok=True, status=200, content=content, latency_ms=12)


def model_judgement(
    *,
    stance: str = "支持",
    confidence: float = 0.8,
    reason: str = "理由",
    other: str = "",
    suggestion: str = "",
    citations: list[dict] | None = None,
) -> pair_judge.PairJudgement:
    return pair_judge.PairJudgement(
        ok=True,
        stance=stance,
        confidence=confidence,
        reason=reason,
        other=other,
        suggestion=suggestion,
        citations=[dict(item) for item in (VALID_CITATIONS if citations is None else citations)],
    )


PROVIDER = {"base_url": "http://mock/v1", "api_key": "x", "models": [{"id": "m", "remote_name": "m"}]}


def test_pair_judge_parses_a_valid_reply(monkeypatch: pytest.MonkeyPatch):
    async def fake_chat(messages, **kwargs):
        assert "待审查的数据" in messages[-1]["content"]
        assert "[证据 1]" in messages[-1]["content"]
        return reply("削弱", 0.8, "属于厂商公开说明", "厂商公开的产品说明")

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    result = _run(pair_judge.judge_pair(draft(), PROVIDER, "m"))
    assert result.ok and result.stance == "削弱" and result.confidence == 0.8
    assert result.other == "厂商公开的产品说明"
    assert result.citations == VALID_CITATIONS


@pytest.mark.parametrize(
    "citations",
    [
        [],
        [{"evidence_index": 2, "quote": "本项目拟投入的养护人员共 12 人"}],
        [{"evidence_index": 1, "quote": ""}],
    ],
    ids=["empty", "wrong-index", "empty-quote"],
)
def test_pair_judge_rejects_missing_or_invalid_citations(monkeypatch: pytest.MonkeyPatch, citations):
    async def fake_chat(messages, **kwargs):
        return reply("支持", 0.8, citations=citations)

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    result = _run(pair_judge.judge_pair(draft(), PROVIDER, "m"))
    assert not result.ok and "不合规" in (result.error or "")


def test_pair_judge_rejects_a_bad_stance(monkeypatch: pytest.MonkeyPatch):
    async def fake_chat(messages, **kwargs):
        return reply("随便", 0.9)

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    result = _run(pair_judge.judge_pair(draft(), PROVIDER, "m"))
    assert not result.ok and "不合规" in (result.error or "")


def test_pair_judge_reports_transport_failure(monkeypatch: pytest.MonkeyPatch):
    async def fake_chat(messages, **kwargs):
        return ChatResult(ok=False, error="ConnectError", latency_ms=5)

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    result = _run(pair_judge.judge_pair(draft(), PROVIDER, "m"))
    assert not result.ok and result.error == "ConnectError"


def test_strong_evidence_is_not_sent_to_the_model():
    # 关掉“法定情形一律复核”：强证据只出规则结论，不送模型
    no_statutory = mid.policy_module.Policy(statutory_always=False)
    assert not mid._needs_model(draft("B10-01", "重点核查"), no_statutory)
    assert not mid._needs_model(draft("B1-06", "重点核查"), no_statutory)
    # 等级高但需要排除公共素材的仍然送；弱信号一律送
    assert mid._needs_model(draft("B3-01", "重点核查"), no_statutory)
    assert mid._needs_model(draft("B1-07", "一般关注"), no_statutory)


def test_policy_decides_what_goes_to_the_model():
    strong = draft("B1-06", "重点核查")  # 法定“视为串通”的强规则
    weak = draft("B3-01", "一般关注")

    # 默认：法定情形一律复核 → 强规则也送；弱信号照常送
    default = mid.policy_module.Policy()
    assert mid._needs_model(strong, default) is True
    assert mid._needs_model(weak, default) is True

    # 关掉“法定情形一律复核” → 强规则不再送
    relaxed = mid.policy_module.Policy(statutory_always=False)
    assert mid._needs_model(strong, relaxed) is False

    # 关掉“只送不确定的线索” → 连已经判到最高档、证据充分的也送
    all_in = mid.policy_module.Policy(low_confidence_only=False)
    assert mid._needs_model(draft("B2-02", "重点核查"), all_in) is True


def test_fusion_keeps_grade_when_model_supports():
    item = draft("B3-01", "疑似异常")
    mid._fuse(item, model_judgement(stance="支持", confidence=0.7, reason="并非模板"))
    assert item.grade == "疑似异常"
    assert item.judged_by == "rule+model"
    assert item.citation_passed is True
    assert "逐字" in item.citation_note
    assert item.fusion_decision == "规则 + 模型支持 → 保持等级"
    assert "并非模板" in item.reason


def test_fusion_raises_one_step_only_for_weak_signal_with_high_confidence():
    item = draft("B1-07", "一般关注")
    mid._fuse(item, model_judgement(stance="支持", confidence=0.85, reason="同一人编制"))
    assert item.grade == "疑似异常"
    # 弱信号抬档后也到不了最高档
    assert item.grade != "重点核查"


def test_fusion_lowers_one_step_when_model_finds_another_explanation():
    item = draft("B3-01", "重点核查")
    mid._fuse(item, model_judgement(stance="削弱", confidence=0.8, reason="厂商公开说明", other="公开"))
    assert item.grade == "疑似异常"
    assert item.confidence <= 0.5
    assert item.other_explanations == "公开"
    assert item.fusion_decision == "规则命中 + 模型认为另有合理解释 → 降一档"


def test_fusion_never_raises_to_the_top_grade():
    item = draft("B1-07", "一般关注")
    mid._fuse(item, model_judgement(stance="支持", confidence=0.99, reason="确定"))
    assert item.grade == "疑似异常"


def test_fusion_keeps_rule_grade_when_model_is_unsure_or_low_confidence():
    for judgement in (
        model_judgement(stance="不足以判断", confidence=0.9, reason="看不出来"),
        model_judgement(stance="削弱", confidence=0.3, reason="也许"),
    ):
        item = draft("B3-01", "疑似异常")
        mid._fuse(item, judgement)
        assert item.grade == "疑似异常"


@pytest.mark.parametrize(
    "citations",
    [
        [],
        [{"evidence_index": 1, "quote": ""}],
        [{"evidence_index": 1, "quote": "本项目拟投入的养护人员共 13 人，均具备相应资格。"}],
        [{"evidence_index": 2, "quote": "本项目拟投入的养护人员共 12 人，均具备相应资格。"}],
    ],
    ids=["empty", "empty-quote", "tampered", "wrong-index"],
)
def test_fusion_rejects_invalid_citations_before_fusing(monkeypatch: pytest.MonkeyPatch, citations):
    def fuse_must_not_run(**kwargs):
        raise AssertionError("引文未通过时不得进入升降级融合")

    monkeypatch.setattr(mid.fusion, "fuse_pair", fuse_must_not_run)
    item = draft("B1-07", "一般关注")
    original_reason = item.reason
    mid._fuse(item, model_judgement(stance="支持", confidence=0.99, citations=citations))

    assert item.grade == "一般关注"
    assert item.reason == original_reason
    assert item.judged_by == "rule"
    assert item.model_grade is None
    assert item.citation_passed is False
    assert "模型结论" in item.citation_note
    assert item.fusion_decision == "规则结论（引文未逐字校验，模型结论丢弃）"


def test_fusion_rejects_a_quote_attributed_to_the_wrong_evidence(monkeypatch: pytest.MonkeyPatch):
    def fuse_must_not_run(**kwargs):
        raise AssertionError("错配证据编号时不得进入升降级融合")

    monkeypatch.setattr(mid.fusion, "fuse_pair", fuse_must_not_run)
    item = draft("B3-01", "重点核查")
    item.evidence.append(Evidence("d2", "乙.docx", "b2", "乙", 4, None, "另一份文件的真实原文。"))
    citations = [{"evidence_index": 2, "quote": "本项目拟投入的养护人员共 12 人，均具备相应资格。"}]
    mid._fuse(item, model_judgement(stance="削弱", confidence=0.9, citations=citations))

    assert item.grade == "重点核查"
    assert item.citation_passed is False
    assert item.judged_by == "rule"


def test_fusion_accepts_whitespace_only_citation_differences():
    item = draft("B1-07", "一般关注")
    citations = [{"evidence_index": 1, "quote": "本项目拟投入的养护人员 共 12 人，均具备相应资格。"}]
    mid._fuse(item, model_judgement(stance="支持", confidence=0.85, citations=citations))

    assert item.grade == "疑似异常"
    assert item.citation_passed is True
    assert item.judged_by == "rule+model"


def test_fusion_marks_missing_and_failed_model_honestly():
    absent = draft("B3-01", "疑似异常")
    mid._fuse(absent, None)
    assert absent.judged_by == "rule" and "未经模型研判" in absent.other_explanations

    failed = draft("B3-01", "疑似异常")
    mid._fuse(failed, pair_judge.PairJudgement(ok=False, error="ConnectError"))
    assert failed.judged_by == "rule" and "模型研判失败" in failed.other_explanations


def test_review_step_skips_without_provider_and_records_the_reason():
    recorder = Recorder()
    results, detail, reason = _run(mid._review_with_model([draft()], None, recorder))
    assert results == {} and reason == "未配置模型网关"
    assert recorder.steps[-1][2] == "skipped"


def test_review_step_marks_mode_reason_when_every_call_fails(monkeypatch: pytest.MonkeyPatch):
    async def fake_chat(messages, **kwargs):
        return ChatResult(ok=False, error="ConnectError")

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    recorder = Recorder()
    results, detail, reason = _run(mid._review_with_model([draft()], PROVIDER, recorder))
    assert len(results) == 1 and reason == "模型调用全部失败，本次只执行规则比对"
    assert detail["失败"] == 1


def test_truncated_output_is_not_accepted_as_a_model_answer(monkeypatch: pytest.MonkeyPatch):
    """推理模型把 max_tokens 用在思考上、正文为空时，必须当成失败。

    这条曾经会静默通过：空正文被当作“模型没有异议”，还会写进结果缓存，
    之后相同输入一直命中空答案——等级永远停在规则那一档，没人看得出模型其实没答。
    """
    truncated = ChatResult(
        ok=True,
        status=200,
        content="",
        finish_reason="length",
        reasoning="想了很久……",
        latency_ms=30,
    )

    async def fake_chat(messages, **kwargs):
        return truncated

    monkeypatch.setattr(pair_judge.client, "chat", fake_chat)
    recorder = Recorder()
    results, detail, reason = _run(mid._review_with_model([draft()], PROVIDER, recorder))
    # 没有可用的模型结论：如实记为失败，而不是“模型认为没问题”
    assert reason == "模型调用全部失败，本次只执行规则比对"
    assert detail["失败"] == 1
    assert all(item.ok is False for item in results.values())


def _run(coroutine):
    import asyncio

    return asyncio.run(coroutine)


def test_platform_rows_with_different_headers_do_not_crash():
    """两份平台文件表头不同（例如 xlsx 用“投标人名称”、csv 用“供应商”），
    混在一起分析时不能因为缺列直接抛 KeyError——实际踩过，整个审查会失败。"""
    from app.inspection import mid

    rows_a = [{"投标人名称": "甲公司", "投标报价": "100"}, {"投标人名称": "乙公司", "投标报价": "105"}]
    rows_b = [{"供应商": "丙公司", "上传IP": "10.0.0.1"}, {"供应商": "丁公司", "上传IP": "10.0.0.1"}]
    drafts = mid._analyse_platform([*rows_a, *rows_b], [])
    assert isinstance(drafts, list)
    # csv 那一组的上传 IP 相同，应当报出来
    assert any("IP" in draft.title for draft in drafts)


def test_platform_rule_title_uses_column_label_not_bidder_name():
    """线索标题必须写清“是什么相同”。

    曾经因为内层循环变量覆盖了外层的列名变量，制作机器码/加密锁/创建标识码/
    保证金账户四类线索的标题全都变成“某投标人名字相同”，用户读不出含义。
    """
    from app.inspection import mid

    rows = [
        {"投标人名称": "甲公司", "制作机器码": "MACHINE-1"},
        {"投标人名称": "乙公司", "制作机器码": "MACHINE-1"},
    ]
    drafts = mid._analyse_platform(rows, [])
    machine = [draft for draft in drafts if draft.rule_id == "B1-06" and "机器码" in draft.title]
    assert machine, f"没有生成机器码线索：{[d.title for d in drafts]}"
    assert machine[0].title.startswith("制作机器码相同"), machine[0].title
    assert "甲公司" in machine[0].title and "乙公司" in machine[0].title
