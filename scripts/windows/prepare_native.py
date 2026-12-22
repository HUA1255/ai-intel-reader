"""仅为隔离测试准备 Windows x64 依赖，不修改系统配置。"""

import hashlib
import os
import subprocess
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


def extract(url, name, sha256, *members):
    archive = DATA / name
    if not archive.exists():
        partial = DATA / (name + ".part")
        subprocess.run(
            [
                "curl.exe",
                "--fail",
                "--location",
                "--retry",
                "3",
                "--continue-at",
                "-",
                "--output",
                partial,
                url,
            ],
            check=True,
        )
    else:
        partial = archive
    with partial.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha256:
            raise ValueError(f"SHA-256 不符，请检查并移走此文件后重试 {partial}")
    if partial != archive:
        partial.rename(archive)
    subprocess.run(["tar.exe", "-xf", archive, "-C", DATA, *members], check=True)


def main():
    DATA.mkdir(exist_ok=True)
    extract(
        "https://get.enterprisedb.com/postgresql/postgresql-17.9-1-windows-x64-binaries.zip",
        "pg-bin.zip",
        "e4b31879202d87894375eee6cfc88adf5afbb030687a3674361d78e427357f24",
        "pgsql/bin",
        "pgsql/lib",
        "pgsql/share",
    )
    extract(
        "https://dl.google.com/go/go1.27.5.windows-amd64.zip",
        "go.zip",
        "d32fac0b088b92c35df5c230fd5e8a71f3b68c5196c5c53dd349cbcb989e1847",
    )
    extract(
        "https://proxy.golang.org/miniflux.app/v2/@v/v2.3.6.zip",
        "src.zip",
        "f7d161177ee477648aa5c22cc3ec309069e935304d90b2cab883f28334bc8134",
    )
    subprocess.run(
        [
            DATA / "go/bin/go.exe",
            "build",
            "-buildvcs=false",
            "-ldflags",
            "-s -w -X miniflux.app/v2/internal/version.Version=2.3.6",
            "-o",
            DATA / "miniflux.exe",
            ".",
        ],
        env=os.environ
        | {
            "GOENV": "off",
            "CGO_ENABLED": "0",
            "GOCACHE": str(DATA / "gocache"),
            "GOPATH": str(DATA / "gopath"),
            "GOPROXY": "https://proxy.golang.org",
        },
        cwd=DATA / "miniflux.app/v2@v2.3.6",
        check=True,
    )
    subprocess.run([DATA / "pgsql/bin/postgres.exe", "--version"], check=True)
    subprocess.run([DATA / "miniflux.exe", "-version"], check=True)


if __name__ == "__main__":
    main()
