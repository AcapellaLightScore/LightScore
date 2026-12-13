# Nachtbericht 11./12.12.2026

![Übersicht](uebersicht.png)

## Nachtrag vom Vormittag: ein Lauf mit dem Endstand

Alle 14 Stücke liefen einmal mit demselben Code in der günstigen Einstellung, Scarborough Fair mit den neuen Fotos. Die Tabelle je Stück steht im README im Abschnitt „Lauf mit dem Endstand“.

- **14 Stücke, 20 769 Noten:** 97,53 % (514 Fehler), 14,9 % markiert, außerhalb der Markierung 99,62 % (67 Fehler), 1,22 ct pro System.
- **Die 13 Stücke der Nacht:** 97,73 % statt der zusammengesetzten 98,15 % weiter unten. Der Unterschied ist Schwankung zwischen Läufen und bestätigt den Vorbehalt dazu.
- **Scarborough Fair:** 96,3 %, alle 28 Systeme gefunden.
- **Neu behoben (harness-v12):** Terra schreibt gelegentlich eine Stimme in einem ganzen System eine Oktave daneben. Das wird jetzt aus der zweiten Lesung korrigiert. Kostenlos nachgespielt: Space Oddity 55 → 6 Fehler, sonst nichts verändert, zusammen 97,76 %.
- **Abrechnung:** Der Lauf kostete 2,40 $, insgesamt sind es damit 11,67 $.

Die Grafik zeigt noch die Läufe der Nacht.

## Das Ergebnis in Kürze

- **Chilly** (Fotos) steht bei **99,6 %** für 0,27 $ (günstige Einstellung, 5 Fehler außerhalb der Markierung) bzw. 99,55 % für 0,56 $ (bisherige Einstellung, 1 Fehler außerhalb). Am Abend des 11.12. waren es 76,3 %.
- **Alle 13 brauchbaren Stücke des Entwicklungssatzes** zusammen (17 868 Noten):

| Einstellung | Genauigkeit | markiert | Genauigkeit außerhalb der Markierung | Kosten pro System |
|---|---|---|---|---|
| Denkaufwand mittel (bisher) | 98,42 % (282 Fehler) | 12,6 % | 99,89 % (17 Fehler) | 1,84 ct |
| **ohne Denkschritt** (neu) | 98,15 % (331 Fehler) | 12,7 % | 99,65 % (55 Fehler) | **1,09 ct** |

- Bei 98,5 % oder mehr liegen 11 von 13 Stücken (mittel) bzw. 10 von 13 (ohne Denkschritt). Bei 99 % oder mehr sind es 8 bzw. 10.
- **Die Zeile „ohne Denkschritt“ enthält für zwei Stücke einen Wiederholungslauf.** Mit den ersten Läufen wären es 356 statt 331 Fehler, also 98,0 % (siehe „Vorbehalte“).
- Das Kostenziel von etwa 1,3 ct pro System (20 ct für 15 Systeme) ist mit der günstigen Einstellung erreicht. Ohne zwischengespeicherte Anfragen gerechnet sind es etwa 1,2 statt 1,09 ct (siehe „Vorbehalte“).
- Das Genauigkeitsziel von 99 % ist über alle Stücke noch nicht erreicht. Es scheitert an zwei Stücken: I Sing (86–93 %) und Crucifixus (91–94 %).

## Was sich über Nacht geändert hat

### 1. Notenzeilen-Suche und Begradigung (staffwarp-v5 → v6)

- Spurstücke einer Notenzeile werden über Falten hinweg verbunden. Vorher wurden Zeilen, die eine Falte in Stücke unter 35 % der Breite zerteilte, ganz verworfen.
- Eine dritte Entzerr-Stufe und ein „Nachziehen“ des begradigten Bildes kamen dazu.
- Die Normal-Prüfung sieht jetzt ins Bild, statt nur der eigenen Spur zu glauben.
- Wirkung bei Chilly: p6s1 46 → 1 Fehler, p4s1 39 → 4, p4s4 31 → 0, p2s1 11 → 0.
- Bild: `v6_chilly_p6s1.jpg` (vorher / nachher).

### 2. Markierung pro Takt und Stimme statt pro System (harness-v11)

- Eine Zelle gilt als abgesichert, wenn homr sie Note für Note bestätigt, oder wenn der Schiedsrichter auf einem normalen Bild homr recht gibt und der Rhythmus übereinstimmt. Alles andere wird mit Grund markiert.
- Gleicher Lauf, beide Regeln (Chilly v5, nachgespielt): pro Zelle 10,5 % markiert mit 7 Fehlern außerhalb, pro System 21,9 % mit 9 Fehlern außerhalb.
- Im Lauf mit v6 und der neuen Regel: 6,2 % markiert, außerhalb 1 Fehler auf 4159 Noten. Dieser Gewinn kommt von Begradigung und Markierung zusammen.
- Butterfly: 18 % markiert, außerhalb kein Fehler.

### 3. Drei Struktur-Fehler, gefunden durch die Gegenprobe auf neuen Stücken

| Fehler | Stück | vorher | nachher |
|---|---|---|---|
| Fotos nicht in Seitenreihenfolge | Radio | 56,7 % | 98,8 % |
| Fotos nicht in Seitenreihenfolge, Taktnummern falsch gelesen | Crucifixus | 49,9 % | 90,7 % |
| Schiefe Seite: Notenzeilen dem falschen System zugeordnet | Hymn of Acxiom | 79,9 % | 98,5 % |
| Zwei Systeme mit derselben Taktnummer: ein Takt ging verloren | Love of my Life | 98,5 % | 100 % |
| dasselbe | Butterfly | 97,1 % | 99,0 % |

Bilder: `hymn_p2_overlay.jpg` (alle 20 Notenzeilen gefunden, die Zuordnung war das Problem), `crucifixus_p2_overlay.jpg` (oberes System nicht gefunden).

**Einschränkung zu den beiden letzten Zeilen:** In den Wiederholungsläufen trat die doppelte Taktnummer nicht wieder auf. Die „nachher“-Werte zeigen also nicht die Korrektur bei der Arbeit. Kostenlos nachgespielt auf den fehlerhaften Läufen behebt sie den Fehler: Love of my Life 98,5 → 100 %, Butterfly 97,1 → 99,3 %.

### 4. 14 von 21 bestätigten Fehlern aus dem Gegenlesen behoben

Zehn weitere Instanzen haben den Code gegengelesen und vier Fragen untersucht. Die Gegenleser fanden 21 Fehler, alle von einer zweiten Instanz bestätigt. 14 habe ich behoben, 7 mit geringer Wirkung sind offen (in `workflow_result.json`). Die wichtigsten:

- Die Hilfslinien für Tenor-Zeilen im Schiedsrichter-Ausschnitt waren eine Oktave zu tief beschriftet.
- Triolen aus homr wurden nie erkannt.
- Ein Fehler im optionalen zweiten Kanal konnte die bereits bezahlte Transkription verwerfen.
- Die Metrik mit Markierung zählte fehlende Takte nicht mit und ordnete bei gleichnamigen Stimmen falsch zu.

Die vier Untersuchungsberichte liegen in den Unterordnern (`*/REPORT.md`), die Funde des Gegenlesens in `workflow_result.json`.

### 5. Kosten: Transkription ohne Denkschritt

- Die Transkription läuft mit `none` statt `medium`. homr und die Markierung sichern ab.
- Chilly: 0,56 $ → 0,27 $ bei gleicher Genauigkeit (99,55 % / 99,64 %).
- Schwächer wird es bei schwierigen Bildern: I Sing 92,7 → 86,1 %, Hymn 98,5 → 97,9 %. Außerhalb der Markierung steigen die Fehler von 17 auf 55, davon 36 bei I Sing.

## Was nicht funktioniert hat

- **Neu-Lesen unbestätigter Zellen:** hilft bei Chilly, schadet bei Butterfly (99,00 → 98,90 %). Nicht eingebaut. Bei Chilly stieg das Ergebnis im Test von 99,55 auf 99,86 %. Etwa die Hälfte davon kam aber von erneuten Schiedsrichter-Entscheidungen im selben Test. Das Neu-Lesen allein bringt etwa 99,7 %.
- **Begradigen in Dritteln:** verworfen, die Teilstücke hängen um eine Linie versetzt aneinander.
- **Stufe „minimal“:** gibt es bei diesem Modell nicht (Fehlversuch, etwa 9 ct).

## Offene Punkte, nach Wirkung geordnet

1. **I Sing You Sing (86–93 %).** Rhythmus-Fehllesungen (überlesener 2/4-Takt, Punktierungen) und ein verschmiertes System. 42 % sind markiert. Hier hilft homr nicht, weil wir von homr nur Tonhöhen übernehmen.
2. **Crucifixus, ein System.** Stark zerknittert und perspektivisch verkleinert, 4 von 8 Zeilen werden nicht gefunden. Die Fehler dort sind markiert (im günstigen Lauf liegt 1 Fehler an anderer Stelle außerhalb).
3. **Oktavfehler einer Stimme in einem System** (We Will Rock You, Bass, 26 Noten im ersten günstigen Lauf). Sie werden jetzt markiert. Das ist per Test und kostenlosem Nachspielen belegt, nicht durch einen bezahlten Lauf, denn im Wiederholungslauf trat der Fehler nicht wieder auf. Automatisch korrigieren ließe es sich, weil homr über alle Systeme hinweg dieselbe Oktave liest.
4. **Vorzeichen in bestätigten Zellen.** homr bestätigt nur die Linienlage. Ein falsch gelesenes Vorzeichen bleibt unmarkiert (Chilly m81).
5. **Mondlicht:** Text-Genauigkeit nur 60 % (mittel) bzw. 80 % (ohne Denkschritt), nicht untersucht.

## Hinweise zum Datensatz

- **Scarborough Fair:** Die 7 Fotos decken das Stück nicht ab (Sprung von Takt 23 auf Takt 77, das GT hat 201 Takte). Als Foto-Test so nicht brauchbar.
- **Radio und Crucifixus:** Die Fotos liegen nicht in Seitenreihenfolge im Ordner. Der Harness sortiert jetzt selbst.

## Vorbehalte

- **Einzelläufe mit deutlicher Schwankung.** Jede Zahl stammt aus einem Lauf. We Will Rock You lag in zwei Läufen derselben günstigen Einstellung bei 97,1 % und 99,9 %, weil Terra einmal den Bass eine Oktave zu tief schrieb. Auf alle 13 Stücke gerechnet sind das 0,14 Punkte. Unterschiede von wenigen Zehntelpunkten zwischen den Einstellungen sind deshalb nicht belastbar.
- **Zwei Stücke der günstigen Zeile sind Wiederholungsläufe.** Love of my Life lag im ersten Lauf bei 36 %, weil meine in dieser Nacht eingebaute Prüfung der Seitenreihenfolge richtig liegende Seiten vertauschte. Das war mein Fehler, er ist behoben. Bei We Will Rock You ist der bessere zweite Lauf Zufall, keine Wirkung der Korrektur. Mit den ersten Läufen läge die günstige Zeile bei 98,0 %.
- **Kaum eine Zahl wurde mit dem endgültigen Code gemessen.** Die Korrekturen kamen im Lauf der Nacht nacheinander dazu. Mit dem letzten Stand liefen nur die beiden Wiederholungen. Ein vollständiger Lauf über alle Stücke mit dem Endstand steht aus (etwa 2 $ in der günstigen Einstellung).
- **Abstimmung an den Daten.** Die Schwellen der Begradigung und die Markierungsregel wurden an Chilly, Butterfly und I Sing eingestellt. Die Struktur-Korrekturen wurden an Radio, Crucifixus, Hymn, Love of my Life und We Will Rock You entwickelt. Wirklich unberührte Gegenproben sind fünf Stücke: Nachtigall, Everybody Wants to Be a Cat, Mondlicht, Space Oddity und Walking in the Air.
- **Testsatz.** Für die beiden Test-Stücke gab es keine Modell-Läufe. Die Gegenleser haben aber deren Ground-Truth-Dateien geladen, um den Fehler der Metrik bei gleichnamigen Stimmen nachzustellen.
- **Kosten der günstigen Einstellung.** In diesen Läufen waren Anfragen teilweise zwischengespeichert, bei den beiden Wiederholungen auch die Transkription. Ohne das liegen die Kosten bei etwa 1,14 bis 1,19 ct pro System statt 1,09. Auch die Zeile „mittel“ ist bei fünf Stücken leicht begünstigt.
- **homr ist AGPL-lizenziert.** Für LightScore ist das noch zu klären.

## Zahlen je Stück

„mittel“ und „ohne“ meinen den Denkaufwand der Transkription. Welcher Lauf je Stück zählt, steht in `final_runs.json`.

| Stück | Noten | mittel: Genauigkeit | mittel: ct/System | ohne: Genauigkeit | ohne: Fehler | ohne: markiert | ohne: Fehler außerhalb | ohne: ct/System |
|---|---|---|---|---|---|---|---|---|
| everybody-wants-to-be-a-cat | 779 | 99,36 % | 1,5 | 100,00 % | 0 | 0,0 % | 0 | 1,1 |
| love-of-my-life | 782 | 100,00 % | 1,0 | 100,00 % | 0 | 0,0 % | 0 | 0,4 |
| walking-in-the-air | 1076 | 100,00 % | 1,5 | 100,00 % | 0 | 0,0 % | 0 | 1,0 |
| we-will-rock-you | 892 | 100,00 % | 1,8 | 99,89 % | 1 | 19,4 % | 0 | 0,6 |
| nachtigall | 438 | 99,77 % | 1,7 | 99,77 % | 1 | 0,2 % | 0 | 0,9 |
| chilly | 4434 | 99,55 % | 2,3 | 99,64 % | 16 | 5,8 % | 5 | 1,1 |
| space-oddity | 1324 | 98,72 % | 1,9 | 99,62 % | 5 | 1,7 % | 4 | 0,8 |
| butterfly | 2005 | 99,00 % | 2,1 | 99,30 % | 14 | 17,5 % | 0 | 1,6 |
| mondlicht | 1095 | 99,36 % | 1,6 | 99,27 % | 8 | 32,1 % | 1 | 1,0 |
| radio | 1876 | 98,77 % | 1,8 | 99,15 % | 16 | 9,4 % | 0 | 1,2 |
| hymn-of-axciom | 965 | 98,55 % | 1,5 | 97,93 % | 20 | 23,8 % | 8 | 1,1 |
| crucifixus | 732 | 90,71 % | 1,5 | 93,72 % | 46 | 12,2 % | 1 | 1,5 |
| i-sing-you-sing | 1470 | 92,72 % | 2,9 | 86,12 % | 204 | 42,0 % | 36 | 1,6 |

## Abrechnung

Siehe `BUDGET.md`: 9,27 $ von 10 $.

## Stand im Repository

- Alles ist lokal in Git gesichert, 227 Tests laufen.
- Zwei weitere Instanzen haben diesen Bericht gegen die Daten und den Code geprüft (`report_verification.json`). Ihre Einwände sind hier eingearbeitet.
- Fehlgeschlagene Zeilen der Stufe „minimal“ stehen als 0-%-Läufe in `runs/results.jsonl` (Lauf `2026-12-12_minimal`).
