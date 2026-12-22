"""稍后读归个人阅读器所有，不修改引擎的收藏或分享。"""

from contextlib import closing

from .storage import database


class ReadLater:
    def __init__(self, user_id: int):
        self.user_id = user_id
        with closing(database()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS read_later (
                    user_id INTEGER NOT NULL, entry_id INTEGER NOT NULL,
                    PRIMARY KEY (user_id, entry_id)
                )
            """)

    def set(self, entry_id, enabled):
        with closing(database()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO read_later (user_id, entry_id) VALUES (?, ?)"
                if enabled else "DELETE FROM read_later WHERE user_id=? AND entry_id=?",
                (self.user_id, entry_id),
            )

    def annotate(self, items):
        if not items:
            return items
        placeholders = ",".join("?" for _ in items)
        with closing(database()) as db:
            saved = {str(row["entry_id"]) for row in db.execute(
                f"SELECT entry_id FROM read_later WHERE user_id=? AND entry_id IN ({placeholders})",
                (self.user_id, *(item["id"] for item in items)),
            )}
        for item in items:
            item["later"] = item["id"] in saved
        return items

    def entries(self, fetch, params):
        # Miniflux 支持按 ID 区间查询，用下一条已存 ID 跳过未保存的区段。
        with closing(database()) as db:
            saved = [row["entry_id"] for row in db.execute(
                "SELECT entry_id FROM read_later WHERE user_id=? AND entry_id<=? ORDER BY entry_id",
                (self.user_id, int(params.get("before_entry_id", 2**63)) - 1),
            )]
        ids = set(saved)
        entries = []
        while saved:
            query = {**params, "limit": 100, "order": "id"}
            if saved[-1] < 2**63 - 1:
                query["before_entry_id"] = saved[-1] + 1
            if saved[0] > 1:
                query["after_entry_id"] = saved[0] - 1
            page = fetch(query)
            entries.extend(entry for entry in page if entry["id"] in ids)
            if len(page) < query["limit"]:
                break
            while saved and saved[-1] >= page[-1]["id"]:
                saved.pop()
        return entries
