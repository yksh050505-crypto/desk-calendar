"""일정 저장소. 개인 파일과 팀 공유 파일이 같은 구조를 쓴다.

공유 드라이브에서는 SQLite WAL 모드가 PC끼리 동작하지 않으므로 DELETE 모드를 쓰고,
연결은 작업할 때만 잠깐 연다.
"""
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import fields
from pathlib import Path

from model import Event

_COLS = [f.name for f in fields(Event) if f.name != "team"]
_SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
  time TEXT NOT NULL, finish TEXT NOT NULL DEFAULT '', note TEXT NOT NULL, color TEXT NOT NULL, repeat TEXT NOT NULL,
  until TEXT NOT NULL, skips TEXT NOT NULL, remind INTEGER NOT NULL,
  holiday INTEGER NOT NULL, author TEXT NOT NULL, rev INTEGER NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS shifts(date TEXT PRIMARY KEY, name TEXT NOT NULL);
"""


class StoreError(Exception):
    pass


class Conflict(StoreError):
    """내가 연 뒤에 다른 사람이 먼저 고쳤거나 지웠다."""


def copy_db(src, dst):
    """쓰는 중이어도 온전하게 복사한다. 다 된 뒤에 바꿔 놓아 중간에 꺼져도 dst가 깨지지 않는다."""
    tmp = dst + ".tmp"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(tmp):
            os.remove(tmp)
        a = sqlite3.connect(Path(src).absolute().as_uri() + "?mode=ro", uri=True)
        try:
            b = sqlite3.connect(tmp)
            try:
                a.backup(b)
            finally:
                b.close()
        finally:
            a.close()
        os.replace(tmp, dst)
    except (OSError, sqlite3.Error) as e:
        raise StoreError(f"복사하지 못했습니다: {e}") from e


def daily_backups(folder):
    """날마다 만든 백업 파일 이름. 오래된 것부터."""
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder) if re.fullmatch(r"personal-\d{4}-\d\d-\d\d\.db", f))


def backup_daily(src, folder, today, keep=7):
    """오늘 백업이 없으면 만들고 최근 keep개만 남긴다. 만들었으면 True."""
    name = f"personal-{today}.db"
    if name in daily_backups(folder):
        return False
    copy_db(src, os.path.join(folder, name))
    try:
        for old in daily_backups(folder)[:-keep]:
            os.remove(os.path.join(folder, old))
    except OSError as e:
        raise StoreError(f"오래된 백업을 지우지 못했습니다: {e}") from e
    return True


class Store:
    def __init__(self, path, team=False):
        self.path = path
        self.team = team
        self.checked = False

    def create(self):
        """파일이 없으면 만든다. 이미 있으면 그대로 둔다."""
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            con = sqlite3.connect(self.path, timeout=5)
            try:
                con.execute("PRAGMA journal_mode=DELETE")
                con.executescript(_SCHEMA)
            finally:
                con.close()
        except (OSError, sqlite3.Error) as e:
            raise StoreError(f"저장 파일을 만들 수 없습니다: {e}") from e

    @contextmanager
    def _db(self, write=False):
        # 드라이브가 끊겼을 때 빈 파일을 새로 만들지 않도록 먼저 확인한다
        if not os.path.exists(self.path):
            raise StoreError(f"저장 파일을 찾을 수 없습니다: {self.path}")
        try:
            # 여러 명이 한꺼번에 저장해도 차례를 기다리도록 넉넉히 잡는다
            con = sqlite3.connect(self.path, timeout=20)
            try:
                if not self.checked:
                    self._add_finish(con)
                with con:
                    if write:
                        con.execute("BEGIN IMMEDIATE")
                    yield con
            finally:
                con.close()
        except sqlite3.Error as e:
            raise StoreError(f"저장 파일을 읽거나 쓸 수 없습니다: {e}") from e

    def _add_finish(self, con):
        """끝나는 시간이 없던 때 만든 파일에 칸을 더한다. 기본값이 있어 예전 프로그램도 계속 쓸 수 있다."""
        has = lambda: any(r[1] == "finish" for r in con.execute("PRAGMA table_info(events)"))
        if not has():
            with con:
                con.execute("BEGIN IMMEDIATE")
                if not has():       # 기다리는 사이 다른 PC가 더했을 수 있다
                    con.execute("ALTER TABLE events ADD COLUMN finish TEXT NOT NULL DEFAULT ''")
        self.checked = True

    def load(self):
        with self._db() as con:
            rows = con.execute(f"SELECT {','.join(_COLS)} FROM events WHERE deleted=0").fetchall()
        return [Event(**dict(zip(_COLS, r)), team=self.team) for r in rows]

    def save(self, ev):
        self.save_many([ev])

    def save_many(self, events):
        """전부 저장되거나 전부 취소된다. rev 0은 새 일정."""
        with self._db(write=True) as con:
            for ev in events:
                values = {c: getattr(ev, c) for c in _COLS}
                values["rev"] = ev.rev + 1
                if ev.rev == 0:
                    con.execute(
                        f"INSERT INTO events({','.join(_COLS)}) "
                        f"VALUES({','.join(':' + c for c in _COLS)})", values)
                else:
                    sets = ",".join(f"{c}=:{c}" for c in _COLS if c != "id")
                    cur = con.execute(
                        f"UPDATE events SET {sets} WHERE id=:id AND rev=:old AND deleted=0",
                        {**values, "old": ev.rev})
                    if cur.rowcount == 0:
                        raise Conflict("다른 사람이 먼저 수정했거나 지운 일정입니다.")
        for ev in events:
            ev.rev += 1

    def delete(self, ev):
        """실수로 지워도 살릴 수 있게 표시만 한다."""
        with self._db(write=True) as con:
            cur = con.execute(
                "UPDATE events SET deleted=1, rev=rev+1 WHERE id=? AND rev=? AND deleted=0",
                (ev.id, ev.rev))
            if cur.rowcount == 0:
                raise Conflict("다른 사람이 먼저 수정했거나 지운 일정입니다.")

    def load_shifts(self):
        with self._db() as con:
            return dict(con.execute("SELECT date, name FROM shifts"))

    def set_shifts(self, items):
        """{날짜: 근무}. 값이 None이면 지정을 풀어 반복 패턴으로 돌아간다."""
        with self._db(write=True) as con:
            for d, name in items.items():
                if name is None:
                    con.execute("DELETE FROM shifts WHERE date=?", (d,))
                else:
                    con.execute("INSERT OR REPLACE INTO shifts VALUES(?,?)", (d, name))
