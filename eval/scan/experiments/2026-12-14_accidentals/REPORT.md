# Unplausible Vorzeichen (eingebaut als harness-v24)

Stand 2026-12-14. Gruppe D der Chilly-Fehler (siehe `../2026-12-14_nocrop/REPORT.md`): 16
Vorzeichen-Fehler, die einzigen außerhalb der grauen Markierung.

## Regeln (`scoretext.implausible_accidentals`, aufgerufen in `runners/harness.py`)

Die Lesung des Modells (ScoreText mit gedruckten Vorzeichen) wird vor der zweiten Lesung geprüft:

- **R1:** Ein b auf einem Ton, der an dieser Stelle erhöht ist (Tonart oder früheres Zeichen im
  Takt), wird zum Auflösungszeichen. Chilly T. 68: Die Tonart wechselt zu drei Kreuzen, die
  Auflösungszeichen vor C (Tenor) und G (Bass) las das Modell als b.
- **R2:** Doppel-b wird b, Doppelkreuz wird Kreuz. Chilly T. 64 und 81 Alt: ein b als Doppel-b
  gelesen.
- **Verworfen, R3:** Kreuz auf einem erniedrigten Ton → Auflösungszeichen. Bohemian Rhapsody
  druckt 7 solche Kreuze, und in den Läufen griff die Regel einmal, und zwar falsch.

Die umgeschriebenen Noten werden nicht markiert. Jede Änderung steht im Laufprotokoll
(`fixes`: „pXsY accidental mN Stimme: alt -> neu (R1/R2)“).

## Vermerk: was wir uns dabei gedacht haben

Auf Wunsch des Besitzers, falls das später Probleme macht:

- **Warum es sicher schien:** In allen 17 Vorlagen (1516 gedruckte Vorzeichen) kommt kein
  einziges Doppel-Vorzeichen vor und kein b auf einem erhöhten Ton. Schreibt das Modell so etwas,
  hat es ein Zeichen falsch gelesen.
- **Wie dünn der Beleg ist:** Auf 9 gespeicherten Läufen griff die Regel 10-mal, jedes Mal
  richtig, aber alles in einem Stück (Chilly, T. 64, 68 und 81).
- **Wo es falsch werden kann:**
  - echte Doppel-Vorzeichen (Spätromantik, Jazz, enharmonische Schreibweise);
  - ein b, das einen erhöhten Ton wirklich um zwei Halbtöne senkt;
  - ein Vorzeichen, das per Haltebogen aus dem Vortakt kommt (Bögen verfolgt die Regel nicht).
- **Woran man es merkt:** Im Laufprotokoll stehen alle Änderungen. Wenn ein Stück an einer
  solchen Stelle falsch ist, dort zuerst nachsehen.
- **Abschalten:** die beiden mit „harness-v24“ vermerkten Aufrufe in `runners/harness.py`
  überspringen (`_fix_accidentals` im Systemweg, `implausible_accidentals` im Ganzseitenweg für PDFs).

## Nachrechnung ohne Modellkosten (`replay_accidentals.py`, mit dem eingebauten Code)

Auf harness-v23 aufgesetzt; `ACC=0` schaltet v24 ab und ergibt die v23-Zahlen.

| Lauf | Fehler v23 → v24 | außerhalb der Markierung |
|---|---|---|
| 2026-12-14_step3 | 106 → 97 | 34 → 25 |
| 2026-12-13_v21 | 79 → 75 | 4 → 0 |
| 2026-12-13_v20 | 297 → 291 | 144 → 138 |
| 2026-12-13_v16 | 195 → 188 | 83 → 76 |
| 2026-12-12_v14 | 394 → 393 | 51 → 50 |
| final-none, dev-a, structure, pdf-smoke | unverändert | unverändert |

Zusammen 27 Fehler weniger, keiner mehr. **Chilly im Schritt-3-Lauf: 66 (v22) → 46 (v23) → 37
(v24), also 99,17 %.** Damit liegen nachgerechnet alle 14 Entwicklungsfotos über 99 %.

## Was offen bleibt

- Zwei Fehlerstellen der Gruppe D bleiben (T. 63 Alt, T. 95 Bass, 7 Fehler): Dort liegt das
  Modell eine Stufe daneben, homr hat die richtige Stufe, übersieht aber das Auflösungszeichen.
- Nur nachgerechnet, kein echter Lauf mit v24.
