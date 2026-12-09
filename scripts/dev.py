"""开发模式：后端热重载 + 前端开发服务器（页面在 http://127.0.0.1:5173）。

用法：python scripts/dev.py
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys

from _launcher import BACKEND, FRONTEND, ensure_backend_env, npm_executable, node_executable


def main() -> int:
    npm = npm_executable()
    if not npm or not node_executable():
        print("未找到 Node.js 与 npm，无法启动前端开发服务器。", file=sys.stderr)
        return 1
    python = ensure_backend_env()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    backend = subprocess.Popen([python, "-m", "app", "--reload"], cwd=BACKEND, env=env)
    frontend = subprocess.Popen([npm, "run", "dev"], cwd=FRONTEND, env=env)
    print("后端 http://127.0.0.1:8765    前端 http://127.0.0.1:5173    按 Ctrl+C 结束")
    try:
        backend.wait()
        frontend.wait()
    except KeyboardInterrupt:
        for process in (frontend, backend):
            process.send_signal(signal.SIGINT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
