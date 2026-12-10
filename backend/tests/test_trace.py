"""全链路追踪：每一环的状态与一句话说明都要对着真实数据算出来。"""

from __future__ import annotations

from types import SimpleNamespace

from app.inspection import trace


def _doc(role: str = "bid", status: str = "parsed"):
    return SimpleNamespace(id=f"{role}-{status}", file_name=f"{role}.docx", role=role, parse_status=status, page_count=3)


def _step(key: str, status: str = "done", detail: dict | None = None):
    return SimpleNamespace(seq=1, key=key, name=key, status=status, detail=detail or {}, started_at=None, finished_at=None)


def _finding(rule_id: str = "B1-01", reviewed: bool = False):
    return SimpleNamespace(
        id=rule_id,
        rule_id=rule_id,
        review_status="accepted" if reviewed else "pending",
        category_name="同人编制",
        title="投标文件由同一账户制作",
        grade="疑似异常",
        judged_by="rule",
        fusion_decision=None,
        model_grade=None,
        model_reason=None,
        fact="",
        other_explanations="",
        suggestion="",
        basis="",
        evidence=[],
    )


def _model(**overrides):
    return {
        "judge": {"status": "done", "detail": {}},
        "synthesis": {"status": "done", "detail": {}},
        "calls": [],
        "call_count": 2,
        "paused": 0,
        **overrides,
    }


def _links(documents, findings, steps, model=None, retrieval=None, reviews=None, stage="mid"):
    return {
        link["key"]: link
        for link in trace._links(documents, findings, steps, model or _model(), retrieval or [], reviews or [], stage)
    }


def test_every_link_reports_what_it_did():
    documents = [_doc("bid"), _doc("bid", "parsed"), _doc("tender"), _doc("platform", "pending")]
    findings = [_finding("B1-01"), _finding("B6-01"), _finding("B8-01")]
    links = _links(
        documents,
        findings,
        [_step("compare"), _step("entities", "done", {"说明": "比对 5 家投标人的企业信息与历史投标"})],
        retrieval=[{"kind": "retrieve"}],
    )
    # 投标文件分析解析的是投标文件、招标资料与评标资料；平台导出表由专门读取器直接读，不计入解析成败
    assert links["materials"]["status"] == "done"
    assert links["materials"]["count"] == 3
    assert links["materials"]["summary"] == "3 份材料，全部解析成功"
    assert links["rules"]["status"] == "done"
    assert links["rules"]["count"] == 1
    assert "外部事实命中 2 条" in links["rules"]["summary"]
    assert links["entities"]["status"] == "done"
    assert links["entities"]["summary"] == "比对 5 家投标人的企业信息与历史投标"
    assert links["model"]["summary"] == "模型调用 2 次，项目级研判已完成"
    assert links["retrieval"]["summary"] == "检索 1 次"
    assert links["review"]["status"] == "pending"
    assert [key for key in links] == list(trace.LINK_ORDER)


def test_links_that_did_not_run_say_so():
    links = _links(
        [_doc("bid", "parsed"), _doc("bid", "failed")],
        [_finding(reviewed=True)],
        [],
        model=_model(synthesis={"status": None, "detail": None}, judge={"status": None, "detail": None}, call_count=0),
    )
    assert links["materials"]["status"] == "partial"
    assert links["materials"]["summary"] == "2 份材料，1 份没有解析成功"

    # 招标文件分析只看招标资料：上一次投标分析解析好的投标文件，不能被它计成解析失败
    pre = _links([_doc("tender", "parsed"), _doc("bid", "failed")], [], [], stage="pre")
    assert pre["materials"]["status"] == "done"
    assert pre["materials"]["summary"] == "1 份材料，全部解析成功"
    assert links["rules"]["status"] == "skipped"
    assert links["entities"]["summary"] == "这一阶段不涉及"
    assert links["model"]["status"] == "skipped"
    assert links["model"]["summary"] == "模型调用 0 次，项目级研判未完成"
    assert links["retrieval"]["status"] == "skipped"
    assert links["review"]["status"] == "done"


def test_step_summaries_say_what_happened():
    """每一步做了什么要能一句话说清：说明字段优先，没有就按这一步的明细拼。"""
    def done(key: str, detail: dict) -> SimpleNamespace:
        return _step(key, "done", detail)

    assert trace._step_summary(done("compare", {"两两比对": 10, "线索": 4})) == "两两比对 10 对文件，命中线索 4 条"
    assert (
        trace._step_summary(done("judge", {"应研判": 11, "已研判": 10, "未研判": 1, "失败": 0, "平均耗时毫秒": 2992}))
        == "模型研判 10 / 11 条，平均 2992 毫秒"
    )
    assert (
        trace._step_summary(done("rules", {"规则条数": 35, "待研判条款": 7, "送模型研判": 5, "超上限只出规则结论": 2, "停用的规则": ["A3-01"]}))
        == "规则 35 条，命中 7 条条款，送模型研判 5 条；2 条超出单次上限，只出规则结论；停用 1 条（A3-01）"
    )
    assert (
        trace._step_summary(done("entities", {"企业关联": 0, "历史共同投标": 0, "说明": "外部事实里没有查出投标人之间的关联"}))
        == "外部事实里没有查出投标人之间的关联"
    )
    assert trace._step_summary(done("rate", {"项目等级": "重点核查", "未核事项": ["a", "b"]})) == "项目风险等级 重点核查；未核事项 2 条"
    assert trace._step_summary(done("synthesize", {"推理要点": 6, "关联组": 3, "下一步": 6, "无依据未采用": 1})) == "推理要点 6 条、关联组 3 组、下一步 6 条；1 条推理没有线索依据，未采用"
    assert trace._step_summary(done("scoring", {"打分表": 0, "说明": "没有上传评标资料"})) == "没有上传评标资料"
    assert trace._step_summary(_step("judge", "skipped", {})) == "这一步没有执行"


def test_clue_numbers_match_by_rule_and_title():
    findings = [_finding("B1-01"), _finding("B1-01"), _finding("B3-06")]
    judgement = {"clues": [{"n": 1, "rule_id": "B1-01", "title": "投标文件由同一账户制作"}, {"n": 2, "rule_id": "B9-99", "title": "对不上"}]}
    numbering = trace._clue_numbering(judgement, findings)
    # 同一规则同一标题的几条线索拿到同一个序号；对不上的一条不编号
    assert numbering == {"B1-01": 1}
