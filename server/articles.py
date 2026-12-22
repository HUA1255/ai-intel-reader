"""在 Miniflux 条目上补充官网正文，保留每一次内容修订。"""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Lock
from urllib.parse import urljoin, urlsplit

import httpx
import nh3
from bs4 import BeautifulSoup
from fastapi import Body, HTTPException, Path
from markdownify import markdownify

from .anthropic import anthropic_status, is_anthropic_index, retry_time
from .images import download_image, public_image
from .later import ReadLater
from .miniflux import item_fields
from .opml import public_url
from .preferences import ReaderPreferences
from .publishers import identify
from .storage import database


def safe_content(html):
    def check_url(tag, name, value):
        if name in {"src", "href", "cite", "poster"} and not public_url(value):
            return None
        return value

    return nh3.clean(
        html, url_schemes={"http", "https"}, attribute_filter=check_url,
        tags=nh3.ALLOWED_TAGS | {"video", "audio", "source"},
        attributes={**nh3.ALLOWED_ATTRIBUTES, "audio": {"src", "controls"},
                    "video": {"src", "poster", "controls"}, "source": {"src", "type"}},
    )


def article_images(entry, content):
    images = {}
    for attachment in entry.get("enclosures") or []:
        url = attachment.get("url")
        if ((attachment.get("mime_type") or "").startswith("image/")
                and isinstance(url, str) and public_url(url)):
            images[url] = None
    if "<img" in content.lower():
        for image in BeautifulSoup(content, "html.parser").select("img[src]"):
            if url := public_image(image):
                images[url] = None
    return list(images)


class ArticleError(Exception):
    def __init__(self, reason, code=502, retry=None):
        super().__init__(reason)
        self.code = code
        self.retry = retry


class ArticleStore:
    def __init__(self):
        self.preferences = ReaderPreferences(user_id=1)
        self.later = ReadLater(user_id=1)
        self.locks = {}
        with closing(database()) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS article_failures (
                    entry_id INTEGER PRIMARY KEY, host TEXT NOT NULL, code INTEGER NOT NULL,
                    reason TEXT NOT NULL, retry_at TEXT, attempts INTEGER NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS article_revisions (
                    entry_id INTEGER NOT NULL, revision INTEGER NOT NULL,
                    content_hash TEXT NOT NULL, content TEXT NOT NULL, markdown TEXT NOT NULL,
                    author TEXT NOT NULL, fetched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ')),
                    PRIMARY KEY (entry_id, revision)
                )
            """)

    def check_limit(self, host, entry_id):
        with closing(database()) as db:
            row = db.execute(
                "SELECT reason, code FROM article_failures WHERE "
                "(entry_id=? OR (host=? AND code=429)) AND (retry_at IS NULL OR retry_at>?)",
                (entry_id, host, datetime.now(UTC).isoformat()),
            ).fetchone()
            if row:
                raise HTTPException(row["code"], row["reason"])

    def fail(self, entry_id, host, error):
        code, reason, retry = error.code, str(error), error.retry
        with closing(database()) as db, db:
            previous = db.execute(
                "SELECT attempts FROM article_failures WHERE entry_id=?", (entry_id,)
            ).fetchone()
            attempts = previous["attempts"] + 1 if previous else 1
            if code != 403 and not retry:
                seconds = min(3600, 30 * 2 ** min(attempts - 1, 7))
                retry = datetime.now(UTC) + timedelta(seconds=seconds)
            db.execute("INSERT OR REPLACE INTO article_failures VALUES (?,?,?,?,?,?)",
                       (entry_id, host, code, reason, retry.isoformat() if retry else None, attempts))
        raise HTTPException(code, reason)

    def save(self, entry_id, content, author):
        digest = sha256(content.encode()).hexdigest()
        markdown = markdownify(content, heading_style="ATX")
        with closing(database()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM article_failures WHERE entry_id=?", (entry_id,))
            previous = db.execute(
                "SELECT revision, content_hash FROM article_revisions WHERE entry_id=? "
                "ORDER BY revision DESC LIMIT 1", (entry_id,),
            ).fetchone()
            if previous and previous["content_hash"] == digest:
                return
            revision = previous["revision"] + 1 if previous else 1
            db.execute(
                "INSERT INTO article_revisions "
                "(entry_id, revision, content_hash, content, markdown, author) VALUES (?, ?, ?, ?, ?, ?)",
                (entry_id, revision, digest, content, markdown, author),
            )

    def history(self, entry_id):
        with closing(database()) as db:
            return [dict(row) for row in db.execute(
                "SELECT revision, content, markdown, author, fetched_at FROM article_revisions "
                "WHERE entry_id=? ORDER BY revision", (entry_id,),
            )]

    def items(self, entries, *, detail=False):
        items = self.later.annotate(self._items(entries, detail=detail))
        self.preferences.annotate(items)
        return items

    def public_items(self, entries, *, detail=False):
        fields = {
            "id", "source", "title", "url", "author", "published_at", "discovered_at",
            "content_status", "content", "summary", "revision", "publisher", "sections",
        }
        return [{k: v for k, v in item.items() if k in fields}
                for item in self._items(entries, detail=detail)]

    def _items(self, entries, *, detail):
        items = [item_fields(e, detail=detail) for e in entries]
        for entry, item in zip(entries, items):
            if not public_url(item["url"]):
                item["url"] = ""
            if detail:
                for field in ("content", "summary"):
                    if item.get(field):
                        item[field] = safe_content(item[field])
            content = item.get("content") or item.get("summary") or ""
            if not detail and "<img" in entry["content"].lower():
                content = safe_content(entry["content"])
            item["images"] = article_images(entry, content)
        selected = {int(i["id"]): i for i in items if "publisher" in i}
        if not selected:
            return items
        columns = "entry_id, author, max(revision) AS revision"
        if detail:
            columns += ", content, markdown"
        else:
            columns += ", CASE WHEN instr(content, '<img') THEN content END AS content"
        placeholders = ",".join("?" for _ in selected)
        # SQLite 的单个 max 保证同组其他列取自对应行。列表只提取含图修订的媒体。
        with closing(database()) as db:
            for row in db.execute(
                f"SELECT {columns} FROM article_revisions WHERE entry_id IN ({placeholders}) "
                "GROUP BY entry_id", tuple(selected),
            ):
                item = selected[row["entry_id"]]
                item.update(revision=row["revision"], content_status="ready", author=row["author"])
                if row["content"]:
                    item["images"] = list(dict.fromkeys(item["images"] + article_images({}, row["content"])))
                if detail:
                    item.update(content=row["content"], markdown=row["markdown"])
            failures = {r["entry_id"]: r for r in db.execute(
                f"SELECT * FROM article_failures WHERE entry_id IN ({placeholders})", tuple(selected),
            )}
            limits = {r["host"]: r for r in db.execute(
                "SELECT * FROM article_failures WHERE code=429 AND retry_at>?",
                (datetime.now(UTC).isoformat(),),
            )}
            for entry_id, item in selected.items():
                failure = failures.get(entry_id)
                if limits and public_url(item["url"]):
                    limit = limits.get(urlsplit(item["url"]).netloc)
                    if limit and (not failure or (failure["retry_at"] and limit["retry_at"] > failure["retry_at"])):
                        failure = limit
                if failure:
                    item.update(content_error=failure["reason"], retry_at=failure["retry_at"])
                    if not item["revision"]:
                        item["content_status"] = "restricted" if failure["code"] == 403 else "failed"
        return items


def normalize_openai_code(document):
    # 官网页面用两列显示行号与源码。仅在整段匹配时合并，保留行内链接和缩进。
    for block in document.find_all("pre"):
        lines = []
        rows = [node for node in block.children if node.name or node.strip()]
        for number, row in enumerate(rows, 1):
            if row.name != "div":
                break
            cells = [node for node in row.children if node.name or node.strip()]
            if (len(cells) != 2 or cells[0].name != "span" or cells[1].name != "div"
                    or cells[0].get_text(strip=True) != str(number)):
                break
            lines.append(cells[1])
        else:
            if not lines:
                continue
            code = document.new_tag("code")
            for index, line in enumerate(lines):
                if index:
                    code.append("\n")
                code.extend(list(line.contents))
            block.clear()
            block.append(code)


def extract(entry, html):
    publisher = identify(entry)
    document = BeautifulSoup(html, "html.parser")
    author = entry["author"]
    if publisher.name == "openai":
        normalize_openai_code(document)
        # 官方页把变动频繁的推荐卡片放在 article 末尾。
        related = document.find("h2", string="Keep reading")
        if related:
            for node in list(related.next_siblings):
                node.extract()
            related.decompose()
        authors = document.find("h2", string=["Authors", "Author"])
        if authors and authors.next_sibling:
            author = authors.next_sibling.get_text(strip=True) or author
    text = document.get_text(strip=True)
    if not text or text == BeautifulSoup(entry["content"], "html.parser").get_text(strip=True):
        raise ArticleError("未提取到正文")
    return str(document).strip(), author


def resolve_link(base, value):
    try:
        target = urljoin(base, value)
    except ValueError:
        return None
    return target if public_url(target) else None


def read_page(url, redirects=3):
    with httpx.stream("GET", url, timeout=15, trust_env=False, follow_redirects=False) as response:
        status = response.status_code
        if response.has_redirect_location:
            target = resolve_link(url, response.headers["location"])
            if (not redirects or not target or urlsplit(target).scheme != "https"
                    or urlsplit(target).netloc != urlsplit(url).netloc):
                raise ArticleError("原文重定向受限")
            return read_page(target, redirects - 1)
        if status == 429:
            retry = retry_time(response.headers.get("Retry-After", ""))
            raise ArticleError("原文 HTTP 429", 429, retry)
        if status != 200:
            raise ArticleError(f"原文 HTTP {status}", 403 if status in (401, 403) else 502)
        page = bytearray()
        for chunk in response.iter_bytes():
            if len(page) + len(chunk) > 5 * 1024 * 1024:
                raise ArticleError("原文超过 5 MiB")
            page.extend(chunk)
        return page, url


def download(entry, publisher):
    # Miniflux fetch-content 不透传上游状态和 Retry-After，不能失败后再补发一次探测。
    try:
        page, url = read_page(entry["url"])
    except httpx.TimeoutException:
        raise ArticleError("原文获取超时", 504) from None
    except (httpx.RequestError, httpx.InvalidURL):
        raise ArticleError("原文网络请求失败") from None
    document = BeautifulSoup(page.decode("utf-8", errors="replace"), "html.parser")
    body = document.select_one(publisher.selector)
    if not body:
        raise ArticleError("未提取到正文")
    heading = body.find("h1")
    # OpenAI uses non-breaking hyphens on the web and ASCII hyphens in RSS.
    if heading and heading.get_text().replace("‑", "-").split() == entry["title"].replace("‑", "-").split():
        heading.decompose()
    for node in body.select("form, script, style, iframe, nav, button, .sr-only, [hidden]"):
        node.decompose()
    for node in body.select("a[href], img[src]"):
        key = "href" if node.name == "a" else "src"
        if target := resolve_link(url, node[key]):
            node[key] = target
        else:
            del node[key]
    return extract(entry, safe_content(body.decode_contents()))


def current_feed(engine, entry):
    # Miniflux 内嵌的 feed 可能缺少停用状态和认证信息。
    feed = engine.request("GET", f"/feeds/{entry['feed_id']}")
    if (not isinstance(feed, dict) or feed.get("id") != entry["feed_id"]
            or feed.get("feed_url") != entry["feed"]["feed_url"]):
        raise HTTPException(409, "订阅地址已变动，请刷新后重试")
    return feed


def fetch_article(engine, store, entry, *, feed=None):
    publisher = identify(entry)
    if not publisher or not public_url(entry["url"]):
        raise HTTPException(422, "该入口不支持原文补齐")
    url = urlsplit(entry["url"])
    if url.scheme != "https" or url.netloc not in publisher.hosts:
        raise HTTPException(422, "原文不属于已登记的厂商域名")
    if feed is None:
        feed = current_feed(engine, entry)
    paused = (anthropic_status(feed["id"])["paused"] if is_anthropic_index(feed["feed_url"])
              else feed.get("disabled"))
    if paused:
        raise HTTPException(409, "订阅已停用")
    with store.locks.setdefault(url.netloc, Lock()):
        store.check_limit(url.netloc, entry["id"])
        try:
            content, author = download(entry, publisher)
        except ArticleError as error:
            engine.entry(entry["id"])
            store.fail(entry["id"], url.netloc, error)
        current = engine.entry(entry["id"])
        if current["url"] != entry["url"]:
            raise HTTPException(409, "原文链接已变动，请刷新后重试")
        store.save(entry["id"], content, author)
    return store.items([current], detail=True)[0]


def register_articles(router, engine, store):
    @router.post("/items/{item_id}/fetch-content")
    def fetch_content(item_id: int = Path(gt=0, le=2**63 - 1)):
        return fetch_article(engine, store, engine.entry(item_id))

    @router.post("/items/{item_id}/image")
    def image(item_id: int = Path(gt=0, le=2**63 - 1), url: str = Body(max_length=8192)):
        item = store.items([engine.entry(item_id)])[0]
        if url in item["images"] and (data := download_image(url)):
            return data
        raise HTTPException(404, "图片不可用")

    @router.get("/items/{item_id}/revisions")
    def revisions(item_id: int = Path(gt=0, le=2**63 - 1)):
        engine.entry(item_id)
        return {"revisions": store.history(item_id)}
