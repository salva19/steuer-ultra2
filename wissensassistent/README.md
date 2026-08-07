# Wissensassistent

Selbstgehostetes Wissens-Assistenzsystem nach Fabians Bauanleitung. Enthält
bisher **Baustein 1 (Vault)** und **Baustein 2 (Suchschicht "brain")**.
Die weiteren Bausteine (Absturzsicherheit/systemd, Regelwerk für Claude Code,
Skills, Gedächtnis, Dauerbetrieb) folgen in den nächsten Schritten.

## Struktur

```
wissensassistent/
├── vault/                  # Baustein 1: der Wissensspeicher (Markdown = einzige Wahrheit)
│   ├── 00-Index.md
│   ├── _Regeln.md
│   └── Themen/Beispiel-Thema/00-Uebersicht.md
└── brain/                   # Baustein 2: lokale Hybridsuche über den Vault
    ├── common.py            # Notiz-Parsing, Chunking, Hashing (keine KI-Logik)
    ├── indexer.py           # Stufe A (Katalog+Graph) + Stufe B (FTS5+Embeddings)
    ├── search.py            # Hybridsuche: BM25 + Cosinus, per RRF fusioniert
    ├── searchd.py            # HTTP-Daemon, lädt/entlädt das Modell bei Bedarf
    ├── brain                 # CLI: `brain suche "..."`
    ├── stopwords_de.txt
    └── requirements.txt
```

`brain/index/` (Katalog, Graph, SQLite-Suchindex) wird von `indexer.py`
erzeugt und ist bewusst nicht eingecheckt (`.gitignore`) — alles daraus ist
aus dem Vault jederzeit neu erzeugbar.

## Einrichtung

```bash
cd wissensassistent/brain
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt   # lädt u. a. sentence-transformers + Modellgewichte beim ersten Lauf
```

## Index bauen

```bash
python3 indexer.py                 # Stufe A + B (mit Embedding-Modell)
python3 indexer.py --stage-a-only  # nur Katalog + Graph, in Sekunden
```

**Wichtig:** Das ist der direkte Aufruf für Tests. Im echten Betrieb läuft
der Indexlauf nie im selben Prozess wie der Assistent — dafür kommt in
Baustein 3 `reindex.sh` als eigener, speichergedeckelter systemd-Job.

## Suchen

```bash
./brain suche "Wie lege ich ein neues Thema an?"
./brain suche "Eigenname" --woertlich   # reine Wortsuche ohne Modell
```

## Als Daemon

```bash
python3 searchd.py   # http://127.0.0.1:8631/suche?q=...&limit=5&woertlich=0
```

Lädt das Embedding-Modell erst bei der ersten Bedeutungssuche-Anfrage und
entlädt es nach 5 Minuten Leerlauf wieder (`BRAIN_IDLE_TIMEOUT_SECONDS`).

## Getestet

Stufe A (Katalog/Graph), FTS5-Wortsuche, inkrementelles Hashing (unveränderte
Notizen werden nicht neu eingebettet) und der HTTP-Daemon wurden in dieser
Sandbox end-to-end verifiziert. Der Download der echten Modellgewichte von
Hugging Face war in dieser Sandbox durch die Netzwerk-Policy blockiert —
die Embedding-/Cosinus-/RRF-Pipeline wurde deshalb zusätzlich mit einem
deterministischen Test-Stub durchgespielt. Auf dem Zielserver mit normalem
Internetzugang lädt `sentence-transformers` das Modell beim ersten Lauf
automatisch von Hugging Face.
