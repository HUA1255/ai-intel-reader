import os
import sqlite3
from pathlib import Path


def database() -> sqlite3.Connection:
    """每次给调用者一个独立连接。用 closing(database()) 管理连接，with db 管理事务。"""
    path = Path(os.getenv("AI_READER_DB") or "data/reader.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db
