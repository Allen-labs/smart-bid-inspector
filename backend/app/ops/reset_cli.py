"""重置演示数据的命令行入口：python -m app.ops.reset（后端必须已停止）。"""

from __future__ import annotations

import asyncio
import sys


async def _run() -> dict:
    from app.ops.reset import reset_and_load_sample

    return await reset_and_load_sample()


def main() -> int:
    try:
        result = asyncio.run(_run())
    except Exception as exc:  # noqa: BLE001 - 给用户看的中文说明
        print(f"重置失败：{exc}", file=sys.stderr)
        return 1
    accounts = "、".join(account["username"] for account in result.get("demo_accounts", []))
    print(f"已重置演示数据：示例项目 {result.get('project_id')}；演示账号：{accounts or '无'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
