"""Windows 前台模式回归。仅使用临时目录、虚构凭据和回环地址。"""

import argparse
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
PORTS = (35414, 38014, 38114)
API = f"http://127.0.0.1:{PORTS[-1]}"


def launch(binaries, folder, token):
    stop = folder / "stop"
    stop.unlink(missing_ok=True)
    environment = {key: os.environ[key] for key in ("SystemRoot", "PATH", "TEMP", "TMP", "ComSpec")}
    if token:
        environment["AI_READER_TOKEN"] = token
    command = [
        sys.executable, "-X", "utf8", "scripts/windows/start-reader.py", "--dev",
        "--bin-dir", binaries, "--home", folder, "--ports", *map(str, PORTS), "--stop-file", stop,
    ]
    if token:
        sample = folder / "invalid.opml"
        sample.write_text('<opml><body><outline xmlUrl="file:///blocked"/></body></opml>')
        command.extend(["--opml", sample])
    proc = subprocess.Popen(command, cwd=ROOT, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        with httpx.Client(base_url=API, trust_env=False, timeout=3) as client:
            deadline = time.monotonic() + 60
            while proc.poll() is None and time.monotonic() < deadline:
                try:
                    if client.get("/health").is_success:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.2)
            else:
                raise AssertionError("前台服务未就绪")
            assert client.get("/api/v1/items").status_code == 401
            if token:
                client.headers["Authorization"] = "Bearer " + token
                assert client.get("/api/v1/sources").raise_for_status().json() == {"sources": []}
            assert (folder / "data/reader.sqlite").exists()
            if token:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if "import #1" in (folder / "logs/reader.log").read_text(encoding="utf-8"):
                        break
                    time.sleep(0.1)
            control = subprocess.check_output(
                [binaries / "pgsql/bin/pg_controldata.exe", folder / "data/cluster"],
                env=environment | {"LC_ALL": "C"},
            )
            return next(line for line in control.splitlines() if line.startswith(b"Database system identifier"))
    finally:
        stop.touch()
        output = proc.communicate(timeout=90)[0].decode("utf-8")
        if token:
            assert token not in output
            for log in (folder / "logs").glob("*.log*"):
                assert token not in log.read_text(encoding="utf-8")
        assert "开发阅读令牌" not in output
        assert proc.returncode == 0, output
        if token:
            assert "failed=1 fetch_failed=0" in output, output
        assert "forced termination" not in (folder / "logs/reader.log").read_text(encoding="utf-8")
        for port in PORTS:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bin-dir", type=Path, default=ROOT / "data")
    binaries = parser.parse_args().bin_dir.resolve()
    with tempfile.TemporaryDirectory(prefix="reader test ") as tmp:
        home = Path(tmp)
        (home / "logs").mkdir()
        (home / "logs/reader.log").write_bytes(b"x" * 1024 * 1024)
        first = launch(binaries, home, None)
        assert (home / "logs/reader.log.1").exists()
        assert first and first == launch(binaries, home, secrets.token_urlsafe(32))
    print("PASS: foreground, auth, isolation, restart, clean shutdown")
