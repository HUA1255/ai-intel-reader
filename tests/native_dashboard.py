"""隔离的 Windows 采集服务与双端看板操作。"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import httpx

from native_engine import PASSWORD, ROOT, USER, client_ports, fixture_feed, stack

sys.path.insert(0, str(ROOT))
from server.filings import TWSE, monthly, sec
from server.industry import COMTRADE, save_news
from server.observations import Observation, save_observations

PORTS = client_ports(15526, 18226, 18126)


def sample():
    fact = {"start": "2025-01-01", "end": "2025-12-31", "form": "20-F", "fp": "FY",
            "filed": "2026-04-13", "fy": 2025, "accn": "0001234567-26-000001", "val": 7000000000001}
    amendment = dict(fact, val=7000000000002, form="20-F/A", filed="2026-04-15",
                     accn="0001234567-26-000002")
    report = {"cik": "1046179", "facts": {
        "ifrs-full": {"Revenue": {"units": {"TWD": [fact, amendment]}}},
    }}
    with (
        patch.dict(os.environ, AI_READER_SEC_USER_AGENT="Sample test@example.org"),
        patch("server.filings.fetch", return_value=httpx.Response(200, json=report).content),
    ):
        save_observations([
            monthly("twse", 2025, 12, None, "千元", TWSE, generated_on="2026-01-12"),
            Observation("comtrade", "台积电", "TSM", "0001046179", "trade_value", "2025-12",
                        "2025-12-01", "2025-12-31", "产业背景 · 美国自全球进口集成电路（HS 8542）",
                        "USD", "USD", "0", None, COMTRADE, {"scope": "industry"}),
            *sec(),
        ])
    save_news([("台积电", f"https://example.org/{n}", f"TSMC 历史样本 {n}",
                f"https://example.org/{n}", "Chinese", "2025-10-30T12:00:00+00:00")
               for n in range(50)])
    save_news([("台积电", "https://example.org/story", "TSMC 新闻样本",
                "https://example.org/story", "Chinese", "2025-12-30T12:00:00+00:00")])


def verify(binaries, folder):
    with patch.dict(os.environ, AI_READER_DB=str(folder / "reader.sqlite")):
        sample()
    with (
        fixture_feed() as url,
        stack(binaries, folder, ports=PORTS, allow_private=True) as api,
        httpx.Client(
            base_url=f"http://127.0.0.1:{PORTS[1]}/v1/", auth=(USER, PASSWORD), trust_env=False,
        ) as engine,
    ):
        engine.post("feeds", json={"feed_url": url}).raise_for_status()
        api.post("me/topics", json={"name": "存储", "keywords": ["HBM"]}).raise_for_status()
        subprocess.run(["node", "tests/client/reader.mjs", "--dashboard"], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        verify(args.bin_dir.resolve(), Path(directory))
