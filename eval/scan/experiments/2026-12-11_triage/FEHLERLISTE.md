# Fehlerliste nach System (2026-12-11)

## Grundlage

- **Läufe:** Chilly, Butterfly (zwei +homr-Läufe) und I Sing (isys-v6). Alle mit Fotos, Terra medium und warp.
- **Fehler:** Jeder Notenfehler (ohne Text) wird dem System zugeordnet, in dem er liegt.
- **Normal-Prüfung:** Jedes System wird auf dem Bild geprüft, das das LLM tatsächlich gelesen hat. Als „normal“ gilt es, wenn alle Notenzeilen gefunden sind, Krümmung und Schräglage unter 1 Linienabstand liegen und die Linien auf über 60 % der Breite erkannt werden.
- **Neu erzeugen:** `uv run python experiments/2026-12-11_triage/catalogue.py`. Das Ergebnis pro System steht in `systems.json`.
- **Hinweis:** Die Notenzahl zählt hier auch Pausen mit. Die Prozentwerte sind deshalb nur zum Vergleich gedacht und nicht mit der Benchmark-Metrik gleichzusetzen.

## Ergebnis

| Stück | normal | nicht normal |
|---|---|---|
| Chilly | 10 Systeme, 6 Fehler (99,7 %) | 14 Systeme, 1035 Fehler (68,6 %) |
| Butterfly | 25 Systeme, 83 Fehler (98,0 %) | 3 Systeme, 12 Fehler (97,5 %) |
| I Sing | 12 Systeme, 239 Fehler (86,2 %) | 1 System, 78 Fehler (46,2 %) |
| **alle** | **47 Systeme, 96,0 %** | **18 Systeme, 71,2 %** |

## Fehlerarten

| Art | normal | nicht normal |
|---|---|---|
| Rhythmus (Dauer, fehlende oder zusätzliche Noten) | **234** | 62 |
| Tonhöhe 1 Stufe | 39 | **631** |
| Tonhöhe 2 Stufen | 3 | 198 |
| Tonhöhe 3+ Stufen | 4 | 174 |
| Vorzeichen | 15 | 45 |
| Haltebogen | 27 | 9 |
| Takt- oder Tonart | 6 | 5 |

## Folgerung: zwei getrennte Probleme

1. **Nicht normale Systeme → Tonhöhe.** Gelingt die Begradigung nicht, liest Terra die Tonhöhen falsch, meist um 1–2 Stufen. Der Rhythmus bleibt fast immer richtig. Hebel: das Bild normal machen, also die Begradigung reparieren. Gelingt das nicht, wird das System als unsicher markiert.
2. **Normale Systeme → Rhythmus.** Auf geraden Bildern sind Tonhöhen fast immer richtig. Die verbleibenden Fehler sind Rhythmus und Haltebögen.
   - Ein großer Teil stammt aus einem einzigen System: I Sing p4s1 hat 182 Rhythmusfehler, vermutlich einen verschobenen Takt.
   - Hebel: Rhythmus-Prüfungen und ein zweiter Rhythmus-Kanal. homr hilft hier bisher nicht, weil wir nur seine Tonhöhen nutzen.

## Nicht normale Systeme bei Chilly

Die meisten haben starke Krümmung (bend 4–7 Linienabstände) oder fehlende Notenzeilen. Seite 5 ist zusätzlich stark schräg (tilt 25–29).

Systeme: p1s4, p2s1, p2s3, p2s4, p3s1, p3s4, p4s1, p4s4, p5s1–4, p6s1, p6s4. Mit Abstand die meisten Fehler haben p5s1 (165), p5s2 (161) und p4s4 (123).

**Achtung:** Diese Bilder stammen aus dem Lauf vor staffwarp-v3. Die neue Begradigung bekommt laut Seitenprüfung 17 statt 13 Systeme gerade.

## Die Normal-Prüfung als Schranke

Die Prüfung trennt die Fälle sehr scharf, besonders bei Chilly (99,7 % gegen 68,6 %). Sie eignet sich deshalb direkt als Qualitätsschranke im Harness:
- Ein nicht normales System bekommt eine gezielte Reparatur.
- Gelingt die Reparatur nicht, werden seine Tonhöhen als unsicher markiert.
