"""根据 Miniflux 返回的订阅地址及原始标签筛选厂商栏目。"""

from dataclasses import dataclass, field

from fastapi import HTTPException


@dataclass(frozen=True)
class Publisher:
    name: str
    hosts: tuple[str, ...]
    feeds: dict[str, str]
    tags: dict[str, str] = field(default_factory=dict)
    selector: str = "article"


OPENAI = Publisher(
    name="openai",
    hosts=("openai.com", "developers.openai.com"),
    feeds={
        "https://openai.com/news/rss.xml": "news",
        "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_openai_main.xml": "news",
    },
    tags={"engineering": "engineering", "research": "research"},
)
ANTHROPIC_INDEXES = {
    "https://www.anthropic.com/engineering": "engineering",
    "https://www.anthropic.com/research": "research",
    "https://www.anthropic.com/news": "news",
    "https://alignment.anthropic.com/": "alignment",
}
ANTHROPIC = Publisher(
    name="anthropic",
    hosts=("www.anthropic.com", "alignment.anthropic.com", "institute.anthropic.com"),
    selector="[data-article-body='true'], d-article, article",
    feeds={
        "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_engineering.xml": "engineering",
        "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_research.xml": "research",
        "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml": "news",
        **ANTHROPIC_INDEXES,
    },
)
DEVELOPER = "https://developer.nvidia.com/blog/feed/"
NETWORK = "https://blogs.cisco.com/networking/feed"
DATACENTER = "https://blogs.cisco.com/datacenter/feed"
HARDWARE = (
    Publisher("nvidia", ("developer.nvidia.com", "blogs.nvidia.com"), {
        DEVELOPER: "developer", "https://blogs.nvidia.com/feed/": "blog",
    }, selector=".entry-content"),
    Publisher("sk-hynix", ("news.skhynix.com",), {
        "https://news.skhynix.com/feed/": "newsroom",
        "https://news.skhynix.com/en/feed/": "newsroom",
    }, selector=".post-contents"),
    Publisher("amd", ("ir.amd.com",), {
        "https://ir.amd.com/news-events/press-releases/rss": "press",
    }, selector="article.full-news-article"),
    Publisher("intel", ("www.intc.com",), {
        "https://www.intc.com/news-events/press-releases/rss": "press",
    }, selector="article.full-news-article"),
    Publisher("cisco", ("blogs.cisco.com",), {
        NETWORK: "networking", DATACENTER: "datacenter",
    }, selector=".entry-content"),
    Publisher("dell", ("www.dell.com",), {"https://www.dell.com/en-us/blog/feed/": "blog"}),
)
PUBLISHERS = (OPENAI, ANTHROPIC, *HARDWARE)


def identify(entry):
    origin = (entry.get("feed") or {}).get("feed_url")
    return next((p for p in PUBLISHERS if origin in p.feeds), None)


def describe(entry, publisher):
    origin = entry["feed"]["feed_url"]
    sections = [publisher.feeds[origin]]
    tags = {t.casefold() for t in entry.get("tags") or []}
    for tag, section in publisher.tags.items():
        if tag in tags and section not in sections:
            sections.append(section)
    fields = {
        "publisher": publisher.name, "sections": sections, "origins": [origin],
        "revision": 0, "content_status": "pending",
    }
    # 引擎导入时会为缺少首发日期的链接填当前时间。补充入口用标签保留缺失语义。
    if "unknown-published" in tags:
        fields["published_at"] = None
    return fields


def feed_urls(engine, feed_id):
    """Miniflux 的条目列表不支持按 URL 查询。按稳定 ID 分页，可在命中时提前退出。"""
    params = {"feed_id": feed_id, "order": "id", "direction": "desc", "limit": 300}
    while True:
        entries = engine.request("GET", "/entries", params=params)["entries"] or []
        yield from (entry["url"] for entry in entries)
        if len(entries) < params["limit"]:
            return
        params["before_entry_id"] = entries[-1]["id"]


def with_origins(engine, item):
    """详情聚合相同原文的入口，保留当前订阅自己的已读和收藏状态。"""
    if item.get("publisher") != ANTHROPIC.name:
        return item
    for feed in engine.request("GET", "/feeds") or []:
        origin = feed["feed_url"]
        if origin not in ANTHROPIC.feeds or origin in item["origins"]:
            continue
        if item["url"] in feed_urls(engine, feed["id"]):
            item["origins"].append(origin)
            if ANTHROPIC.feeds[origin] not in item["sections"]:
                item["sections"].append(ANTHROPIC.feeds[origin])
    return item


def publisher_queries(engine, params, publisher, section):
    sources = [p for p in PUBLISHERS if not publisher or p.name == publisher]
    if not sources or (section and not any(
        section in p.feeds.values() or section in p.tags.values() for p in sources
    )):
        raise HTTPException(422, "无效的厂商或栏目")
    for feed in engine.request("GET", "/feeds") or []:
        if "feed_id" in params and feed["id"] != params["feed_id"]:
            continue
        for source in sources:
            fixed = source.feeds.get(feed["feed_url"])
            if not fixed:
                continue
            query = {**params, "feed_id": feed["id"]}
            if section and fixed != section:
                tag = next((t for t, name in source.tags.items() if name == section), None)
                if not tag:
                    continue
                query["tags"] = tag
            yield query
