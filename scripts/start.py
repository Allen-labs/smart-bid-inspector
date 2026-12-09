"""启动慧眼识标：后端连同内嵌数据库、前端页面一起起来。

用法：
    python scripts/start.py              # 启动并打开浏览器
    python scripts/start.py --no-browser # 只启动
    python scripts/start.py --port 8770  # 换端口
    python scripts/start.py --reload     # 后端热重载（开发用）
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import webbrowser

from _launcher import BACKEND, DEFAULT_PORT, FRONTEND, ensure_backend_env


def self_check(port: int) -> list[str]:
    """启动前自检：把会在启动后立刻出问题的情况提前说清楚。返回需要提示的句子。"""
    import shutil
    import socket
    from pathlib import Path

    notes: list[str] = []
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            notes.append(f"端口 {port} 已被占用：慧眼识标可能已经在运行，直接打开 http://127.0.0.1:{port} 即可。")
    repo = Path(__file__).resolve().parents[1]
    data = repo / "data"
    try:
        data.mkdir(parents=True, exist_ok=True)
        free_gb = shutil.disk_usage(data).free / 1024**3
        if free_gb < 10:
            notes.append(f"磁盘剩余只有 {free_gb:.1f} GB，低于建议的 10 GB；上传材料或备份可能失败。")
    except OSError as exc:
        notes.append(f"数据目录不可写：{exc}")
    if not (repo / "frontend" / "dist" / "index.html").exists():
        notes.append("还没有前端构建产物，页面打不开。请先运行：python scripts/build.py")
    env_file = repo / ".env"
    if not env_file.exists():
        notes.append("没有找到 .env：模型网关未配置，审查将只执行规则检查。")
    return notes


def main() -> int:
    args = [arg for arg in sys.argv[1:] if arg != "--no-browser"]
    port = DEFAULT_PORT
    if "--port" in args:
        port = int(args[args.index("--port") + 1])

    for note in self_check(port):
        print(f"提示：{note}")

    python = ensure_backend_env()
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    url = f"http://127.0.0.1:{port}"
    print(f"正在启动慧眼识标：{url}")
    print("停止请运行：python scripts/stop.py    （不要直接关窗口，数据库需要正常收尾）")
    process = subprocess.Popen([python, "-m", "app", *args], cwd=BACKEND, env=env)
    if "--no-browser" not in sys.argv:
        threading.Timer(8, lambda: webbrowser.open(url)).start()
    try:
        return process.wait()
    except KeyboardInterrupt:
        print("\n收到中断信号，正在停止…")
        return process.wait()


if __name__ == "__main__":
    sys.exit(main())
