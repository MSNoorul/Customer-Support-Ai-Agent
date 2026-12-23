"""PostToolUse hook: format the file Claude just edited, the same way CI checks it.

Go -> gofmt, Python -> ruff format (from the service's .venv, else PATH). Silent and best
effort: a missing tool never blocks the session; CI still checks formatting.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def _ruff(file: Path) -> str | None:
    for parent in file.parents:
        for rel in (".venv/Scripts/ruff.exe", ".venv/bin/ruff"):
            if (parent / rel).exists():
                return str(parent / rel)
        if (parent / ".git").exists():
            break
    return shutil.which("ruff")


def main() -> int:
    event = json.load(sys.stdin)
    file_path = (event.get("tool_input") or {}).get("file_path")
    if not file_path or not Path(file_path).exists():
        return 0
    file = Path(file_path)
    cmd = None
    if file.suffix == ".go" and not file.name.endswith(".gen.go") and shutil.which("gofmt"):
        cmd = ["gofmt", "-w", str(file)]
    elif file.suffix == ".py" and (ruff := _ruff(file)):
        cmd = [ruff, "format", "--quiet", str(file)]
    if cmd:
        subprocess.run(cmd, capture_output=True, cwd=file.parent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
