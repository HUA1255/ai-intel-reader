"""个人专题规则与手工收录，原文和星标仍由 Miniflux 管理。"""

import json
import sqlite3
from contextlib import closing
from typing import Annotated, Literal

from fastapi import Body, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, with_config
from typing_extensions import TypedDict

from .storage import database

Id = Annotated[int, Path(gt=0, le=2**63 - 1)]
Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Words = Annotated[list[Word], Field(max_length=32)]


class NewTopic(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Word
    keywords: Words = Field(default_factory=list)


@with_config(ConfigDict(extra="forbid", strict=True))
class Changes(TypedDict, total=False):
    keywords: Words
    following: bool


@with_config(ConfigDict(extra="forbid", strict=True))
class Feedback(TypedDict, total=False):
    rating: Literal["more", "less", "neutral"]
    separate: bool


def selection(preferences):
    user_id = preferences.user_id
    terms = set(preferences.settings().get("interests", []))
    with closing(database()) as db:
        for row in db.execute("SELECT keywords FROM topics WHERE user_id=? AND following", (user_id,)):
            terms.update(json.loads(row[0]))
        manual = {row[0] for row in db.execute("""
            SELECT entry_id FROM topic_members JOIN topics ON topic_id=id WHERE user_id=? AND following
        """, (user_id,))}
        feedback = {row["entry_id"]: row for row in db.execute(
            "SELECT * FROM reader_feedback WHERE user_id=?", (user_id,),
        )}
    return terms, manual, feedback


def topic_filter(user_id, topic_id):
    with closing(database()) as db:
        topic = db.execute("SELECT keywords FROM topics WHERE user_id=? AND id=?",
                           (user_id, topic_id)).fetchone()
        if not topic:
            raise HTTPException(404, "专题不存在")
        manual = {row[0] for row in db.execute(
            "SELECT entry_id FROM topic_members WHERE topic_id=?", (topic_id,),
        )}
        return json.loads(topic["keywords"]), manual


def register_topics(router, engine, preferences):
    user_id = preferences.user_id
    with closing(database()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL,
                keywords TEXT NOT NULL, following INTEGER NOT NULL DEFAULT 1,
                UNIQUE (user_id, name)
            );
            CREATE TABLE IF NOT EXISTS topic_members (
                topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
                entry_id INTEGER NOT NULL, PRIMARY KEY (topic_id, entry_id)
            );
            CREATE TABLE IF NOT EXISTS reader_feedback (
                user_id INTEGER NOT NULL, entry_id INTEGER NOT NULL, rating TEXT NOT NULL,
                separate INTEGER NOT NULL, PRIMARY KEY (user_id,entry_id)
            );
            CREATE INDEX IF NOT EXISTS topic_member_entries ON topic_members(entry_id);
        """)

    @router.patch("/me/feedback/{entry_id}")
    def feedback(entry_id: Id, changes: Annotated[Feedback, Body(min_length=1)]):
        engine.entry(entry_id)
        with closing(database()) as db, db:
            db.execute("""
                INSERT INTO reader_feedback VALUES (:user,:entry,coalesce(:rating,'neutral'),coalesce(:separate,0))
                ON CONFLICT(user_id,entry_id) DO UPDATE SET
                rating=coalesce(:rating,rating), separate=coalesce(:separate,separate)
            """, dict(
                user=user_id, entry=entry_id, rating=changes.get("rating"), separate=changes.get("separate"),
            ))
            return changes

    @router.get("/me/topics")
    def topics(entry_id: int | None = Query(None, gt=0, le=2**63 - 1)):
        with closing(database()) as db:
            rows = db.execute("""
                SELECT id,name,keywords,following,entry_id FROM topics
                LEFT JOIN topic_members ON topic_id=id AND entry_id=?
                WHERE user_id=? ORDER BY id
            """, (entry_id, user_id))
            feedback = db.execute(
                "SELECT rating,separate FROM reader_feedback WHERE user_id=? AND entry_id=?",
                (user_id, entry_id),
            ).fetchone()
            return {
                "rating": feedback["rating"] if feedback else "neutral",
                "separate": bool(feedback and feedback["separate"]),
                "interests": preferences.settings().get("interests", []),
                "topics": [
                    {"id": row["id"], "name": row["name"], "keywords": json.loads(row["keywords"]),
                     "following": bool(row["following"]), "included": row["entry_id"] is not None}
                    for row in rows
                ],
            }

    @router.post("/me/topics")
    def create(topic: NewTopic):
        with closing(database()) as db, db:
            try:
                row = db.execute("INSERT INTO topics(user_id,name,keywords) VALUES (?,?,?)",
                                 (user_id, topic.name, json.dumps(topic.keywords)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "已有同名专题") from None
            return {"id": row.lastrowid}

    @router.patch("/me/topics/{topic_id}")
    def update(topic_id: Id, changes: Annotated[Changes, Body(min_length=1)]):
        with closing(database()) as db, db:
            keywords = json.dumps(changes["keywords"]) if "keywords" in changes else None
            row = db.execute("""
                UPDATE topics SET keywords=coalesce(?,keywords), following=coalesce(?,following)
                WHERE user_id=? AND id=?
            """, (keywords, changes.get("following"), user_id, topic_id))
            if not row.rowcount:
                raise HTTPException(404, "专题不存在")
            return {"id": topic_id}

    @router.patch("/me/topics/{topic_id}/items/{entry_id}")
    def include(topic_id: Id, entry_id: Id, included: Annotated[bool, Body(embed=True, strict=True)]):
        engine.entry(entry_id)
        with closing(database()) as db, db:
            if not db.execute("SELECT 1 FROM topics WHERE user_id=? AND id=?", (user_id, topic_id)).fetchone():
                raise HTTPException(404, "专题不存在")
            if included:
                db.execute("INSERT OR IGNORE INTO topic_members VALUES (?,?)", (topic_id, entry_id))
            else:
                db.execute("DELETE FROM topic_members WHERE topic_id=? AND entry_id=?", (topic_id, entry_id))
            return {"included": included}
