"""重置演示数据：清空项目与材料，重新载入示例项目与演示账号。

用法：python scripts/reset_demo.py
要求慧眼识标已经停止（先运行 python scripts/stop.py）。
"""

from __future__ import annotations

import sys

from _launcher import BACKEND, ensure_backend_env, run


def main() -> int:
    python = ensure_backend_env()
    return run([python, "-m", "app.ops.reset_cli"], BACKEND)


if __name__ == "__main__":
    sys.exit(main())
