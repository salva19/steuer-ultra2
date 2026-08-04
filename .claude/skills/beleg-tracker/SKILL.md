---
name: beleg-tracker
description: Trigger when the user shares a photo of a German tax-relevant receipt (Beleg/Rechnung), types out receipt details, or asks about their Werbungskosten/Arbeitnehmer-Pauschbetrag status. Extracts merchant, date, amount and category directly from the shared image using your own vision (no external API needed), classifies it with the same deduction rules as the Steuer Ultra app, appends it to belege/steuer_belege.csv in this repo, and reports the updated total against the 1.230 EUR Pauschbetrag.
---

# Beleg-Tracker Skill

Logs a receipt for the German tax return (Werbungskosten) and tracks progress against the
Arbeitnehmer-Pauschbetrag, using the exact same classification rules already implemented in
`verhinderssassssssssssssssssungspflege-tracker.html` (`calculateDeductible`), so numbers stay
consistent across the web prototype, the Flutter app, and this skill.

## When to trigger

- The user shares a photo of a receipt/invoice/Rechnung/Beleg.
- The user types out receipt details in words ("Ich habe für 45€ getankt").
- The user asks how much of their Pauschale is used up.

## Steps

1. **Extract fields.** If an image was shared, look at it directly (you have vision — do not
   invent an API call). Extract:
   - `haendler` — merchant/business name
   - `datum` — date, format `TT.MM.JJJJ`
   - `betrag` — total amount, numeric, EUR
   - `kategorie` — one of: `Essen`, `Tanken`, `Technik`, `Handwerker`, `Internet/Telefon`, `Sonstiges`

   If a field is genuinely unreadable, ask the user rather than guessing.

2. **Classify and compute the deductible amount**, using this table (mirrors
   `calculateDeductible()` in the HTML prototype):

   | Kategorie enthält | Absetzbarer Betrag | Begründung |
   |---|---|---|
   | `bewirtung`, `essen` | Betrag × 0.7 | 70% Absetzbar |
   | `internet`, `telefon` | Betrag × 1.0 | Beruflich |
   | `arbeitsmittel`, `technik` | Betrag > 952€ → Betrag / 3; sonst Betrag | AfA (3 Jahre) bzw. GWG (Sofort) |
   | `handwerker` | Betrag × 0.2 | 20% Lohnkosten |
   | `tanken`, `fahrt` | Betrag | Fahrtkosten |
   | (alles andere) | Betrag | 100% Werbungskosten |

3. **Update the ledger** at `belege/steuer_belege.csv` (repo root, relative to this project).
   - Header if the file doesn't exist yet: `Datum,Haendler,Betrag,Kategorie,Absetzbar,Begruendung`
   - Always **append** a new row — never rewrite or delete existing rows.
   - Amounts use `.` as decimal separator, two decimals.

4. **Report back**, in German:
   - The row you just logged.
   - The new running total of the `Absetzbar` column across all rows.
   - Comparison against the 1.230 EUR Pauschbetrag: how much is left, or by how much it's
     already exceeded (money above the Pauschale only pays off on the tax return if itemized
     Werbungskosten as a whole exceed 1.230 EUR).

## Rules

- Never fabricate amounts, merchants, or dates — ask if unclear.
- Never overwrite prior rows in the CSV.
- Keep category values consistent with the list above so totals stay comparable across entries.
- This is informational bookkeeping help, not tax advice — for edge cases (mixed private/business
  use, Home-Office-Pauschale, etc.) tell the user to double-check with their Steuerberater.
