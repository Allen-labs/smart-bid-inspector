"""数据库进程管理的边角：残留的 pid 文件、使用名单里已经不存在的进程。"""

from __future__ import annotations

import os
from pathlib import Path

from app.core import db


def _write_pid_file(pgdata: Path, pid: int) -> None:
    lines = [str(pid), str(pgdata), "1700000000", "5432", "", "127.0.0.1", "", "ready   "]
    (pgdata / "postmaster.pid").write_text("\n".join(lines) + "\n", encoding="utf-8")


class _Server:
    def __init__(self, pids: list[int]):
        self.global_process_id_list = _DiskList(pids)


class _DiskList:
    def __init__(self, pids: list[int]):
        self._pids = pids

    def get(self) -> list[int]:
        return self._pids


def test_stale_pid_file_whose_pid_is_taken_by_another_program_is_removed(tmp_path: Path):
    # 进程号还活着，但不是数据库（就是本测试进程）：留着它，数据库启动时会一直等
    _write_pid_file(tmp_path, os.getpid())
    assert db._postmaster(tmp_path) is None
    assert not (tmp_path / "postmaster.pid").exists()


def test_pid_file_of_a_dead_process_is_left_to_postgres(tmp_path: Path):
    _write_pid_file(tmp_path, 999_999_999)
    assert db._postmaster(tmp_path) is None
    assert (tmp_path / "postmaster.pid").exists()


def test_live_handles_count_only_other_python_processes():
    mine = os.getpid()
    assert db._live_handles(_Server([mine, 999_999_999])) == []
    assert db._live_handles(_Server([])) == []
    # 名单里的进程号被别的程序占用了，不算数
    assert db._live_handles(_Server([mine, 4])) == []  # 4 是系统进程，不是 Python
