from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, StrictBool

from .anthropic import is_anthropic_index, set_anthropic_paused
from .icons import FeedIcons
from .miniflux import Miniflux
from .source_runs import SourceRuns, get_run, list_runs, source_status

SourceId = Annotated[int, Path(gt=0, le=2**63 - 1)]


class ChangeSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: StrictBool


def register_sources(router: APIRouter, engine: Miniflux, jobs: SourceRuns, preferences):
    @router.get("/jobs/{task_id}")
    def job(task_id: str):
        return get_run(task_id)

    @router.get("/runs")
    def runs(source: int | None = Query(None, gt=0, le=2**63 - 1)):
        return {"runs": list_runs(source)}

    @router.get("/sources")
    def sources():
        feeds = engine.request("GET", "/feeds")
        views = preferences.settings().get("subscription_views", {})
        unread = engine.request("GET", "/feeds/counters")["unreads"]
        return {
            "sources": [
                {
                    "id": str(feed["id"]),
                    "title": feed["title"],
                    "url": feed["feed_url"],
                    "site_url": feed["site_url"],
                    "view": views.get(str(feed["id"]), 0),
                    "category": feed["category"]["title"],
                    "unread": unread.get(str(feed["id"]), 0),
                    **source_status(feed),
                }
                for feed in feeds or []
            ]
        }

    icons = FeedIcons(engine)

    @router.get("/sources/{source_id}/icon")
    def icon(source_id: SourceId):
        return {"icon": icons.get(source_id)}

    @router.patch("/sources/{source_id}")
    def change_source(source_id: SourceId, change: ChangeSource):
        with jobs.guard(source_id):
            if jobs.busy(source_id):
                raise HTTPException(409, "请等待本次刷新完成")
            path = f"/feeds/{source_id}"
            feed = engine.request("GET", path)
            if is_anthropic_index(feed["feed_url"]):
                if not feed["disabled"]:
                    engine.request("PUT", path, json={"disabled": True})
                set_anthropic_paused(source_id, change.paused)
            else:
                feed = engine.request("PUT", path, json={"disabled": change.paused})
            return source_status(feed)

    @router.delete("/sources/{source_id}", status_code=204)
    def remove_source(source_id: SourceId):
        with jobs.guard(source_id):
            if jobs.busy(source_id):
                raise HTTPException(409, "请等待本次刷新完成")
            engine.request("DELETE", f"/feeds/{source_id}")

    @router.post("/sources/{source_id}/refresh", status_code=202)
    def refresh_source(source_id: SourceId):
        return {"task_id": jobs.submit(source_id).task_id}
