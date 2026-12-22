from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event, Lock, Thread
from uuid import uuid4

from fastapi import HTTPException

from .anthropic import anthropic_status, is_anthropic_index, refresh_anthropic
from .cleanup import SYNC_BATCH, extension_ids, synchronize
from .miniflux import Miniflux
from .opml import fetch_error
from .storage import database


def now():
    return datetime.now(UTC).isoformat()


def source_status(feed):
    if is_anthropic_index(feed["feed_url"]):
        state = anthropic_status(feed["id"])
        return {
            "paused": state["paused"],
            "checked_at": state["checked_at"],
            "next_at": None if state["paused"] else state["next_at"],
            "error": state["error"] or None,
        }
    error = feed.get("parsing_error_message")
    return {
        "paused": feed.get("disabled"),
        "checked_at": feed.get("checked_at"),
        "next_at": None if feed.get("disabled") else feed.get("next_check_at"),
        "error": fetch_error(error) if error else None,
    }


@contextmanager
def history():
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS source_runs (
            task_id TEXT PRIMARY KEY, source TEXT NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT, status TEXT NOT NULL, count INTEGER, error TEXT, next_at TEXT
        )""")
        yield db


def get_run(task_id):
    with history() as db:
        row = db.execute("SELECT * FROM source_runs WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            raise HTTPException(404, "刷新任务不存在")
        return dict(row)


def list_runs(source):
    with history() as db:
        rows = db.execute(
            """SELECT * FROM source_runs WHERE ? IS NULL OR source = ?
               ORDER BY rowid DESC LIMIT 100""", (source, source)
        )
        return [dict(row) for row in rows]


@dataclass
class Refresh:
    task_id: str
    future: Future


class SourceRuns:
    """单进程阅读器共享任务。网络调用不占用其他来源的锁。"""

    def __init__(self, engine: Miniflux):
        self.engine = engine
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.active = {}
        self.locks = {}
        self.adapters = {}

    @asynccontextmanager
    async def lifespan(self, _app):
        with history() as db:
            db.execute(
                """UPDATE source_runs SET status='failed', error='服务中断', finished_at=?
                   WHERE status='running'""", (now(),)
            )
        stop = Event()
        scheduler = Thread(target=self.schedule, args=(stop,), daemon=True)
        scheduler.start()
        try:
            yield
        finally:
            stop.set()
            scheduler.join()
            self.pool.shutdown()

    def schedule(self, stop):
        # Scan only registered supplemental adapters. Miniflux owns RSS polling.
        after = 0
        while not stop.is_set():
            try:
                feeds = self.engine.request("GET", "/feeds") or []
            except HTTPException:
                feeds = []
            for feed in feeds:
                if stop.is_set():
                    return
                if is_anthropic_index(feed["feed_url"]):
                    try:
                        self.submit(feed["id"], scheduled=True)
                    except HTTPException:
                        continue
            for source in self.adapters:
                if stop.is_set():
                    return
                self.submit_adapter(source)
            if stop.is_set():
                return
            try:
                ids = extension_ids(after, limit=SYNC_BATCH)
                after = ids[-1] if len(ids) == SYNC_BATCH else 0
                synchronize(self.engine, ids, stop=stop)
            except HTTPException:
                # 服务或网络故障不代表条目已删除。下轮继续核对。
                pass
            stop.wait(60)

    def submit_adapter(self, source, *, scheduled=True):
        with self.guard(source):
            if self.busy(source):
                return self.active[source]
            with history() as db:
                previous = db.execute(
                    "SELECT status,next_at FROM source_runs WHERE source=? ORDER BY rowid DESC LIMIT 1",
                    (source,),
                ).fetchone()
                if previous:
                    due = previous["next_at"]
                    waiting = due and datetime.fromisoformat(due) > datetime.now(UTC)
                    if waiting and previous["status"] == "rate_limited":
                        if not scheduled:
                            raise HTTPException(429, "请等待来源限流结束")
                        return None
                    if scheduled and (previous["status"] == "restricted" or waiting):
                        return None
            return self.start(source, self.adapters[source])

    def guard(self, source):
        return self.locks.setdefault(source, Lock())

    def adapter_status(self, source):
        with history() as db:
            latest = db.execute(
                """SELECT status,error,next_at,started_at FROM source_runs
                   WHERE source=? ORDER BY rowid DESC LIMIT 1""", (source,),
            ).fetchone()
            success = db.execute(
                "SELECT MAX(finished_at) FROM source_runs WHERE source=? AND status='success'",
                (source,),
            ).fetchone()[0]
        enabled = source in self.adapters
        return {
            "source": source,
            "status": (latest["status"] if latest else "pending") if enabled else "disabled",
            "checked_at": latest["started_at"] if latest else None,
            "last_success_at": success,
            "error": latest["error"] if latest and enabled else None,
            "next_at": latest["next_at"] if latest and enabled else None,
        }

    def busy(self, source):
        task = self.active.get(source)
        return task is not None and not task.future.done()

    def submit(self, source, *, scheduled=False):
        with self.guard(source):
            if self.busy(source):
                return self.active[source]
            feed = self.engine.request("GET", f"/feeds/{source}")
            state = source_status(feed)
            if scheduled:
                due = state["next_at"]
                if state["paused"] or (due and datetime.fromisoformat(due) > datetime.now(UTC)):
                    return None
            if state["paused"]:
                raise HTTPException(409, state["error"] or "来源已暂停")
            return self.start(source, lambda: self.refresh(feed))

    def start(self, source, callback):
        task_id = uuid4().hex
        with history() as db:
            db.execute(
                """INSERT INTO source_runs(task_id, source, started_at, status)
                   VALUES(?, ?, ?, 'running')""", (task_id, str(source), now())
            )
        task = Refresh(task_id, self.pool.submit(self.run, callback, task_id))
        self.active[source] = task
        return task

    def refresh(self, feed):
        if is_anthropic_index(feed["feed_url"]):
            return refresh_anthropic(self.engine, feed["id"])
        path = f"/feeds/{feed['id']}"
        failure = None
        try:
            self.engine.request("PUT", path + "/refresh", timeout=60)
        except HTTPException as exc:
            failure = exc.detail
        state = source_status(self.engine.request("GET", path))
        error = state["error"] or failure
        return {"status": "failed" if error else "success", "error": error, "next_at": state["next_at"]}

    def run(self, callback, task_id):
        try:
            outcome = callback()
        except Exception:
            # Never store upstream response text or credentials.
            outcome = {"status": "failed", "error": "刷新失败，请稍后重试"}
        count = outcome.get("count") if outcome["status"] == "success" else None
        with history() as db:
            db.execute(
                """UPDATE source_runs SET finished_at=?, status=?, count=?, error=?, next_at=?
                   WHERE task_id=?""",
                (now(), outcome["status"], count, outcome.get("error"),
                 outcome.get("next_at"), task_id)
            )
        return outcome
