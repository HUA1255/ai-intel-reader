"""阅读列表按发现时间排序，首发时间用于筛选和展示。"""

import json
from contextlib import closing
from datetime import datetime, timezone as tz
from hashlib import sha256
from heapq import merge
from html import unescape
from itertools import islice, takewhile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import nh3
from fastapi import HTTPException

from .hardware import hardware_key
from .miniflux import item_fields
from .opml import public_url
from .publishers import identify, publisher_queries
from .software import canonical_link, software_key
from .storage import database
from .topics import selection, topic_filter


def discovered(entry):
    return datetime.fromisoformat(entry["created_at"]), entry["id"]


def reader_zone(timezone):
    try:
        return ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "无效的读者时区") from None


def public_origin(entry):
    origin = (entry.get("feed") or {}).get("feed_url")
    return origin if origin and public_url(origin) else None


def event_key(entry):
    if known := hardware_key(entry) or software_key(entry):
        return known
    try:
        url = urlsplit(entry["url"])
        if url.scheme in {"http", "https"} and url.hostname:
            return canonical_link(url).geturl()
    except ValueError:
        pass
    return entry["id"]


def first_party(entry):
    return bool(identify(entry) or (item_fields(entry).get("software") or {}).get("channel") == "fixed")


def featured(entries, timezone, limit, articles):
    zone = reader_zone(timezone)
    today = datetime.now(zone).date()
    terms, manual, feedback = selection(articles.preferences)
    candidates = []
    ungrouped = set()
    for entry in entries:
        day = discovered(entry)[0].astimezone(zone).date()
        if day < today:
            break
        if day == today:
            key = event_key(entry)
            candidates.append((key, entry))
            if entry["id"] in feedback and feedback[entry["id"]]["separate"]:
                ungrouped.add(key)

    # 解除的是整组；保留各自的发现顺序与原有 ID。
    groups = {}
    for key, entry in candidates:
        groups.setdefault(entry["id"] if key in ungrouped else key, []).append(entry)

    matched = set()
    if terms:
        rows = ((e, 0) for _, e in candidates)
        matched = {e["id"] for e, _ in topic_rows(rows, articles, terms, manual)}
    ranked = []
    for group in groups.values():
        ratings = {feedback[e["id"]]["rating"] for e in group if e["id"] in feedback}
        if "less" in ratings:
            continue
        saved = any(e["id"] in manual for e in group)
        if terms and not (saved or "more" in ratings or any(e["id"] in matched for e in group)):
            continue
        # 同一排序等级沿用事件首次出现在倒序流中的位置，优先打开一手原文。
        primary = max(group, key=first_party)
        rank = ("more" not in ratings, not saved, not first_party(primary))
        ranked.append((rank, primary, group))
    selected = []
    alternatives = {}
    for _, primary, group in sorted(ranked, key=lambda row: row[0])[:min(limit, 10)]:
        if len(group) > 1:
            others = [e for e in group if e is not primary]
            alternatives[str(primary["id"])] = [
                {"id": str(e["id"]), "title": e["title"],
                 "url": e["url"] if public_url(e["url"]) else "",
                 "source": str(e["feed_id"]), "origin": public_origin(e)}
                for e in others
            ]
        selected.append(primary)
    return selected, alternatives


def read_cursor(cursor, scope):
    if cursor is None:
        return None, 0
    try:
        digest, stamp, number, offset = cursor.split("|")
        boundary = datetime.fromisoformat(stamp)
        if (digest == scope and boundary.tzinfo and number.isdecimal() and offset.isdecimal()
                and 0 < int(number) < 2**63 and int(offset) < 2**31):
            return (boundary, int(number)), int(offset)
    except ValueError:
        pass
    raise HTTPException(422, "无效的分页游标")


def encode_cursor(scope, entry, index):
    stamp, number = discovered(entry)
    return f"{scope}|{stamp.astimezone(tz.utc).isoformat()}|{number}|{index}"


def scan(fetch, params, boundary, offset):
    # Miniflux 2.3.6 的 before 是首发时间。按 created_at、id 倒序查，
    # 偏移量只用于定位，插入、删除或状态变化后以游标的两列重新校准。
    locating = True
    while True:
        page = fetch({**params, "offset": offset})
        if locating and offset and boundary and (not page or discovered(page[0]) < boundary):
            offset //= 2
            continue
        locating = False
        for index, entry in enumerate(page, offset):
            key = discovered(entry)
            if not boundary or key < boundary:
                yield entry, index
                boundary = key
        if len(page) < params["limit"]:
            return
        offset += len(page)


def searchable(rows, articles):
    while batch := list(islice(rows, 50)):
        official = [e for e, _ in batch if identify(e)]
        revised = {item["id"]: item["content"] for item in articles.items(official, detail=True)}
        for entry, offset in batch:
            body = revised.get(str(entry["id"])) or entry["content"]
            fields = item_fields(entry)
            text = " ".join([
                fields["title"], *(entry.get("tags") or []),
                *(fields.get("topics") or []), fields.get("vendor") or "",
                fields.get("publisher", ""), (entry.get("feed") or {}).get("title", ""),
                unescape(nh3.clean(body, tags=set())),
            ]).casefold()
            yield entry, offset, text


def public_searchable(rows, articles):
    # 个人搜索包含可编辑的订阅名和标签。外部查询只检索详情可见的字段。
    while batch := list(islice(rows, 50)):
        items = articles.public_items([e for e, _ in batch], detail=True)
        for (entry, offset), item in zip(batch, items):
            body = item.get("content") or item.get("summary") or ""
            text = " ".join([item["title"], item["author"], item.get("publisher", ""),
                             unescape(nh3.clean(body, tags=set()))])
            yield entry, offset, text.casefold()


def search_rows(rows, articles, q, topic, *, external):
    words = (q + " " + topic).casefold().split()
    search = public_searchable if external else searchable
    for entry, offset, text in search(rows, articles):
        if all(word in text for word in words):
            yield entry, offset


def topic_rows(rows, articles, keywords, manual):
    if not keywords:
        if manual:
            yield from (row for row in rows if row[0]["id"] in manual)
        return
    terms = [word.casefold() for word in keywords]
    for entry, offset, text in searchable(rows, articles):
        if entry["id"] in manual or any(term in text for term in terms):
            yield entry, offset


def timeline(engine, articles, *, source, publisher, section, state, view, timezone, limit, cursor,
             q, topic, since, until, topic_id=None, external=False, after=None, timeline_view=None):
    params = {"order": "created_at", "direction": "desc", "limit": max(50, limit + 2)}
    if source:
        params["feed_id"] = source
    if state in ("read", "unread"):
        params["status"] = state
    elif state == "starred":
        params["starred"] = True
    # 引擎无法索引补齐后的正文，中文短词在 Windows 实测也有漏召回。
    if not external and q and q.isascii():
        with closing(database()) as db:
            if not db.execute("SELECT 1 FROM article_revisions LIMIT 1").fetchone():
                params["search"] = q
    filters = [source, publisher, section, state, view, q, topic]
    if topic_id:
        keywords, manual = topic_filter(articles.preferences.user_id, topic_id)
        filters.extend([topic_id, keywords])
    if since or until or external:
        if since and until and since > until:
            raise HTTPException(422, "开始日期不得晚于结束日期")
        zone = reader_zone(timezone)
        filters.extend([str(since), str(until), timezone])
    if timeline_view is not None:
        views = articles.preferences.settings().get("subscription_views", {})
        filters.extend(["timeline", timeline_view, sorted(views.items())])
    if external:
        filters.append("external")
        checkpoint_scope = sha256(json.dumps(filters).encode()).hexdigest()[:24]
        lower, _ = read_cursor(after, checkpoint_scope)
        filters.append(after)
    scope = sha256(json.dumps(filters).encode()).hexdigest()[:24]
    boundary, offset = read_cursor(cursor, scope)

    def fetch(query):
        return engine.request("GET", "/entries", params=query)["entries"] or []

    def candidates(query):
        if state == "later":
            saved = sorted(articles.later.entries(fetch, query), key=discovered, reverse=True)
            return ((e, 0) for e in saved if not boundary or discovered(e) < boundary)
        return scan(fetch, query, boundary, offset)

    if publisher or section:
        streams = [candidates(q) for q in publisher_queries(engine, params, publisher, section)]
        rows = merge(*streams, key=lambda row: discovered(row[0]), reverse=True)
    else:
        rows = candidates(params)

    rows = (row for row in rows if row[0].get("status") != "removed")
    if timeline_view is not None:
        rows = ((e, offset) for e, offset in rows if views.get(str(e["feed_id"]), 0) == timeline_view)
    if external and lower:
        rows = takewhile(lambda row: discovered(row[0]) > lower, rows)
    if since or until:
        def within_dates(entry):
            published = item_fields(entry)["published_at"]
            if not published:
                return False
            day = datetime.fromisoformat(published).astimezone(zone).date()
            return (not since or day >= since) and (not until or day <= until)
        rows = (row for row in rows if within_dates(row[0]))
    if topic or (q and "search" not in params):
        rows = search_rows(rows, articles, "" if "search" in params else q, topic, external=external)

    if topic_id:
        rows = topic_rows(rows, articles, keywords, manual)

    next_cursor = None
    alternatives = {}
    if view == "featured":
        if cursor:
            raise HTTPException(422, "精选不支持分页")
        entries, alternatives = featured((e for e, _ in rows), timezone, limit, articles)
    else:
        page = list(islice(rows, limit + 1))
        entries = [e for e, _ in page[:limit]]
        if len(page) > limit:
            last, index = page[limit - 1]
            next_cursor = encode_cursor(scope, last, index)
    if external:
        result = {"items": articles.public_items(entries), "next_cursor": next_cursor}
        if not cursor:
            result["checkpoint"] = encode_cursor(checkpoint_scope, entries[0], 0) if entries else after
        return result
    items = articles.items(entries)
    for entry, item in zip(entries, items):
        if others := alternatives.get(item["id"]):
            item["alternatives"] = others
            if origin := public_origin(entry):
                item.setdefault("origins", [origin])
            origins = set(item.get("origins", []))
            item["origins"] = [*item.get("origins", []), *sorted(
                {o["origin"] for o in others if o["origin"]} - origins
            )]
    return {"items": items, "next_cursor": next_cursor}
