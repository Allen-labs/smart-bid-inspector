"""智能体助手对话接口：路由登记、登录与权限、网关不可用、正常回答与输入约束。"""

from __future__ import annotations

from conftest import _ensure_user
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app import assistant_agent
from app.audit.models import AuditLog
from app.auth import route_permissions
from app.auth.permissions import FINDING_VIEW
from app.core import db
from app.main import app


class _FakeResult:
    """假装是 pydantic-ai 的 RunResult：只带回答与消息。"""

    def __init__(self, content: str) -> None:
        self.output = content

    def all_messages(self) -> list:
        return []


class _FakeAgent:
    def __init__(self, content: str | None, captured: dict) -> None:
        self._content = content
        self._captured = captured

    async def run(self, prompt, **kwargs):
        self._captured["prompt"] = prompt
        self._captured["kwargs"] = kwargs
        if self._content is None:
            raise RuntimeError("未配置模型网关")
        return _FakeResult(self._content)


def _install_fake(monkeypatch, content: str | None) -> dict:
    """把 Agent 构造换成假实现，记下收到的参数供断言用。

    content 为 None 表示模型不可用（构造 Agent 失败）。
    """
    captured: dict = {}

    def fake_build(skill_prompt="", toolsets=None):
        captured["skill_prompt"] = skill_prompt
        captured["toolsets"] = toolsets
        return _FakeAgent(content, captured)

    monkeypatch.setattr(assistant_agent, "build_agent", fake_build)
    return captured


async def test_assistant_route_is_registered_with_a_permission_point():
    """POST /api/assistant/chat 必须登记权限点：中间件按表拦截，未登记的路由一律拒绝。"""
    assert route_permissions.is_registered("POST", "/api/assistant/chat")
    assert route_permissions.required_permissions("POST", "/api/assistant/chat") == (FINDING_VIEW,)


async def test_assistant_requires_login(client):
    """没登录就被中间件拦下：助手要能对应到人，审计才有意义。"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        response = await anon.post("/api/assistant/chat", json={"message": "你好"})
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_REQUIRED"


async def test_assistant_reports_unavailable_when_gateway_fails(client, monkeypatch):
    """网关不可用时如实说暂时不可用，附一句脱敏后的短原因，不回传原始报文。"""
    _install_fake(monkeypatch, None)
    response = await client.post("/api/assistant/chat", json={"message": "这个项目有什么风险？"})
    assert response.status_code == 503
    body = response.json()
    assert body["code"] == "ASSISTANT_UNAVAILABLE"
    assert body["message"] == "助手服务暂时不可用，请稍后再试"
    assert "未配置模型网关" in body["detail"]


async def test_assistant_answers_without_a_project(client, monkeypatch):
    """不带项目编号也能问：回答去掉首尾空白，没有命中的推荐就不给动作。"""
    captured = _install_fake(monkeypatch, "  只提示风险，由人复核。  ")
    response = await client.post("/api/assistant/chat", json={"message": "什么是审查发现？"})
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "只提示风险，由人复核。"
    assert body["actions"] == []
    # 走 pydantic-ai 的 Agent：提示词与模型参数通过 run() 传进去
    assert captured["prompt"] == "什么是审查发现？"
    assert captured["kwargs"]["model_settings"] is not None

    # 提问要留审计：谁问了、问了多少字
    factory = db.session_factory()
    async with factory() as session:
        rows = list(
            (await session.execute(select(AuditLog).where(AuditLog.action == "assistant.chat"))).scalars()
        )
    assert rows and rows[-1].object_id is None and rows[-1].after["chars"] == len("什么是审查发现？")


async def test_assistant_trims_history_and_suggests_pages(client, monkeypatch):
    """历史只带最近 8 轮、每轮截断到 800 字；推荐动作只给全局页面，最多 3 条。"""
    captured = _install_fake(monkeypatch, "好的")
    history = [{"role": "user", "text": f"第{i}轮"} for i in range(8)]
    history.append({"role": "user", "text": "尾" * 900})
    history.insert(0, {"role": "assistant", "text": "最早的一轮，应该被丢掉"})
    response = await client.post(
        "/api/assistant/chat",
        json={"message": "帮我新建一次审查，顺便讲讲九类特征", "history": history},
    )
    assert response.status_code == 200
    body = response.json()
    # 关键词命中：新建 → 新建审查；特征 → 知识库；没提项目就不推项目页
    assert [action["to"] for action in body["actions"]] == ["/new", "/knowledge"]

    # 历史转成 pydantic-ai 的消息：只保留最近 8 轮、每轮截断到 800 字
    sent = captured["kwargs"]["message_history"]
    assert len(sent) <= 9
    joined = " ".join(str(part.content) for message in sent for part in getattr(message, "parts", []))
    assert "最早的一轮" not in joined
    assert "尾" * 900 not in joined
    assert ("尾" * 800) in joined


async def test_assistant_with_project_access(client, login_as, monkeypatch):
    """复核人只能带自己参与的项目编号提问；带了对的项目，系统提示里要有项目简况。"""
    mine = (await client.post("/api/projects", json={"name": "助手自己参与的项目", "jurisdiction": "gov"})).json()
    other = (await client.post("/api/projects", json={"name": "助手看不见的项目", "jurisdiction": "gov"})).json()

    reviewer = await _ensure_user("assistant-reviewer", "reviewer", "助手复核人")
    added = await client.post(
        f"/api/projects/{mine['id']}/members",
        json={"user_id": reviewer["id"], "role_in_project": "reviewer"},
    )
    assert added.status_code in (200, 201, 409), added.text

    # 不存在的项目编号：能看全部的管理员才会拿到 404（不存在才 404，不拿编号探测别人的项目）
    _install_fake(monkeypatch, "好的")
    missing = await client.post(
        "/api/assistant/chat", json={"message": "这个项目怎么样？", "project_id": "assistant-missing"}
    )
    assert missing.status_code == 404

    captured = _install_fake(monkeypatch, "结合项目情况看")
    await login_as("reviewer", username="assistant-reviewer")

    denied = await client.post(
        "/api/assistant/chat", json={"message": "这个项目怎么样？", "project_id": other["id"]}
    )
    assert denied.status_code == 403

    allowed = await client.post(
        "/api/assistant/chat", json={"message": "这个项目现在是什么情况？", "project_id": mine["id"]}
    )
    assert allowed.status_code == 200
    # 项目简况拼进 system prompt（这里通过 build_agent 的入参断言）
    skill_prompt = captured["skill_prompt"]
    assert "当前项目简况" in skill_prompt and mine["name"] in skill_prompt


async def test_conversation_is_private_to_its_owner(client, login_as):
    """助手会话按用户隔离：别人的会话读不到、也删不掉。

    以前 GET/DELETE 只按会话编号查，任何登录用户拿到别人的编号就能读或删（IDOR）。
    编号是 uuid、不好猜，但授权缺陷不能用“猜不到”来兜。
    """
    from app.assistant_settings import append_message, ensure_conversation
    from app.models import AssistantMessage

    factory = db.session_factory()
    async with factory() as session:
        # 造成一个属于别人的会话（owner-user 不是当前登录账号）
        conversation = await ensure_conversation(
            session, conversation_id=None, user_id="owner-user", project_id=None, first_message="测试会话"
        )
        await append_message(session, conversation, role="user", text="只有会话主人能看的内容")
        await session.commit()
        conversation_id = conversation.id

    # 换个账号（reviewer）登录：看不到、删不掉
    await login_as("reviewer")
    reading = await client.get(f"/api/assistant/conversations/{conversation_id}")
    assert reading.status_code == 404, reading.text
    deleting = await client.delete(f"/api/assistant/conversations/{conversation_id}")
    assert deleting.status_code == 404, deleting.text

    # 会话仍在，且内容没被删
    async with factory() as session:
        rows = await session.execute(
            select(AssistantMessage).where(AssistantMessage.conversation_id == conversation_id)
        )
        assert list(rows.scalars()), "别人的会话被删掉了"
