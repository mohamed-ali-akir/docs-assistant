"""PostToolUse : formate avec ruff le fichier Python que l'agent vient d'écrire."""

import json
import pathlib
import subprocess
import sys

chemin = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
fichier = pathlib.Path(chemin)
backend = pathlib.Path(__file__).resolve().parents[2] / "backend"
if fichier.suffix == ".py" and backend in fichier.resolve().parents:
    subprocess.run(
        [sys.executable, "-m", "uv", "run", "ruff", "format", "-q", str(fichier)],
        cwd=backend,
        check=False,
    )
