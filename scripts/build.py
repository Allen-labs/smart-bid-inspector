"""构建前端：安装依赖并打包，产物由后端托管。

用法：python scripts/build.py
"""

from __future__ import annotations

import sys

from _launcher import FRONTEND, npm_executable, node_executable, run


def main() -> int:
    npm = npm_executable()
    if not npm or not node_executable():
        print("未找到 Node.js 与 npm。请安装 Node 20 以上版本后重试。", file=sys.stderr)
        return 1
    if not (FRONTEND / "node_modules").exists():
        code = run([npm, "install", "--no-audit", "--no-fund"], FRONTEND)
        if code:
            return code
    return run([npm, "run", "build"], FRONTEND)


if __name__ == "__main__":
    sys.exit(main())
