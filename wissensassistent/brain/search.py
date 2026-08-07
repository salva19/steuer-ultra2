"""Hybridsuche über den Vault-Index: Wortsuche (BM25/FTS5) + Bedeutungssuche
(Cosinus über lokale Embeddings), zusammengeführt per Reciprocal Rank Fusion.

Importierbar von cli.py und searchd.py. Keine eigene Modell-Ladung hier
außer über den optionalen model-Parameter — wer das Modell lädt, entscheidet
der Aufrufer (cli.py lädt pro Aufruf neu, searchd.py hält es warm).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from common import BRAIN_DIR, DB_PATH, EMBEDDING_DIM

RRF_K = 60  # Standardkonstante für Reciprocal Rank Fusion


def load_stopwords() -> set[str]:
    path = BRAIN_DIR / "stopwords_de.txt"
    if not path.exists():
        return set()
    return {w.strip().lower() for w in path.read_text(encoding="utf-8").splitlines() if w.strip()}


_STOPWORDS = load_stopwords()


def normalize_query_for_embedding(query: str) -> str:
    """Bringt eine klein getippte Frage in Title-Case.

    Das Embedding-Modell ist groß-/kleinschreibungsempfindlich; eine komplett
    klein geschriebene Frage liefert spürbar schlechtere Treffer als
    normal geschriebener Text. Einfache Heuristik (str.title()-artig),
    kein vollständiger deutscher Grammatik-Check.
    """
    words = query.split()
    return " ".join(w[:1].upper() + w[1:] if w else w for w in words)


def _fts_query_terms(query: str) -> str:
    tokens = [t for t in query.replace('"', " ").split() if t.lower() not in _STOPWORDS]
    if not tokens:
        tokens = query.split()
    # Jeder Term optional (OR), damit auch Teiltreffer etwas finden; FTS5-Sonderzeichen escapen
    escaped = [f'"{t}"' for t in tokens]
    return " OR ".join(escaped) if escaped else '""'


@dataclass
class Hit:
    note_rel_path: str
    heading: str
    text: str
    prefixed_text: str
    score: float
    source: str  # "wort", "bedeutung" oder "beide"


def bm25_search(conn: sqlite3.Connection, query: str, limit: int = 20) -> list[Hit]:
    fts_query = _fts_query_terms(query)
    rows = conn.execute(
        """
        SELECT c.note_rel_path, c.heading, c.text, c.prefixed_text, bm25(chunks_fts) AS rank
        FROM chunks_fts
        JOIN chunks c ON c.id = chunks_fts.rowid
        WHERE chunks_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (fts_query, limit),
    ).fetchall()
    # bm25() in FTS5 ist "kleiner = besser"; für einheitliche Score-Richtung invertieren
    return [Hit(r[0], r[1], r[2], r[3], -r[4], "wort") for r in rows]


def semantic_search(conn: sqlite3.Connection, model, query: str, limit: int = 20) -> list[Hit]:
    import numpy as np

    rows = conn.execute(
        "SELECT note_rel_path, heading, text, prefixed_text, embedding FROM chunks WHERE embedding IS NOT NULL"
    ).fetchall()
    if not rows:
        return []

    matrix = np.frombuffer(b"".join(r[4] for r in rows), dtype="float32").reshape(len(rows), EMBEDDING_DIM)
    norms = np.linalg.norm(matrix, axis=1)
    norms[norms == 0] = 1e-9

    normalized_query = normalize_query_for_embedding(query)
    query_vec = model.encode([normalized_query], convert_to_numpy=True)[0].astype("float32")
    query_norm = query_vec / (np.linalg.norm(query_vec) or 1e-9)

    similarities = (matrix / norms[:, None]) @ query_norm
    top_idx = similarities.argsort()[::-1][:limit]

    return [
        Hit(rows[i][0], rows[i][1], rows[i][2], rows[i][3], float(similarities[i]), "bedeutung")
        for i in top_idx
    ]


def _rrf_key(hit: Hit) -> tuple[str, int]:
    return (hit.note_rel_path, hash(hit.text))


def hybrid_search(
    conn: sqlite3.Connection,
    model,
    query: str,
    limit: int = 10,
    woertlich: bool = False,
) -> list[Hit]:
    """Führt Wort- und Bedeutungssuche per Reciprocal Rank Fusion zusammen.

    Mit --woertlich (model=None ebenfalls möglich, z. B. für Eigennamen)
    läuft nur die reine Wortsuche ohne Modell.
    """
    wort_hits = bm25_search(conn, query, limit=max(limit * 3, 20))
    if woertlich or model is None:
        for h in wort_hits[:limit]:
            h.source = "wort"
        return wort_hits[:limit]

    bedeutung_hits = semantic_search(conn, model, query, limit=max(limit * 3, 20))

    scores: dict[tuple[str, int], float] = {}
    sources: dict[tuple[str, int], set[str]] = {}
    hit_by_key: dict[tuple[str, int], Hit] = {}

    for rank, hit in enumerate(wort_hits):
        key = _rrf_key(hit)
        scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
        sources.setdefault(key, set()).add("wort")
        hit_by_key[key] = hit

    for rank, hit in enumerate(bedeutung_hits):
        key = _rrf_key(hit)
        scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
        sources.setdefault(key, set()).add("bedeutung")
        hit_by_key.setdefault(key, hit)

    ranked_keys = sorted(scores, key=lambda k: scores[k], reverse=True)[:limit]
    results = []
    for key in ranked_keys:
        hit = hit_by_key[key]
        hit.score = scores[key]
        hit.source = "beide" if len(sources[key]) == 2 else next(iter(sources[key]))
        results.append(hit)
    return results


def open_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"Kein Suchindex unter {db_path} gefunden. Zuerst 'python indexer.py' laufen lassen."
        )
    return sqlite3.connect(str(db_path))
