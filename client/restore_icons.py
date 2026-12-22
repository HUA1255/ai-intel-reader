"""Restore local-use Folo icons. Never package these for redistribution."""
import hashlib
import io
from pathlib import Path
import sys
import urllib.request
import zipfile

COMMIT = "0da9abaa2eb88e354ba5ddb927631f4ac3592496"
ARCHIVE = f"https://codeload.github.com/RSSNext/Folo/zip/{COMMIT}"
SHA256 = "784f1136c388f147717c8928f149510f7fd835f298d4364122982076478aa26c"


def restore(archive: bytes):
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise ValueError("Folo ZIP 校验失败")
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        if source.comment.decode() != COMMIT:
            raise ValueError("Folo 提交号不符")
        target = Path(__file__).resolve().parent / "icons/mgc"
        target.mkdir(parents=True, exist_ok=True)
        prefix = f"Folo-{COMMIT}/icons/mgc/"
        for member in source.infolist():
            if not member.filename.startswith(prefix) or member.is_dir():
                continue
            path = target / member.filename.removeprefix(prefix)
            if not path.resolve().is_relative_to(target.resolve()):
                raise ValueError(member.filename)
            data = source.read(member)
            if path.exists() and path.read_bytes() == data:
                continue
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as f:
                f.write(data)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        restore(Path(sys.argv[1]).read_bytes())
    else:
        with urllib.request.urlopen(ARCHIVE, timeout=90) as response:
            restore(response.read())
