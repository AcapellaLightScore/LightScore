# Notenerkennung für LightScore: Stand und Einbau

> **Im Repository:** Dieses Dokument stammt aus dem Entwicklungsordner der Evaluation. Im Repository liegen nur Code und Doku unter `eval/scan/`. Noten, Vorlagen (`benchmark/gt/`), Zwischenspeicher und Laufausgaben (`runs/`) liegen im privaten Datenordner `$SCANEVAL_DATA`, das Messprotokoll als Momentaufnahme unter `results/results.jsonl`. Siehe [README.md](README.md).

Stand 24.12.2026, harness-v38 (einzelne Abschnitte nennen ältere Zahlen mit Datum). Dieses Dokument beschreibt, was das System kann und wie man es einbaut. Die Entstehungsgeschichte mit allen Versuchen steht im Logbuch [LOGBUCH.md](LOGBUCH.md).

## In Kürze

- **Aufgabe:** Aus Handyfotos oder einem PDF eines A-cappella-Chorsatzes wird MusicXML, mit Noten, Notenwerten, Bögen und Liedtext je Stimme.
- **Genauigkeit bei Fotos:** 99,61 % der Noten richtig im letzten Gesamtlauf (harness-v27, 15.12., 15 Entwicklungsstücke, 27 554 Noten; schwächstes Stück 98,78 %). In the Bleak ist nicht eingerechnet, das Foto schwankt zwischen 81 und 96 %.
- **Genauigkeit bei PDFs:** 99,87 % im selben Lauf (16 Stücke, 28 806 Noten), ebenfalls ohne In the Bleak (98,1 %).
- **Zurückgehaltene Stücke** (harness-v36 mit Eskalation, 21.12.): vier PDFs ohne Fehler (4737 Noten), zwei Stücke als Foto 99,97 % (3641 Noten). **Mit harness-v37 und v38 gab es noch keinen Gesamtlauf** (v38 ändert keine Note, siehe Bindebögen).
- **Bindebögen** (seit harness-v38, 24.12.) kommen von homr, der zweiten Lesung, und werden per Code auf die gelesenen Noten gelegt; kein Modellaufruf, keine Leseanweisung geändert. Nachgerechnet an den 47 gespeicherten Lesungen: auf PDFs 93 % der gedruckten Bögen gefunden, 97 % der gesetzten richtig, auf Fotos 90 % und 91 % (Entwicklungsstücke, beide Enden müssen stimmen). Zurückgehaltene Stücke: PDFs 93 % und 99 %; das eine Foto mit Bögen (Wie kann es sein) 0 von 10. Noten, Pausen, Haltebögen und Text sind in allen 47 gleich geblieben.
- **Kosten:** etwa 1,0 bis 1,8 Cent pro System, bei 15 Systemen also rund 20 Cent pro Stück.
- **Unsichere Stellen werden benannt.** Etwa 5 bis 6 % der Noten sind markiert. Außerhalb der Markierung stimmten 99,7 % und 99,4 %.
- **Wichtigste Regel für Nutzer:** eine Seite pro Foto.
- **Ein Aufruf für den Einbau:** `scaneval.api.recognize(...)` nimmt Fotos oder ein PDF und liefert ein Ergebnisobjekt, auch im Fehlerfall. Was noch fehlt, steht unter „Für den Einbau noch zu tun“.

## Ablauf

```
Fotos / PDF
   │
   ├─ Foto-Schranke        zu klein? unscharf? keine Noten?                    ohne Modell
   ├─ Vorverarbeitung      drehen, Kontrast angleichen                         1 kleiner Aufruf je Foto
   ├─ Überblick            Stimmen, Schlüssel, Tonart, Taktart                 1 Aufruf
   ├─ Systemsuche          Systeme je Seite, erste Taktnummer                  1 Aufruf je Seite
   ├─ Begradigung          jede Notenzeile gerade ziehen, auch perspektivisch  ohne Modell
   ├─ Lesung               jedes System einzeln → ScoreText                    1 Aufruf je System
   │  Zweite Lesung        homr liest dieselben Systembilder, gleichzeitig     lokal, ohne Modell
   ├─ Prüfung und Reparatur  Taktlängen, Taktzahl, Seitenreihenfolge           1 Aufruf je auffälligem System
   ├─ Vergleich            Tonart, dann Takt für Takt gegen die zweite Lesung  ohne Modell
   ├─ Schiedsrichter       wo die Lesungen abweichen, entscheidet ein Blick    kleine Aufrufe, etwa einer
   │                       auf den Bildausschnitt                              je Streitfall
   └─ Ausgabe              MusicXML, Fassung mit aufgeteilten Stimmen, Liste unsicherer Stellen
```

- **Modell:** GPT-6.1 Terra von OpenAI. Die Lesung läuft ohne Denkschritt (`none`), die Hilfsaufrufe mit geringem (`low`).
- **Zwischenformat:** Das Modell schreibt kein MusicXML, sondern ScoreText, eine Textzeile pro Takt. Der Code übersetzt das fest und nachvollziehbar nach MusicXML ([scaneval/scoretext.py](scaneval/scoretext.py)).
- **homr** ist ein frei verfügbares Notenerkennungsprogramm. Es dient als zweite Meinung: Seine Lesung wird nur übernommen, wo der Schiedsrichter ihr am Bild recht gibt, wo sie einen Fehler über ein ganzes System aufdeckt oder wo sich für den Schiedsrichter kein Bildausschnitt bauen lässt (dann bleibt die Stelle markiert).
- **Der Aufruf in der Vorverarbeitung** fragt nur, ob das Foto auf dem Kopf steht. Er läuft nach der Foto-Schranke: Ein abgelehntes Foto kostet nichts und verlässt das Gerät nicht.

## Eingabe

### Fotos

- JPEG oder PNG, **eine Seite pro Foto**, das ganze Blatt im Bild.
- Hoch- oder Querformat und die Lage im Bild sind egal. Das System dreht selbst.
- Die Reihenfolge der Fotos sollte stimmen. Vertauschte Seiten werden über die Taktnummern meist erkannt und sortiert.
- Schräg aufgenommen, gewellt, zerknittert oder fleckig ist in Ordnung.
- Entwickelt wurde mit 12-Megapixel-Fotos (4032 × 3024).

### PDF

- Notensatz als PDF, eine oder mehrere Seiten. Die Seiten werden als Bilder gerendert und laufen durch denselben Ablauf.
- Begradigung und Foto-Schranke entfallen bei PDFs.

## Ausgabe

Alles liegt im Arbeitsordner des Laufs (`runs/<Lauf>/work/<Stück>__<photo|pdf>__<Methode>/`).

| Datei | Inhalt |
|---|---|
| `prediction.musicxml` | Das Ergebnis. Eine Stimme je Notenzeile, geteilte Stellen als Akkord oder zweite Stimme. |
| `prediction.split.musicxml` | Dasselbe mit geteilten Stimmen als eigene Zeilen. Nur vorhanden, wenn sich eine Stimme teilt. |
| `prediction.sung.musicxml` | Die Fassung für die App, wie gesungen: die Zeilen der geteilten Fassung (oder `prediction.musicxml`, wenn sich nichts teilt), jede gesungene Note mit Silbe, Bögen und Haltelinien über Melismen. Siehe unten. |
| `scoretext.txt` | Das Ergebnis im Zwischenformat, gut lesbar zur Fehlersuche. |
| `log.json` | Protokoll: unsichere Stellen, angewandte Korrekturen, Urteil je Takt und Stimme. |
| `gate.json` | Urteil der Foto-Schranke je Foto (nur bei Fotos). |
| `result.json` | Das Ergebnisobjekt von `recognize` als Datei. |
| `escalated/` | Notendateien und `result.json` des zweiten Aufrufs `escalate`, falls er lief. |
| `pages/` | Die vorverarbeiteten Seiten dieses Auftrags. |
| `pNsM.jpg` | Das Bild jedes Systems, so wie das Modell es bekommen hat (Seite N, System M). `pN.jpg`, wenn auf einer Seite kein System gefunden und sie als Ganzes gelesen wurde. |
| `homr/` | Zweite Lesung, Streitfälle (`disputes.json`), Prüfungen geteilter Stellen (`divided_checks.json`). |

Seit der Ausgabeversion musicxml-v2 (13.12., siehe `experiments/2026-12-13_output-v2/REPORT.md`) hat jede Stimme ihren Schlüssel (aus dem Überblick), ein Auftakt behält seine Länge statt einer versteckten Füllpause, und Silben sind als begin, middle, end oder single getrennt.

Die Taktnummern sind in allen Notendateien dieselben: die gedruckten Nummern, vom System weitergezählt. Alle Texte, die der Code erzeugt (Fehlermeldungen, Gründe, Meldungen der Foto-Schranke), sind englisch.

### Geteilte Stimmen

Stehen auf einer Zeile zwei oder drei Noten gleichzeitig, bekommt in `prediction.split.musicxml` jede einen eigenen Verlauf ([scaneval/divisi.py](scaneval/divisi.py)):

- Die Stimme selbst behält die unteren Noten und läuft durch.
- Die oberen Noten stehen in einer Zusatzzeile „<Name> 1“, bei drei Noten die mittleren in „<Name> 2“.
- Wo die Stimme nicht geteilt ist, singt die Zusatzzeile dieselben Noten mit.
- Bei zwei Stimmen mit eigenem Rhythmus entscheidet die Halsrichtung, wer oben ist, auch wenn sich die Stimmen kreuzen.
- Die Zusatzzeilen stehen in der Datei **vor** ihrer Stimme: „Alt 1“, dann „Alt“.
- Das Ergebnisobjekt nennt unter `split_parts` jede Zeile der Datei mit Namen, zugehöriger Stimme und dem Vermerk, ob sie eine Zusatzzeile ist. Die Namen allein reichen zur Zuordnung nicht, weil ein Stück auch echte Stimmen „Bass 1“ und „Bass 2“ haben kann.

### Wie gesungen (für die App)

`prediction.sung.musicxml` ([scaneval/sung.py](scaneval/sung.py), seit 13.12., siehe `experiments/2026-12-13_sung-output/REPORT.md`). Die Bewertung vergleicht weiter die gelesene Fassung mit der Vorlage; diese Datei ist nur für die App.

- Jede gesungene Note bekommt eine Silbe: die gedruckte, sonst die einer Stimme, die im selben Rhythmus dasselbe singt (Text einmal für mehrere Stimmen gedruckt, zweite Stimme ohne Text), sonst aus dem Zusammenhang: ein Takt, der den Rhythmus eines früheren Takts derselben Stimme mit Text wiederholt, oder die Lautsilbe (doo, la, ba), die die Stimme oder eine Nachbarstimme gerade singt.
- Aus dem Zusammenhang erschlossene Silben sind grau (`color="#808080"` am `<lyric>`). Die App zeigt sie grau zur Prüfung an (Entscheidung vom 13.12.).
- Eine Silbe über mehrere Noten bekommt einen Bogen über die Noten und, wenn sie ihr Wort beendet, eine Haltelinie (`<extend>`). Getrennte Wörter haben Bindestriche (begin, middle, end).
- Tonart, Taktart und Schlüssel stehen nur dort, wo sie sich ändern: Was am Zeilenanfang der Vorlage nur wiederholt ist, fällt weg (seit 24.12.).
- Noten, für die keine Regel eine Silbe findet, zählt das Ergebnis (`sung_unresolved`, im Protokoll mit Stimme und Takt unter `sung`).
- Wiederholungen, Klammern, Sprungzeichen und Strophen werden vorher ausgeschrieben ([scaneval/unfold.py](scaneval/unfold.py)): Takte in gesungener Reihenfolge, neu nummeriert, im n-ten Durchgang Strophe n (sonst die niedrigste Strophe der Stimme in diesem Takt). Im Ergebnis unter `sung.unfolded` (gedruckte und gesungene Taktzahl, Reihenfolge). Die Lesung erfasst Wiederholungen und Strophen aber noch nicht, bei einer Lesung ändert das heute also nichts. Das Zwischenformat kann sie seit dem 13.12. tragen (ScoreText v2: `repeat-start`, `ending=1`, `repeat-end`, `segno`, `ds-al-coda` … im Taktkopf, Strophen als `"Sing""Hum"`, siehe [scaneval/structure.py](scaneval/structure.py) und `experiments/2026-12-13_structure-format/REPORT.md`); das Modell wird danach noch nicht gefragt.

### Wo die Takte auf der Seite stehen (für die Prüfansicht)

`places` in `result.json` ([scaneval/places.py](scaneval/places.py), seit 24.12.). Ohne Modell und ohne Kosten, aus den Notenlinien, den Taktstrichen und den Notenpositionen von homr. An der Lesung ändert es nichts; geht dabei etwas schief, fehlt nur diese Angabe.

- `printed`: je gedrucktem Takt die Seite und seine Form, dazu je Notenzeile eine eigene (`null`, wenn die Zeilen des Systems nicht einzeln gefunden sind). Eine Form hat sechs Punkte in Bruchteilen der hochgeladenen Seite, damit sie schrägen Taktstrichen und gewölbten Zeilen folgt.
- `lines`: zu jeder Stimme der gesungenen Fassung die gedruckte Zeile. `sung`: zu jedem gesungenen Takt der gedruckte (Wiederholungen zeigen auf denselben).
- `uncertain`: die markierten Stellen in Takten und Stimmen der gesungenen Fassung.

`compare` in `result.json` ([scaneval/compare.py](scaneval/compare.py), seit 24.12.) liefert dazu alles, um Original und Noten Zeile für Zeile nebeneinander zu legen: je gedrucktem System die Taktbreiten, den Verlauf jeder Notenzeile und wo jeder Schlag steht. Das Format steht am Anfang der Datei. Auch das ist ohne Modell und ohne Kosten; ein System, das nicht gefunden wird, hat nur seine Taktnummern.

`readings` in `result.json` ([scaneval/readings.py](scaneval/readings.py), seit 24.12.) nennt zu unsicheren Stellen, was sonst noch gelesen wurde: die Noten von homr und die erste Lesung vor dem Gegenlesen, je `{measure, part, notes: [[Länge, Tonhöhen]]}` in Takten und Stimmen der gedruckten Fassung. Genannt wird nur, was den Takt genauso füllt und sich von unserer Lesung unterscheidet; viele unsichere Stellen haben deshalb keine zweite Lesung. Kein Modellaufruf, keine Note ändert sich.

**Korrekturen von Hand** macht die App selbst, nicht das Paket ([src/scan-edit.ts](../../src/scan-edit.ts), dieselbe Datei in Seite und Server). Sie liegen neben der Lesung: Das Ergebnis des Scans wird nie überschrieben, und ein erneuter Vergleich mit einer Referenz misst weiter die Lesung, nicht die Korrektur.

Bekannte Schwäche: einzelne Taktgrenzen auf stark verzogenen Fotos sitzen daneben.

### Unsichere Stellen

Das Ergebnisobjekt führt sie unter `uncertain`, je Eintrag:

- `first`, `last`: Taktnummern (bisher immer gleich).
- `part`: Index der Stimme in `prediction.musicxml`, `null` heißt alle Stimmen.
- `split_parts`: die Zeilen in `prediction.split.musicxml`, für die die Stelle gilt, also die Stimme und ihre Zusatzzeilen.
- `code`: festes Kürzel des Grunds. `why`: derselbe Grund als englischer Satz.

`log.json` enthält dieselben Stellen (`uncertain_spots`) und zusätzlich als Text mit zusammengefassten Takten (`uncertain`).

Ein Takt einer Stimme gilt als abgesichert, wenn

- homr dieselben Noten liest, oder
- der Schiedsrichter am Bild der zweiten Lesung recht gegeben hat, der Rhythmus beider Lesungen gleich war und das Systembild in Ordnung ist, oder
- bei geteilten Stellen eine frische Einzellesung des Takts die erste bestätigt.

Alles andere ist markiert, auch wenn der Schiedsrichter der ersten Lesung recht gegeben hat.

| `code` | `why` | Bedeutung |
|---|---|---|
| `unread` | `no second reading` | homr hat den Takt nicht vergleichbar gelesen |
| `rhythm` | `second reading has another rhythm` | Tonhöhen stimmen überein, Notenwerte nicht |
| `llm`, `llm~` | `readings disagree` | Tonhöhen weichen ab, der Schiedsrichter blieb bei der ersten Lesung |
| `homr~` | `readings disagree, rhythm too` | zweite Lesung übernommen, aber auch der Rhythmus wich ab |
| `homr` | `readings disagree, image not normal` | zweite Lesung übernommen, aber das Systembild ist nicht sauber begradigt |
| `neither`, `nocrop` | `readings disagree, undecided` | keine Entscheidung möglich |
| `unchecked` | `readings disagree, second reading taken unchecked` | kein Bildausschnitt möglich, bei gleichem Rhythmus gilt die zweite Lesung (homr hatte in diesen Fällen meist recht) |
| `crossing` | `two voices cross: …` | zwei Stimmen kreuzen sich, die Zuordnung hängt allein an den Hälsen |
| `system` | `whole system was off, corrected from the second reading` | eine Stimme war im ganzen System versetzt und wurde korrigiert |
| `whole_page` | `page read as a whole` | auf der Fotoseite wurde kein System gefunden, nichts prüft die Lesung |
| `escalated` | `re-read by a second model, its reading taken` | nur nach dem zweiten Aufruf: das stärkere Modell hat die Stelle geändert (von 107 solchen Stellen waren 6 danach falsch) |
| `not_normal` | `pNsM image not normal` | nur ohne zweite Lesung: das ganze System ist markiert |

**Wenn die zweite Lesung ausfällt,** läuft das Stück trotzdem durch, aber nichts ist geprüft. Das Ergebnisobjekt sagt es: `second_reading` ist dann `failed: …` statt `ok`, und `complete` ist falsch. `second_reading_systems` nennt, wie viele Systeme homr lesen konnte.

**Wenn ein System nicht gelesen werden konnte,** fehlt es im Ergebnis und steht unter `failed_systems`, mit seinen Taktnummern oder, wo die unbekannt sind, mit dem letzten Takt davor (`after_measure`). Die folgenden Takte sind dann ohne Lücke weitergezählt.

### Foto-Schranke

`gate.json` hat je Foto `ok`, `reasons` und `message` ([scaneval/gate.py](scaneval/gate.py)).

| Grund | Bedeutung | Was dem Nutzer zu sagen ist |
|---|---|---|
| `too_small` | Notenzeilen zu klein, meist zwei Seiten auf einem Foto | eine Seite pro Foto, näher heran |
| `blurred` | Foto unscharf | ruhig halten, auf die Noten scharfstellen |
| `no_staves` | keine Notenzeilen gefunden | das Blatt ganz und aufrecht fotografieren |

- `message` enthält dazu einen fertigen englischen Satz. Die Übersetzung ist Sache der App.
- Dazu kommen die Messwerte `staff_space_px`, `line_width_rel`, `staves`, `clear_strips` und `width_px`.
- `recognize` bricht bei einem abgelehnten Foto ab, bevor irgendein Modellaufruf läuft (abschaltbar mit `gate=False`). Im Messaufbau geschieht das nur mit der Option `+gate`, sonst wird das Urteil bloß protokolliert.
- **Neues Foto nach einer Ablehnung:** einfach erneut aufrufen. Die Seiten werden am Inhalt der Dateien erkannt, nicht am Namen.
- Geprüft am 13.12.: Zwei alte Fotos mit je zwei Seiten wurden in 8 Sekunden abgelehnt, ohne Modellaufruf und ohne Kosten.

## Aufruf

### Für den Einbau: ein Aufruf

```python
from scaneval.api import recognize

res = recognize(photos=["/pfad/seite1.jpg", "/pfad/seite2.jpg"], workdir="/auftraege/4711")
# oder: recognize(pdf="/pfad/noten.pdf", workdir="/auftraege/4712")
# oder: recognize(pdf_pages=["/pfad/s1.png", "/pfad/s2.png"], ...)   PDF-Seiten, schon als Bilder gerendert

if res.ok:
    res.musicxml            # Pfad zu prediction.musicxml
    res.split_musicxml      # Fassung mit aufgeteilten Stimmen, None wenn sich keine Stimme teilt
    res.sung_musicxml       # Fassung für die App, wie gesungen (None, wenn sie nicht geschrieben werden konnte)
    res.sung_unresolved     # gesungene Noten, für die keine Silbe gefunden wurde
    res.uncertain           # unsichere Stellen
    res.complete            # falsch, wenn die zweite Lesung ausfiel oder ein System fehlt
elif res.error_kind == "photo_rejected":
    res.rejected            # Nummern der abgelehnten Fotos, ab 1
    res.photos              # je Foto: ok, reasons, message
else:
    res.error_kind, res.error
res.cost_usd, res.seconds
```

Von der Kommandozeile:

```bash
uv run scaneval recognize --photos seite1.jpg seite2.jpg --out auftraege/4711 --provider openrouter
```

- **In der App (seit 22.12., ausgeschaltet):** Der Worker startet genau diesen Befehl, wenn `TRANSCRIPTION_ENGINE=scaneval` gesetzt ist ([server/transcription-engine.server.ts](../../server/transcription-engine.server.ts)). Bei jeder neuen Harness-Version dort `scanevalIdentity` mitziehen; ein Test erinnert daran.
- **Stoppen:** `SIGTERM` beendet den Befehl geordnet, `result.json` enthält dann die bisherigen Kosten.
- **Schlüssel:** `OPENAI_API_KEY` oder, mit `provider="openrouter"`, `OPENROUTER_API_KEY` als Umgebungsvariable. Alle Zahlen in diesem Dokument ab dem 12.12. sind über OpenRouter gemessen.
- **Ein Ordner je Auftrag.** Alles liegt in `workdir`, auch die vorverarbeiteten Seiten. Den Ordner zu löschen entfernt den Auftrag.
- **Keine Ausnahmen im Betrieb.** `recognize` wirft nur bei falschen Argumenten. Alles andere steht im Ergebnis, mit den bis dahin angefallenen Kosten:

| `error_kind` | Bedeutung | Was die App tun sollte |
|---|---|---|
| `photo_rejected` | die Foto-Schranke lehnt Fotos ab | diese Fotos neu erbitten |
| `no_score` | keine Stimmen gefunden | melden, dass keine lesbaren Noten erkannt wurden |
| `unreadable` | kein System lesbar oder Ergebnis nicht übersetzbar | neu versuchen oder neu fotografieren |
| `auth` | Schlüssel fehlt oder ist ungültig, Guthaben leer, Modell unbekannt | Einrichtung prüfen, nicht den Auftrag |
| `setup` | homr nicht gefunden | Installation prüfen |
| `cancelled`, `deadline` | vom Aufrufer gestoppt | – |
| `failed` | alles andere: Netz, Überlast, Absturz | später neu versuchen, `error` hat die Einzelheiten |

- **Genauer nachsehen (Eskalation):** `res.escalation` sagt nach dem Lesen, ob sich ein zweiter, bezahlter Blick lohnt. Siehe unten.
- **Fortschritt:** `progress=funktion(stufe, erledigt, gesamt)` meldet die Stufen `prepare`, `overview`, `read` (mit Zähler je System), `second` (Zweitleser, gleichzeitig mit `read`, mit Zähler je System), `repair`, `check`. `share_read()` macht daraus einen Anteil von 0 bis 1. `scaneval recognize` schreibt ihn laufend nach `progress.json` im Auftragsordner; der Worker liest die Datei jede Sekunde und gibt den Anteil als `read` am Auftrag an die App weiter (Feld `read` in `transcription_jobs.provenance`, keine Migration).
- **Abbruch und Frist:** `cancel=threading.Event()` und `deadline_s=Sekunden`. Geprüft wird vor jedem Modellaufruf. Laufende Aufrufe werden noch beendet und bezahlt, neue nicht mehr begonnen. Fällt die Frist in die letzte Stufe, bleibt die bis dahin gemachte Lesung erhalten und `second_reading` meldet den Ausfall.
- **Mehrere Aufträge gleichzeitig** in einem Prozess sind möglich; jeder Lauf hält seinen Zustand für sich. Ein Auftrag nutzt bis zu 8 gleichzeitige Modellaufrufe und bis zu 3 homr-Prozesse. Gemessen wurde mit zwei Stücken nebeneinander.
- **Probelauf am 13.12.:** Nachtigall von drei Fotos über `recognize`: 99,77 %, 11 Cent, 92 Sekunden. Der eine Fehler in 438 Noten (ein Notenwert im Alt, Takt 17) liegt genau an der einzigen Stelle, die als unsicher gemeldet wurde.

### Genauer nachsehen: der zweite Aufruf

Ein stärkeres Modell (`gpt-6.2-sol`, hoher Denkaufwand) liest die Systeme mit unsicheren Stellen noch einmal und darf nur diese Stellen ändern. Das kostet extra, deshalb läuft es nie von selbst: Das erste Ergebnis macht einen Vorschlag, die App fragt, und erst dann folgt der zweite Aufruf.

```python
from scaneval.api import escalate

if res.escalation["suggested"]:                  # nur bei Fotos mit vielen unsicheren Stellen
    # der App-Nutzer schaltet es frei, dann:
    more = escalate("/auftraege/4711")           # Dateien in /auftraege/4711/escalated/
    if more.ok:
        more.musicxml, more.sung_musicxml, more.uncertain
        more.escalation["changed"]               # je geänderter Stelle: measure, part, split_parts, old, new
```

| Feld in `res.escalation` | Bedeutung |
|---|---|
| `suggested` | wahr, wenn bei einem Foto mindestens 3,5 % der Stellen (Takt × Stimme) unsicher sind und die zweite Lesung lief |
| `reason` | warum nicht: `pdf`, `few_marks`, `no_second_reading`, `done` (schon eskaliert); `failed: …`, wenn der Vorschlag nicht berechnet werden konnte |
| `cells_marked`, `cells`, `share` | unsichere Stellen, alle Stellen, Anteil |
| `systems`, `systems_marked` | Systeme, die mit dem Deckel gefragt würden, und alle mit unsicheren Stellen |
| `estimate_usd` | geschätzte Kosten, ohne Modellaufruf berechnet |

- **Das erste Ergebnis bleibt gültig.** Der zweite Aufruf ändert daran keine Datei. Schlägt er fehl oder wird er abgebrochen (`ok` falsch, `error_kind` wie oben), arbeitet die App mit dem ersten weiter.
- **Deckel:** `cap_ct=15` ist eine Schätzung, die echten Kosten lagen bei höchstens 19 ct. Bei neun Stimmen reicht das nur für etwa zwei Notensysteme (Human Heart: 2 von 6). `None` heißt ohne Deckel.
- **Nichts doppelt bezahlen:** Bezahlte Antworten bleiben im Ordner. Derselbe Aufruf noch einmal zahlt nur, was fehlt. `cost_usd` ist der Preis dieses einen Aufrufs.
- **Der Auftragsordner muss noch da sein,** mit den Systembildern. Er enthält also Bilder der Noten, solange der Vorschlag offen ist.
- **Eigene Korrekturen schützen:** Hat jemand inzwischen Noten von Hand geändert, übernimmt die App nur die Einträge aus `changed`, deren Stelle noch unverändert ist.
- **Was bleibt markiert:** Gleich gelesene Stellen verlieren ihre Markierung, geänderte behalten sie mit dem Kürzel `escalated`.
- **Nutzen (48 gespeicherte Ergebnisse, Deckel 15 ct):** verschmutzte und zerknitterte Fotos 89 → 19 falsche Noten, normale Fotos 62 → 41, PDFs 184 → 143. Einzelheiten in `experiments/2026-12-22_escalation-by-input/REPORT.md`.

Von der Kommandozeile (kostet Geld):

```bash
uv run scaneval escalate-job auftraege/4711
```

### Im Messaufbau

```bash
uv run scaneval run --method "harness:openai:gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr+structure" --pieces nachtigall --inputs photo --run-id mein-lauf
```

- `--inputs photo` oder `--inputs pdf`. Das Stück muss in [benchmark/manifest.yaml](benchmark/manifest.yaml) stehen.
- Über OpenRouter: `harness:openrouter:openai/gpt-6.1-terra:none+…` mit denselben Optionen.
- Die vorverarbeiteten Seiten liegen hier unter `benchmark/cache/<id>__photo__prep-v2/`, ebenfalls an den Inhalt der Dateien gebunden.

### Die Optionen der empfohlenen Einstellung

| Option | Wirkung |
|---|---|
| `none` (nach dem Modellnamen) | Lesung ohne Denkschritt. Im Vergleich vom 12.12. rund 40 % billiger als `medium`, bei 0,3 Punkten weniger Genauigkeit (98,15 gegen 98,42 %, damaliger Stand). |
| `aux=low` | geringer Denkaufwand für Überblick und Systemsuche |
| `tight` | Systembilder auf die Noten zuschneiden. Wirkt bei PDFs und bei Fotosystemen, die sich nicht begradigen ließen. |
| `crop=2576` | längste Kante der Systembilder in Pixel |
| `warp` | Begradigung der Notenzeilen (nur Fotos) |
| `homr` | zweite Lesung, Schiedsrichter und Markierung |
| `gate` | Abbruch bei abgelehntem Foto |
| `structure` | (seit 13.12. fest in der empfohlenen Einstellung und in `recognize`, an 8 Stücken gemessen) Die Lesung gibt auch Wiederholungszeichen, Klammern, Sprungzeichen und alle Strophen an (ScoreText v2). Love of my Life und Misty danach in richtiger Reihenfolge mit Strophe 2, Noten nicht schlechter, rund 10 % teurer. Siehe `experiments/2026-12-13_structure-run/REPORT.md`. Ohne die Option bleibt der Prompt wie bisher; ältere Läufe sind so weiter vergleichbar. |

Weitere Schalter stehen in `OPTIONS` in [scaneval/runners/harness.py](scaneval/runners/harness.py).

## Was man erwarten kann

### Fotos

| Messung | Noten | Genauigkeit | markiert | Fehler außerhalb der Markierung | Kosten pro System |
|---|---|---|---|---|---|
| Gesamtlauf 1 (`2026-12-13_v16`) | 26 388 | 99,22 % (205 Fehler) | 6,5 % | 83 | 1,42 ct |
| Gesamtlauf 2 (`2026-12-13_v20`) | 26 254 | 98,74 % (332 Fehler) | 5,1 % | 144 | 1,38 ct |
| Gesamtlauf 2 mit der danach korrigierten Tonart-Regel, nachgerechnet | 26 254 | 99,22 % (205 Fehler) | – | – | – |

Fehler je Stück in beiden Läufen:

| Stück | Lauf 1 | Lauf 2 | Anmerkung |
|---|---|---|---|
| Butterfly | 57 | 0 | neue Fotos, eine Seite pro Foto |
| Love of my Life | 20 | 0 | Tonart-Prüfung gegen homr |
| Hymn of Acxiom | 55 | 19 | Taktzahl-Prüfung gegen homr |
| Nachtigall, Everybody, We Will Rock You | 0 | 0 | |
| Walking in the Air, I Sing You Sing | 2, 2 | 0, 1 | |
| Mondlicht, Space Oddity | 9, 6 | 8, 6 | |
| Crucifixus | 2 | 8 | |
| Radio | 12 | 41 | verstreut, bis auf einen Fehler alle markiert |
| Scarborough Fair | 17 | 58 | ein System, Bass versetzt, alle markiert |
| Chilly | 23 | 191 | Tonartwechsel falsch gelesen, siehe unten; mit korrigierter Regel 64 |

- **Was besser wurde, ist echt:** Die drei Verbesserungen oben gehen auf neue Fotos und auf Prüfungen zurück, die seit Lauf 1 dazukamen.
- **Was schlechter wurde, sind Ausrutscher einzelner Systeme.** Das Modell liest dasselbe Bild nicht jedes Mal gleich. In Radio und Scarborough Fair lagen die zusätzlichen Fehler fast alle an markierten Stellen.
- **Chilly** war ein Fehler der Nachbearbeitung: Das Modell las einen Wechsel von drei Kreuzen zu keinem Vorzeichen als drei Be, und die Tonart-Glättung übertrug das auf die zwei richtig gelesenen Systeme danach. Diese Regel ist korrigiert (harness-v21). Nachgerechnet aus den gespeicherten Lesungen bleiben 64 statt 191 Fehler, davon 24 im Bass des letzten Systems.
- **Ehrliche Erwartung:** im Mittel rund 99 %, die meisten Stücke 99,5 bis 100 %, einzelne Stücke in einem Lauf auch 96 bis 98,7 %. In Lauf 2 lagen 9 von 14 Stücken bei 99,5 % oder mehr.
- Außerhalb der markierten Stellen stimmten 99,66 % (Lauf 1) und 99,42 % (Lauf 2). Ohne Chilly waren es in Lauf 2 nur 14 Fehler.
- Der Liedtext stimmt zu etwa 97 %, je Stück zwischen 92 und 100 %.
- Laufzeit: im Mittel 25 bis 27 Sekunden pro System, je Stück zwischen 14 und 46. Ein Stück mit 14 Systemen brauchte zwischen 4 und 9 Minuten, das längste (24 Systeme) 15 Minuten. Die Systeme eines Stücks laufen dabei schon parallel.
- Kostenverteilung: Lesung 60 %, Systemsuche 18 %, Reparatur 8 %, Schiedsrichter 8 %, Überblick 5 %. Der Aufruf der Vorverarbeitung fehlt darin, weil die Seiten im Zwischenspeicher lagen. Er ist sehr klein.

### PDFs

| Stück | Genauigkeit | markiert | Kosten pro System | Laufzeit |
|---|---|---|---|---|
| Nachtigall | 99,77 % (1 Fehler) | 0,2 % | 1,4 ct | 76 s |
| Hymn of Acxiom | 99,93 % (1 Fehler) | 1,5 % | 1,4 ct | 96 s |
| Love of my Life | 100 % | 1,7 % | 1,1 ct | 86 s |

Das ist ein Kurztest vom 13.12. (`2026-12-13_pdf-smoke`). Die übrigen elf Stücke sind als PDF mit dem heutigen Stand nicht gelaufen.

### Wie die Zahlen zu lesen sind

- **Strophen, Zeichen, Reihenfolge** (seit 13.12., in jedem Vergleich): `verse_accuracy` (Silben ab Strophe 2), `structure_accuracy` (Wiederholungszeichen, Klammern, Sprungzeichen), `order_accuracy` (Taktfolge wie gesungen). Leer, wo die Vorlage nichts davon hat. Heute 0 % bei Stücken mit Wiederholungen oder Strophen, weil die Lesung sie nicht erfasst.
- **Liedtext** (`lyric_accuracy`): Silben der ersten Strophe ohne Satzzeichen. Eine Silbe auf einer Note, die in der Vorlage keine hat, zählt als Fehler. Ausnahme seit 14.12. (Entscheidung des Besitzers, vorläufig): Steht dieselbe Silbe an derselben Stelle in einer anderen Stimme gedruckt, zählt sie nicht. Das ist der Fall, wenn der Text einmal für mehrere Stimmen gedruckt ist und die Lesung ihn den mitsingenden Stimmen gibt. Diese Silben stehen unter `counts.lyric_copied`. Neu ausgewertet, Schritt-3-Lauf: Mondlicht 74,9 → 95,0 %, Scarborough Fair 93,4 → 99,4 %, Hymn 97,1 → 98,8 %, Butterfly 98,6 → 99,8 %. Die Notenzahlen bleiben gleich.
- **Ein Takt in zwei Stücken** (seit 14.12.): Zwei benachbarte kurze Takte, die zusammen genau einen Takt füllen, gelten als ein Takt, auf beiden Seiten. Beispiel In the Bleak: drei Schläge am Zeilenende, der vierte als Auftakt des nächsten Abschnitts. Der erste Takt (Auftakt) wird nie zusammengelegt. Tragen beide Stücke dieselbe Nummer ("4", "4b"), werden sie auch zusammengelegt, wenn ein falscher Notenwert die Summe verschiebt. Das zweite Stück wird vom Taktende her gesetzt.
- **Stücke ohne Fotos** (`photos_excluded` im Manifest): If Music und Come Again laufen nur als PDF, weil ihre Fotos eine andere Ausgabe zeigen als Vorlage und PDF.
- **Notengenauigkeit** = 1 − Fehler / Noten der Vorlage. Als Fehler zählen falsche Tonhöhe, falscher Notenwert, fehlende und überzählige Noten ([scaneval/evaluate.py](scaneval/evaluate.py)).
- **Geteilte Stimmen zählen mehrfach.** Verglichen wird in der Fassung mit eigenen Zeilen. Eine Stimme mit Zusatzzeile zählt doppelt, ihre Fehler ebenso.
- **Jede Zahl ist ein einzelner Lauf.** Zwei Läufe mit demselben Stand (harness-v15) wichen auf 25 Seiten um 0,12 Punkte voneinander ab. Gemessen waren 28 einzelne Seiten. Drei blieben außen vor, weil sich einzelne Seiten ohne den Rest des Stücks dort nicht sauber auswerten ließen; mit ihnen läge der Unterschied bei 1,6 Punkten. Einzelne Stücke können also deutlich schwanken, wenn das Modell in einem System ausrutscht.
- **Die Kosten** stammen aus der Abrechnung von OpenRouter. Sie liegt für Eingabe-Token etwa 25 % über der Preistabelle im Code. Welche Zahl für den direkten OpenAI-Zugang gilt, ist offen.

## Was die Genauigkeit trägt

In der Reihenfolge ihrer Wirkung auf den Fotos dieser Sammlung:

1. **Eine Seite pro Foto.** Zwei Stücke stiegen allein dadurch von 87 und 98 % auf 100 und 99,9 %.
2. **Begradigung** jeder Notenzeile, auch über Falten und bei schräger Aufnahme ([scaneval/staffwarp.py](scaneval/staffwarp.py), [scaneval/perspective.py](scaneval/perspective.py)).
3. **Systemweise lesen** statt seitenweise.
4. **Zweite Lesung mit Schiedsrichter** ([scaneval/arbiter.py](scaneval/arbiter.py)).
5. **Prüfungen gegen die zweite Lesung:** Anfangstonart, Taktzahl je System, Oktavlage einer Stimme, Schlüssel je Stimme. Ein Schlüsselwechsel innerhalb einer Stimme (Violinschlüssel mit und ohne 8) wird seit harness-v33 in die eine, seit v37 in die andere Richtung übernommen, jeweils nur nach einer Kontrollfrage am Bildausschnitt; ein Wechsel hin und zurück innerhalb eines Systems wird in der Richtung von v37 nicht erkannt.

## Abhängigkeiten

- **Python** ab 3.12. Einrichtung mit `uv sync --extra llm`. Ohne `--extra llm` fehlt das `openai`-Paket, das auch der Weg über OpenRouter braucht. Die Pakete stehen in [pyproject.toml](pyproject.toml): `music21`, `opencv-python-headless`, `pymupdf`, `pillow`, `pyyaml`, `musicdiff` (nur für die Auswertung).
- **homr** 1.0.0 (PyPI-Paket `homr`, Variante `cpu`) in einer eigenen Python-Umgebung. Der Code sucht das Programm in dieser Reihenfolge: Variable `SCANEVAL_HOMR` (Pfad der ausführbaren Datei), `.homr.nosync/bin/homr` im Projektordner, `homr` im Suchpfad.
  - Beim ersten Start lädt homr seine Modelle aus dem Netz, zusammen rund 430 MB.
  - Es läuft lokal ohne Grafikprozessor und hat pro System höchstens 300 Sekunden.
  - Der Code liest homrs Protokollausgabe und Positionskommentare. Eine andere homr-Version kann das brechen, die Version gehört also festgeschrieben.
  - Festgeschrieben für Linux: Pakete in [homr-requirements.txt](homr-requirements.txt), Prüfsummen der Modelle in [homr-models.sha256](homr-models.sha256), benutzt von `Dockerfile.scan`. Ein Mac nimmt für die Segmentierung die Datei mit `_fp16` im Namen; an zwölf Systemen wichen 3 von 2772 Noten und Pausen ab.
- **Modellzugang:** OpenAI direkt (`OPENAI_API_KEY`) oder OpenRouter (`OPENROUTER_API_KEY`).

### Lizenzen und Datenweg

- **homr** steht unter AGPL-3.0 mit einer Zusatzerlaubnis für Closed-Source-Apps (`LICENSE_EXCEPTION.md` und `LICENSE_FAQ.md` im homr-Repository). Das ist vor dem Einbau rechtlich zu prüfen. Ohne homr entfallen Schiedsrichter, Markierung und die Prüfungen aus Punkt 5.
- **Notenbilder gehen an den Modellanbieter.** Beim direkten OpenAI-Zugang ist eingestellt, dass Anfragen nicht gespeichert werden. Über OpenRouter lässt sich das nicht zusichern.

## Bekannte Grenzen

- **Zu kleine oder unscharfe Notenzeilen** führen zu Fehlern bei Notenwerten und Punktierungen. Dafür ist die Foto-Schranke da.
- **Fehlende Seiten** erkennt das System nicht.
- **Seltene Ausrutscher über ein ganzes System:** eine Stimme um eine Oktave oder einen festen Abstand versetzt, eine falsche Tonart. Die meisten werden erkannt und korrigiert oder markiert, einzelne kosten 10 bis 30 Fehler in einem Stück.
- **Vorzeichen in abgesicherten Takten:** homr bestätigt die Lage der Noten, nicht jedes Vorzeichen.
- **Zwei Stimmen pro Notenzeile (seit harness-v25, Taktlängen seit v26):** Hat ein System weniger Notenzeilen als Stimmen oder nur zwei Notenzeilen (In the Bleak: Sopran/Alt und Tenor/Bass auf je einer Zeile), zählt homrs Taktzahl schon bei zwei übereinstimmenden Zeilen, und die Reparatur bekommt homrs Länge jedes Takts gesagt (z. B. 1, 4, 4, 4, 3 Viertel), jede homr-Zeile wird in obere und untere Stimme geteilt und dient so als Gegenprobe, und ein Auftakt oder ein über zwei Zeilen geteilter Takt (3 + 1 Schläge) gilt nicht als Längenfehler. Wo homr nur eine von zwei Noten liest, bekommen beide Stimmen sie; solche Streitfälle werden nie ungeprüft übernommen. Alles greift nur, wenn die Seite selbst weniger Notenzeilen als Stimmen hat; bei allen anderen Stücken ändert sich nichts. Bericht: [experiments/2026-12-14_bleak/REPORT.md](experiments/2026-12-14_bleak/REPORT.md).
- **Zwei Vorzeichen werden umgeschrieben (seit harness-v24), ohne Markierung:** ein b auf einem Ton, der an dieser Stelle erhöht ist, wird zum Auflösungszeichen. Ein Doppel-b oder Doppelkreuz wird zum einfachen Zeichen. *Vermerk, falls das später Probleme macht:* Wir haben das eingebaut, weil keine der 17 Vorlagen (1516 gedruckte Vorzeichen) ein solches Zeichen enthält und das Modell sie nur schreibt, wenn es ein Zeichen falsch liest (Chilly: Auflösungszeichen als b, b als Doppel-b). In den gespeicherten Läufen lag die Regel 10-mal richtig und nie falsch, aber alles in einem Stück. Falsch wird sie bei echten Doppel-Vorzeichen (Spätromantik, Jazz, enharmonische Schreibweise), bei einem b, das einen erhöhten Ton wirklich um zwei Halbtöne senkt, und bei einem übergebundenen Vorzeichen aus dem Vortakt. Jede Änderung steht im Laufprotokoll (`fixes`, „accidental …“). Abschalten: die beiden mit harness-v24 vermerkten Aufrufe in `runners/harness.py` überspringen. Begründung im Code: `scoretext.implausible_accidentals`; Bericht: [experiments/2026-12-14_accidentals/REPORT.md](experiments/2026-12-14_accidentals/REPORT.md).
- **Mehr als drei gleichzeitige Noten** auf einer Zeile sind nicht vorgesehen.
- **Dynamik, Artikulation und Tempoangaben** werden nicht ausgewertet.
- **Bindebögen** (`scaneval/slurs.py`, `HARNESS_SLURS=0` schaltet sie ab): homr kennt Halte- und Bindebogen nur als ein Zeichen und markiert einen Notenkopf nur einmal. Haltebögen werden deshalb an den Tonhöhen der Lesung erkannt; beginnt oder endet ein Bindebogen auf einer übergebundenen Note, entscheiden die Silben. Ein Bogen über eine Pause wird nicht gesetzt, Bögen an Vorschlagsnoten ebenso wenig. Liest homr ein System anders als Terra (unter 60 % gleiche Noten), bleibt es ohne gelesene Bögen; die über eine einzelne Silbe ergänzt `sung.py` dann trotzdem. Mindestens eine Vorlage lässt gedruckte Bögen weg (In the Bleak: gestrichelte Bögen für einzelne Strophen), dort zählt die Messung richtige Bögen als falsch. Ein Bogen über einen Rücksprung (Wiederholung) entfällt in der gesungenen Fassung, ebenso in jeder Strophe, die unter ihm mehrere Silben singt, während eine andere dort eine hält.
- **Die Schwellen der Foto-Schranke** gelten für 12-Megapixel-Fotos.
- **Klavierauszüge und Instrumentalstimmen** waren nicht Teil der Entwicklung.

## Wie belastbar das ist

- **Entwickelt an 14 Stücken**, und an denselben gemessen. Viele Schwellen wurden an ihnen eingestellt.
- **Zurückgehalten sind vier Stücke** (wie-kann-es-sein, words, if-music, come-again). Sie liefen am 14. und 21.12. durch das System; keine Regel wurde wegen ihnen geändert. Es sind überwiegend leichte Stücke. Sechs weitere PDF-Stücke stehen im Manifest auf `test`, an ihnen wurde aber schon gearbeitet; unabhängig sind sie nicht mehr.
- **Der letzte Gesamtlauf** ist harness-v27 vom 15.12. Was danach kam (v28 bis v37), ist an gespeicherten Antworten und in kleineren Läufen geprüft, nicht im Ganzen.
- **Die Foto-Schranke** ist an allen 62 aktuellen Fotos (alle angenommen) und an den alten Fotos mit zwei Seiten (4 von 5 abgelehnt) geprüft.
- **Der Umbau für den Einbau (v20)** ändert die Lesung nicht: Für 60 der 62 Fotos entstehen pixelgleiche Seiten wie zuvor, bei allen dasselbe Schranken-Urteil. Die zwei übrigen lagen noch in einer älteren, kleineren Auflösung im Zwischenspeicher. Die Fehlerwege (Abbruch, Frist, Ausfall eines Systems, Ausfall der zweiten Lesung) sind mit nachgestellten Modellantworten getestet, nicht im echten Betrieb.
- **259 automatische Tests** laufen ohne die privaten Daten, 350 weitere mit ihnen.

## Für den Einbau noch zu tun

Erledigt mit harness-v20: ein Aufruf mit Ergebnisobjekt, einheitliche Fehler mit Kosten, Teilergebnis bei einem ausgefallenen System, Meldung einer ausgefallenen zweiten Lesung, Seitenspeicher am Dateiinhalt, Schranke vor dem ersten Modellaufruf, Fortschritt, Abbruch und Frist.

Offen:

1. **homr-Lizenz prüfen** und entscheiden, ob homr mitgeliefert oder als Dienst betrieben wird.
2. **Preise klären** und die Preistabelle im Code berichtigen.
3. **Ein Gesamtlauf mit dem heutigen Stand,** am besten durch den Worker der App.
8. **Ausrutscher ganzer Systeme abfangen**, etwa durch eine zweite Lesung eines Systems, wenn dort viele Takte markiert sind. Das ist die größte verbleibende Fehlerquelle.
4. **Zweite Stufe der Nachfrage:** nach der Lesung gezielt um ein neues Foto bitten, wenn ein System unsicher bleibt, und fehlende Seiten über Lücken in den Taktnummern melden.
5. **homr beim Abbruch sofort beenden.** Der Worker der App beendet nach einer Schonfrist die ganze Prozessgruppe. Wer `recognize` direkt aufruft, wartet auf ein laufendes System noch bis zu 300 Sekunden.
9. **Unsichere Stellen auf die gesungene Fassung abbilden.** `uncertain` nennt die gedruckten Taktnummern und Stimmen. Die App speichert die gesungene Fassung, in der Takte ausgeschrieben und neu nummeriert sind.
10. **Auftragsordner für den zweiten Aufruf aufheben.** Der Worker löscht ihn nach jedem Lauf, `escalate` braucht ihn.
6. **Lücke freihalten,** wenn ein System ohne bekannte Taktnummern ausfällt. Bisher wird weitergezählt und nur die Stelle gemeldet.
7. **Meldungen übersetzen.** Alle Texte aus dem Code sind englisch.

## Wo was steht

| Thema | Ort |
|---|---|
| Aufruf für den Einbau | [scaneval/api.py](scaneval/api.py) |
| Ablauf und alle Prüfungen | [scaneval/runners/harness.py](scaneval/runners/harness.py) |
| Zwischenformat | [scaneval/scoretext.py](scaneval/scoretext.py) |
| Begradigung, Perspektive | [scaneval/staffwarp.py](scaneval/staffwarp.py), [scaneval/perspective.py](scaneval/perspective.py) |
| Zweite Lesung, Schiedsrichter | [scaneval/homr.py](scaneval/homr.py), [scaneval/arbiter.py](scaneval/arbiter.py) |
| Geteilte Stimmen | [scaneval/divisi.py](scaneval/divisi.py) |
| Foto-Schranke | [scaneval/gate.py](scaneval/gate.py) |
| Auswertung, Markierung | [scaneval/evaluate.py](scaneval/evaluate.py), [scaneval/marking.py](scaneval/marking.py) |
| Modellaufrufe, Preise | [scaneval/llm.py](scaneval/llm.py) |
| Stücke und Vorlagen | [benchmark/manifest.yaml](benchmark/manifest.yaml), `benchmark/gt/`, `benchmark/gt_split/` |
| Alle Messergebnisse | `runs/results.jsonl` im Datenordner, Momentaufnahme in `results/results.jsonl` |
| Entstehung, Versuche, Sackgassen | [LOGBUCH.md](LOGBUCH.md) |
