import json
import sqlite3
from pathlib import Path


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("CREATE TABLE IF NOT EXISTS kv (name TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def close(self):
        self._db.close()

    def get(self, name):
        row = self._db.execute("SELECT value FROM kv WHERE name = ?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def set(self, name, value):
        self._db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (name, json.dumps(value)))

    def delete(self, name):
        self._db.execute("DELETE FROM kv WHERE name = ?", (name,))

    def names(self, prefix):
        rows = self._db.execute("SELECT name FROM kv WHERE substr(name, 1, ?) = ?", (len(prefix), prefix))
        return [name for name, in rows]
