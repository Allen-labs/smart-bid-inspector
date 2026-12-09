"""启动前自检与入口包装：scripts/backup.py、restore.py、reset_demo.py 的真正逻辑在这里。

用法（在 backend 目录）：
    python -m app.ops.backup            # 备份
    python -m app.ops.backup --restore data/backups/backup-xxx.zip
    python -m app.ops.reset             # 重置演示数据
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="慧眼识标备份与恢复")
    parser.add_argument("--restore", metavar="压缩包", help="从备份压缩包恢复（后端必须已停止）")
    parser.add_argument("--out", metavar="目录", help="备份输出目录，默认 data/backups")
    args = parser.parse_args(argv)
    from app.ops.backup import create_backup, restore_backup

    try:
        if args.restore:
            result = restore_backup(Path(args.restore))
            print(f"已恢复数据库，文件：{'、'.join(result['files']) or '无'}")
        else:
            result = create_backup(Path(args.out) if args.out else None)
            print(f"已备份：{result['path']}（{result['size'] / 1e6:.1f} MB）")
    except Exception as exc:  # noqa: BLE001 - 给用户看的中文说明
        print(f"操作失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
