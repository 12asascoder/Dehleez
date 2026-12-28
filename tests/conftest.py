import sqlite3
from functools import partial

import pytest

from server import config, db, llm


@pytest.fixture
def offline(monkeypatch, tmp_path):
    """No language model, and an empty database."""
    async def none(expects, text):
        return None
    monkeypatch.setattr(llm, "read", none)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(db, "_db", None)
    # Each test client runs its own thread. The real server has a single one.
    monkeypatch.setattr(sqlite3, "connect", partial(sqlite3.connect, check_same_thread=False))
