"""应用库中的指标观测。不依赖文章及其清理周期。"""
import json
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from hashlib import sha256

from fastapi import Depends, HTTPException, Query

from .storage import database


@dataclass(frozen=True)
class Company:
    name: str
    ticker: str
    cik: str
    aliases: tuple[str, ...]


TSMC = Company("台积电", "TSM", "0001046179", (
    "TSMC", "台積電", "2330", "2330.TW", "TWSE:2330", "NYSE:TSM",
    "Taiwan Semiconductor Manufacturing Company Limited",
    "台湾积体电路制造股份有限公司", "台灣積體電路製造股份有限公司",
))


def company_for(alias: str) -> Company | None:
    for company in (TSMC,):
        identifiers = (company.name, company.ticker, company.cik, str(int(company.cik)), *company.aliases)
        if any(alias.strip().casefold() == key.casefold() for key in identifiers):
            return company
    return None


@dataclass(frozen=True)
class Observation:
    source: str
    company: str
    ticker: str
    cik: str
    metric: str
    period: str
    period_start: str
    period_end: str
    basis: str
    unit: str
    currency: str | None
    value: str | None
    published_at: str | None
    url: str
    details: dict = field(default_factory=dict)


@contextmanager
def observations():
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS observations (
            id INTEGER PRIMARY KEY, source TEXT NOT NULL, company TEXT NOT NULL,
            ticker TEXT NOT NULL, cik TEXT NOT NULL, metric TEXT NOT NULL,
            period TEXT NOT NULL, period_start TEXT NOT NULL, period_end TEXT NOT NULL,
            basis TEXT NOT NULL, unit TEXT NOT NULL, currency TEXT, value TEXT,
            published_at TEXT, url TEXT NOT NULL, details TEXT NOT NULL,
            revision INTEGER NOT NULL, discovered_at TEXT NOT NULL
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS observation_series
                      ON observations(source, company, metric, period, basis, unit, currency)""")
        yield db


def save_observations(rows):
    with observations() as db:
        db.execute("BEGIN IMMEDIATE")
        for row in rows:
            data = asdict(row)
            data["details"] = json.dumps(row.details, sort_keys=True)
            # 同一申报编号的上次记录用于辨别重放，修订号按整组口径递增。
            prior = db.execute("""
                SELECT * FROM observations WHERE source=:source AND company=:company
                    AND metric=:metric AND period=:period AND period_start=:period_start
                    AND period_end=:period_end AND basis=:basis AND unit=:unit AND currency IS :currency
                ORDER BY id DESC
            """, data).fetchall()
            last = next((r for r in prior if r["url"] == row.url), None)
            if last and all(last[key] == value for key, value in data.items()):
                continue
            db.execute("""INSERT INTO observations VALUES (
                NULL,:source,:company,:ticker,:cik,:metric,:period,:period_start,:period_end,
                :basis,:unit,:currency,:value,:published_at,:url,:details,:revision,:now
            )""", {**data, "revision": len(prior) + 1, "now": datetime.now(UTC).isoformat()})


def page_boundary(filters, cursor):
    scope = sha256(json.dumps(filters).encode()).hexdigest()[:16]
    boundary = 2**63 - 1
    if cursor:
        fingerprint, number = cursor.split(":")
        if fingerprint != scope or int(number) > boundary:
            raise HTTPException(422, "无效的分页游标")
        boundary = int(number)
    return scope, boundary


def page_cursor(items, limit, scope):
    if len(items) > limit:
        items.pop()
        return f"{scope}:{items[-1]['id']}"
    return None


def register_observations(router, jobs, queries, is_external, sources=("twse", "tsmc", "sec")):
    @router.post("/observations/{source}/refresh", status_code=202)
    def refresh(source: str):
        if source not in sources or source not in jobs.adapters:
            raise HTTPException(404, "未启用该产业来源")
        return {"task_id": jobs.submit_adapter(source, scheduled=False).task_id}

    @queries.get("/observations")
    def query(
        external: bool = Depends(is_external),
        company: str = Query("", max_length=160),
        metric: str = Query("", max_length=100),
        period: str = Query("", pattern=r"^([0-9]{4}(-(0[1-9]|1[0-2]))?)?$"),
        source: str = Query("", max_length=80),
        unit: str = Query("", max_length=80),
        basis: str = Query("", max_length=500),
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = Query(None, pattern=r"^[a-f0-9]{16}:[1-9][0-9]{0,18}$"),
    ):
        if entity := company_for(company):
            company = entity.name
        filters = dict(company=company, metric=metric, period=period, source=source, unit=unit, basis=basis)
        scope, boundary = page_boundary(filters, cursor)
        with observations() as db:
            items = [dict(row) for row in db.execute("""
                SELECT * FROM observations WHERE (:company='' OR company=:company)
                  AND (:metric='' OR metric=:metric) AND (:period='' OR period=:period)
                  AND (:source='' OR source=:source) AND (:unit='' OR unit=:unit)
                  AND (:basis='' OR basis=:basis) AND id < :boundary
                ORDER BY id DESC LIMIT :size
            """, {**filters, "boundary": boundary, "size": limit + 1})]
        next_cursor = page_cursor(items, limit, scope)
        for item in items:
            item["details"] = json.loads(item["details"])
        result = {"items": items, "next_cursor": next_cursor}
        if not external:
            result["sources"] = [jobs.adapter_status(name) for name in sources]
        return result
