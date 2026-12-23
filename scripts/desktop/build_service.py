"""Build the same native Reader backend on macOS and Windows, in a clean checkout."""
import base64
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

DIST = Path("dist").resolve()
TARGET = DIST / "service"
NOTICES = TARGET / "notices"
ARCH = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
SYSTEM = {"win32": "windows", "darwin": "darwin"}[sys.platform]
PG_HASHES = {
    "windows-x64": "BAbR0nRsyJZs/4wO7b5fyF3HsrhTevEo74zUr5nmFS+zX1s7MbrIOVSos0fGQoLNmpP1Ljj+Jik0B3JDz6xx9w==",
    "darwin-arm64": "9JObUQ/ocZG31vGTi6dRppA98Y5SaYFs2xfyEtioMTs2V79aO+kb5l2U7ElnVNcmKr+/uXLzsVkAiNEwD81BMw==",
    "darwin-x64": "zHseOdcPUfHkbUfvqSzsblUZYucSdPGUxDLOHUX4yGVpyD5r4UcWceQNaRd66URZYjhPGguL2FBRLLIQbT4C2g==",
}


def fetch(url, name, digest):
    dest = DIST / name
    if not dest.exists():
        with urlopen(url, timeout=120) as response, dest.open("wb") as stream:
            shutil.copyfileobj(response, stream)
    with dest.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256" if len(digest) == 32 else "sha512")
    if actual.digest() != digest:
        raise ValueError("Unexpected archive: " + name)
    return dest


def postgres():
    package = f"{SYSTEM}-{ARCH}"
    name = f"{package}-17.12.0-beta.19.tgz"
    archive = fetch(f"https://registry.npmjs.org/@embedded-postgres/{package}/-/{name}",
                    name, base64.b64decode(PG_HASHES[package]))
    with tarfile.open(archive) as source:
        source.extractall(DIST / "pg", filter="data")
    pg = DIST / "pg/package"
    if json.loads((pg / "native/pg-symlinks.json").read_text()):
        raise ValueError("Review new PostgreSQL symlinks")
    shutil.copytree(pg / "native", TARGET / "pgsql")
    shutil.copyfile(pg / "LICENSE.md", NOTICES / "embedded-postgres.md")
    shutil.copyfile(pg / "README.md", NOTICES / "embedded-postgres-credits.md")
    shutil.copyfile("client/third-party-licenses/PostgreSQL.txt", NOTICES / "PostgreSQL.txt")


def miniflux():
    archive = fetch("https://proxy.golang.org/miniflux.app/v2/@v/v2.3.6.zip", "src.zip",
                    bytes.fromhex("f7d161177ee477648aa5c22cc3ec309069e935304d90b2cab883f28334bc8134"))
    with zipfile.ZipFile(archive) as source:
        source.extractall(DIST)
    folder = DIST / "miniflux.app/v2@v2.3.6"
    exe = "miniflux.exe" if os.name == "nt" else "miniflux"
    env = os.environ | {"GOENV": "off", "CGO_ENABLED": "0", "GOWORK": "off"}
    subprocess.run(["go", "build", "-trimpath", "-buildvcs=false", "-mod=readonly", "-ldflags",
                    "-s -w -X miniflux.app/v2/internal/version.Version=2.3.6",
                    "-o", TARGET / exe, "."], cwd=folder, env=env, check=True)
    shutil.copyfile(folder / "LICENSE", NOTICES / "Miniflux.txt")
    modules = subprocess.check_output(["go", "list", "-deps", "-f",
        "{{if .Module}}{{.Module.Path}} {{.Module.Dir}}{{end}}", "."], cwd=folder, env=env, text=True)
    with (NOTICES / "Go.txt").open("w", encoding="utf8") as out:
        goroot = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
        out.write((goroot / "LICENSE").read_text(encoding="utf8"))
        for line in sorted(set(modules.splitlines())):
            if not line.strip():
                continue
            module, path = line.split(" ", 1)
            for file in sorted(Path(path).glob("LICENSE*")):
                if file.is_file():
                    out.write("\n\n" + module + "\n" + file.read_text(encoding="utf8", errors="replace"))


def freeze():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
                    "--name", "reader-api", "--distpath", TARGET, "--specpath", DIST,
                    "--workpath", DIST / "frozen", "--paths", ".", "--collect-data", "tzdata",
                    "--hidden-import", "uvicorn.logging", "--hidden-import", "uvicorn.loops.asyncio",
                    "--hidden-import", "uvicorn.protocols.http.h11_impl", "--hidden-import", "uvicorn.lifespan.on",
                    "--exclude-module", "pytest", "--exclude-module", "tkinter", "scripts/desktop/local_service.py"],
                   check=True)
    with (NOTICES / "Python.txt").open("w", encoding="utf8") as out:
        import sysconfig
        license_file = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
        if not license_file.exists():
            license_file = Path(sys.base_prefix) / "LICENSE.txt"
        if not license_file.exists():
            license_file = Path("client/third-party-licenses/Python.txt")
        out.write(license_file.read_text(encoding="utf8", errors="replace"))
        for package in importlib.metadata.distributions():
            out.write("\n\n" + package.name + " " + package.version + "\n")
            for file in package.files or []:
                if file.name.lower().startswith(("license", "copying", "notice")) and file.suffix != ".pyc":
                    out.write(Path(file.locate()).read_text(encoding="utf8", errors="replace"))


if __name__ == "__main__":
    NOTICES.mkdir(parents=True, exist_ok=True)
    postgres()
    miniflux()
    freeze()
