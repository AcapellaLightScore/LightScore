# Geteilte Zellen: Nachprüfung + homr gegen die erste Lesung (eingebaut in harness-v22)

Stand 2026-12-13. Die Regel ist eingebaut: `scaneval/arbiter.py`, Funktionen `check_overrules` und
`tie_partner`, Aufruf im Block "harness-v22" am Ende von `second_channel`; Tests in
`tests/test_arbiter.py`. `divided_overrule.patch` ist die eingebaute Änderung als Diff gegen
harness-v21 (zum Nachlesen, nicht noch einmal anwenden). Gegenüber dem ersten Vorschlag kam nach
einer Gegenprüfung dazu: Der Takt bleibt markiert; kein Ton wandert mehr als 4 Stufen; die Stimme
braucht mindestens einen einstimmigen, von homr bestätigten Takt; ein angebundener Ton im
Nachbartakt wandert mit. Zahlen des eingebauten Stands: `replay_output_built_in.txt`
(v21 87 → 51, v20 316 → 287, v16 205 → 193; Scarborough Fair 46 → 10, 58 → 30, 17 → 6).
Die Abschnitte unten beschreiben den ersten Vorschlag; wo sie abweichen, gilt dieser Kopf.
`replay_div.py` taugt nur für Läufe bis v21.

## Befund

Scarborough Fair, Foto, Seite 8 System 3 (Takte 156–166), dazu Takt 154 (p8s2) und 168 (p9s1):
Die Basszeile ist dort geteilt (zwei Stimmen mit eigenen Hälsen). Die erste Lesung des Modells
schreibt fast das ganze System eine Stufe zu hoch (F→G, Es→F). Das war in den Läufen v20 und v21
gleich, im Lauf v16 nicht. Ursache im Bild ist nicht erkennbar: Zeile ist gerade, fünf Linien, gut
lesbar (`scarborough_p8s3_bass.png`).

Die anderen beiden Quellen hatten es richtig:
- homr liest die Zeile korrekt,
- die Nachprüfung geteilter Zellen (das Modell liest den einen Takt neu) ebenfalls.

Die heutige Regel verwirft beides: homr bestätigt geteilte Zellen nur, es korrigiert sie nicht,
und eine abweichende Nachprüfung "ändert nichts" (allein nur 2 von 9 richtig). Die Zellen bleiben
als unsicher markiert (Code `unread`), die Fehler bleiben stehen.

## Vorschlag (`divided_overrule.patch`, gegen `scaneval/arbiter.py` von harness-v21)

Neue Funktion `check_overrules` und ein Aufruf in der Nachprüfung am Ende von `second_channel`:
Weicht die Nachprüfung von der ersten Lesung ab, wird die Zelle mit den Tonhöhen der Nachprüfung
neu geschrieben, wenn
- homr in diesem Takt genau dieselben Noten hat (mit Oktave; ein gemeinsamer Notenkopf darf ein-
  oder zweimal zählen) und homrs Taktstriche in diesem System nicht umgruppiert wurden,
- der Rhythmus der Nachprüfung Stimme für Stimme dem der ersten Lesung gleicht (Silben, Bögen und
  gedruckte Vorzeichen bleiben an ihrer Stelle),
- keine der beiden Lesungen einen Akkord enthält.
Die Zelle gilt danach als bestätigt (bei kreuzenden Stimmen weiter als `crossing` markiert).
Kosten: keine, die Nachprüfung wird schon heute gefragt.

(Eingebaut, siehe Kopf.)

## Nachrechnung ohne Modellkosten (`replay_div.py`, Ausgabe in `replay_output*.txt`)

Gespeicherte Lesungen, gespeicherte homr-Ergebnisse und gespeicherte Antworten der Nachprüfung
(`homr/divided_checks.json`), neu durch `second_channel` geschickt.

| Lauf | Zellen neu geschrieben | Fehler vorher → nachher | davon Scarborough Fair | Hymn of Acxiom |
|---|---|---|---|---|
| 2026-12-13_v21 (3 Stücke) | 11 | 87 → 53 | 46 → 12 | – |
| 2026-12-13_v20 (14 Stücke) | 12 | 316 → 291 (98,80 → 98,89 %) | 58 → 34 | 19 → 18 |
| 2026-12-13_v16 (14 Stücke) | 6 | 205 → 193 (99,22 → 99,27 %) | 17 → 6 | 55 → 54 |
| 2026-12-13_pdf-smoke (3 PDFs) | 0 | 2 → 2 | – | – |

In den beiden älteren Läufen 2026-12-12_var-a/-b griff die Regel je 8-mal, ebenfalls nur mit
weniger Fehlern (die Gesamtzahlen dort sind nicht vergleichbar, die Auswertung passt nicht zum
Ablageformat dieser Läufe). Kein Stück wurde in irgendeinem Lauf schlechter; betroffen waren nur
Scarborough Fair und Hymn of Acxiom. Fehler außerhalb der Markierung: unverändert.

Die v20-Zahl 316 ist der Stand mit der Tonart-Regel aus v21 nicht eingerechnet; es zählt die
Differenz.

## Was offen bleibt

- Takt 158 (p8s3) bleibt falsch: homr hat dort eine Note zu wenig, also keine Übereinstimmung.
- Scarborough Fair v20 hat danach noch 34 Fehler (nicht einzeln untersucht).
- Takt 155 (nicht geteilt, As als C gelesen) fällt nicht unter diese Regel.
- Nur nachgerechnet, kein echter Lauf mit der Regel.
- Belegt fast nur an einem Stück: 21 verschiedene Takte, 20 davon in Scarborough Fair.
- homr sichert die Noten des Takts, nicht Reihenfolge und Stimme; Vorzeichen bleiben an ihrer Position.
