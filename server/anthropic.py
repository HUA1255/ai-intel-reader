"""按需补充 Anthropic HTML 目录，由 Miniflux 保存条目与阅读状态。"""

import json
import re
from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import escape
from threading import Lock
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException

from .images import public_image
from .publishers import ANTHROPIC_INDEXES, feed_urls
from .storage import database

INDEX = "https://alignment.anthropic.com/"
_locks = {}


def is_anthropic_index(url: str) -> bool:
    return url in ANTHROPIC_INDEXES


def published(text):
    match = re.fullmatch(r"(?:Published )?([A-Za-z]+) (\d{1,2})(?:st|nd|rd|th)?, (\d{4})", text)
    if match:
        month, day, year = match.groups()
        try:
            return int(parsedate_to_datetime(f"{day} {month} {year} 00:00:00 GMT").timestamp())
        except ValueError:
            pass
    return None


def text(node, selector):
    field = node.select_one(selector)
    return field.get_text(" ", strip=True) if field else ""


def card_summary(card, index, selector):
    summary = escape(text(card, selector))
    for image in card.select("img[src]"):
        if url := public_image(image, index):
            return f'<img src="{escape(url)}">' + summary
    return summary


def cards(document, index):
    if index == INDEX:
        for link in document.select(".toc a[href]"):
            yield (link, text(link, "h3"), text(link, ".meta"), text(link, ".byline"),
                   card_summary(link, index, ".description"))
        return
    for card in document.select("main article:not(:has(article)), main li:has(time)"):
        heading = card.select_one("h3, h2")
        if not heading:
            continue
        link = heading.select_one("a[href]") or heading.find_parent("a", href=True)
        if link:
            yield link, heading.get_text(" ", strip=True), text(card, "time"), "", card_summary(card, index, "p")


def articles(page, index):
    document = BeautifulSoup(page, "html.parser")
    found = {}
    for link, title, date_text, author, summary in cards(document, index):
        try:
            url = urljoin(index, link["href"]).partition("#")[0]
        except ValueError:
            continue
        if not re.fullmatch(
            r"https://(?:alignment\.anthropic\.com/\d{4}|institute\.anthropic\.com|"
            r"www\.anthropic\.com(?:/(?:research|news|engineering|institute|features))?)/"
            r"[a-zA-Z0-9_-]+(?:/(?:index\.html)?)?", url
        ) or url in found:
            continue

        if not title:
            continue
        entry = {
            "title": title, "url": url, "content": summary,
            "author": author, "status": "unread",
        }
        if date := published(date_text):
            entry["published_at"] = date
        else:
            entry["tags"] = ["unknown-published"]
        found[url] = entry
    return found


def anthropic_status(feed_id):
    with closing(database()) as db:
        db.execute("CREATE TABLE IF NOT EXISTS anthropic_state (feed_id INTEGER PRIMARY KEY, state TEXT)")
        row = db.execute("SELECT state FROM anthropic_state WHERE feed_id=?", (feed_id,)).fetchone()
    return json.loads(row["state"]) if row else {
        "status": "pending", "paused": False, "count": 0, "error": "",
        "next_at": None, "checked_at": None, "etag": "",
    }


def save_state(feed_id, state):
    with closing(database()) as db, db:
        db.execute("INSERT OR REPLACE INTO anthropic_state VALUES (?,?)", (feed_id, json.dumps(state)))
    return state


def set_anthropic_paused(feed_id, paused):
    with _locks.setdefault(feed_id, Lock()):
        state = anthropic_status(feed_id)
        state["paused"] = paused
        if state["status"] != "rate_limited":
            state.update(status="paused" if paused else "pending", next_at=None, error="")
        return save_state(feed_id, state)


def retry_time(value):
    try:
        if value.isdecimal():
            return datetime.now(UTC) + timedelta(seconds=int(value))
        return parsedate_to_datetime(value).astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        return datetime.now(UTC) + timedelta(hours=1)


def refresh_anthropic(engine, feed_id):
    with _locks.setdefault(feed_id, Lock()):
        state = anthropic_status(feed_id)
        now = datetime.now(UTC)
        if state["paused"] or state["status"] == "restricted":
            return state
        if state["status"] == "rate_limited" and datetime.fromisoformat(state["next_at"]) > now:
            return state
        state.update(checked_at=now.isoformat(), status="failed", error="",
                     next_at=(now + timedelta(minutes=30)).isoformat())
        try:
            feed = engine.request("GET", f"/feeds/{feed_id}")
            if not is_anthropic_index(feed["feed_url"]):
                raise HTTPException(422)
            if not feed["disabled"]:
                engine.request("PUT", f"/feeds/{feed_id}", json={"disabled": True})
            discover(engine, feed_id, feed["feed_url"], state)
        except httpx.RequestError:
            state.update(error="Anthropic 目录网络请求失败")
        except HTTPException:
            state.update(error="Anthropic 引擎写入或查询失败")
        return save_state(feed_id, state)


def discover(engine, feed_id, index, state):
    headers = {"If-None-Match": state["etag"]} if state["etag"] else {}
    next_at = (datetime.now(UTC) + timedelta(hours=6)).isoformat()
    with httpx.stream("GET", index, headers=headers, timeout=15, follow_redirects=False, trust_env=False) as response:
        if response.status_code == 304 and headers:
            state.update(status="success", next_at=next_at)
            return
        if response.status_code != 200:
            state["error"] = f"Anthropic 目录 HTTP {response.status_code}"
            if response.status_code in (401, 403):
                state.update(status="restricted", next_at=None, paused=True)
            if response.status_code == 429:
                retry = retry_time(response.headers.get("Retry-After", ""))
                state.update(status="rate_limited", next_at=retry.isoformat())
            return
        page = bytearray()
        for chunk in response.iter_bytes():
            if len(page) + len(chunk) > 1024 * 1024:
                state["error"] = "Anthropic 目录超过 1 MiB"
                return
            page.extend(chunk)
    entries = articles(page.decode("utf-8", errors="replace"), index)
    if not entries:
        state["error"] = "Anthropic 目录为空或格式已变"
        return
    import_missing(engine, feed_id, entries)
    state.update(status="success", count=len(entries), etag=response.headers.get("etag", ""), next_at=next_at)


def import_missing(engine, feed_id, entries):
    # 引擎重复导入会重新设为未读。哈希游标避免清理后回灌，API 核对覆盖写入后断电的窗口。
    with closing(database()) as db:
        db.execute("CREATE TABLE IF NOT EXISTS anthropic_cursor "
                   "(feed_id INTEGER, digest TEXT, PRIMARY KEY(feed_id, digest))")
        known = {r[0] for r in db.execute(
            "SELECT digest FROM anthropic_cursor WHERE feed_id=?", (feed_id,)
        )}
        pending = {sha256(url.encode()).hexdigest(): entry for url, entry in entries.items()}
        if known.issuperset(pending):
            return
        existing = set(feed_urls(engine, feed_id))
        for digest, entry in reversed(pending.items()):
            if digest in known:
                continue
            if entry["url"] not in existing:
                engine.request("POST", f"/feeds/{feed_id}/entries/import", json=entry)
            with db:
                db.execute("INSERT OR IGNORE INTO anthropic_cursor VALUES (?,?)", (feed_id, digest))
