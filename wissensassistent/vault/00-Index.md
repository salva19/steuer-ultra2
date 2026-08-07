---
typ: index
kurzbeschreibung: Einstiegspunkt in den Vault
---

# Index

Dies ist der Einstiegspunkt des Vaults. Markdown-Dateien in diesem Ordner
sind die einzige Wahrheit — alle Indizes (Katalog, Graph, Suchindex) werden
daraus automatisch abgeleitet und sind jederzeit neu erzeugbar (siehe
`../brain/indexer.py`).

## Regeln

Siehe [[_Regeln]] für das Eintragsschema, bevor du neue Notizen anlegst.

## Themen

- [[Themen/Beispiel-Thema/00-Uebersicht]] — Beispielordner, als Vorlage für neue Themen kopieren.

## Konventionen

- Ein Thema = ein Unterordner unter `Themen/`.
- Verknüpfungen zwischen Notizen als `[[Wikilink]]` (Dateiname ohne `.md`, relativ eindeutig).
- Nach jeder inhaltlichen Änderung: `git add` + `git commit` (siehe CLAUDE.md-Regelwerk).
