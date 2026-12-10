"""数据库进程管理的边角：残留的 pid 文件、使用名单里已经不存在的进程。"""

from __future__ import annotations

import os
from pathlib import Path

import pgserver
import psutil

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


class _Postgres:
    """一个在跑的数据库进程：名字是 postgres，命令行由测试指定。"""

    pid = 4242

    def __init__(self, argv, error: Exception | None = None):
        self._argv = argv
        self._error = error
        self.process = self

    def is_running(self) -> bool:
        return True

    def name(self) -> str:
        return "postgres.exe"

    port = 55658
    status = "ready"

    def cmdline(self) -> list[str]:
        if self._error is not None:
            raise self._error
        return self._argv

    def get_uri(self) -> str:
        return f"postgresql://postgres@127.0.0.1:{self.port}/postgres"


def _live_postgres(monkeypatch, info) -> None:
    monkeypatch.setattr(
        pgserver.postgres_server.PostmasterInfo, "read_from_pgdata", classmethod(lambda cls, pgdata: info)
    )


def test_live_postgres_with_unreadable_cmdline_keeps_its_pid_file(tmp_path: Path, monkeypatch):
    """数据库在跑，但这一刻命令行读不全：不能把它的 pid 文件当成残留删掉。

    pid 文件一删，正在运行的库会在一分钟内自行关掉（它发现锁文件没了），
    连着它的后端全部超时——这就是那次“后端活着却一直连不上库”的原因。
    """
    pid_file = tmp_path / "postmaster.pid"
    _write_pid_file(tmp_path, _Postgres.pid)
    exe = "C:/pg/bin/postgres.exe"
    for argv in ([exe], [exe, "-D"], []):
        _live_postgres(monkeypatch, _Postgres(argv))
        assert db._postmaster(tmp_path) is None
        assert pid_file.exists(), f"命令行读不全（{argv}）时删掉了在跑的库的 pid 文件"


def test_live_postgres_whose_info_cannot_be_read_keeps_its_pid_file(tmp_path: Path, monkeypatch):
    _write_pid_file(tmp_path, _Postgres.pid)
    _live_postgres(monkeypatch, _Postgres([], error=psutil.AccessDenied(pid=_Postgres.pid)))
    assert db._postmaster(tmp_path) is None
    assert (tmp_path / "postmaster.pid").exists()


def test_live_postgres_of_this_data_dir_is_recognised(tmp_path: Path, monkeypatch):
    """路径写成斜杠、大小写不同，也应当认出是本数据目录的库。"""
    _write_pid_file(tmp_path, _Postgres.pid)
    shown = str(tmp_path).replace(os.sep, "/").upper()
    _live_postgres(monkeypatch, _Postgres(["C:/pg/bin/postgres.exe", "-D", shown, "-h", "127.0.0.1"]))
    assert db._postmaster(tmp_path) is not None
    assert (tmp_path / "postmaster.pid").exists()


def test_pid_file_pointing_at_another_postgres_cluster_is_removed(tmp_path: Path, monkeypatch):
    """进程号被另一个数据目录的数据库占用：这个 pid 文件是残留的，要清掉，否则启动时一直等。"""
    pid_file = tmp_path / "postmaster.pid"
    _write_pid_file(tmp_path, _Postgres.pid)
    _live_postgres(monkeypatch, _Postgres(["C:/pg/bin/postgres.exe", "-D", "C:/elsewhere/pgdata"]))
    assert db._postmaster(tmp_path) is None
    assert not pid_file.exists()


def _record_ctl(monkeypatch) -> list[list[str]]:
    """把启动、停库的调用记下来，不真的去动数据库。"""
    calls: list[list[str]] = []
    monkeypatch.setattr(pgserver, "pg_ctl", lambda args, **kwargs: calls.append(list(args)))
    monkeypatch.setattr(pgserver.utils, "find_suitable_port", lambda host: 5433)
    return calls


def test_running_postgres_that_drops_connections_is_restarted(tmp_path: Path, monkeypatch):
    """进程在、端口也开着，但一连上就被断开：这是上一个后端被强杀后留下的库，
    它的子进程已经起不来了。接管它会一直连不上，必须停掉重起。"""
    (tmp_path / "PG_VERSION").write_text("16", encoding="utf-8")
    _live_postgres(monkeypatch, _Postgres(["C:/pg/bin/postgres.exe", "-D", str(tmp_path)]))
    calls = _record_ctl(monkeypatch)
    monkeypatch.setattr(db, "_probe", lambda url: 'connection to server at "127.0.0.1" failed: server closed the connection')

    db._ensure_postgres_ready(tmp_path)

    actions = [args[-1] if "start" in args else "stop" for args in calls]
    assert actions == ["stop", "start"], calls
    assert "fast" in calls[0]


def test_running_postgres_that_answers_is_kept(tmp_path: Path, monkeypatch):
    (tmp_path / "PG_VERSION").write_text("16", encoding="utf-8")
    _live_postgres(monkeypatch, _Postgres(["C:/pg/bin/postgres.exe", "-D", str(tmp_path)]))
    calls = _record_ctl(monkeypatch)
    monkeypatch.setattr(db, "_probe", lambda url: None)

    db._ensure_postgres_ready(tmp_path)

    assert calls == [], "能连上的库不该被停掉重起"


def test_live_handles_count_only_other_python_processes():
    mine = os.getpid()
    assert db._live_handles(_Server([mine, 999_999_999])) == []
    assert db._live_handles(_Server([])) == []
    # 名单里的进程号被别的程序占用了，不算数
    assert db._live_handles(_Server([mine, 4])) == []  # 4 是系统进程，不是 Python
