"""显式 --online 后从官方订阅打开文章，双端各补齐一篇。"""

import argparse
import socket
import subprocess
import tempfile
from pathlib import Path

from native_engine import ROOT, client_ports, stack
from native_openai import RSS, report

PORTS = client_ports(35707, 38708, 38707)


def verify(api):
    opml = f'<opml><body><outline text="OpenAI" xmlUrl="{RSS}"/></body></opml>'
    response = api.post("import", content=opml, headers={"Content-Type": "application/xml"}, timeout=90)
    result = response.raise_for_status().json()
    assert result["added"] and not result["fetch_failed"], result
    count = 0
    params = {"publisher": "openai", "limit": 100}
    while True:
        page = api.get("items", params=params).raise_for_status().json()
        count += len(page["items"])
        if not page["next_cursor"]:
            break
        params["cursor"] = page["next_cursor"]
    report(RSS, "import API", response.status_code, count)
    subprocess.run(["node", "tests/client/reader.mjs", "--recovery"], cwd=ROOT, check=True)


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
