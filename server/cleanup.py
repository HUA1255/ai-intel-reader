"""只按 Miniflux 单篇查询确认的删除清理扩展记录。"""

from contextlib import closing
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from .miniflux import EntryMissing
from .storage import database


SYNC_BATCH = 100
ARTICLE_TABLES = (
    "ai_cache", "article_failures", "article_revisions", "read_later",
    "reading_positions", "topic_members", "reader_feedback",
)


EntryId = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")]


class EntryIds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_ids: list[EntryId] = Field(max_length=SYNC_BATCH)

    @field_validator("entry_ids")
    @classmethod
    def in_range(cls, ids):
        if any(int(value) >= 2**63 for value in ids):
            raise ValueError("条目 ID 超出范围")
        return ids


class LocalCopies(EntryIds):
    include_states: StrictBool = False


class ReadBatch(EntryIds):
    entry_ids: list[EntryId] = Field(min_length=1)
    read: StrictBool


def extension_ids(after=0, limit=-1):
    query = " UNION ".join(f"SELECT entry_id FROM {table}" for table in ARTICLE_TABLES)
    with closing(database()) as db:
        rows = db.execute(f"SELECT entry_id FROM ({query}) WHERE entry_id>? ORDER BY entry_id LIMIT ?",
                          (after, limit))
        return [row[0] for row in rows]


def active_entries(engine, batch):
    # 用一页跳过已确认存活的 ID。分页缺失和 removed 仍逐篇复核。
    if len(batch) < 2:
        return {}
    params = {"order": "id", "direction": "asc", "limit": SYNC_BATCH}
    if batch[0] > 1:
        params["after_entry_id"] = batch[0] - 1
    if batch[-1] < 2**63 - 1:
        params["before_entry_id"] = batch[-1] + 1
    page = engine.request("GET", "/entries", params=params)
    if not isinstance(page, dict) or not isinstance(page.get("entries"), (list, type(None))):
        raise HTTPException(502, "采集服务返回列表异常")
    return {
        row["id"]: row for row in page.get("entries") or []
        if isinstance(row, dict) and type(row.get("id")) is int and row.get("status") in ("read", "unread")
    }


def synchronize(engine, ids, *, stop=None, include_states=False):
    states = []
    removed = []
    for start in range(0, len(ids), SYNC_BATCH):
        batch = ids[start:start + SYNC_BATCH]
        active = active_entries(engine, batch)
        for entry_id in batch:
            if stop and stop.is_set():
                break
            try:
                row = active.get(entry_id) or engine.entry(entry_id)
            except EntryMissing:
                removed.append(entry_id)
                continue
            if include_states:
                states.append({"id": str(entry_id), "read": row["status"] == "read", "starred": row["starred"]})
    if removed:
        values = [(i,) for i in removed]
        with closing(database()) as db, db:
            for table in ARTICLE_TABLES:
                db.executemany(f"DELETE FROM {table} WHERE entry_id=?", values)
    result = {"removed": list(map(str, removed))}
    if include_states:
        result["states"] = states
    return result
