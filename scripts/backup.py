"""备份：数据库、上传的文件与主密钥打成一个压缩包。

用法：python scripts/backup.py [--out 目录]
后端在跑也能备份；后端没在跑时脚本自己把数据库拉起来，备份完再停掉。
"""

from __future__ import annotations

import sys

from _launcher import BACKEND, ensure_backend_env, run


def main() -> int:
    python = ensure_backend_env()
    return run([python, "-m", "app.ops.backup_cli", *sys.argv[1:]], BACKEND)


if __name__ == "__main__":
    sys.exit(main())
