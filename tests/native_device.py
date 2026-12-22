"""在独立 Windows 数据目录验收两端接续阅读，--online 另核对 OpenAI 官网。"""

import argparse
import socket
import subprocess
import tempfile
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from native_engine import BASE, ROOT, collect, fixture_feed, stack
from native_openai import RSS, report

ARTICLE = "https://openai.com/index/unrolling-the-codex-agent-loop"


def official(api):
    opml = f'<opml><body><outline text="OpenAI" xmlUrl="{RSS}"/></body></opml>'
    result = api.post("import", content=opml, headers={"Content-Type": "application/xml"},
                      timeout=90).raise_for_status().json()
    assert result["added"] and not result["fetch_failed"], result
    page = api.get("items", params={"q": "Unrolling the Codex agent loop"}, timeout=30).raise_for_status()
    item = next(row for row in page.json()["items"] if row["url"].rstrip("/") == ARTICLE)
    path = "items/" + item["id"]
    body = api.post(path + "/fetch-content", timeout=70).raise_for_status().json()
    response = httpx.get(ARTICLE + "/", trust_env=False, timeout=30).raise_for_status()
    original = BeautifulSoup(response.content, "html.parser")
    author = original.find("h2", string="Author").find_next_sibling().get_text(strip=True)
    assert body["author"] == author and author
    expected = [
        "\n".join(line.get_text() for line in block.select(":scope > div > div"))
        for block in original.select("article pre")
    ]
    blocks = BeautifulSoup(body["content"], "html.parser").select("pre")
    assert expected and all(expected) and len(blocks) == len(expected)
    for index, (block, text) in enumerate(zip(blocks, expected)):
        assert block.get_text() == text, f"代码块 {index + 1} 与原网页不符"
    report("PASS", body["url"], author, len(blocks), "code blocks")
    api.patch("me/" + path, json={"later": True}).raise_for_status()
    return item


def verify(binaries, folder, online):
    with stack(binaries, folder, allow_private=not online) as api:
        if online:
            item = official(api)
        else:
            with fixture_feed() as url:
                item = next(row for row in collect(api, url) if "HBM" in row["title"])
        path = "items/" + item["id"]
        assert api.get("ai").raise_for_status().json()["enabled"] is False
        args = ["node", "tests/client/reader.mjs", "--device", item["id"]]
        subprocess.run(args, cwd=ROOT, check=True)
        saved = api.get(path).raise_for_status().json()
        assert saved["read"] and saved["starred"] and saved["position"] == 150
        first = api.get("items?limit=1").raise_for_status().json()
        assert first["next_cursor"]
    with stack(binaries, folder) as api, httpx.Client(base_url=BASE + "/api/v1/", trust_env=False) as guest:
        assert api.get("ai").raise_for_status().json()["enabled"] is False
        assert guest.get("items").status_code == guest.get(path).status_code == 401
        params = {"limit": 1, "cursor": first["next_cursor"]}
        assert guest.get("items", params=params).status_code == 401
        second = api.get("items", params=params).raise_for_status().json()
        assert len(second["items"]) == 1 and first["items"][0]["id"] != second["items"][0]["id"]
        assert api.get(path).raise_for_status().json() == saved
        report("PASS restart, AI off, unauthorized requests, cursor continuity")
        subprocess.run([*args, "--resume", "--web-only"], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    for port in (15432, 18080, 18000):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as directory:
        verify(args.bin_dir.resolve(), Path(directory), args.online)
