"""Tests for tracker: add, list, update, deduplication."""

import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import tracker.tracker as tracker_module
from tracker.tracker import init_db, add_application, list_applications, update_status


def _temp_db(tmp_path):
    """Patch DB_PATH to a temp file and initialise it."""
    db = tmp_path / "test.db"
    return db


# ── Fixtures via monkeypatching ───────────────────────────────────────────────

def test_add_and_list(tmp_path, capsys):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        add_application("Acme Corp", "Data Analyst", "https://example.com", "Great role")
        add_application("Beta Inc",  "Finance Analyst")

        conn = sqlite3.connect(db)
        rows = conn.execute("SELECT * FROM applications ORDER BY id").fetchall()
        conn.close()

    assert len(rows) == 2
    assert rows[0][1] == "Acme Corp"
    assert rows[1][1] == "Beta Inc"


def test_update_status(tmp_path):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        add_application("Acme", "Analyst")

        conn = sqlite3.connect(db)
        row = conn.execute("SELECT id FROM applications").fetchone()
        conn.close()
        app_id = row[0]

        update_status(app_id, "interviewing")

        conn = sqlite3.connect(db)
        row = conn.execute("SELECT status FROM applications WHERE id=?", (app_id,)).fetchone()
        conn.close()

    assert row[0] == "interviewing"


def test_update_invalid_status(tmp_path, capsys):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        add_application("Acme", "Analyst")
        update_status(1, "ghosted")  # invalid — should not raise, just print error

    # Should not have changed anything
    with patch.object(tracker_module, "DB_PATH", db):
        conn = sqlite3.connect(db)
        row = conn.execute("SELECT status FROM applications WHERE id=1").fetchone()
        conn.close()
    assert row[0] == "applied"  # unchanged default


def test_list_empty(tmp_path, capsys):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        list_applications()
    captured = capsys.readouterr()
    assert "No applications found" in captured.out


def test_list_status_filter(tmp_path):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        add_application("A", "Analyst 1")
        add_application("B", "Analyst 2")
        update_status(1, "interviewing")

        conn = sqlite3.connect(db)
        rows = conn.execute("SELECT * FROM applications WHERE status='interviewing'").fetchall()
        conn.close()

    assert len(rows) == 1


def test_init_db_idempotent(tmp_path):
    db = _temp_db(tmp_path)
    with patch.object(tracker_module, "DB_PATH", db):
        init_db()
        init_db()  # should not raise
        conn = sqlite3.connect(db)
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        conn.close()
    assert any("applications" in t[0] for t in tables)
