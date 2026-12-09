"""Lance un script JavaScript dans `node`, par un fichier temporaire : sous Linux, un seul argument est plafonné à
128 Kio (MAX_ARG_STRLEN), et le script de la page du dashboard le dépasse ; `node -e` y échouerait."""

import subprocess
import tempfile
from pathlib import Path


def run_node(script: str, **options) -> subprocess.CompletedProcess:
    """Écrit `script` dans un fichier `.js` supprimé après coup, le joue avec `node` ; `options` va à `subprocess.run`."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "script.js"
        file.write_text(script)
        return subprocess.run(["node", str(file)], **options)
