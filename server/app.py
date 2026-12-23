import os
from datetime import date
from pathlib import Path as FilePath
from secrets import compare_digest
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Body,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .ai import register_ai
from .articles import ArticleStore, register_articles
from .cleanup import LocalCopies, ReadBatch, extension_ids, synchronize
from .discovery import discovery_adapters, register_discovery
from .feed import rss
from .filings import filing_adapters
from .industry import industry_adapters, register_news
from .miniflux import Miniflux
from .observations import register_observations
from .opml import register_opml
from .preferences import ItemChanges, Settings
from .publishers import with_origins
from .source_runs import SourceRuns
from .sources import register_sources
from .timeline import timeline
from .topics import register_topics


def create_app(*, settings_store=None) -> FastAPI:
    token = os.environ["AI_READER_TOKEN"]
    if not token.strip():
        raise RuntimeError("AI_READER_TOKEN must not be empty")

    readonly = os.environ.get("AI_READER_READONLY_TOKEN", "")
    if readonly and (not readonly.strip() or readonly == token):
        raise RuntimeError("只读授权须与个人授权不同且有效")

    def is_external(response: Response, authorization: str = Header("")) -> bool:
        response.headers["Cache-Control"] = "private, no-store"
        if compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            return False
        if readonly and compare_digest(authorization.encode(), f"Bearer {readonly}".encode()):
            return True
        raise HTTPException(401, "请先登录", headers={"WWW-Authenticate": "Bearer"})

    def authenticate(external: bool = Depends(is_external)):
        if external:
            raise HTTPException(403, "需要个人阅读授权")

    engine = Miniflux()
    articles = ArticleStore()
    jobs = SourceRuns(engine)
    jobs.adapters.update(filing_adapters())
    jobs.adapters.update(discovery_adapters())
    jobs.adapters.update(industry_adapters())
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=jobs.lifespan)
    router = APIRouter(prefix="/api/v1", dependencies=[Depends(authenticate)])
    queries = APIRouter(prefix="/api/v1", dependencies=[Depends(is_external)])

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/me")
    def me():
        return {
            "id": "1", "name": "本地读者", "handle": "reader",
            "settings": articles.preferences.settings(),
        }

    @router.patch("/me/settings")
    def save_settings(changes: Settings):
        return articles.preferences.settings(changes)

    @router.post("/me/sync")
    def sync(copies: LocalCopies | None = None):
        ids = extension_ids() if copies is None else sorted({int(i) for i in copies.entry_ids})
        return synchronize(engine, ids, include_states=copies and copies.include_states)

    @queries.get("/items")
    def items(
        request: Request,
        external: bool = Depends(is_external),
        q: str = Query("", max_length=200),
        topic: str = Query("", max_length=80),
        topic_id: int | None = Query(None, gt=0, le=2**63 - 1),
        since: date | None = None,
        until: date | None = None,
        source: int | None = Query(None, gt=0, le=2**63 - 1),
        publisher: str | None = Query(None, pattern="^[a-z-]{1,32}$"),
        section: str | None = Query(None, pattern="^[a-z-]{1,32}$"),
        state: Literal["later", "read", "unread", "starred"] | None = None,
        view: Literal["all", "featured"] = "all",
        timeline_view: int | None = Query(None, ge=0, le=5),
        timezone: str = Query("UTC", min_length=1, max_length=64),
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = Query(None, min_length=1, max_length=128),
        after: str | None = Query(None, min_length=1, max_length=128),
    ):
        if external and (state or topic_id or view != "all"):
            raise HTTPException(403, "不支持个人阅读筛选")
        if external and set(request.query_params) - {
            "q", "topic", "source", "publisher", "section", "since", "until", "timezone",
            "view", "limit", "cursor", "after",
        }:
            raise HTTPException(422, "不支持的查询参数")
        if after and not external:
            raise HTTPException(422, "增量查询请使用独立只读授权")
        return timeline(
            engine, articles, source=source, publisher=publisher, section=section,
            q=q.strip(), topic=topic.strip(), topic_id=topic_id, since=since, until=until,
            state=state, view=view, timeline_view=timeline_view, timezone=timezone, limit=limit, cursor=cursor, external=external, after=after,
        )

    @queries.get("/feed.xml")
    def feed(request: Request, limit: int = Query(50, ge=1, le=100),
             source: int | None = Query(None, gt=0, le=2**63 - 1)):
        if set(request.query_params) - {"limit", "source"}:
            raise HTTPException(422, "RSS 仅支持 limit 和 source")
        page = timeline(
            engine, articles, source=source, publisher=None, section=None, state=None, view="all",
            timezone="UTC", limit=limit, cursor=None, q="", topic="", since=None, until=None,
            external=True,
        )
        return rss(str(request.url.replace(query="")), page["items"])

    @queries.get("/items/{item_id}")
    def item(item_id: int = Path(gt=0, le=2**63 - 1), external: bool = Depends(is_external)):
        entry = engine.entry(item_id)
        if external:
            return articles.public_items([entry], detail=True)[0]
        return with_origins(engine, articles.items([entry], detail=True)[0])

    @router.post("/me/reads", status_code=204)
    def update_reads(batch: ReadBatch):
        ids = sorted({int(i) for i in batch.entry_ids})
        if synchronize(engine, ids)["removed"]:
            raise HTTPException(409, "部分条目已删除，请刷新")
        engine.request("PUT", "/entries", json={
            "entry_ids": ids, "status": "read" if batch.read else "unread",
        })

    @router.patch("/me/items/{item_id}")
    def update_item(
        changes: Annotated[ItemChanges, Body(min_length=1)],
        item_id: int = Path(gt=0, le=2**63 - 1),
    ):
        payload = {"entry_ids": [item_id]}
        if "read" in changes:
            payload["status"] = "read" if changes["read"] else "unread"
        if "starred" in changes:
            payload["starred"] = changes["starred"]
        if "read" in changes or "starred" in changes:
            # 先核对状态，避免重放离线写入时恢复已移除的条目。
            engine.entry(item_id)
            engine.request("PUT", "/entries", json=payload)
        updated = item(item_id, external=False)
        if "later" in changes:
            articles.later.set(item_id, changes["later"])
            updated["later"] = changes["later"]
        if "position" in changes:
            articles.preferences.set_position(item_id, changes["position"])
            updated["position"] = changes["position"]
        return updated

    register_ai(router, engine, articles, settings_store)
    register_topics(router, engine, articles.preferences)
    register_articles(router, engine, articles)
    register_sources(router, engine, jobs, articles.preferences)
    add_source = register_opml(router, engine, jobs)
    register_discovery(router, engine, jobs, add_source)
    register_observations(router, jobs, queries, is_external, sources=("twse", "tsmc", "sec", "comtrade", "gdelt"))
    register_news(queries, jobs, is_external)
    app.include_router(router)
    app.include_router(queries)
    web = FilePath(__file__).resolve().parents[1] / "client/apps/desktop/out/web"
    if web.is_dir():

        @app.get("/settings/{route:path}")
        @app.get("/timeline/{route:path}")
        def timeline_page(route: str):
            return FileResponse(web / "index.html")

        app.mount("/", StaticFiles(directory=web, html=True), name="reader")
    return app
