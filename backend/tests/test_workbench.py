"""总览指挥台与智能体研判记录：跨项目看全局，数字都从库里的真实数据算出来。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core import db
from app.models import Finding, Project, Run, RunStep


async def _seed() -> dict:
    """两个项目：一个分析过（有线索、有一条送过模型、有一类未核、还有一次体检在跑），一个刚建。"""
    async with db.session_factory()() as session:
        done = Project(name="总览口径-已分析项目", jurisdiction="gov", industry="lighting-maintenance")
        fresh = Project(name="总览口径-新项目", jurisdiction="gov")
        session.add_all([done, fresh])
        await session.flush()
        finished = Run(
            project_id=done.id,
            stage="mid",
            status="succeeded",
            mode="rule+model",
            summary={
                "rating": "疑似异常",
                "rating_reason": "同一组投标人有两条独立线索。",
                "coverage": [
                    {"category": "B1", "name": "同人编制", "status": "已核", "findings": 2},
                    {"category": "B6", "name": "股东关联", "status": "未核", "missing": "缺企业信息", "findings": 0},
                ],
                "judgement": {"available": True, "headline": "两家投标人的投标文件由同一账户制作。"},
            },
            started_at=datetime.now(UTC) - timedelta(minutes=3),
            finished_at=datetime.now(UTC) - timedelta(minutes=2),
        )
        running = Run(project_id=done.id, stage="pre", status="running", mode="rule", summary={})
        session.add_all([finished, running])
        await session.flush()
        session.add(
            RunStep(run_id=finished.id, seq=1, key="judge", name="逐条研判", status="done", detail={"events": [{"kind": "llm_call", "status": "done"}]})
        )
        session.add(RunStep(run_id=running.id, seq=1, key="parse", name="解析招标文件", status="done", detail={}))
        session.add(RunStep(run_id=running.id, seq=2, key="extract", name="抽取条款", status="running", detail={}))
        common = {"run_id": finished.id, "project_id": done.id, "stage": "mid", "reason": "", "evidence": [], "basis": ""}
        judged = Finding(
            **common,
            rule_id="B1-01",
            category="B1",
            category_name="同人编制",
            title="投标文件由同一账户制作",
            grade="重点核查",
            judged_by="rule+model",
            model_grade="支持",
            model_reason="两份文件的作者与最后保存人相同。",
            fusion_decision="规则 + 模型支持 → 保持等级",
        )
        plain = Finding(
            **common,
            rule_id="B3-06",
            category="B3",
            category_name="文件异常一致",
            title="报价呈规律性差异",
            grade="疑似异常",
        )
        excluded = Finding(**common, rule_id="B1-02", category="B1", category_name="同人编制", title="公共素材", grade="一般关注", channel="excluded")
        session.add_all([judged, plain, excluded])
        await session.commit()
        return {"done": done.id, "fresh": fresh.id, "finished": finished.id, "running": running.id, "judged": judged.id}


def _entry(entries: list[dict], key: str) -> dict:
    return next(item for item in entries if item["key"] == key)


async def test_overview_counts_only_what_the_user_sees(client):
    ids = await _seed()
    response = await client.get("/api/overview")
    assert response.status_code == 200, response.text
    body = response.json()

    projects = {item["id"]: item for item in body["projects"]}
    assert set(ids[key] for key in ("done", "fresh")) <= set(projects)
    analysed = projects[ids["done"]]
    assert analysed["grade"] == "疑似异常"
    assert analysed["clue_count"] == 2  # 已排除的那一条不算线索
    assert analysed["pending_count"] == 2
    assert analysed["status"] == "running"  # 这个项目还有一次体检在跑：在跑优先于待复核
    assert analysed["analysis_count"] == 2
    assert analysed["gaps"] == ["股东关联"]
    assert projects[ids["fresh"]]["status"] == "preparing"
    assert projects[ids["fresh"]]["grade"] is None

    assert _entry(body["metrics"], "projects")["value"] >= 2
    assert _entry(body["metrics"], "analysed")["value"] >= 1
    assert _entry(body["metrics"], "clues")["value"] >= 2
    assert _entry(body["metrics"], "pending")["value"] >= 2
    assert _entry(body["metrics"], "running")["value"] >= 1

    grades = {item["grade"]: item["count"] for item in body["grades"]}
    assert grades["疑似异常"] >= 1
    assert set(grades) == {"重点核查", "疑似异常", "一般关注", "暂无法评级", "未发现异常"}

    categories = {item["key"]: item for item in body["categories"]}
    assert categories["B1"]["hits"] >= 2
    assert categories["B6"]["unanalysed_projects"] >= 1

    # 全量跑时前面用例留下的运行会排在前面：按编号找，找不到时给可读的断言，不抛 StopIteration
    active = next((item for item in body["running"] if item["run_id"] == ids["running"]), None)
    assert active is not None, "正在分析列表里找不到本次用例的运行"
    assert active["stage_name"] == "招标文件体检"
    assert active["step_name"] == "抽取条款"
    assert active["done"] == 1

    # 最近完成只保留最近 8 条（全量跑时别的用例会把它挤出去）：先核对排序与字段口径，
    # 再看本项目那一行——项目行来自“每个项目最近一次分析”，不受 8 条窗口影响。
    finished_at = [item["finished_at"] for item in body["recent"]]
    assert finished_at == sorted(finished_at, reverse=True), "最近完成没有按时间倒序"
    assert all({"grade", "synthesised", "with_model"} <= set(item) for item in body["recent"])
    assert analysed["grade"] == "疑似异常"
    assert analysed["status"] == "running"

    assert body["agent"]["runs"] >= 2
    assert body["agent"]["runs_with_model"] >= 1
    assert body["agent"]["synthesised"] >= 1
    assert body["agent"]["model_calls"] >= 1
    assert body["agent"]["period_days"] == 7
    assert isinstance(body["agent"]["model_configured"], bool)
    assert isinstance(body["agent"]["web_search_available"], bool)
    todo = {item["key"]: item for item in body["todo"]}
    assert {"review", "missing", "unanalysed"} <= set(todo)


async def test_judgements_list_what_the_model_actually_judged(client):
    ids = await _seed()
    response = await client.get("/api/assistant/judgements")
    assert response.status_code == 200, response.text
    body = response.json()
    record = next((item for item in body["records"] if item["id"] == ids["judged"]), None)
    assert record is not None, "研判记录里找不到本次用例的线索"
    assert record["project_name"] == "总览口径-已分析项目"
    assert record["model_opinion"] == "支持"
    assert record["final_grade"] == "重点核查"
    assert record["reason"] == "两份文件的作者与最后保存人相同。"
    assert record["decision"] == "规则 + 模型支持 → 保持等级"
    assert record["consistent"] is True
    assert body["stats"]["total"] >= 1
    assert body["stats"]["supported"] >= 1

    # 只看“推翻”的：支持的那条不该出现
    filtered = (await client.get("/api/assistant/judgements", params={"opinion": "推翻"})).json()
    assert all(item["model_opinion"] == "推翻" for item in filtered["records"])

    layers = {item["key"]: item for item in body["layers"]}
    assert set(layers) == {"offline", "model", "retrieval"}
    assert body["boundary"]["can"] and body["boundary"]["cannot"]
