"""台积电关联产业背景。UN Comtrade 的口径是商品贸易，不能归因到企业。"""
import json
import os
import re
from calendar import monthrange
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from urllib.parse import urlencode, urlsplit

from fastapi import Depends, HTTPException, Query

from .filings import collect, fetch
from .observations import Observation, TSMC, company_for, page_boundary, page_cursor
from .opml import public_url
from .software import canonical_link
from .storage import database


COMTRADE = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
TRADE = {"reporterCode": 842, "flowCode": "M", "partnerCode": 0, "partner2Code": 0,
         "cmdCode": "8542", "customsCode": "C00", "motCode": 0}


def comtrade():
    # 预览接口每次仅允许一个月，预留统计发布延迟。
    start = datetime.now(UTC).date().replace(day=1)
    for _ in range(3):
        start = (start - timedelta(days=1)).replace(day=1)
    params = {"period": start.strftime("%Y%m"), **TRADE}
    url = COMTRADE + "?" + urlencode(params)
    data = json.loads(fetch(url), parse_float=Decimal)
    if not isinstance(data, dict) or data.get("error") or data["count"] != 1:
        raise ValueError
    row, = data["data"]
    expected = {**params, "typeCode": "C", "freqCode": "M", "classificationSearchCode": "HS"}
    if any(row[key] != value for key, value in expected.items()):
        raise ValueError
    value = row["primaryValue"]
    if value is not None and type(value) not in (int, Decimal):
        raise ValueError
    end = start.replace(day=monthrange(start.year, start.month)[1])
    return [Observation(
        source="comtrade", company=TSMC.name, ticker=TSMC.ticker, cik=TSMC.cik,
        metric="trade_value", period=start.isoformat()[:7],
        period_start=start.isoformat(), period_end=end.isoformat(),
        basis="产业背景 · 美国自全球进口集成电路（HS 8542）", unit="USD", currency="USD",
        value=str(value) if value is not None else None, published_at=None, url=url,
        details={**expected, "scope": "industry", "field": "primaryValue",
                 "classificationCode": row["classificationCode"],
                 "isAggregate": row.get("isAggregate"), "isReported": row.get("isReported")},
    )]


def industry_adapters():
    enabled = {name.strip() for name in os.getenv("AI_READER_INDUSTRY", "").split(",")}
    adapters = {
        "comtrade": partial(collect, comtrade, monthly_check=True, label="贸易"),
        "gdelt": partial(collect, gdelt, save=save_news, label="新闻"),
    }
    return {name: callback for name, callback in adapters.items() if name in enabled}


GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?" + urlencode({
    "query": '(TSMC OR "Taiwan Semiconductor Manufacturing")', "mode": "artlist",
    "format": "json", "timespan": "2d", "sort": "datedesc", "maxrecords": 75,
})
# 不用可能指代电竞队的 TSM 或纯数字证券代码去匹配新闻标题。
COMPANY_TITLE = re.compile(
    r"(?<![a-z0-9])(?:TSMC|Taiwan Semiconductor Manufacturing)(?![a-z0-9])"
    r"|台积电|台積電|台湾积体电路制造|台灣積體電路製造", re.I,
)


def gdelt():
    articles = json.loads(fetch(GDELT))["articles"]
    if not isinstance(articles, list):
        raise ValueError
    news = {}
    for article in articles:
        title = article["title"]
        url = article["url"]
        language = article.get("language")
        if not isinstance(title, str) or not isinstance(url, str) or not isinstance(language, (str, type(None))):
            raise ValueError
        if not COMPANY_TITLE.search(title) or not public_url(url):
            continue
        seen = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        key = canonical_link(urlsplit(url)).geturl()
        news.setdefault(key, (TSMC.name, key, title, url, language, seen.isoformat()))
    return list(reversed(news.values()))


@contextmanager
def company_news():
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS company_news (
            id INTEGER PRIMARY KEY, company TEXT NOT NULL, canonical TEXT NOT NULL,
            title TEXT NOT NULL, url TEXT NOT NULL, language TEXT, seen_at TEXT NOT NULL,
            discovered_at TEXT NOT NULL, UNIQUE(company, canonical)
        )""")
        yield db


def save_news(rows):
    now = datetime.now(UTC).isoformat()
    with company_news() as db:
        db.executemany("""INSERT INTO company_news VALUES (NULL,?,?,?,?,?,?,?)
                          ON CONFLICT(company, canonical) DO NOTHING""", [(*row, now) for row in rows])


def register_news(router, jobs, is_external):
    @router.get("/company-news")
    def query(
        external: bool = Depends(is_external),
        company: str = Query("", max_length=160),
        period: str = Query("", pattern=r"^([0-9]{4}-(0[1-9]|1[0-2]))?$"),
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = Query(None, pattern=r"^[a-f0-9]{16}:[1-9][0-9]{0,18}$"),
    ):
        if entity := company_for(company):
            company = entity.name
        scope, boundary = page_boundary(["gdelt", company, period], cursor)
        with company_news() as db:
            items = [dict(row) for row in db.execute("""
                SELECT id, 'gdelt' AS source, company, title, url, language, seen_at,
                       discovered_at, NULL AS published_at
                FROM company_news WHERE (:company='' OR company=:company)
                AND (:period='' OR substr(seen_at,1,7)=:period) AND id < :boundary
                ORDER BY id DESC LIMIT :size
            """, dict(company=company, period=period, boundary=boundary, size=limit + 1))]
        next_cursor = page_cursor(items, limit, scope)
        result = {"items": items, "next_cursor": next_cursor}
        if not external:
            result["sources"] = [jobs.adapter_status("gdelt")]
        return result
