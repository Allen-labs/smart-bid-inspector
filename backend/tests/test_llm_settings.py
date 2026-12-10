"""密钥从哪里读：环境变量 → 工程根目录 .env → 数据目录下的本机密钥文件。三处口径一致。"""

from __future__ import annotations

import pytest

from app.llm import settings as llm_settings


@pytest.fixture
def sources(monkeypatch, tmp_path):
    """把三个来源都换成可控的假来源，并清掉密钥文件的缓存。"""
    monkeypatch.delenv("SBI_TEST_KEY", raising=False)
    monkeypatch.setattr("app.core.config.resolve_env", lambda name: {"SBI_TEST_KEY": "from-dotenv"}.get(name, ""))
    monkeypatch.setattr(llm_settings, "_load_secrets", lambda: {"SBI_TEST_KEY": "from-file"})
    return monkeypatch


def test_key_falls_back_to_env_file_then_secret_file(sources):
    assert llm_settings.resolve_env_from_secrets("SBI_TEST_KEY") == "from-dotenv"
    sources.setattr("app.core.config.resolve_env", lambda name: "")
    assert llm_settings.resolve_env_from_secrets("SBI_TEST_KEY") == "from-file"


def test_environment_variable_wins(sources):
    sources.setenv("SBI_TEST_KEY", "from-process")
    assert llm_settings.resolve_env_from_secrets("SBI_TEST_KEY") == "from-process"


def test_missing_key_is_empty_not_none(sources):
    assert llm_settings.resolve_env_from_secrets("SBI_NOPE") == ""
