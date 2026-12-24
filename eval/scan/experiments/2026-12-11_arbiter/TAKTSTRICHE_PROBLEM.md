# Problem-Inventur: Taktstrich-Erkennung auf fotografierten Chorpartituren

> **Nachtrag 2026-12-11:** Weitgehend gelöst, ohne Taktstriche. homr schreibt für jede Note und Pause die Bildposition in sein MusicXML (`<!-- imgpos: x, y -->`). Der Schiedsrichter-Ausschnitt wird jetzt um diese Positionen gelegt, mit Prüfungen auf Reihenfolge, Nachbartakte und richtige Notenzeile. Die Taktstriche dienen nur noch als Rückfall, wenn keine Positionen vorliegen. Siehe README, Abschnitt „Ortung über homrs Notenpositionen“.

Stand: 2026-12-11. Das Dokument soll für sich allein verständlich sein und dient als Vorlage für ein anderes Modell oder einen anderen Menschen, der Lösungsideen beitragen soll. Es beschreibt meinen Wissensstand: Fakten (gemessen), Annahmen (nicht geprüft) und Ideen (nicht gebaut) sind jeweils als solche gekennzeichnet.

---

## 1. Hintergrund: worum es insgesamt geht

- **Projekt:** Benchmark für Notenerkennung (OMR) für eine A-cappella-App. Nutzer fotografieren Chorpartituren mit dem Handy; daraus soll eine korrekte digitale Partitur (MusicXML) werden.
- **Ziel:** 99,9 % Notengenauigkeit („keine Note falsch“, oder unsichere Stellen ehrlich markieren). Kosten langfristig etwa 0,20 $ pro Stück (5–10 Seiten).
- **Hauptfall:** Handyfotos von gedruckten Partituren. Die Testfotos enthalten absichtlich Artefakte: Knicke, Wellen, Perspektive, Schatten, Flecken, Kritzeleien, teils zwei Seiten auf einem Foto.
- **Partituren:** Chorsätze mit 4–6 Notenzeilen pro System (z. B. S1, S2, A, T, B1, B2), Liedtext unter jeder Zeile, Violin-, oktavierter Violin- und Bassschlüssel, Taktwechsel (6/8 ↔ 3/8), Doppelstriche, Wiederholungen möglich.

### Pipeline (vereinfacht)

1. **Seitenvorbereitung:** Drehung, Begradigung (Deskew), Kontrast (CLAHE).
2. **Systeme finden:** Ein LLM-Aufruf liefert pro Seite die Systeme: obere und untere Kante als Anteil der Bildhöhe, Nummer des ersten Takts, Zahl der Notenzeilen.
3. **Bild pro System:** zwei Varianten.
   - **„crop“:** einfacher Ausschnitt über die volle Seitenbreite, beschnitten auf den Notenbereich, auf 2576 px lange Kante skaliert.
   - **„warp“:** jede Notenzeile wird entlang ihrer eigenen Linien begradigt (eigenes Modul `staffwarp`, siehe 3.1). Die Notenzeilen werden auf einer gemeinsamen x-Achse übereinander gestapelt und ebenfalls auf 2576 px skaliert. Das ist derzeit unsere Hauptvariante.
4. **Transkription:** Das LLM (GPT-6.1 Terra) liest jedes Systembild in ein eigenes Textformat (eine Zeile pro Takt, alle Stimmen), Reparaturrunde bei Unstimmigkeiten.
5. **Zweiter Kanal (neu):** homr, ein quelloffenes OMR-Programm (Transformer), liest dasselbe Systembild unabhängig.
   - Wo beide Lesungen dieselbe Folge von Noten und Pausen haben, die Tonhöhen aber abweichen, entsteht eine **Streitstelle**: ein Takt einer Stimme.
6. **Schiedsrichter (neu):** Pro Streitstelle wird **eine Notenzeile über einen Takt** ausgeschnitten.
   - Der Ausschnitt ist begradigt und auf 60 px pro Linienabstand vergrößert; die fünf Linien sind farbig nachgezeichnet und mit ihrer Tonhöhe beschriftet.
   - Ein kleiner LLM-Aufruf bekommt den Ausschnitt plus beide Lesarten und wählt „1“, „2“ oder „keine“.

**Hier sitzt das Problem:** Für Schritt 6 muss das Programm wissen, wo im Systembild der gesuchte Takt beginnt und endet. Das ermittle ich aus den **Taktstrichen**. Ohne verlässliche Taktgrenzen gibt es keinen Ausschnitt. Die Streitstelle bleibt dann so, wie das LLM sie gelesen hat, und wird nur als „unsicher“ markiert.

### Warum es zählt (gemessen)

- Auf der Butterfly-Partitur hat homr in Streitfällen zu rund 90 % recht, der Schiedsrichter mit gutem Ausschnitt entscheidet 89 von 102 Fällen richtig. Eine Streitstelle ohne Ausschnitt ist also meist ein Fehler, der stehen bleibt.
- Nachgespielte Läufe (Butterfly, 4 Läufe; I Sing you sing, 1 Lauf): Streitstellen ohne Ausschnitt.

| Lauf | Streitstellen | davon ohne Ausschnitt | Notengenauigkeit jetzt | wenn homr bei allen Stellen übernommen würde |
|---|---|---|---|---|
| Butterfly a, warp | 38 | 8 | 97,9 % | ~99,0 % |
| Butterfly a, crop | 14 | 1 | 97,5 % | – |
| Butterfly b, warp | 14 | 2 | 99,1 % | – |
| Butterfly b, crop | 30 | 3 | 96,9 % | – |
| I Sing, crop | 13 | **9** | 92,4 % | (homr dort oft falsch) |

- Bei I Sing hängt fast der ganze mögliche Gewinn des zweiten Kanals an diesem Schritt.

---

## 2. Die Bilder

- **Systembild (Eingabe):** etwa 2576 × 900–1150 px, Graustufen-JPEG.
  - Linienabstand im Bild etwa 12–14 px.
  - Ein System hat 4–9 Takte.
- **Typische Störungen:**
  - Perspektive: Taktstriche stehen schräg, je nach Lage bis etwa 5–10°.
  - Krümmung der Seite (Welle).
  - Schatten (dunkle Zonen über halbe Systeme).
  - Flecken, Kritzeleien.
  - Unschärfe bei Doppelseitenfotos (eine Seite auf etwa 2000 px Breite).
- **Notensatz:**
  - In beiden Testpartituren gehen die Taktstriche durch alle Notenzeilen des Systems durch (Chorsatz mit durchgezogenen Strichen). **Annahme:** Das ist nicht bei allen Chorpartituren so. Häufig sind die Striche nur pro Notenzeile gezogen, und zwischen den Zeilen steht Liedtext.
  - Am linken Rand stehen eine geschweifte oder eckige Klammer sowie ein durchgehender System-Anfangsstrich.
  - Doppelstriche vor Taktwechseln, dahinter gestapelte Taktartziffern (3/8, 6/8). Diese Ziffernstapel haben ebenfalls fast senkrechte Kanten.
  - Notenhälse sind etwa 3,5 Linienabstände lang, also fast so lang wie eine Notenzeile (4 Abstände). Ganze Pausen und Taktpausen kommen in leeren Takten vor; dort gibt es außer dem Taktstrich kaum senkrechte Elemente.
  - Bindebögen und Balken kreuzen Taktstriche.

---

## 3. Heutiger Algorithmus (Fakten aus dem Code)

### 3.1 Notenzeilen finden (`scaneval/staffwarp.py`, `trace_staves`)

- **Linienmaske:** adaptive Schwelle (Fenster 51, C = 12), dann Öffnung mit einem waagerechten Element 1 × 25 px. Übrig bleiben waagerechte Linien, aber auch Balken und Bögen.
- **Profile:** Das Bild wird in senkrechte Streifen von 32 px Breite zerlegt; pro Streifen entsteht ein Zeilenprofil.
- **Kamm-Filter:** Fünf Linien im Abstand s ergeben eine Antwort. Das schwächste der fünf Maxima minus die Tinte zwischen den Linien. Der Linienabstand s wird global geschätzt, dann pro Streifen fein angepasst.
- **Verfolgung:** Kandidaten werden von Streifen zu Streifen zu Spuren verbunden. Lange Spuren (mindestens 35 % der Breite) werden nach beiden Seiten mit Vorhersage verlängert, dann geglättet.
- **Ergebnis pro Notenzeile:** Mittellinie y(x) und Linienabstand s(x) entlang der x-Achse.
- **Bekannte Schwäche:** Eine Notenzeile direkt am Bildrand oder unter starkem Schatten wird manchmal nicht gefunden. Bei Butterfly p3s1 fehlte die oberste Zeile. Ich ergänze dann eine fehlende Zeile, indem ich die Nachbarzeile um den mittleren Zeilenabstand verschiebe. Das ist ungenau, wenn die Seite gekrümmt ist.

### 3.2 Begradigen (`rectify`)

- Jede Notenzeile wird so neu abgetastet, dass die fünf Linien waagerecht und genau 48 px auseinander liegen.
- Alle Notenzeilen eines Systems teilen **dieselbe lineare x-Abbildung**: x_neu = (x_alt − x0) · scale.
- **Wichtig:** Begradigt wird nur senkrecht, also y. Die perspektivische Verschiebung quer zu den Zeilen bleibt erhalten.
  - Ein Taktstrich, der im Foto schräg steht, liegt in der obersten Zeile an einer anderen x-Position als in der untersten.
  - Innerhalb einer Zeile bleibt er ebenfalls leicht schräg.

### 3.3 Taktstriche finden (`scaneval/arbiter.py`, `system_geometry`)

1. **Vorverarbeitung:** adaptive Schwelle (Fenster 31, C = 15) auf dem **Systembild**, nicht auf den begradigten Zeilen. Dann Öffnung mit einem senkrechten Element (1 × 1,5 Linienabstände). Übrig bleiben senkrechte Striche.
2. **Liniensegmente:** Hough-Transformation (`HoughLinesP`), Mindestlänge 3,6 Linienabstände, Lücken bis 0,6 Abstände. Nur Segmente, deren waagerechte Ausdehnung unter 25 % der senkrechten liegt (bis etwa 14° Neigung).
3. **Pro Notenzeile:** Ein Segment zählt, wenn es die ganze Zeile überspannt, von mindestens 1,8 Abständen über bis 1,8 Abstände unter der Mittellinie. Seine x-Position auf Höhe der Mittellinie wird in die begradigten Koordinaten umgerechnet.
4. **Abstimmung über das System:**
   - Alle x-Positionen aller Zeilen werden sortiert und zu Gruppen zusammengefasst (Abstand unter 1,2 Linienabständen).
   - Eine Gruppe gilt als Taktstrich, wenn mindestens die Hälfte der Notenzeilen einen Treffer innerhalb von 1,5 Abständen um den Gruppenmedian hat.
5. **Zusammenfassen:** Striche, die näher als 3,5 Abstände beieinander liegen, werden verschmolzen (Doppelstrich, Wiederholungszeichen).
6. **Klammer am Anfang:** Ist bei mindestens drei Strichen der erste Abstand kleiner als der halbe Median-Abstand, wird der erste Strich verworfen.
7. **Annahme der Takt-Grenzen** (`measure_bounds`), mit nm = Zahl der Takte des Systems laut LLM-Lesung:
   - Gefunden nm + 1 Striche: übernehmen.
   - Gefunden nm Striche: Es wird angenommen, dass genau einer fehlt. Ist rechts noch mehr als ein halber Takt Platz, wird das Bildende als letzter Strich ergänzt, sonst ein Strich einen Takt vor dem ersten.
   - Sonst: kein Ausschnitt.
8. **Ausschnitt:** Takt k liegt zwischen Strich k und k + 1, plus 25 % Rand links und rechts.

### 3.4 Welche Informationen zusätzlich verfügbar sind (bisher ungenutzt)

- **Taktzahl pro System:** von der LLM-Lesung und unabhängig von homr. homr liefert pro Notenzeile eine Liste von Takten; in 27 von 28 Systemen stimmte die Zahl der Notenzeilen, meist auch die Taktzahl.
- **Inhalt jedes Takts:** Noten, Dauern, Taktart, aus beiden Lesungen. Damit ist grob bekannt, wie „breit“ ein Takt im Notensatz sein müsste, etwa über die Zahl der Noten. **Annahme:** Die Taktbreite korreliert mit der Notenzahl der dichtesten Stimme.
- **homr:** Es erkennt Taktstriche intern (es gibt „barline“-Token), gibt in der Konsole aber **keine Koordinaten** aus. Es hat die Optionen `--write-staff-positions`/`--read-staff-positions` und `--debug`. Was diese genau ausgeben, ist ungeprüft. Möglicherweise lassen sich Taktstrich-Positionen aus dem Debug-Modus oder aus dem homr-Code gewinnen. Lizenz AGPL-3.0.
- **Rohes Systembild und begradigte Zeilen** inklusive Spurverlauf y(x) und s(x) jeder Notenzeile.
- **LLM-Aufrufe sind möglich,** kosten aber Geld; ein Aufruf mit kleinem Bild kostet etwa 0,1–0,2 Cent.

---

## 4. Messung (Fakten)

Geprüft an 41 Systembildern: Butterfly crop 14, Butterfly warp 14, I Sing crop 13. „Brauchbar“ heißt hier nur, dass die **Anzahl** der Striche zur Taktzahl passt.

| Bilder | brauchbar | nicht brauchbar |
|---|---|---|
| Butterfly crop | 12 | 2 (p2s2: 4 Striche für 6 Takte; p3s2: 6 für 7) |
| Butterfly warp | 8 | **6** (p1s3: 8 für 6; p2s2: 5 für 6; p2s3: 10 für 8; p3s2: 6 für 7; p4s1: 9 für 7; p5s2: 6 für 4) |
| I Sing crop | 11 | 2 (p1s3: nur 3 von 5 Notenzeilen gefunden; p4s1: 6 für 7) |

### Wichtiger Zusatzbefund: stille Fehler

Butterfly crop p1s2 zählt als „brauchbar“ (6 Striche für 6 Takte), ist aber falsch.

- Ein schräger Taktstrich (nach Takt 8) wurde **nicht** gefunden.
- Dafür wurden Doppelstrich und Taktartwechsel 6/8 → 3/8 → 6/8 als zwei getrennte Striche gezählt.
- Die Regel „einer fehlt, ergänze ihn am Ende“ ordnet dann mehrere Takte falsch zu. Der Schiedsrichter sieht in diesem System möglicherweise den falschen Takt.
- Die Zahl stimmt also nur zufällig. **Die Erfolgsquote in der Tabelle ist damit eine Obergrenze;** wie viele „brauchbare“ Systeme in Wahrheit falsche Grenzen haben, ist nicht gemessen.
- Bisher gibt es keine Prüfung der Lage, etwa ob ein Ausschnitt tatsächlich die erwarteten Noten enthält.

---

## 5. Beobachtete Fehlerursachen (aus den Beispielbildern)

### A. Schräge Taktstriche, quer zur Zeilenrichtung nicht korrigiert (zu wenige Striche)

- Durch die Perspektive wandert derselbe Taktstrich von der obersten zur untersten Notenzeile um 1–2 Linienabstände in x, nach rechts im Bild zunehmend.
- Die Abstimmung verlangt Übereinstimmung innerhalb von 1,5 Abständen um **einen** Median über alle Zeilen. Bei 6 Zeilen und starker Schräge zerfällt ein Strich in zwei Gruppen, von denen keine die Hälfte der Zeilen erreicht.
- Gesehen bei: Butterfly crop p2s2 (rechte Hälfte fehlt komplett), crop p1s2, crop p3s2.

### B. Falsche Treffer an den Rändern (zu viele Striche)

- Bei den warp-Bildern liegen Treffer außerhalb des Notenbereichs, z. B. bei x = −1030 und −927, also links vom Bildanfang.
- **Annahme:** Das sind Segmente aus dem Randbereich (Klammer, Stimmenbezeichnung, Bildrand der gestapelten Streifen), deren Umrechnung über die Spur der Notenzeile hinaus extrapoliert.
- Gesehen bei: warp p1s3, p5s2. Bei p1s3 waren bis auf diesen einen Treffer alle echten Striche richtig gefunden.

### C. Doppelstriche und Taktartwechsel (zu viele oder verschobene Striche)

- Vor einem Taktwechsel steht ein Doppelstrich, direkt dahinter ein Ziffernstapel (3/8), danach oft ein sehr kurzer Takt (ein 3/8-Takt) und wieder ein Doppelstrich mit 6/8.
- Die Verschmelzung (Abstand unter 3,5 Linienabständen) fasst manchmal echte Striche zusammen, nämlich den kurzen Takt, oder trennt einen Doppelstrich mit Ziffern in zwei.
- Gesehen bei: Butterfly crop p1s2, warp p2s3, warp p4s1.

### D. Fehlende Notenzeilen (gar keine Geometrie)

- I Sing crop p1s3: verschmiertes, fleckiges System, nur 3 von 5 Notenzeilen gefunden. Die Ergänzung greift nur bei genau einer fehlenden Zeile.

### E. Nähte im warp-Bild

- Das warp-Bild besteht aus gestapelten, einzeln begradigten Streifen mit Nähten zwischen den Notenzeilen.
- Ein Taktstrich ist darin nicht durchgehend, sondern an den Nähten versetzt (in den Bildern als Treppenstufen sichtbar).
- Meine Hough-Suche läuft auf diesem Bild erneut, nach erneuter Notenzeilen-Suche. **Annahme:** Das macht die warp-Variante anfälliger als crop (6 von 14 gegenüber 2 von 14 Fehlschlägen).

### F. Grundsätzliche Annahmen, die nicht immer gelten

- „Taktstriche gehen durch alle Zeilen“: gilt in den Testpartituren, nicht allgemein.
- „Hälse sind kürzer als eine Notenzeile“: knapp; ein Hals plus Balken kann die Zeile überspannen.
- „Die Taktzahl der LLM-Lesung stimmt“: meist, aber nicht immer.

---

## 6. Ideen zur Lösung (nicht gebaut, grob nach Aufwand)

1. **Ränder säubern:** Treffer außerhalb [0, Breite] und außerhalb des verfolgten Bereichs der Notenzeilen verwerfen. Klammer und Systemanfangsstrich gezielt erkennen (erster langer Strich links vom ersten Schlüssel). Behebt Fall B.
2. **Schräge Striche von Zeile zu Zeile verfolgen statt um einen Median zu sammeln:**
   - Treffer in Zeile i mit dem nächsten in Zeile i+1 verbinden, solange der Versatz klein ist (benachbarte Zeilen verschieben sich wenig).
   - Ein Strich zählt, wenn eine Kette durch die meisten Zeilen läuft. Alternativ pro Strich eine Gerade x(Zeile) anpassen.
   - Zielt auf Fall A.
3. **Horizontale Perspektive mitkorrigieren:** Die Begradigung um eine Scherung erweitern, sodass Taktstriche senkrecht werden. Die Schräge ließe sich aus den gefundenen langen Strichen oder aus den Seitenrändern schätzen. Hilft auch dem LLM beim Lesen.
4. **Die bekannte Taktzahl als harte Vorgabe:**
   - Aus allen Kandidaten (mit Stärke, Länge, Zahl der Zeilen) wählt eine dynamische Programmierung genau nm + 1 Striche.
   - Bewertet werden Stärke der Kandidaten und Plausibilität der Abstände, etwa Taktbreiten proportional zur Notenzahl der dichtesten Stimme.
   - Liefert zugleich eine Lageprüfung gegen stille Fehler (Abschnitt 4).
5. **Stiele und Ziffern gezielt ausschließen:**
   - Ein Kandidat mit Notenkopf an einem Ende ist ein Hals.
   - Ein Kandidat mit Ziffernstapel daneben gehört zum Taktwechsel.
   - Ein Taktstrich hat oben und unten keinen Kopf und ist meist dünner und gleichmäßig dunkel.
6. **Lageprüfung nach dem Ausschnitt:** Im Ausschnitt die Zahl der Notenköpfe pro Zeile grob zählen und mit der erwarteten Notenzahl vergleichen. Bei Abweichung kein Ausschnitt oder ein Nachbartakt. Macht stille Fehler sichtbar.
7. **homr anzapfen:** prüfen, ob `--debug` oder `--write-staff-positions` Koordinaten von Taktstrichen oder Symbolen liefert, oder ob die Positionen aus homrs Zwischenergebnissen (Segmentierung) gewonnen werden können. Wäre unabhängig von meiner Heuristik.
8. **Eigene Segmentierung:** Ein kleines Netz oder klassisches Verfahren, das Taktstriche als Klasse erkennt. homr und andere Programme haben eine Segmentierungsstufe, die Taktstriche, Notenköpfe und Hälse unterscheidet.
9. **Rückfall ohne Taktstriche:** Der Schiedsrichter bekommt die ganze Notenzeile mit dem Hinweis „der k-te Takt“ und einer groben Markierung. Ungenauer, aber besser als keine Prüfung; etwas teurer pro Aufruf.
10. **LLM als Ortungshilfe:** Ein billiger Aufruf auf das Systembild: „Gib die x-Positionen der Taktstriche als Anteil der Breite.“ Kostet Geld. **Annahme:** LLMs sind bei solchen Koordinaten ungenau; im Projekt waren sie bei der System-Ortung (y) brauchbar.

---

## 7. Abhängigkeiten und Randbedingungen

- **Vorgelagert:** die Notenzeilen-Verfolgung (3.1). Wird eine Zeile nicht gefunden, scheitert alles Weitere. Die Lösung sollte robust gegen eine falsch extrapolierte Zeile sein.
- **Nachgelagert:**
  - Ausschnitt und Schiedsrichter: Takt k muss exakt der k-ten Messlinie der LLM-Lesung entsprechen.
  - Falsche Grenzen sind schlimmer als keine, denn sie erzeugen stille Fehlentscheidungen.
  - Lieber „kein Ausschnitt“ als „falscher Ausschnitt“.
- **Technik:** Python, OpenCV, NumPy, alles auf dem Mac-CPU. Laufzeit pro System sollte im Bereich von Sekunden bleiben. Kostenlos bevorzugt (keine LLM-Aufrufe).
- **Beide Bildvarianten (crop und warp)** sollen funktionieren; warp ist die Hauptvariante.
- **Datenmenge zum Testen:** 41 Systembilder mit bekannter Taktzahl, siehe Abschnitt 8. Die richtigen x-Positionen der Taktstriche sind **nicht** annotiert; eine Wahrheit über die Lage gibt es bisher nur durch Ansehen.

---

## 8. Material

Ordner: `experiments/2026-12-11_arbiter/barlines/`. Pro Fall gibt es:

- `<stück>_<variante>_<system>_input.jpg`: das Systembild, wie es in die Erkennung geht.
- `<stück>_<variante>_<system>_overlay.png`: die begradigten Notenzeilen übereinander, mit den gefundenen Taktstrichen als rote senkrechte Linien. Beschriftet mit gefundenen Strichen und erwarteter Taktzahl. Bei fehlenden Notenzeilen werden stattdessen die gefundenen Notenzeilen aufs Originalbild gezeichnet.

| Datei-Präfix | Taktzahl | Ergebnis | Fall |
|---|---|---|---|
| butterfly_crop_p2s2 | 6 | 4 Striche | A |
| butterfly_crop_p3s2 | 7 | 6 Striche | A |
| butterfly_crop_p1s2 | 6 | 6 Striche, aber falsch verteilt | A + C, stiller Fehler |
| butterfly_warp_p1s3 | 6 | 8 Striche | B |
| butterfly_warp_p2s2 | 6 | 5 Striche | A |
| butterfly_warp_p2s3 | 8 | 10 Striche | C |
| butterfly_warp_p3s2 | 7 | 6 Striche | A |
| butterfly_warp_p4s1 | 7 | 9 Striche | C |
| butterfly_warp_p5s2 | 4 | 6 Striche | B |
| butterfly_warp_p3s3 | 6 | 7 Striche | richtig (Vergleich) |
| i-sing-yo_crop_p1s3 | 8 | nur 3/5 Notenzeilen | D |
| i-sing-yo_crop_p4s1 | 7 | 6 Striche | A |
| i-sing-yo_crop_p2s2 | 7 | 8 Striche | richtig (Vergleich) |

### Code

- `scaneval/staffwarp.py`: Notenzeilen verfolgen, begradigen.
- `scaneval/arbiter.py`: `system_geometry`, `measure_bounds`, `crop_png`.
- Die übrige Pipeline (`scaneval/runners/harness.py`, `scaneval/homr.py`) ist für das Problem nur Kontext.

---

## 9. Offene Fragen an einen Ideengeber

1. Gibt es ein robustes klassisches Verfahren für schräge, nicht durchgehende Taktstriche in perspektivisch verzerrten Fotos, das keine Lernphase braucht?
2. Lohnt sich die horizontale Perspektivkorrektur (Scherung) als eigener Schritt, statt die Schräge nur bei der Suche zu tolerieren?
3. Wie lässt sich die bekannte Taktzahl und der bekannte Inhalt der Takte (Notenzahl, Dauern) am besten als Vorwissen in die Auswahl der Striche einbringen?
4. Welche billige Lageprüfung würde stille Fehler zuverlässig aufdecken?
5. Gibt es frei nutzbare (nicht AGPL) Segmentierungsmodelle für Notensymbole, die Taktstriche liefern und auf Fotos funktionieren?
6. Ist es klüger, auf Takt-Ausschnitte ganz zu verzichten und den Schiedsrichter mit der ganzen Notenzeile plus Taktnummer arbeiten zu lassen? Was verliert man dabei an Auflösung und Treffsicherheit?
