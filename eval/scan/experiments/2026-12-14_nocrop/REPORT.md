# Unprüfbare Streitfälle: homr statt Modell (eingebaut als harness-v23)

Stand 2026-12-14. Anlass: Chilly war im Lauf `2026-12-14_step3` das einzige Entwicklungsstück
unter 99 % (98,51 %, 66 Notenfehler).

## Chillys 66 Notenfehler nach Ursache

| | Ursache | Fehler | Takte (Stimme) | grau markiert |
|---|---|---|---|---|
| A | Streitfall ohne Prüfausschnitt: die Lesung des Modells bleibt, homr hatte recht | 21 | 36 (S1), 94 (T, B), 96 (S1) | ja |
| B | Schiedsrichter wählt das Modell; im Ausschnitt liegen die Hilfslinien gerade auf einer gebogenen Notenzeile | 11 | 72 (A), 31 (A) | ja |
| C | keine brauchbare homr-Lesung, Modell eine Stufe daneben | 18 | 33 (S1), 96 (B), 28 (A) | ja |
| D | Vorzeichen: Auflösungszeichen als b gelesen (68 T/B), b als Doppel-b (64, 81 A), Auflösungszeichen von beiden übersehen (63 A, 95 B) | 16 | | nein |

Alle 16 Fehler außerhalb der Markierung sind Vorzeichen (D).

## A im Detail

Ein Streitfall (Modell und homr: gleicher Rhythmus, andere Tonhöhen) geht an den Schiedsrichter
mit einem Ausschnitt der Notenzeile. Lässt sich kein Ausschnitt bauen (Notenzeilen nicht
verfolgt; homr-Positionen fehlen, laufen rückwärts oder passen nicht zu den Taktstrichen), hieß das
Urteil `nocrop` und die Lesung des Modells blieb stehen. Bei Chilly: T. 36 S1 (homr ohne Position
für die letzten Ereignisse), T. 94 T (homr-Noten reichen über den nächsten Takt hinaus), T. 94 B und
T. 96 S1 (x läuft rückwärts, zwei Stimmen).

Gegen die Vorlage gezählt (alle `nocrop`-Streitfälle mit gleichem Rhythmus in 11 gespeicherten
Läufen): mit der Lesung des Modells 121 falsche Noten, mit der von homr 21. Fast alle Fälle liegen
in Chilly; daneben Space Oddity, Scarborough Fair, Hymn of Acxiom, Everybody Wants to Be a Cat,
Butterfly, I Sing You Sing.

## Regel (harness-v23)

`arbiter.take_unchecked`: Ein `nocrop`-Streitfall mit gleichem Rhythmus, der nicht zu einer
systemweiten Abstimmung gehört, übernimmt homrs Tonhöhen. Vom Modell gedruckte Vorzeichen bleiben
wie bei jedem homr-Urteil auf der Note. Die Zelle bleibt markiert (Status `unchecked`, „readings
disagree, second reading taken unchecked“). Anderer Rhythmus: unverändert `nocrop`. Kosten: keine.
Tests: `tests/test_arbiter.py` (beide Fälle).

## Nachrechnung ohne Modellkosten (`replay_nocrop.py`)

`log.json` enthält den Text nach dem Schiedsrichter. Die Nachrechnung schickt ihn mit den
gespeicherten Urteilen (je Takt und Stimme) und ohne die Nachprüfung geteilter Zellen noch einmal
durch `second_channel`; nur die neue Regel kann den Text dann noch ändern. Ohne Regel (`RULE=0`)
ergibt sie genau die gespeicherten Fehlerzahlen.

| Lauf | Fehler ohne → mit Regel | geändert |
|---|---|---|
| 2026-12-14_step3 (18 Aufträge) | 126 → 106 (99,60 → 99,67 %) | Chilly 66 → 46 |
| 2026-12-13_v21 (3 Stücke) | 87 → 79 | Chilly 22 → 14 |
| 2026-12-13_v20 (14 Stücke) | 316 → 297 | Chilly 175 → 164, Scarborough 58 → 51, Hymn 19 → 18 |
| 2026-12-13_v16 (14 Stücke) | 205 → 195 | Chilly 23 → 13 |
| 2026-12-12_v14 | 406 → 394 | Chilly 49 → 37 |
| 2026-12-12_dev-a | 400 → 386 | Cat 5 → 0, Space Oddity 17 → 8 |
| 2026-12-12_final-none | 471 → 473 | Chilly 46 → 44, **I Sing You Sing 166 → 170** (T. 18 S1) |
| 2026-12-13_structure, 2026-12-13_pdf-smoke | unverändert | |

Zusammen 81 Fehler weniger, einmal ein Stück schlechter. Fehler außerhalb der Markierung:
unverändert (die Zellen waren schon markiert). Die Läufe `2026-12-12_var-a/-b` passen nicht zum
Ablageformat der Nachrechnung.

## Was offen bleibt

- Chilly liegt danach bei 98,96 % (46 Fehler), also noch knapp unter 99 %. Bei 4434 Noten
  erlaubt das Ziel höchstens 44 Fehler.
- B (Hilfslinien auf gebogener Zeile) und D (Vorzeichen) sind nicht angegangen. Ideen: bei
  stark gebogenen Zeilen die Hilfslinien weglassen oder der Krümmung folgen lassen; ein b auf
  einem von der Tonart erhöhten Ton als Auflösungszeichen lesen; Doppel-b prüfen. Beides zuerst
  an allen 17 Vorlagen nachzählen.
- Nur nachgerechnet, kein echter Lauf mit v23.
