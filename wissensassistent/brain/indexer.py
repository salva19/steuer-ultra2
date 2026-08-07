#!/usr/bin/env python3
"""Deterministischer Indexer für den Vault. KEINE KI-Logik hier außer dem
reinen Embedding-Aufruf in Stufe B — Ranking/Suche passiert in search.py.

WICHTIG: Läuft nie im Prozess des Assistenten. Das Embedding-Modell braucht
kurzzeitig viel RAM; dieses Skript gehört in einen eigenen, speicher-
gedeckelten systemd-Job (siehe reindex.sh, Baustein 3).

Stufe A (Sekunden, ohne Modell): index/catalog.md + index/graph.json
Stufe B (Minuten, mit Modell):   index/brain.sqlite (FTS5 + Embeddings),
    inkrementell über Inhalts-Hash, atomarer Wechsel via os.replace.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
from pathlib import Path

from common import (
    CATALOG_PATH,
    DB_PATH,
    DB_TMP_PATH,
    EMBEDDING_DIM,
    GRAPH_PATH,
    VAULT_DIR,
    Note,
    chunk_note,
    ensure_index_dir,
    iter_note_paths,
    parse_note,
)

EMBED_BATCH_SIZE = 32
_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"


# --------------------------------------------------------------------------
# Stufe A: Katalog + Graph (kein Modell, schnell)
# --------------------------------------------------------------------------

def build_catalog_and_graph(notes: list[Note]) -> None:
    ensure_index_dir()

    # Katalog: eine Zeile je Notiz, thematisch gruppiert nach oberstem Ordner
    groups: dict[str, list[Note]] = {}
    for note in notes:
        top = note.rel_path.split("/", 1)[0]
        group = top if "/" in note.rel_path else "(Wurzel)"
        groups.setdefault(group, []).append(note)

    lines = ["# Katalog", "", "Automatisch erzeugt von indexer.py — nicht von Hand bearbeiten.", ""]
    for group in sorted(groups):
        lines.append(f"## {group}")
        for note in sorted(groups[group], key=lambda n: n.rel_path):
            status = f" — {note.kurzstatus}" if note.kurzstatus else ""
            typ = f" ({note.typ})" if note.typ else ""
            lines.append(f"- [[{note.rel_path[:-3]}]]{status}{typ}")
        lines.append("")
    CATALOG_PATH.write_text("\n".join(lines), encoding="utf-8")

    # Graph: Knoten + Kanten aus [[Wikilinks]]
    by_stem: dict[str, str] = {}
    for note in notes:
        by_stem[Path(note.rel_path).stem] = note.rel_path
        by_stem[Path(note.rel_path).name[:-3]] = note.rel_path

    nodes = [{"id": n.rel_path, "title": n.title} for n in notes]
    edges = []
    for note in notes:
        for link in note.wikilinks:
            target_stem = Path(link).name
            target = by_stem.get(target_stem)
            if target and target != note.rel_path:
                edges.append({"source": note.rel_path, "target": target})

    GRAPH_PATH.write_text(json.dumps({"nodes": nodes, "edges": edges}, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------
# Stufe B: FTS5 + Embeddings (mit Modell, inkrementell, atomar)
# --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE notes (
    rel_path TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content_hash TEXT NOT NULL
);

CREATE TABLE chunks (
    id INTEGER PRIMARY KEY,
    note_rel_path TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    heading TEXT,
    text TEXT NOT NULL,
    prefixed_text TEXT NOT NULL,
    embedding BLOB
);

CREATE VIRTUAL TABLE chunks_fts USING fts5(
    prefixed_text,
    content='chunks',
    content_rowid='id',
    tokenize="unicode61 remove_diacritics 2"
);
"""


def _load_old_chunks(old_db_path: Path) -> dict[str, dict]:
    """Liest den alten Index: note_rel_path -> {hash, chunks: [row,...]}."""
    if not old_db_path.exists():
        return {}
    old: dict[str, dict] = {}
    conn = sqlite3.connect(str(old_db_path))
    try:
        for rel_path, content_hash in conn.execute("SELECT rel_path, content_hash FROM notes"):
            old[rel_path] = {"hash": content_hash, "chunks": []}
        for row in conn.execute(
            "SELECT note_rel_path, chunk_index, heading, text, prefixed_text, embedding FROM chunks"
        ):
            note_rel_path = row[0]
            if note_rel_path in old:
                old[note_rel_path]["chunks"].append(row)
    finally:
        conn.close()
    return old


def build_search_index(notes: list[Note], skip_embeddings: bool = False) -> None:
    ensure_index_dir()
    old = _load_old_chunks(DB_PATH)

    changed_notes = [n for n in notes if old.get(n.rel_path, {}).get("hash") != n.content_hash]

    model = None
    if changed_notes and not skip_embeddings:
        from sentence_transformers import SentenceTransformer  # import erst wenn wirklich nötig

        print(f"Lade Embedding-Modell {_MODEL_NAME} (nur weil {len(changed_notes)} Notiz(en) geändert)...")
        model = SentenceTransformer(_MODEL_NAME)

    if DB_TMP_PATH.exists():
        DB_TMP_PATH.unlink()

    conn = sqlite3.connect(str(DB_TMP_PATH))
    conn.executescript(SCHEMA)

    changed_set = {n.rel_path for n in changed_notes}
    reused, recomputed = 0, 0

    for note in notes:
        conn.execute(
            "INSERT INTO notes (rel_path, title, content_hash) VALUES (?, ?, ?)",
            (note.rel_path, note.title, note.content_hash),
        )

        if note.rel_path not in changed_set and note.rel_path in old:
            for row in old[note.rel_path]["chunks"]:
                conn.execute(
                    "INSERT INTO chunks (note_rel_path, chunk_index, heading, text, prefixed_text, embedding) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    row,
                )
            reused += len(old[note.rel_path]["chunks"])
            continue

        recomputed += 1
        chunks = chunk_note(note)
        if not chunks:
            continue

        embeddings = [None] * len(chunks)
        if model is not None:
            texts = [c.prefixed_text for c in chunks]
            vectors = model.encode(texts, batch_size=EMBED_BATCH_SIZE, show_progress_bar=False, convert_to_numpy=True)
            embeddings = [v.astype("float32").tobytes() for v in vectors]

        for chunk, emb in zip(chunks, embeddings):
            conn.execute(
                "INSERT INTO chunks (note_rel_path, chunk_index, heading, text, prefixed_text, embedding) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (note.rel_path, chunk.chunk_index, chunk.heading, chunk.text, chunk.prefixed_text, emb),
            )

    conn.execute("INSERT INTO chunks_fts (rowid, prefixed_text) SELECT id, prefixed_text FROM chunks")
    conn.commit()
    conn.close()

    os.replace(DB_TMP_PATH, DB_PATH)  # atomarer Wechsel — bricht der Lauf vorher ab, bleibt der alte Index stehen
    print(f"Index geschrieben: {len(notes)} Notizen, {reused} Chunks wiederverwendet, {recomputed} Notizen neu berechnet.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Vault-Indexer (Katalog, Graph, Hybrid-Suchindex)")
    parser.add_argument("--stage-a-only", action="store_true", help="Nur Katalog + Graph, kein Modell/Suchindex")
    parser.add_argument("--skip-embeddings", action="store_true", help="Suchindex ohne Embeddings bauen (nur FTS, für Tests ohne Modell)")
    args = parser.parse_args()

    start = time.time()
    notes = [parse_note(p) for p in iter_note_paths(VAULT_DIR)]
    print(f"{len(notes)} Notizen gefunden.")

    build_catalog_and_graph(notes)
    print(f"Stufe A fertig ({time.time() - start:.2f}s).")

    if args.stage_a_only:
        return

    stage_b_start = time.time()
    build_search_index(notes, skip_embeddings=args.skip_embeddings)
    print(f"Stufe B fertig ({time.time() - stage_b_start:.2f}s).")


if __name__ == "__main__":
    main()
