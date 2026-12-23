"""Exercise the shipped service with a temporary, empty profile."""
import http.client
import json
import os
import secrets
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def run(executable, home, keys, first):
    proc = subprocess.Popen([executable], cwd=home, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            env=os.environ | {"READER_TEST_INIT": "1"})
    try:
        token = secrets.token_hex(32)
        proc.stdin.write(json.dumps(dict(keys, token=token)).encode() + b"\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        assert line.strip().isdigit(), "no ready port"
        port = int(line)

        def call(method, route, payload=None, authenticated=True):
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                headers = {"Content-Type": "application/json"}
                if authenticated:
                    headers["Authorization"] = "Bearer " + token
                client.request(method, "/api/v1/" + route, json.dumps(payload) if payload else None, headers)
                result = client.getresponse()
                assert result.status == (200 if authenticated else 401), (route, result.status)
                return json.load(result)

        call("GET", "me", authenticated=False)
        me = call("GET", "me")
        assert me["handle"] == "reader"
        call("GET", "sources")
        if first:
            call("PATCH", "me/settings", {"theme": "dark"})
            call("PUT", "ai/settings", {"model": "glm-5.3-flash", "daily_limit": 42,
                                        "key": "sample-only", "enabled": False})
        else:
            assert me["settings"]["theme"] == "dark"
            assert call("GET", "ai/settings")["key_source"] == "local"
    finally:
        proc.stdin.close()
        assert proc.wait(timeout=40) == 0
    assert not (Path(home) / "cluster/postmaster.pid").exists()


if __name__ == "__main__":
    keys = {name: secrets.token_hex(32) for name in ("admin", "database", "engine", "settings")}
    with tempfile.TemporaryDirectory(prefix="reader test ", dir=Path("dist").resolve()) as home:
        for first in (True, False):
            run(str(Path(sys.argv[1]).resolve()), home, keys, first)
    print("Local API, authentication, collector, persistence and shutdown PASS")
