"""从备份恢复：python scripts/restore.py data/backups/backup-YYYYmmdd-HHMMSS.zip

恢复会覆盖现有的数据库与上传文件，所以要求慧眼识标已经停止（先运行 python scripts/stop.py）。
"""

from __future__ import annotations

import sys

from _launcher import BACKEND, ensure_backend_env, run


def main() -> int:
    if len(sys.argv) < 2:
        print("用法：python scripts/restore.py <备份压缩包>", file=sys.stderr)
        return 1
    python = ensure_backend_env()
    return run([python, "-m", "app.ops.backup_cli", "--restore", sys.argv[1]], BACKEND)


if __name__ == "__main__":
    sys.exit(main())
