"""The suite tests the plugin's folder, the one a user receives (ADR 0012): it goes first on Python's path, for this
process and for those the tests start."""

import os
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "runwright"

sys.path.insert(0, str(PLUGIN))
os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [str(PLUGIN), os.environ.get("PYTHONPATH")]))
