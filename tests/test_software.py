import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from server.app import create_app


class SoftwareTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "AI_READER_TOKEN": "reader", "AI_READER_DB": str(Path(directory) / "db.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1", "MINIFLUX_USERNAME": "test",
            "MINIFLUX_PASSWORD": "test-only",
        }))
        self.entries = []
        self.enterContext(patch("httpx.request", self.engine))
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test",
            headers={"Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    def engine(self, method, url, **kwargs):
        path = httpx.URL(url).path
        if path == "/v1/entries":
            return httpx.Response(200, json={"entries": self.entries[::-1], "total": len(self.entries)})
        if path.startswith("/v1/entries/"):
            return httpx.Response(200, json=self.entries[int(path.split("/")[-1]) - 1])
        raise AssertionError(path)

    def add(self, origin, link, content=""):
        number = len(self.entries) + 1
        self.entries.append({
            "id": number, "feed_id": 1, "feed": {"feed_url": origin}, "author": "Example",
            "published_at": "2026-12-01T12:00:00Z", "created_at": "2026-12-02T12:00:00Z",
            "url": link, "title": "Sample", "content": content, "starred": False, "status": "unread",
        })

    async def items(self):
        return (await self.api.get("/api/v1/items")).raise_for_status().json()["items"]

    async def test_same_title_does_not_merge_tags_or_truncate_slashes(self):
        repo = "https://github.com/pytorch/pytorch/releases"
        for tag in ("v1.0", "viable%2Fstrict%2F42"):
            self.add(repo + ".atom", repo + "/tag/" + tag, "<p>Release notes</p>")
        current, previous = await self.items()
        self.assertEqual(current["software"], {
            "channel": "fixed", "kind": "release", "project": "pytorch/pytorch",
            "version": "viable/strict/42", "key": "github:pytorch/pytorch@viable/strict/42",
        })
        self.assertIn("viable/strict/42", current["title"])
        self.assertEqual(previous["software"]["key"], "github:pytorch/pytorch@v1.0")
        detail = (await self.api.get("/api/v1/items/2")).raise_for_status().json()
        self.assertEqual(detail["software"], current["software"])
        self.assertEqual(detail["content"], "<p>Release notes</p>")
        self.assertEqual(detail["original_title"], "Sample")

    async def test_paper_replacements_keep_id_and_never_turn_abstract_into_full_text(self):
        origin = "https://rss.arxiv.org/rss/cs.AI"
        for version in ("v1", "v2"):
            self.add(origin, "https://arxiv.org/abs/2612.00011" + version, "Abstract")
        second, first = await self.items()
        self.assertEqual(second["software"]["key"], first["software"]["key"])
        self.assertEqual(second["software"]["key"], "arxiv:2612.00011")
        self.assertEqual(second["software"]["version"], "v2")
        self.assertIn("修订", second["title"])
        self.assertEqual(second["content_status"], "pending")
        self.entries[1].update(url="https://arxiv.org/abs/2612.00011",
                               content="arXiv:2612.00011v3 Announce Type: replace <br> Abstract")
        detail = (await self.api.get("/api/v1/items/2")).raise_for_status().json()
        self.assertEqual(detail["software"]["version"], "v3")
        self.assertEqual(detail["software"]["key"], first["software"]["key"])
        self.assertIn("Abstract", detail["summary"])

    async def test_model_trends_and_community_links_distinguish_channels_and_share_identity(self):
        model = "https://huggingface.co/example/demo"
        community = "https://news.ycombinator.com/rss"
        self.add("https://cdn.jsdelivr.net/gh/hanishrao/trending-collection@main/api/huggingface/daily/models.xml",
                 model, "Downloads: 10")
        self.add(community, model + "?utm_source=test#about", "Comments")
        self.add("https://mshibanami.github.io/GitHubTrendingRSS/daily/all.xml",
                 "https://github.com/vllm-project/vllm", "Readme")
        self.add("https://huggingface.co/blog/feed.xml", "https://huggingface.co/blog/example")
        blog, trending, hn, model_row = await self.items()
        self.assertEqual(blog["software"]["channel"], "fixed")
        self.assertEqual(blog["software"]["kind"], "blog")
        self.assertEqual(trending["software"]["key"], "github:vllm-project/vllm")
        self.assertEqual(hn["software"]["kind"], "community")
        self.assertEqual(model_row["software"]["kind"], "model")
        self.assertEqual(model_row["software"]["key"], "huggingface:example/demo")
        self.assertEqual(hn["software"]["key"], model_row["software"]["key"])
        for row in (trending, hn, model_row):
            self.assertEqual(row["software"]["channel"], "discovery")
            self.assertEqual(row["content_status"], "pending")
            self.assertIsNone(row["published_at"])

    async def test_featured_shows_one_paper_and_both_releases_without_losing_origins(self):
        repo = "https://github.com/vllm-project/vllm/releases"
        for tag in ("v1", "v2"):
            self.add(repo + ".atom", repo + "/tag/" + tag)
        for suffix in ("v1", "v2"):
            self.add("https://rss.arxiv.org/rss/cs.AI", "https://arxiv.org/abs/2612.00011" + suffix)
        self.add("https://news.ycombinator.com/rss", repo + "/tag/v1?utm_source=hn")
        for entry in self.entries:
            entry["created_at"] = datetime.now(UTC).isoformat()
        featured = (await self.api.get("/api/v1/items?view=featured")).raise_for_status().json()["items"]
        self.assertEqual(len(featured), 3)
        self.assertEqual({row["software"]["key"] for row in featured}, {
            "github:vllm-project/vllm@v1", "github:vllm-project/vllm@v2", "arxiv:2612.00011",
        })
        release = next(item for item in featured if item["software"]["key"].endswith("@v1"))
        self.assertEqual(release["origins"], [repo + ".atom", "https://news.ycombinator.com/rss"])
        self.assertEqual(release["alternatives"][0]["url"], repo + "/tag/v1?utm_source=hn")
        self.assertEqual(len(await self.items()), 5)

    async def test_unversioned_replacement_and_distinct_query_links(self):
        self.add("https://rss.arxiv.org/rss/cs.AI", "https://arxiv.org/abs/2612.00011",
                 "arXiv:2612.00011 Announce Type: replace <br> Abstract")
        for tag in ("stable", "preview"):
            self.add("https://news.ycombinator.com/rss", f"https://github.com/example/demo?tag={tag}")
        preview, stable, paper = await self.items()
        self.assertTrue(paper["software"]["revised"])
        self.assertIsNone(paper["software"]["version"])
        self.assertNotEqual(stable["software"]["key"], preview["software"]["key"])
