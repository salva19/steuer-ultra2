---
typ: regeln
kurzbeschreibung: Eintragsschema für Vault-Notizen
---

# Regeln für Vault-Notizen

Diese Datei beschreibt, wie eine Notiz in diesem Vault aussehen muss, damit
`brain` (die Suchschicht) sie sauber indizieren kann und ein Mensch sie
sofort einordnen kann.

## Frontmatter (Pflicht)

Jede Notiz beginnt mit YAML-Frontmatter:

```yaml
---
typ: <kurzes Schlagwort, z. B. "fakt", "vorhaben", "referenz">
kurzstatus: <ein Satz, worum es geht>
quellen: [<optional: URLs oder Dateiverweise>]
---
```

## Aufbau

1. **Überschrift** (`# Titel`) — wird als Notiztitel für Chunk-Präfixe verwendet.
2. **Kurzstatus** direkt darunter, ein bis zwei Sätze.
3. **Fließtext**, gegliedert mit `##`-Zwischenüberschriften. Der Indexer
   nutzt diese Überschriften als Kontext-Präfix für jeden Chunk
   (`"Titel — Überschrift: ..."`), also aussagekräftig benennen.
4. **Quellen** am Ende als Liste, falls vorhanden.
5. **Verknüpfungen** als `[[Wikilink]]` überall im Text, wo ein Bezug zu
   einer anderen Notiz besteht — daraus baut der Indexer den Graphen.

## Widersprüche

Wird eine bestehende Aussage durch eine neue widerlegt oder unklar, **nicht
stillschweigend überschreiben**. Stattdessen im Text markieren, z. B.:

```markdown
> ⚠️ Widerspruch: Notiz [[Alte-Notiz]] sagt X, neue Quelle sagt Y (Stand: 2026-08-07).
```

## Größe

Notizen dürfen beliebig lang sein — der Indexer zerlegt sie ohnehin in
~45-Wort-Chunks für die Bedeutungssuche. Wichtig ist saubere Gliederung mit
`##`-Überschriften, nicht die Gesamtlänge.
