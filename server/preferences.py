"""本地读者偏好按字段保存，避免不同设备相互覆盖无关设置。"""

import json
from contextlib import closing
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import ConfigDict, Field, JsonValue, StringConstraints, with_config
from typing_extensions import TypedDict

from .storage import database
from .topics import Words

Font = Annotated[str, StringConstraints(min_length=1, max_length=256, pattern=r"^[^;{}]+$")]
Size = Annotated[float, Field(ge=8, le=64)]


@with_config(ConfigDict(extra="forbid", strict=True))
class Appearance(TypedDict, total=False):
    uiFontFamily: Font
    readerFontFamily: Font
    uiTextSize: Size
    contentFontSize: Size
    contentLineHeight: Annotated[float, Field(ge=1, le=4)]
    wideMode: bool


@with_config(ConfigDict(extra="forbid", strict=True))
class Layout(TypedDict, total=False):
    entryColWidth: Annotated[float, Field(ge=160, le=4096)]
    feedColWidth: Annotated[float, Field(ge=120, le=1024)]


@with_config(ConfigDict(extra="forbid", strict=True))
class Settings(TypedDict, total=False):
    theme: Literal["dark", "light", "system"]
    layout: Layout
    appearance: Appearance
    view: Annotated[str, StringConstraints(pattern=r"^(featured|all|later|read|collections|(?:topic-)?[1-9]\d{0,18})$")]
    timeline: Literal["articles", "all", "social-media", "pictures", "videos", "audios", "notifications"]
    subscription_views: dict[Annotated[str, StringConstraints(pattern=r"^[1-9]\d{0,18}$")], Annotated[int, Field(ge=0, le=5)]]
    templates: dict[str, JsonValue]
    interests: Words


@with_config(ConfigDict(extra="forbid", strict=True))
class ItemChanges(TypedDict, total=False):
    read: bool
    starred: bool
    later: bool
    position: Annotated[int, Field(ge=0, le=2**31 - 1)]


class ReaderPreferences:
    def __init__(self, user_id: int):
        self.user_id = user_id
        with closing(database()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS reader_settings (
                    user_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY (user_id, key)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS reading_positions (
                    user_id INTEGER NOT NULL, entry_id INTEGER NOT NULL, position INTEGER NOT NULL,
                    PRIMARY KEY (user_id, entry_id)
                )
            """)

    def set_position(self, entry_id, position):
        with closing(database()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO reading_positions (user_id, entry_id, position) VALUES (?, ?, ?)",
                (self.user_id, entry_id, position),
            )

    def annotate(self, items):
        if not items:
            return
        placeholders = ",".join("?" for _ in items)
        with closing(database()) as db:
            positions = {str(row["entry_id"]): row["position"] for row in db.execute(
                "SELECT entry_id,position FROM reading_positions WHERE user_id=? "
                f"AND entry_id IN ({placeholders})", (self.user_id, *(item["id"] for item in items)),
            )}
        for item in items:
            item["position"] = positions.get(item["id"], 0)

    def settings(self, changes: Settings | None = None):
        with closing(database()) as db, db:
            if changes is not None:
                if "subscription_views" in changes:
                    db.execute("BEGIN IMMEDIATE")
                    previous = db.execute(
                        "SELECT value FROM reader_settings WHERE user_id=? AND key='subscription_views'",
                        (self.user_id,),
                    ).fetchone()
                    if previous:
                        changes["subscription_views"] = json.loads(previous["value"]) | changes["subscription_views"]
                if not changes or len(json.dumps(changes)) > 131072:
                    raise HTTPException(422, "设置为空或过长")
                db.executemany(
                    "INSERT OR REPLACE INTO reader_settings (user_id, key, value) VALUES (?, ?, ?)",
                    [(self.user_id, k, json.dumps(v)) for k, v in changes.items()],
                )
            return {row["key"]: json.loads(row["value"]) for row in db.execute(
                "SELECT key,value FROM reader_settings WHERE user_id=?", (self.user_id,)
            )}
