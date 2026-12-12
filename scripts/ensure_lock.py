"""Bootstrap a real uv.lock when online; never fabricate a resolved dependency graph."""

import subprocess
from pathlib import Path

if Path("uv.lock").exists():
    command = ["uv", "lock", "--check"]
else:
    print(
        "uv.lock is absent. Resolving dependencies; retain and commit the resulting lockfile.",
        flush=True,
    )
    command = ["uv", "lock"]
subprocess.run(command, check=True)
