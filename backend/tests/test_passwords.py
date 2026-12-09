"""密码强度与哈希：公网服务的最低要求。

这组测试锁住三件事：
1. 短密码、单一字符类、常见弱口令片段一律拒绝；
2. 演示账号口令本身必须合规——不许为演示留一个绕过策略的入口；
3. 哈希带随机盐，同一密码两次结果不同，但都能校验通过。
"""

from __future__ import annotations

import pytest

from app.auth.passwords import hash_password, password_problem, verify_password
from app.samples.loader import DEMO_PASSWORD


@pytest.mark.parametrize(
    "password",
    [
        "short",
        "Abcdefgh1",  # 9 位，不足 10
        "1234567890",  # 只有数字
        "aaaaaaaaaa",  # 单一字符
        "Password@2026",  # 含 password
        "MyAdmin#2026",  # 含 admin
        "123456abcX",  # 含 123456
    ],
)
def test_weak_passwords_are_rejected(password: str):
    assert password_problem(password) is not None


@pytest.mark.parametrize(
    "password",
    [
        "Sbi@Show2026",
        "Chongqing#2026x",
        "Zhaobiao-2026Q4",
    ],
)
def test_reasonable_passwords_are_accepted(password: str):
    assert password_problem(password) is None


def test_demo_account_password_meets_the_same_policy():
    """演示口令不能是绕过强度策略的后门。"""
    assert password_problem(DEMO_PASSWORD) is None


def test_hash_uses_a_random_salt():
    first = hash_password("Sbi@Show2026")
    second = hash_password("Sbi@Show2026")
    assert first != second  # 盐不同，哈希就不同
    assert verify_password("Sbi@Show2026", first)
    assert verify_password("Sbi@Show2026", second)
    assert not verify_password("Sbi@Show2027", first)
