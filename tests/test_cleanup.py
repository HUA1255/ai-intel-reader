"""用公开 API 产生扩展数据并核对引擎清理后的行为。"""

import asyncio
import json
import os
import tempfile
import unittest
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

import httpx

from server.app import create_app


class CleanupTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
            "AI_READER_TOKEN": "reader", "AI_READER_DB": str(Path(folder) / "reader.sqlite"),
            "MINIFLUX_URL": "http://127.0.0.1:1", "MINIFLUX_USERNAME": "reader",
            "MINIFLUX_PASSWORD": "test-only",
        }, clear=True))
        self.entries = {i: {
            "id": i, "feed_id": 1, "feed": {"feed_url": "https://openai.com/news/rss.xml"},
            "url": f"https://openai.com/index/story-{i}", "title": f"Story {i}", "author": "Author",
            "content": "<p>Summary</p>", "status": "read", "starred": False, "tags": ["Research"],
            "created_at": "2026-12-01T12:00:00Z", "published_at": "2026-12-01T12:00:00Z",
        } for i in (1, 2)}
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.engine))
        self.enterContext(patch("httpx.stream", lambda *args, **kwargs: nullcontext(self.page)))
        self.api = self.client()
        self.addAsyncCleanup(self.api.aclose)

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/",
            headers={"Authorization": "Bearer reader"},
        )

    def engine(self, request):
        path = request.url.path
        if path == "/v1/entries":
            return httpx.Response(200, json={"total": 2, "entries": getattr(self, "page_entries", [])})
        if path.startswith("/v1/feeds"):
            feed = self.entries[2]["feed"] | {"id": 1}
            return httpx.Response(200, json=[feed] if path == "/v1/feeds" else feed)
        entry = self.entries[int(path.rsplit("/", 1)[-1])]
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, httpx.Response):
            return entry
        return httpx.Response(200, json=entry)

    async def test_only_confirmed_deletions_remove_article_records_and_keep_definitions(self):
        self.assertEqual((await self.api.post("me/sync", headers={"Authorization": ""})).status_code, 401)
        self.page = httpx.Response(200, json=[{
            "公司代號": "2330", "公司名稱": "台積電", "出表日期": "1150112",
            "資料年月": "11412", "營業收入-當月營收": "12",
        }])
        with patch.dict(os.environ, AI_READER_FILINGS="twse"):
            app = create_app()
            async with app.router.lifespan_context(app):
                for _ in range(60):
                    metrics = (await self.api.get("observations")).raise_for_status().json()["items"]
                    if metrics:
                        break
                    await asyncio.sleep(0.025)
                self.assertEqual(metrics[0]["value"], "12")
        settings = {"theme": "dark", "interests": ["GPU"]}
        (await self.api.patch("me/settings", json=settings)).raise_for_status()
        (await self.api.post("me/topics", json={"name": "GPU"})).raise_for_status()
        for i in (1, 2):
            (await self.api.patch(f"me/items/{i}", json={"later": True, "position": 21})).raise_for_status()
            (await self.api.patch(f"me/feedback/{i}", json={"rating": "more"})).raise_for_status()
            (await self.api.patch(f"me/topics/1/items/{i}", json={"included": True})).raise_for_status()
            self.page = httpx.Response(200, text="<article>Unique revision</article>")
            (await self.api.post(f"items/{i}/fetch-content")).raise_for_status()
            self.page = httpx.Response(403)
            self.assertEqual((await self.api.post(f"items/{i}/fetch-content")).status_code, 403)

        saved = self.entries[1]
        self.entries[1] = httpx.Response(404, json={"error_message": "resource not found"})
        for expected in (["1"], []):
            sync = (await self.api.post("me/sync")).raise_for_status().json()
            self.assertEqual(sync["removed"], expected)

        # 模拟从备份恢复相同 ID，确认扩展记录确实清空，不能只借助引擎 404 遮住。
        self.entries[1] = saved
        self.assertEqual((await self.api.get("me")).json()["settings"], settings)
        self.assertEqual((await self.api.get("observations")).json()["items"], metrics)
        for i in (1, 2):
            item = (await self.api.get(f"items/{i}")).raise_for_status().json()
            self.assertEqual(item["later"], i == 2)
            self.assertEqual(item["position"], 21 if i == 2 else 0)
            self.assertEqual(bool(item.get("content_error")), i == 2)
            history = (await self.api.get(f"items/{i}/revisions")).json()["revisions"]
            self.assertEqual(len(history), i - 1)
            topics = (await self.api.get(f"me/topics?entry_id={i}")).json()
            self.assertEqual(topics["rating"], "more" if i == 2 else "neutral")
            self.assertEqual(topics["topics"][0]["included"], i == 2)

    async def test_read_batch_rejects_missing_second_entry_before_any_write(self):
        self.entries[2]["status"] = "removed"
        writes = []

        def record(request):
            if request.method == "PUT":
                writes.append(json.loads(request.content))
                return httpx.Response(204)
            return self.engine(request)

        with patch.object(httpx.HTTPTransport, "handle_request", side_effect=record):
            payload = {"entry_ids": ["1", "2"], "read": False}
            failed = await self.api.post("me/reads", json=payload)
            self.assertEqual(failed.status_code, 409)
            self.assertEqual(writes, [])
            self.entries[2]["status"] = "read"
            self.assertEqual((await self.api.post("me/reads", json=payload)).status_code, 204)
            self.assertEqual(writes, [{"entry_ids": [1, 2], "status": "unread"}])

    async def test_sync_updates_only_requested_snapshots(self):
        self.entries[1]["starred"] = True
        self.page_entries = [self.entries[1], self.entries[2]]
        response = await self.api.post("me/sync", json={"entry_ids": ["1"], "include_states": True})
        self.assertEqual(response.raise_for_status().json(), {
            "removed": [], "states": [{"id": "1", "read": True, "starred": True}],
        })

    async def test_offline_copy_and_removed_marker(self):
        self.entries[1]["status"] = "removed"
        self.page_entries = [self.entries[2], self.entries[1]]
        items = (await self.api.get("items")).raise_for_status().json()["items"]
        self.assertEqual([item["id"] for item in items], ["2"])
        response = await self.api.post("me/sync", json={"entry_ids": ["1", "2"]})
        self.assertEqual(response.raise_for_status().json(), {"removed": ["1"]})
        self.assertEqual((await self.api.get("items/1")).status_code, 404)
        for path, payload in (("items/1", {"read": True}), ("feedback/1", {"rating": "more"})):
            self.assertEqual((await self.api.patch("me/" + path, json=payload)).status_code, 404)
        for invalid in ("-1", "3/4", "0", "9223372036854775808", True, "1.0"):
            self.assertEqual((await self.api.post("me/sync", json={"entry_ids": [invalid]})).status_code, 422)

    async def test_late_model_cannot_write_into_a_new_reservation_after_cleanup(self):
        self.entries[1]["feed"]["feed_url"] = "https://example.org/rss"
        self.entries[1]["url"] = "https://example.org/post"
        started, release = Event(), Event()

        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                result = "fresh"
                if "relevance" in payload["messages"][0]["content"]:
                    result = json.dumps({"summary": "Summary", "tags": ["topic"], "relevance": 75})
                if "Translate only" in payload["messages"][0]["content"] and not started.is_set():
                    started.set()
                    release.wait(10)
                    result = "stale"
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{
                    "message": {"role": "assistant", "content": result}, "finish_reason": "stop"
                }]}).encode())

        model = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Model))
        Thread(target=model.serve_forever, daemon=True).start()
        self.addCleanup(model.shutdown)
        self.enterContext(patch("server.ai.GO_ENDPOINT", f"http://127.0.0.1:{model.server_port}/"))
        os.environ.update(AI_READER_GO_KEY="fake-key", AI_READER_GO_MODEL="test-model")
        async with self.client() as api:
            async def generate(task):
                return await api.post("items/1/ai", json={"task": task})

            self.assertFalse((await generate("translate")).json()["cached"])
            self.assertFalse((await generate("summary")).json()["cached"])
            self.assertTrue((await generate("summary")).json()["cached"])
            pending = asyncio.create_task(generate("title"))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 5))
                self.entries[1]["status"] = "removed"
                for ids in (["1"], []):
                    self.assertEqual((await api.post("me/sync")).json()["removed"], ids)
                self.entries[1]["status"] = "read"
                self.assertFalse((await generate("translate")).json()["cached"])
                self.assertFalse((await generate("summary")).json()["cached"])
                self.assertEqual((await generate("title")).json()["result"], "fresh")
            finally:
                release.set()
            result = await pending
            self.assertEqual((await generate("title")).json()["result"], "fresh")
            self.assertEqual(result.status_code, 404)

    async def test_uncertain_responses_and_pagination_misses_retain_data(self):
        (await self.api.patch("me/items/1", json={"position": 15})).raise_for_status()
        saved = self.entries[1]
        saved["feed"]["disabled"] = True
        self.assertEqual((await self.api.get("items")).json()["items"], [])
        self.assertEqual((await self.api.post("me/sync")).json()["removed"], [])
        for failure in (
            httpx.Response(401), httpx.Response(403), httpx.Response(503),
            httpx.Response(404, text="reverse proxy not found"), httpx.Response(200, text="not JSON"),
            httpx.ReadTimeout("timeout"), httpx.ConnectError("offline"), {"id": 2, "status": "removed"},
            {"id": True, "status": "removed"},
        ):
            self.entries[1] = failure
            self.assertFalse((await self.api.post("me/sync")).is_success)
            self.entries[1] = saved
            self.assertEqual((await self.api.get("items/1")).json()["position"], 15)

    async def test_article_download_failure_after_removal_cannot_recreate_retry_record(self):
        def interrupted(*args, **kwargs):
            self.entries[1]["status"] = "removed"
            raise httpx.ReadTimeout("timeout")

        with patch("httpx.stream", interrupted):
            response = await self.api.post("items/1/fetch-content")
        self.assertEqual(response.status_code, 404)
        self.entries[1]["status"] = "read"
        self.assertFalse((await self.api.get("items/1")).json().get("content_error"))
