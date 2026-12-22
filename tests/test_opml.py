import os
import tempfile
import unittest
from unittest.mock import patch

import httpx

from server.app import create_app


class OpmlTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(
            os.environ,
            {
                **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
                "AI_READER_DB": os.path.join(directory, "reader.sqlite"),
                "AI_READER_TOKEN": "reader",
                "MINIFLUX_URL": "http://127.0.0.1:1",
                "MINIFLUX_USERNAME": "test",
                "MINIFLUX_PASSWORD": "test-only",
            },
            clear=True,
        ))
        app = create_app()
        self.api = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test/api/v1/",
            headers={"Content-Type": "application/xml", "Authorization": "Bearer reader"},
        )
        self.addAsyncCleanup(self.api.aclose)

    async def test_invalid_documents_do_not_reach_engine(self):
        for bad in (b"<opml>", b"<opml/>", b"<html><body/></html>", b"<!DOCTYPE opml><opml><body/></opml>"):
            self.assertEqual((await self.api.post("import", content=bad)).status_code, 422)
        large = await self.api.post("import", content=b"x" * 1048577)
        self.assertEqual(large.status_code, 413)

    async def test_only_reader_can_migrate(self):
        del self.api.headers["Authorization"]
        self.assertEqual((await self.api.post("import", content=b"invalid")).status_code, 401)
        self.assertEqual((await self.api.get("export")).status_code, 401)
