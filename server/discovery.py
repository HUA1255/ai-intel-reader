"""只记录榜单与搜索命中。订阅由读者确认后交给 Miniflux。"""

import json
import os
import re
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException
from bs4 import BeautifulSoup

from .anthropic import retry_time
from .opml import NewSource, public_url
from .storage import database


INTEREST = re.compile(
    r"人工智能|大模型|算力|显卡|存储|芯片|服务器|数据中心|半导体|英伟达|台积电|英特尔|海力士|"
    r"(?<![a-z])(?:ai|gpus?|cpus?|hbm\d*|llms?|cuda|nvidia|openai|anthropic|deepseek|claude|"
    r"chatgpt|vllm|pytorch|ssd|infiniband|ethernet|nvlink)(?![a-z])", re.I
)


@contextmanager
def store():
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS discovery_hits (
            source TEXT, url TEXT, domain TEXT NOT NULL, title TEXT NOT NULL,
            rank INTEGER NOT NULL, sampled_at TEXT NOT NULL, PRIMARY KEY(source, url)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS discovery_decisions (
            domain TEXT PRIMARY KEY, decision TEXT NOT NULL
        )""")
        yield db


def ithome(content):
    board = BeautifulSoup(content, "html.parser").select_one("#rank #d-1")
    if board is None:
        raise ValueError
    for row in board.select("li"):
        link = row.find("a", href=True)
        yield (link.get_text(strip=True), link["href"]) if link else ("", "")


def collect(source, url, parse, interval):
    try:
        return fetch(source, url, parse, interval)
    except (ValueError, KeyError, httpx.InvalidURL):
        error = "响应过大或榜单格式已变化"
    except httpx.HTTPError:
        error = "连接失败，请稍后重试"
    return {"status": "failed", "error": error, "next_at": (datetime.now(UTC) + interval).isoformat()}


def fetch(source, url, parse, interval):
    with httpx.stream("GET", url, timeout=15, follow_redirects=False) as response:
        code = response.status_code
        if code == 429:
            retry = retry_time(response.headers.get("Retry-After", ""))
            return {"status": "rate_limited", "error": "请求过多 (429)", "next_at": retry.isoformat()}
        if code in (401, 403, 451):
            return {"status": "restricted", "error": f"拒绝访问 ({code})", "next_at": None}
        if code != 200:
            return {"status": "failed", "error": f"HTTP {code}",
                    "next_at": (datetime.now(UTC) + interval).isoformat()}
        content = bytearray()
        for chunk in response.iter_bytes():
            if len(content) + len(chunk) > 2_000_000:
                raise ValueError
            content.extend(chunk)

    sampled = datetime.now(UTC)
    hits = {}
    for rank, (title, link) in enumerate(parse(bytes(content)), 1):
        if not isinstance(link, str) or not INTEREST.search(title) or not public_url(link):
            continue
        link = str(httpx.URL(link).copy_with(fragment=None))
        host = urlsplit(link).hostname.rstrip(".")
        hits.setdefault(link, (source, link, host, title, rank, sampled.isoformat()))
    with store() as db:
        db.executemany("INSERT OR REPLACE INTO discovery_hits VALUES(?,?,?,?,?,?)", hits.values())
        db.execute("DELETE FROM discovery_hits WHERE sampled_at < ?",
                   ((sampled - timedelta(days=30)).isoformat(),))
    return {"status": "success", "count": len(hits), "next_at": (sampled + interval).isoformat()}


def rows(records):
    if not isinstance(records, list):
        raise ValueError
    for row in records:
        if not isinstance(row, dict) or not isinstance(row.get("title"), str):
            raise ValueError
        yield row["title"], row.get("url") or ""


def sina(content):
    # 新浪返回 JS 变量赋值。只解析 JSON，不执行脚本。
    data = content.decode("utf-8").strip().removeprefix("var all_1_data =").rstrip(";")
    return rows(json.loads(data)["data"])


def finance():
    today = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")
    url = ("https://top.finance.sina.com.cn/ws/GetTopDataList.php?"
           f"top_type=day&top_cat=finance_0_suda&top_time={today}"
           "&top_show_num=20&top_order=DESC&js_var=all_1_data&get_new=1")
    return collect("sina", url, sina, timedelta(minutes=30))


def algolia(content, topic):
    for title, url in rows(json.loads(content)["hits"]):
        yield title, url if topic.casefold() in title.casefold() else ""


def discovery_adapters():
    jobs = {}
    if os.getenv("AI_DISCOVERY_HOT") == "1":
        jobs["ithome"] = lambda: collect("ithome", "https://www.ithome.com/", ithome, timedelta(minutes=30))
        jobs["sina"] = finance
    if os.getenv("AI_DISCOVERY_SEARCH") == "algolia":
        topic = os.getenv("AI_DISCOVERY_TOPIC", "").strip()[:100] or "GPU"
        url = "https://hn.algolia.com/api/v1/search_by_date?" + urlencode({
            "tags": "story", "query": topic, "restrictSearchableAttributes": "title",
        })
        jobs["algolia"] = lambda: collect(
            "algolia", url, lambda content: algolia(content, topic), timedelta(days=1)
        )
    return jobs


def register_discovery(router, engine, jobs, add_source):
    channels = ("ithome", "sina", "algolia")

    @router.post("/discovery/{channel}/refresh", status_code=202)
    def refresh(channel: str):
        if channel not in channels or channel not in jobs.adapters:
            raise HTTPException(409, "未启用该发现入口")
        return {"task_id": jobs.submit_adapter(channel, scheduled=False).task_id}

    @router.get("/discovery")
    def discovery():
        subscribed = {
            urlsplit(url).hostname.rstrip(".")
            for feed in engine.request("GET", "/feeds") or []
            for url in (feed["feed_url"], feed.get("site_url"))
            if url and public_url(url)
        }
        with store() as db:
            groups = {}
            for row in db.execute("""SELECT * FROM discovery_hits WHERE domain NOT IN
                                   (SELECT domain FROM discovery_decisions)
                                   ORDER BY sampled_at DESC, rank"""):
                if row["domain"] in subscribed:
                    continue
                groups.setdefault(row["domain"], []).append(dict(row))
        return {
            "channels": [jobs.adapter_status(channel) for channel in channels],
            "candidates": [{"domain": domain, "hits": hits} for domain, hits in groups.items()],
        }

    @router.post("/discovery/{domain}/reject", status_code=204)
    def reject(domain: str):
        with jobs.guard("discovery:" + domain), store() as db:
            if not db.execute("""INSERT OR IGNORE INTO discovery_decisions
                                 SELECT domain, 'rejected' FROM discovery_hits WHERE domain=? LIMIT 1""",
                              (domain,)).rowcount:
                raise HTTPException(404, "候选来源不存在或已处理")

    @router.post("/discovery/{domain}/subscribe")
    def subscribe(domain: str, source: NewSource):
        if not public_url(source.url) or urlsplit(source.url).hostname.rstrip(".") != domain:
            raise HTTPException(422, "请输入该域名的公开订阅地址")
        with jobs.guard("discovery:" + domain):
            with store() as db:
                if not db.execute("""SELECT 1 FROM discovery_hits WHERE domain=?
                                     AND domain NOT IN (SELECT domain FROM discovery_decisions)""",
                                  (domain,)).fetchone():
                    raise HTTPException(404, "候选来源不存在或已处理")
            report = add_source(source)
            if report["added"] or report["skipped"]:
                with store() as db:
                    db.execute("INSERT INTO discovery_decisions VALUES(?, 'subscribed')", (domain,))
            return report
