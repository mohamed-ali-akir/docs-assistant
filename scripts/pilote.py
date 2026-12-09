"""Pilote l'API réelle et affiche ce qu'elle renvoie (preuve sur le produit).

Usage :
    python scripts/pilote.py health
    python scripts/pilote.py ask "What's our refund policy?"

L'API doit tourner : cd backend && python -m uv run docs-assistant serve
"""

import io
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

API = os.environ.get("DA_API", "http://localhost:8000")


def get(path: str) -> object:
    with urllib.request.urlopen(f"{API}{path}", timeout=10) as r:
        return json.load(r)


def health() -> int:
    body = get("/health")
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0 if isinstance(body, dict) and body.get("status") == "ok" else 1


def ask(question: str) -> int:
    """Envoie la question à /chat (SSE) et affiche la réponse au fil de l'eau, puis les sources."""
    req = urllib.request.Request(
        f"{API}/chat",
        data=json.dumps({"question": question}).encode(),
        headers={"Content-Type": "application/json"},
    )
    done: dict[str, Any] = {}
    with urllib.request.urlopen(req, timeout=300) as r:
        event = ""
        for raw in r:
            line = raw.decode("utf-8").rstrip("\n")
            if line.startswith("event:"):
                event = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data = json.loads(line.removeprefix("data:").strip())
                if event == "token":
                    print(data["text"], end="", flush=True)
                elif event == "done":
                    done = data
    print("\n\n--- sources citées")
    for c in done.get("citations", []):
        print(f"[{c['n']}] {c['document_title']} ({c['location']}) : {c['excerpt'][:120]}…")
    return 0


def main() -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    try:
        if sys.argv[1] == "health":
            return health()
        if sys.argv[1] == "ask" and len(sys.argv) == 3:
            return ask(sys.argv[2])
    except urllib.error.URLError as exc:
        print(f"API injoignable sur {API} : {exc}")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
