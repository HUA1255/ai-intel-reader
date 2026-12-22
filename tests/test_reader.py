import os
import tempfile
import unittest
from unittest.mock import patch

import httpx

from server.app import create_app


class ReaderTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(
            os.environ,
            {
                **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
                "AI_READER_DB": os.path.join(directory, "reader.sqlite"),
                "AI_READER_TOKEN": "test-reader",
                "MINIFLUX_URL": "http://127.0.0.1:1",
                "MINIFLUX_USERNAME": "test",
                "MINIFLUX_PASSWORD": "test-only",
            },
            clear=True,
        ))
        app = create_app()
        self.api = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.api.aclose)

    async def test_only_health_is_public(self):
        self.assertEqual((await self.api.get("/health")).json(), {"status": "ok"})
        for path in ("/api/v1/items", "/api/v1/items/1", "/api/v1/sources"):
            self.assertEqual((await self.api.get(path)).status_code, 401)
            wrong = await self.api.get(path, headers={"Authorization": "Bearer invalid"})
            self.assertEqual(wrong.status_code, 401)
        update = await self.api.patch("/api/v1/me/items/1", json={"read": True})
        self.assertEqual(update.status_code, 401)

    async def test_topic_privacy_and_rejected_membership(self):
        path = "/api/v1/me/topics"
        payload = {"name": "硬件", "keywords": ["GPU"]}
        self.assertEqual((await self.api.get(path)).status_code, 401)
        self.assertEqual((await self.api.post(path, json=payload)).status_code, 401)
        self.api.headers["Authorization"] = "Bearer test-reader"
        self.assertEqual((await self.api.post(path, json={"name": "   "})).status_code, 422)
        topic = (await self.api.post(path, json=payload)).raise_for_status().json()
        self.assertEqual((await self.api.post(path, json=payload)).status_code, 409)
        entry = path + f"/{topic['id']}/items/1"
        self.assertEqual((await self.api.patch(entry, json={"included": True})).status_code, 503)
        result = (await self.api.get(path + "?entry_id=1")).raise_for_status().json()
        self.assertFalse(result["topics"][0]["included"])
        self.assertEqual((await self.api.get("/api/v1/items?topic_id=999")).status_code, 404)

    async def test_unavailable_engine_is_neither_empty_nor_missing(self):
        self.api.headers["Authorization"] = "Bearer test-reader"
        for path in ("/api/v1/items", "/api/v1/items/1"):
            response = await self.api.get(path)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("test-only", response.text)

    async def test_reader_identity_requires_local_session(self):
        self.assertEqual((await self.api.get("/api/v1/me")).status_code, 401)
        self.api.headers["Authorization"] = "Bearer test-reader"
        profile = (await self.api.get("/api/v1/me")).raise_for_status().json()
        self.assertEqual(profile["id"], "1")
        self.assertNotIn("test-reader", str(profile))

    async def test_preferences_merge_across_restarts(self):
        endpoint = "/api/v1/me/settings"
        self.assertEqual((await self.api.patch(endpoint, json={"theme": "dark"})).status_code, 401)
        headers = {"Authorization": "Bearer test-reader"}
        self.api.headers.update(headers)
        settings = {"theme": "dark", "templates": {"default": "translate"}}
        self.assertEqual((await self.api.patch(endpoint, json=settings)).json(), settings)
        update = {"view": "all", "timeline": "social-media", "subscription_views": {"1": 1},
                  "interests": ["AI 芯片"]}
        self.assertEqual((await self.api.patch(endpoint, json=update)).json(), settings | update)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                    base_url="http://test", headers=headers) as restarted:
            profile = (await restarted.get("/api/v1/me")).raise_for_status().json()
            self.assertEqual(profile["settings"], settings | update)
        for invalid in ({}, {"theme": "bad"}, {"id": "2"}, {"view": "../"},
                        {"timeline": "../"}, {"subscription_views": {"1": 6}}):
            self.assertEqual((await self.api.patch(endpoint, json=invalid)).status_code, 422)

    async def test_readonly_token_cannot_access_personal_routes_or_write(self):
        os.environ["AI_READER_READONLY_TOKEN"] = "test-query"
        headers = {"Authorization": "Bearer test-query"}
        self.assertEqual((await self.api.get("/api/v1/items", headers=headers)).status_code, 401)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://test/api/v1/", headers=headers
        ) as client:
            for path in ("items", "items/1"):
                self.assertEqual((await client.get(path)).status_code, 503)
            for path in ("observations", "company-news"):
                self.assertEqual((await client.get(path)).raise_for_status().json(),
                                 {"items": [], "next_cursor": None})
            for path in ("me", "me/topics", "ai", "sources", "runs", "export", "items/1/revisions"):
                self.assertEqual((await client.get(path)).status_code, 403, path)
            for path in ("sources", "sources/1/refresh", "items/1/ai", "items/1/fetch-content",
                         "observations/sec/refresh", "import", "me/sync"):
                self.assertEqual((await client.post(path, json={})).status_code, 403, path)
            self.assertEqual((await client.delete("sources/1")).status_code, 403)
            for path in ("me/settings", "me/items/1", "sources/1"):
                self.assertEqual((await client.patch(path, json={})).status_code, 403, path)
            for params in ("view=featured", "state=read", "state=starred", "state=later", "topic_id=1"):
                self.assertEqual((await client.get("items?" + params)).status_code, 403, params)
        os.environ["AI_READER_READONLY_TOKEN"] = "test-reader"
        with self.assertRaises(RuntimeError):
            create_app()
