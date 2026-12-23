"""Create a dedicated build environment. Neither read nor change the user's server."""
import os
import subprocess
import sys
from pathlib import Path

base = Path("dist/build-env").resolve()
python = base / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")
env = os.environ | {"UV_PROJECT_ENVIRONMENT": str(base)}
subprocess.run(["uv", "sync", "--frozen", "--no-install-project", "--project", "server",
                "--python", "3.12"], env=env, check=True)
subprocess.run(["uv", "pip", "install", "--python", python, "pg8000==1.31.5",
                "cryptography==46.0.5", "pyinstaller==6.19.0"], check=True)
# Keep repeat builds independent, including the contents of native runtime folders.
service = Path("dist/service")
if service.exists():
    import uuid
    service.rename(Path("dist") / ("previous-service-" + uuid.uuid4().hex))
subprocess.run([python, "scripts/desktop/build_service.py"], check=True)
binary = service / "reader-api" / ("reader-api.exe" if os.name == "nt" else "reader-api")
subprocess.run([sys.executable, "tests/desktop/local.py", binary], check=True, timeout=240)
