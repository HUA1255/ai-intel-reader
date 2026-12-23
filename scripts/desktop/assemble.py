"""Stage only files built for distribution. Never copy a development profile."""
import re
import shutil
import sys
from pathlib import Path

APP = ("main.cjs", "application.cjs", "connection.cjs", "local.cjs", "preload.cjs",
       "connect.html", "connect.css", "connect.js", "package.json")
PRIVATE = re.compile(rb"tail[a-z0-9]{5,}\.ts\.net|"
                     rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{36}|"
                     rb"github_pat_[a-zA-Z0-9_]{55,}|\bsk-[a-zA-Z0-9_-]{32,}")


def sensitive(path):
    data = path.read_bytes()
    if PRIVATE.search(data):
        return True
    # Native libraries can contain their upstream toolchain's debug paths.
    # Check our own checkout and non-CI home in both path spellings.
    roots = [Path.cwd()]
    if Path.home().name.lower() not in ("runner", "runneradmin"):
        roots.append(Path.home())
    return any(prefix.encode(codec) in data for root in roots
               for prefix in {str(root), root.as_posix(), str(root).replace("\\", "\\\\")}
               for codec in ("utf8", "utf-16le"))


def verify(folder):
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        if (path.name.startswith(".env") or path.suffix.lower() in {
            ".key", ".pfx", ".p12", ".sqlite", ".db", ".dpapi", ".log", ".map", ".opml",
        } or path.name in {"connection.bin", "local.bin", "model.bin", "folo-source.zip"}
                or path.suffix == ".pem" and path.name != "cacert.pem"
                or set(path.parts) & {"mgc", "node_modules", "__debug_proxy", "LocalReader"}
                or sensitive(path)):
            raise ValueError(f"Review package file: {path.relative_to(folder)}")


def assemble(resources):
    app = resources / "app"
    app.mkdir()
    for file in APP:
        shutil.copyfile(Path("macos") / file, app / file)
    shutil.copytree("client/apps/desktop/out/web", app / "web",
                    ignore=shutil.ignore_patterns("__debug_proxy*", "favicon-dev.ico", "folo-source.zip"))
    shutil.copyfile("LICENSE", resources / "Reader-LICENSE")
    shutil.copyfile("client/LICENSE", resources / "Folo-LICENSE")
    shutil.copytree("client/third-party-licenses", resources / "third-party-licenses")
    shutil.copyfile("client/node_modules/@fontsource/sn-pro/LICENSE", resources / "third-party-licenses/SN-Pro.txt")
    shutil.copytree("dist/service", resources / "service", symlinks=True)
    if not (app / "web/ThirdPartyNotices.md").is_file():
        raise ValueError("Missing web dependency notices")
    verify(resources)


if __name__ == "__main__":
    if sys.platform == "win32":
        target = Path("dist/Windows")
        shutil.copytree("client/node_modules/electron/dist", target)
        (target / "electron.exe").rename(target / "AI Intel Reader.exe")
        assemble(target / "resources")
    else:
        assemble(Path(sys.argv[1]))
