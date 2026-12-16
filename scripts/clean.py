"""清理可重建缓存与临时产物。

只删除：
- 仓库内的 __pycache__、*.pyc、.pytest_cache、.ruff_cache、.vite
- data/tmp 目录（截图、性能测点等临时输出）

明确不触碰：data/uploads、data/kb、data/graph、data/models、数据库文件、.venv、
frontend/node_modules、release、任何用户材料与配置。

用法：
    python scripts/clean.py
    python scripts/clean.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PRUNE_DIRS = {"node_modules", ".venv", "venv", ".git", "release", "data"}
CACHE_DIRS = {"__pycache__", ".pytest_cache", ".ruff_cache", ".vite"}
TMP = REPO / "data" / "tmp"


def targets() -> list[Path]:
    found: list[Path] = []
    for current, dirs, files in os.walk(REPO, topdown=True, followlinks=False):
        root = Path(current)
        if root == REPO / "data":
            dirs[:] = [name for name in dirs if name != "tmp"]
            continue
        keep: list[str] = []
        for name in dirs:
            path = root / name
            if name in CACHE_DIRS:
                found.append(path)
            elif name not in PRUNE_DIRS:
                keep.append(name)
        dirs[:] = keep
        for name in files:
            if name.endswith(".pyc"):
                found.append(root / name)
    if TMP.exists():
        found.append(TMP)
    # 去重并优先删除外层缓存目录，避免对已删子项重复操作
    unique = sorted(set(found), key=lambda p: (len(p.parts), str(p)))
    result: list[Path] = []
    for path in unique:
        if not any(parent in path.parents for parent in result):
            result.append(path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="清理可重建缓存与 data/tmp")
    parser.add_argument("--dry-run", action="store_true", help="只列出将删除的路径，不实际删除")
    args = parser.parse_args()

    items = targets()
    if not items:
        print("没有可清理的缓存或临时产物。")
        return 0
    for path in items:
        relative = path.relative_to(REPO).as_posix()
        print(("将删除 " if args.dry_run else "删除 ") + relative)
        if args.dry_run:
            continue
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    print(f"{'计划' if args.dry_run else '已'}清理 {len(items)} 项；未触碰上传原件、数据库、知识库、图库、模型缓存与 release。")
    return 0


if __name__ == "__main__":
    sys.exit(main())