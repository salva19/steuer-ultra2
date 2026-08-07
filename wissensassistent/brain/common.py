"""Gemeinsame Bausteine für indexer.py und search.py.

Enthält Pfade, Notiz-Parsing, Chunking und Hashing. Keine KI-Logik hier.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

BRAIN_DIR = Path(__file__).resolve().parent
DEFAULT_VAULT_DIR = BRAIN_DIR.parent / "vault"
VAULT_DIR = Path(os.environ.get("BRAIN_VAULT_DIR", str(DEFAULT_VAULT_DIR))).resolve()
INDEX_DIR = BRAIN_DIR / "index"

CATALOG_PATH = INDEX_DIR / "catalog.md"
GRAPH_PATH = INDEX_DIR / "graph.json"
DB_PATH = INDEX_DIR / "brain.sqlite"
DB_TMP_PATH = INDEX_DIR / "brain.sqlite.new"

CHUNK_WORDS = 45
EMBEDDING_DIM = 384  # paraphrase-multilingual-MiniLM-L12-v2

_HEADING_RE = re.compile(r"^##\s+(.*)$", re.MULTILINE)
_TITLE_RE = re.compile(r"^#\s+(.*)$", re.MULTILINE)
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class Note:
    path: Path  # absolut
    rel_path: str  # relativ zum Vault, mit /
    title: str
    kurzstatus: str
    typ: str
    body: str  # Inhalt ohne Frontmatter
    wikilinks: list[str] = field(default_factory=list)
    content_hash: str = ""


def _parse_frontmatter(raw: str) -> tuple[dict, str]:
    m = _FRONTMATTER_RE.match(raw)
    if not m:
        return {}, raw
    fm_text, rest = m.group(1), raw[m.end():]
    fm: dict[str, str] = {}
    for line in fm_text.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        fm[key.strip()] = value.strip().strip('"').strip("'")
    return fm, rest


def iter_note_paths(vault_dir: Path = VAULT_DIR):
    for path in sorted(vault_dir.rglob("*.md")):
        if INDEX_DIR in path.parents:
            continue
        yield path


def parse_note(path: Path, vault_dir: Path = VAULT_DIR) -> Note:
    raw = path.read_text(encoding="utf-8")
    content_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    frontmatter, body = _parse_frontmatter(raw)

    title_match = _TITLE_RE.search(body)
    title = title_match.group(1).strip() if title_match else path.stem

    wikilinks = sorted(set(_WIKILINK_RE.findall(body)))

    return Note(
        path=path,
        rel_path=str(path.relative_to(vault_dir)),
        title=title,
        kurzstatus=frontmatter.get("kurzstatus", ""),
        typ=frontmatter.get("typ", ""),
        body=body,
        wikilinks=wikilinks,
        content_hash=content_hash,
    )


@dataclass
class Chunk:
    chunk_index: int
    heading: str
    text: str
    prefixed_text: str


def chunk_note(note: Note, chunk_words: int = CHUNK_WORDS) -> list[Chunk]:
    """Zerlegt den Notiztext an ##-Überschriften, dann in ~chunk_words-Wort-Häppchen.

    Jeder Chunk bekommt "Titel — Überschrift: " als Präfix vorangestellt,
    das für die Bedeutungssuche wichtiger Kontext ist (kleine Chunks ohne
    Präfix verlieren sonst ihren Bezug).
    """
    sections: list[tuple[str, str]] = []  # (heading, section_text)
    headings = list(_HEADING_RE.finditer(note.body))
    if not headings:
        sections.append(("Übersicht", note.body.strip()))
    else:
        preamble = note.body[: headings[0].start()].strip()
        # Titelzeile aus der Präambel entfernen, falls vorhanden
        preamble = _TITLE_RE.sub("", preamble).strip()
        if preamble:
            sections.append(("Übersicht", preamble))
        for i, h in enumerate(headings):
            start = h.end()
            end = headings[i + 1].start() if i + 1 < len(headings) else len(note.body)
            sections.append((h.group(1).strip(), note.body[start:end].strip()))

    chunks: list[Chunk] = []
    idx = 0
    for heading, text in sections:
        words = text.split()
        if not words:
            continue
        for start in range(0, len(words), chunk_words):
            piece = " ".join(words[start:start + chunk_words])
            prefixed = f"{note.title} — {heading}: {piece}"
            chunks.append(Chunk(chunk_index=idx, heading=heading, text=piece, prefixed_text=prefixed))
            idx += 1
    return chunks


def ensure_index_dir() -> None:
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
