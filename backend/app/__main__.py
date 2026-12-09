"""启动入口：python -m app [--reload] [--port 8765]

Windows 上 uvicorn 默认用 Proactor 事件循环，而 psycopg 的异步模式只支持 Selector 事件循环。
所以这里先设好事件循环策略，再以 loop=none 交给 uvicorn，不让它改动。
带 --reload 时 uvicorn 用子进程模式，自动就是 Selector 事件循环，不用处理。
"""

from __future__ import annotations

import asyncio
import socket
import sys

import uvicorn

from app.core.config import get_settings
from app.ops.logs import setup_logging


def _port_in_use(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((host, port))
    except OSError:
        return True
    return False


def main() -> None:
    # 中文提示在 Windows 控制台里按 GBK 输出会乱码，统一成 UTF-8
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    settings = get_settings()
    reload = "--reload" in sys.argv
    port = settings.port
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])

    # 日志落盘：数据目录下 logs/，按天滚动。要在拉起服务之前配好，启动过程的报错才留得下来
    log_dir = settings.data_dir / "logs"
    setup_logging(log_dir, settings.log_retention_days)

    # 先看端口再启动数据库：重复双击启动时，第二个实例连不上端口，不该再碰数据库
    if _port_in_use(settings.host, port):
        print(f"端口 {port} 已被占用：慧眼识标可能已经在运行，请直接打开 http://127.0.0.1:{port}", file=sys.stderr)
        print(f"确实要再开一个，请换端口：python scripts/start.py --port {port + 1}", file=sys.stderr)
        sys.exit(1)

    if sys.platform == "win32" and not reload:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    uvicorn.run("app.main:app", host=settings.host, port=port, reload=reload, loop="none")


if __name__ == "__main__":
    main()
