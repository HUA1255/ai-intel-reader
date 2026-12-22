"""从 Miniflux 提供的订阅和原文链接提取软件标识，不改引擎 ID 或阅读状态。"""

import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

RELEASES = {
    "https://github.com/vllm-project/vllm/releases.atom": "vllm-project/vllm",
    "https://github.com/pytorch/pytorch/releases.atom": "pytorch/pytorch",
}
ARXIV = "https://rss.arxiv.org/rss/cs.AI"
MODELS = "https://cdn.jsdelivr.net/gh/hanishrao/trending-collection@main/api/huggingface/daily/models.xml"
TRENDING = "https://mshibanami.github.io/GitHubTrendingRSS/daily/all.xml"
HN = "https://news.ycombinator.com/rss"
BLOG = "https://huggingface.co/blog/feed.xml"
PAPER = re.compile(r"/(?:abs|pdf)/(\d{4}\.\d{4,5}|[\w.-]+/\d{7})(v[1-9]\d*)?(?:\.pdf)?$")


def paper(url, content):
    match = PAPER.fullmatch(url.path)
    if url.netloc != "arxiv.org" or not match:
        return None
    number, version = match.groups()
    # 官方 RSS 链接可能省略版本，公告开头仍可给出版本或 replace。
    heading = content[:256]
    if not version:
        explicit = re.search(rf"arXiv:{re.escape(number)}(v[1-9]\d*)\b", heading)
        version = explicit[1] if explicit else None
    revised = (version and version != "v1") or "Announce Type: replace" in heading
    label = "论文修订" if revised else "论文"
    return f"{label} {number}{version or ''}", {
        "channel": "discovery", "kind": "paper", "key": f"arxiv:{number}",
        "version": version, "revised": bool(revised),
    }


def canonical_link(url):
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    return url._replace(query=urlencode(query), fragment="")


def release(project, url):
    prefix = f"/{project}/releases/tag/"
    if url.netloc != "github.com" or not url.path.startswith(prefix):
        return None
    version = unquote(url.path[len(prefix):])
    if not version or not version.isprintable():
        return None
    return f"版本 {version}", {
        "channel": "fixed", "kind": "release", "project": project,
        "version": version, "key": f"github:{project}@{version}",
    }


def discovery_key(url):
    canonical = canonical_link(url)
    if canonical.query:
        return canonical.geturl()
    if paper_info := paper(url, ""):
        return paper_info[1]["key"]
    for project in RELEASES.values():
        if release_info := release(project, url):
            return release_info[1]["key"]
    if re.fullmatch(r"/[\w.-]+/[\w.-]+/?", url.path):
        project = url.path.strip("/")
        if url.netloc == "github.com":
            return "github:" + project.lower()
        if url.netloc == "huggingface.co" and project.split("/")[0] not in {
            "blog", "spaces", "datasets", "papers", "collections", "docs",
        }:
            return "huggingface:" + project
    return canonical.geturl()


def software_info(entry):
    feed = (entry.get("feed") or {}).get("feed_url")
    if feed not in RELEASES and feed not in (ARXIV, MODELS, TRENDING, HN, BLOG):
        return None
    try:
        url = urlsplit(entry["url"])
    except ValueError:
        return None
    if url.scheme not in {"http", "https"}:
        return None
    if feed == ARXIV:
        return paper(url, entry["content"])
    if feed in RELEASES:
        return release(RELEASES[feed], url)
    if feed == BLOG:
        return "博客", {"channel": "fixed", "kind": "blog", "key": canonical_link(url).geturl()}
    label, kind = {
        MODELS: ("热门模型", "model"), TRENDING: ("热门项目", "project"),
        HN: ("社区", "community"),
    }[feed]
    return label, {"channel": "discovery", "kind": kind, "key": discovery_key(url)}


def software_key(entry):
    result = software_info(entry)
    return result[1]["key"] if result else None


def describe_software(entry, fields, *, detail):
    result = software_info(entry)
    if not result:
        return
    label, software = result
    fields["software"] = software
    fields["original_title"] = entry["title"]
    if software["kind"] == "release" and software["version"] == entry["title"]:
        label = "版本"
    fields["title"] = f"【{label}】{entry['title']}"
    if software["channel"] == "discovery":
        fields.update(content_status="pending", published_at=None)
        if detail:
            fields["summary"] = entry["content"]
