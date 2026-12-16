"""一键检查：后端静态检查与测试、文案检查，前端类型检查与打包。

用法：python scripts/test.py
"""

from __future__ import annotations

import sys

from _launcher import BACKEND, FRONTEND, ensure_backend_env, node_executable, npm_executable, run

CHECK_COPY = str(BACKEND / "scripts" / "check_copy.py")
CHECK_TEMPLATE_REFS = str(BACKEND / "scripts" / "check_template_refs.py")


def main() -> int:
    python = ensure_backend_env()
    failed = 0
    for command in (
        [python, "-m", "ruff", "check", "app", "scripts", "tests"],
        [python, "-m", "pytest", "-q"],
        [python, CHECK_COPY],  # 用语检查：禁用词、裸规则编号、英文技术词
        [python, CHECK_TEMPLATE_REFS],  # 模板引用：字符串引用在生产构建下绑不上
    ):
        failed |= run(command, BACKEND)
    npm = npm_executable()
    if npm and node_executable():
        failed |= run([npm, "run", "build"], FRONTEND)  # 构建里包含 vue-tsc 类型检查
    else:
        print("未找到 Node.js，跳过前端检查。")
    print("全部通过" if not failed else "有检查未通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
