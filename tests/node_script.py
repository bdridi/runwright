"""Runs a JavaScript script in `node`, through a temporary file: on Linux, a single argument is capped at 128 KiB
(MAX_ARG_STRLEN), and the script of the dashboard page exceeds it; `node -e` would fail there."""

import subprocess
import tempfile
from pathlib import Path


def run_node(script: str, **options) -> subprocess.CompletedProcess:
    """Writes `script` to a `.js` file removed afterwards, runs it with `node`; `options` goes to `subprocess.run`."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "script.js"
        file.write_text(script)
        return subprocess.run(["node", str(file)], **options)
