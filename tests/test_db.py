import sqlite3

import pytest

from agentpredict import db
from agentpredict.db import _split_statements


def test_migrate_is_idempotent(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    first = db.migrate(conn)
    assert first, "a fresh database should apply at least one migration"
    assert db.migrate(conn) == []
    assert db.applied_migrations(conn) == {int(n.split("_")[0]) for n in first}


def test_connect_enforces_foreign_keys(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    conn.execute("CREATE TABLE p (id INTEGER PRIMARY KEY)")
    conn.execute("CREATE TABLE c (p_id INTEGER NOT NULL REFERENCES p (id))")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO c VALUES (1)")


def test_read_only_connection_rejects_writes(tmp_path):
    path = tmp_path / "t.sqlite"
    db.migrate(db.connect(path))
    ro = db.connect(path, read_only=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("CREATE TABLE x (id INTEGER)")


def test_split_statements_keeps_trigger_bodies_whole():
    sql = """
    -- leading comment
    CREATE TABLE t (id INTEGER, note TEXT DEFAULT 'a;b');
    CREATE TRIGGER trg AFTER INSERT ON t BEGIN
        UPDATE t SET note = 'x;y' WHERE id = NEW.id;
    END;
    """
    statements = _split_statements(sql)
    assert len(statements) == 2
    assert statements[1].startswith("CREATE TRIGGER")


def test_split_statements_rejects_incomplete_tail():
    with pytest.raises(ValueError):
        _split_statements("CREATE TABLE t (id INTEGER);\nCREATE TABLE u (")
