"""跨平台启动辅助：定位 Python 解释器、Node 与目录。Windows 与 Linux 走同一套逻辑。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"
DEFAULT_PORT = 8765


def venv_dir() -> Path:
    """虚拟环境位置。

    Windows 上数据库程序不能在含中文的路径下运行，所以虚拟环境放到用户目录下的纯英文路径；
    Linux 与 macOS 没有这个限制，但放在同一处便于统一管理。可用环境变量 SBI_VENV 覆盖。
    """
    override = os.environ.get("SBI_VENV")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "smart-bid-inspector" / "venv"


def venv_python() -> Path:
    scripts = "Scripts" if sys.platform == "win32" else "bin"
    name = "python.exe" if sys.platform == "win32" else "python"
    return venv_dir() / scripts / name


def ensure_backend_env() -> str:
    """返回可用的 Python 解释器；虚拟环境不存在时用 uv 创建，没有 uv 就用当前解释器。"""
    python = venv_python()
    if python.exists():
        return str(python)
    uv = shutil.which("uv")
    if uv:
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(venv_dir()))
        subprocess.run([uv, "sync", "--python", "3.12"], cwd=BACKEND, env=env, check=True)
        return str(venv_python())
    print("提示：没有找到虚拟环境，也没有 uv；将使用当前 Python（依赖需已安装）。", file=sys.stderr)
    return sys.executable


def node_executable() -> str | None:
    node = shutil.which("node")
    if node:
        return node
    portable = Path(r"C:\tools\node\node.exe")  # 本机便携版 Node
    return str(portable) if portable.exists() else None


def npm_executable() -> str | None:
    npm = shutil.which("npm")
    if npm:
        return npm
    portable = Path(r"C:\tools\node\npm.cmd")
    return str(portable) if portable.exists() else None


def with_node_on_path(env: dict[str, str] | None = None) -> dict[str, str]:
    """构造子进程环境，保证 node 在 PATH 上。

    npm.cmd 会把 node 当子命令调用；便携版 Node 没有写进系统 PATH 时，
    构建会以「'"node"' 不是内部或外部命令」失败。这里统一补上。
    """
    result = dict(os.environ if env is None else env)
    node = node_executable()
    if node:
        node_dir = str(Path(node).parent)
        parts = [item for item in result.get("PATH", "").split(os.pathsep) if item]
        if node_dir not in parts:
            result["PATH"] = os.pathsep.join([node_dir, *parts])
    return result


def run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
    """在指定目录执行命令，输出直接透传。"""
    print(f"$ {' '.join(command)}", flush=True)
    return subprocess.run(command, cwd=cwd, env=with_node_on_path(env)).returncode
