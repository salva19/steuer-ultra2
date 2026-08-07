#!/usr/bin/env python3
"""Lokaler HTTP-Daemon für die Hybridsuche.

Lädt das Embedding-Modell erst bei der ersten Bedeutungssuche-Anfrage und
entlädt es nach einer Leerlaufzeit wieder (Ruhezustand ~50 MB statt der
mehreren hundert MB, die das geladene Modell braucht). Läuft am besten unter
einer eigenen systemd-Unit mit MemoryMax-Deckel (Baustein 3/7).

Endpunkte:
  GET /suche?q=<frage>&limit=5&woertlich=0
  GET /health
"""
from __future__ import annotations

import gc
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import DB_PATH  # noqa: E402
from search import hybrid_search, open_db  # noqa: E402

HOST = os.environ.get("BRAIN_SEARCHD_HOST", "127.0.0.1")
PORT = int(os.environ.get("BRAIN_SEARCHD_PORT", "8631"))
IDLE_TIMEOUT_SECONDS = int(os.environ.get("BRAIN_IDLE_TIMEOUT_SECONDS", "300"))
MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

_model_lock = threading.Lock()
_model = None
_last_used = 0.0


def _get_model():
    """Lädt das Modell bei Bedarf (lazy) und merkt sich den Zugriffszeitpunkt."""
    global _model, _last_used
    with _model_lock:
        _last_used = time.time()
        if _model is None:
            from sentence_transformers import SentenceTransformer

            print("[searchd] Lade Embedding-Modell ...", file=sys.stderr)
            _model = SentenceTransformer(MODEL_NAME)
            print("[searchd] Modell geladen.", file=sys.stderr)
        return _model


def _idle_unloader() -> None:
    global _model
    while True:
        time.sleep(30)
        with _model_lock:
            if _model is not None and (time.time() - _last_used) > IDLE_TIMEOUT_SECONDS:
                print("[searchd] Leerlauf erkannt, entlade Modell.", file=sys.stderr)
                _model = None
                gc.collect()


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/health":
            self._send_json(200, {"status": "ok", "modell_geladen": _model is not None})
            return

        if parsed.path == "/suche":
            frage = (params.get("q") or [""])[0].strip()
            if not frage:
                self._send_json(400, {"fehler": "Parameter 'q' fehlt"})
                return
            limit = int((params.get("limit") or ["5"])[0])
            woertlich = (params.get("woertlich") or ["0"])[0] in ("1", "true", "True")

            try:
                conn = open_db(DB_PATH)
            except FileNotFoundError as e:
                self._send_json(503, {"fehler": str(e)})
                return

            model = None if woertlich else _get_model()
            hits = hybrid_search(conn, model, frage, limit=limit, woertlich=woertlich)
            conn.close()

            self._send_json(200, {
                "treffer": [
                    {
                        "datei": h.note_rel_path,
                        "ueberschrift": h.heading,
                        "text": h.text,
                        "score": h.score,
                        "quelle": h.source,
                    }
                    for h in hits
                ]
            })
            return

        self._send_json(404, {"fehler": "unbekannter Pfad"})

    def log_message(self, fmt: str, *args) -> None:  # weniger Rauschen im systemd-Journal
        sys.stderr.write(f"[searchd] {fmt % args}\n")


def main() -> None:
    threading.Thread(target=_idle_unloader, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"[searchd] höre auf http://{HOST}:{PORT} (Idle-Timeout {IDLE_TIMEOUT_SECONDS}s)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
