"""显式 --online 后在隔离引擎核对 OpenAI 官方 RSS、栏目和三篇正文。"""

import argparse
import socket
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from native_engine import ROOT, stack

PORTS = (35435, 38085, 38005)
SECTIONS = {
    "engineering": "https://openai.com/news/engineering/",
    "research": "https://openai.com/research/index/",
    "news": "https://openai.com/news/",
}
RSS = "https://openai.com/news/rss.xml"


def report(*values):
    print(datetime.now(timezone.utc).isoformat(), *values, flush=True)


def verify(api):
    opml = f'<opml><body><outline text="OpenAI" xmlUrl="{RSS}"/></body></opml>'
    result = api.post("import", content=opml, headers={"Content-Type": "application/xml"},
                      timeout=90).raise_for_status().json()
    report(RSS, result)
    assert result["added"] and not result["fetch_failed"], result
    with httpx.Client(timeout=15, trust_env=False) as client:
        for section, url in SECTIONS.items():
            response = client.get(url)
            links = BeautifulSoup(response.text, "html.parser").select('main a[href^="/index/"]')
            report(url, response.status_code, len({a["href"] for a in links}))
            response.raise_for_status()
            params = {"publisher": "openai", "section": section, "limit": 100}
            page = api.get("items", params=params).raise_for_status().json()
            article = page["items"][0]
            count = len(page["items"])
            while page["next_cursor"]:
                params["cursor"] = page["next_cursor"]
                page = api.get("items", params=params).raise_for_status().json()
                count += len(page["items"])
            report(section, count, article["url"], article["published_at"], article["content_status"])
            assert article["content_status"] == "pending"
            assert article["url"].startswith("https://openai.com/index/")
            path = f"items/{article['id']}"
            api.patch("me/" + path, json={"starred": True}).raise_for_status()
            response = api.post(path + "/fetch-content", timeout=70)
            body = response.raise_for_status().json()
            report(section, response.status_code, body["content_status"], len(body["content"]))
            assert body["content_status"] == "ready" and body["revision"] == 1
            assert body["starred"] and body["id"] == article["id"] and body["published_at"]
            assert len(body["markdown"]) > 500 and "<script" not in body["content"]
            assert api.get(path).raise_for_status().json() == body


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true", required=True)
    args = parser.parse_args()
    for port in PORTS:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory:
        with stack(args.bin_dir.resolve(), Path(directory), ports=PORTS) as api:
            verify(api)
