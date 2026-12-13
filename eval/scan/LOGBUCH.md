# Scan Eval: Logbuch der Entwicklung

> **Im Repository:** Dieses Logbuch war das README des Entwicklungsordners. Verweise auf `experiments/**/*.py`, auf Bilder, auf `runs/` und auf `benchmark/gt/` zeigen in den privaten Datenordner `$SCANEVAL_DATA` und sind im Repository tot. Einrichtung und Regeln stehen in [README.md](README.md).

> **Wegweiser:** Dieses Dokument ist das Logbuch der Entwicklung, chronologisch gewachsen. Frühere Abschnitte sind teils durch spätere überholt. Den aktuellen Stand und alles für den Einbau beschreibt [LIGHTSCORE.md](LIGHTSCORE.md).

Testumgebung, um Methoden der Notenerfassung (Audiveris, Audiveris + LLM, LLM solo, LLM-Harness) nach **Genauigkeit, Kosten und Geschwindigkeit** zu vergleichen. Ziel sind **99,9 % Notengenauigkeit**.

## Stand: Phase 0 (Datensatz + Metrik)

```
leicht/ mittel/ schwer/        Rohdaten (unverändert): PDF, Fotos, Ground-Truth-MusicXML
benchmark/manifest.yaml        ein Eintrag pro Stück: Eingaben, GT, Split, GT-Status, Notizen
benchmark/gt/<id>.musicxml     normalisierte Ground Truth (unkomprimiert)
benchmark/gt_report.md         Plausibilitätsbericht der GT (`scaneval inspect`)
scaneval/                      Code: events, evaluate, perturb, selftest, runlog, cli
tests/                         pytest: Identität, Fehlerinjektion, Voice-vs-Chord
runs/                          Ergebnisse (results.jsonl + gespeicherte Vorhersagen)
```

### Setup
```bash
uv sync --extra dev
```
`.venv` ist ein Symlink auf `.venv.nosync`, damit iCloud die Umgebung nicht synchronisiert. Ohne das liefen die Tests etwa viermal langsamer.

### Befehle
```bash
uv run scaneval manifest                         # Manifest + gt/ neu bauen (manuelle Felder bleiben erhalten)
uv run scaneval inspect                          # GT-Bericht
uv run scaneval eval radio pred.musicxml         # eine Vorhersage bewerten
uv run scaneval record --run-id 2026-12-08_audiveris --method audiveris \
    --piece radio --input pdf --pred out.musicxml --latency 42 --cost 0
uv run scaneval report                           # Tabelle: Methode × Eingabe × Komplexität
uv run scaneval run --method audiveris --parallel 3   # Methode über alle Stücke × Eingaben laufen lassen
uv run scaneval run --method audiveris --pieces leicht --inputs photo   # Teilmenge
uv run scaneval selftest --seeds 40              # Stresstest des Evaluators
uv run pytest -q
```

## Runner

Jede Methode implementiert `Runner.run(piece, kind, workdir) -> RunOutput` ([scaneval/runners/base.py](scaneval/runners/base.py)). Zeitmessung, Speichern, Bewertung und Protokoll übernimmt [scaneval/bench.py](scaneval/bench.py). Ein Absturz oder eine fehlende Ausgabe wird als 0 % gewertet (alle Noten fehlen), nicht übersprungen.

Eingaben liefert [scaneval/inputs.py](scaneval/inputs.py): `as_pdf()` (Fotos werden EXIF-korrekt gedreht und zu einem PDF zusammengefasst) und `as_pngs(dpi)` für Vision-LLMs. Beides wird in `benchmark/cache/` zwischengespeichert.

**Audiveris** ([scaneval/runners/audiveris.py](scaneval/runners/audiveris.py)): Version 5.11.0 liegt projektlokal in `.tools.nosync/Audiveris.app` (anderer Pfad über `AUDIVERIS_BIN`). Die OCR läuft mit `deu+eng`; die Tesseract-Daten liegen in `~/Library/Application Support/AudiverisLtd/audiveris/tessdata`. Zerlegt Audiveris ein Stück in mehrere Sätze (`.mvtN.mxl`), werden diese stimmenweise wieder zusammengefügt. Die Rohausgabe wird pro Version in `benchmark/cache/audiveris-<version>-<ocr>/` gespeichert, zusammen mit der ursprünglich gemessenen Laufzeit. Varianten mit Nachbearbeitung ([scaneval/runners/audiveris_post.py](scaneval/runners/audiveris_post.py)) rechnen die OMR deshalb nicht neu:

- `audiveris`: Rohexport
- `audiveris+merge`: über Systeme zersplitterte Stimmen werden anhand der Markierung `<staff-details print-object="no">` wieder zusammengeführt
- `audiveris+merge+tenorclef`: G-Schlüssel in Tenorstimmen gilt als oktavierend; die Noten werden eine Oktave tiefer gesetzt

**LLM solo** ([scaneval/runners/llm_solo.py](scaneval/runners/llm_solo.py)): ein Vision-LLM-Aufruf pro Stück. Alle Seiten gehen hinein, die ganze Partitur kommt als **ScoreText** heraus ([scaneval/scoretext.py](scaneval/scoretext.py)) und wird deterministisch nach MusicXML übersetzt. Es gibt keine Werkzeuge, keine Wiederholungen und keine Selbstprüfung; das bleibt dem späteren Harness vorbehalten.

- Methodenname `llm:<provider>:<modell>[:<effort>]`, z. B. `llm:openai:gpt-6-astra:high` oder `llm:anthropic:claude-opus-5-5:high`. Implementiert sind Anthropic und OpenAI (Responses-API) in [scaneval/llm.py](scaneval/llm.py); Gemini kommt als weitere Funktion mit gleicher Rückgabe dazu. Die Preistabelle steht ebenfalls dort; für OpenAI gilt ab 272.000 Eingabe-Token der Langkontext-Tarif.
- OpenAI: Bilder gehen mit `detail: "original"` raus, damit alle Anbieter dieselben Pixel sehen. Mit `store=False` speichert OpenAI die Antworten nicht.
- Seiten werden mit 2576 px auf der langen Kante gesendet (Maximum von Opus 5.5): PDF-Seiten als Graustufen-PNG, Fotos als JPEG.
- ScoreText ist eine Zeile pro Takt mit allen Stimmen, z. B. `m12 | S: C5/4"Nach-" Ab4/8 | A: R | ...`. Ein Roundtrip von GT über ScoreText nach MusicXML ergibt bei allen 15 Stücken 100 % Noten und 100 % Liedtext. Fehler im LLM-Lauf liegen also nicht am Format.
- Der Parser ist tolerant: Ungültige Tokens werden übersprungen und im Protokoll gezählt (`bad_tokens`, `duration_mismatches`).
- Vor jedem Lauf werden Zugang und Modell-ID geprüft; bei Authentifizierungsfehlern bricht der Lauf sofort ab. `--dry-run` bereitet nur Bilder und Anfragen vor.
- Bei einer Ablehnung durch das Modell (Refusal) springt serverseitig ein Ersatzmodell ein (`fallbacks: "default"`); welches Modell geantwortet hat, steht in `extra.served_by`.

```bash
export OPENAI_API_KEY=...        # bzw. für Claude: ant auth login oder ANTHROPIC_API_KEY
uv sync --extra llm
uv run scaneval run --method llm:openai:gpt-6-astra:high --pieces nachtigall --inputs pdf
```

## Metrik

Gezählt wird **pro Notenzeile und geschriebenem Takt**, unabhängig von der Notation. Zwei Stimmen auf einem System und dieselben Töne als Akkord gelten als identisch. Layout, Halsrichtung und Systemumbrüche werden ignoriert.

1. **Stimmen zuordnen:** bei gleicher Anzahl nach Reihenfolge, sonst nach Ähnlichkeit.
2. **Takte alignen** (Needleman-Wunsch in Noteneinheiten): Ein fehlender oder doppelter Takt kostet nur diesen einen Takt, nicht alles danach. Identische Wiederholungstakte werden über den Liedtext unterschieden.
3. **Noten matchen und klassifizieren:** exakt → korrekt · gleicher Einsatz und gleiche Dauer → **Tonhöhenfehler** · gleicher Einsatz und gleiche Tonhöhe → **Dauerfehler** · Rest → **fehlend** / **zusätzlich**. Falsche enharmonische Schreibweise (F# statt Gb) wird erfasst, zählt aber nicht als Fehler.

**Notengenauigkeit = 1 − (Tonhöhe + Dauer + fehlend + zusätzlich) / GT-Noten.** Auf diese Zahl bezieht sich das 99,9-%-Ziel.

Getrennt berichtet werden die Genauigkeit von Liedtext (Silbe pro Note), Haltebögen (Ties), Pausen, Takten, Takt- und Tonartwechseln und Dynamik.
Der Report fasst über Stücke zusammen (Summe Fehler / Summe Noten) und gibt ein 95-%-Wilson-Konfidenzintervall an.
Optional berechnet `--musicdiff` die OMR-NED von `musicdiff` als Zweitmeinung.

**Validierung des Evaluators:** Bekannte Fehler werden mit 40 Seeds in alle 15 Stücke injiziert (600 Läufe). 598 davon ergeben exakt die injizierten Zahlen. In den 2 restlichen findet der Evaluator in repetitiven Passagen eine gleichwertige Erklärung mit ≤ Fehlern; er überschätzt nie.

## Befunde zum Datensatz (vor Phase 1 klären)

- **~21.000 Noten insgesamt.** 99,9 % heißt höchstens ~21 Notenfehler über den ganzen Benchmark.
- **5 Ground Truths sind vertrauenswürdige Transkriptionen** (`gt_status: trusted-transcription`): *love-of-my-life, space-oddity, butterfly, radio, we-will-rock-you*. Nur prüfen, falls sie in den Evals systematisch auffallen.
- **Foto-Sätze haben teils weniger Seiten als das PDF**, weil das PDF neu aus dem XML gerendert wurde. Die Fotos decken immer das ganze Stück ab.
- **Hauptfälle sind PDF und Handyfotos.** *bohemian-rhapsody* hat statt Fotos einen Scan (`photos_are_scan: true` im Manifest). *walking-in-the-air* hat keine Fotos.
- **Test-Split:** *wie-kann-es-sein, sandman, der-affe* (je ein Stück pro Komplexität) dienen nicht zum Prompt-Tuning.
- Kleinere GT-Auffälligkeiten (siehe `notes` im Manifest und `gt_report.md`): *der-affe* T. 70 hat 3/4 Inhalt im 4/4-Takt; *mondlicht* Bass T. 4/30 ist unvollständig.
- **music21 als Writer ist nicht verlustfrei:** Ein Roundtrip von *bohemian-rhapsody* verliert eine übergebundene Triolennote (99,94 %). Pipelines sollten MusicXML nicht unkontrolliert über music21 neu schreiben.

## Nächste Schritte

- **Phase 1:** Audiveris ✅ ([Bericht](runs/2026-12-08_audiveris-5.11.0/REPORT.md)) · LLM solo (Anthropic + OpenAI gebaut, wartet auf API-Zugang) · Audiveris + LLM
- **Phase 2:** Custom Harness (Vorverarbeitung der Fotos, taktweise Transkription, Validatoren, Render-Vergleich, Ensemble).
- **Phase 3:** Rückfragen mit simuliertem User (Orakel aus der GT).

**Erste GPT-Läufe (2026-12-09, Everybody wants to be a Cat, PDF, effort high):** Terra 6.1 und Sol 6.1 je 98,84 % (7 bzw. 20 Cent), Luna 6 verweigert bzw. bricht nach 4 Takten ab. Prompt solo-v2 ergänzt die Konvention, dass Männerstimmen im Violinschlüssel eine Oktave tiefer klingen, auch ohne kleine 8 (v1: 22,85 %, fast nur Oktavfehler; `scaneval eval` zeigt Oktavfehler jetzt getrennt). Die restlichen 9 Fehler sind bei beiden Modellen identisch: ein Auflösungszeichen wird über den Taktstrich hinaus fortgeführt (Bariton T. 3/7/19/35).

**Terra 6.1, Prompt solo-v3 (absolute Tonhöhen inkl. Tonart, kein vorzeitiger Abbruch), je ein Dev-Stück pro Stufe:** PDF: Nachtigall 100 %, Cat 98,84 %, Butterfly 99,85 % (zusammen 28 Cent). Fotos: Nachtigall 57 % (Tonart erkannt, Vorzeichen der Tonart trotzdem weggelassen), Cat 0 % (3 von 4 Fotos liegen quer, Modell verweigert), Butterfly 5 % (bricht nach 10 Takten ab). Fotos brauchen Vorverarbeitung und Prüfungen im Harness.

### Harness (`harness:<provider>:<modell>[:<effort>]`, [scaneval/runners/harness.py](scaneval/runners/harness.py))

Ablauf pro Stück:
1. **Seiten aufbereiten** ([scaneval/preprocess.py](scaneval/preprocess.py)): Fotos in voller Auflösung, Vierteldrehung und Schräglage per Bildverarbeitung, „auf dem Kopf?“ per Mini-Aufruf am Vorschaubild, Kontrastausgleich (CLAHE). PDFs werden hochaufgelöst gerendert. Cache: `benchmark/cache/<id>__<art>__prep-v2/`.
2. **Übersicht:** Stimmenliste, Tonart, Takt (eine Stimme pro beschrifteter Notenzeile; Divisi bleibt eine Stimme).
3. **Systeme verorten:** pro Seite ein Aufruf liefert Lage, erste Taktnummer und Zahl der Notenzeilen je System. Die klassische Notenlinien-Erkennung war auf gewölbten Fotos unzuverlässig.
4. **System für System transkribieren:** vergrößerter Ausschnitt (OpenAI bis 4096 px, Claude 2576 px). Das Modell schreibt nur gedruckte Vorzeichen; Tonart, Geltung bis zum Taktstrich und Haltebögen wendet der Code an (`scoretext.WrittenAccidentals`, Modus `pitch_mode="written"`).
5. **Prüfen über das ganze Stück** (laufende Taktart): Taktdauern, fehlende Stimmen, fehlende/doppelte Taktnummern, unlesbare Zeichen. Systeme mit Problemen bekommen eine Nachfrage; übernommen wird sie nur, wenn sie weniger Probleme hat.

Vorübergehende Serverfehler (Überlastung, 5xx, 429) wiederholt `llm.complete` mit Backoff.

**Ergebnisse Terra 6.1 (2026-12-09):**

| Stück | PDF solo | PDF Harness | Foto solo | Foto Harness |
|---|---|---|---|---|
| Nachtigall (leicht) | 100 % | 99,1 % | 57 % | 97,0 % |
| Everybody wants to be a Cat (mittel) | 98,8 % | 100 % | 0 % | 99,0 % |
| Butterfly (schwer) | 99,9 % | 100 % | 5 % | 84,6 % |

Harness-Kosten 0,22–1,05 $ pro Stück, 1,5–20 min (Butterfly-Foto mit Wiederholungen nach Serverüberlastung). Restfehler bei Fotos sind fast nur Linienpositionen (±1–2 Stufen), über viele Systeme verteilt.

**Modellvergleich (2026-12-09), Entscheidung: weiter mit Terra 6.1.** Gemini 4 Neon über OpenRouter verbrauchte je Lauf 65.536 Denk-Token ohne Antwort (1 $ pro Lauf; eine Einzelseite lief über 30 min). Der direkte Google-Zugang scheitert an einer Richtlinie der Organisation. Sonnet 5.5, Seite 1 von I sing you sing: PDF 112/112 wie Terra, Foto solo schlechter als Terra (121 vs. 144 von 272 Noten richtig) bei 12-fachen Kosten. OpenRouter selbst funktioniert (Terra über OpenRouter liefert dasselbe wie direkt) und bleibt für spätere Vergleiche verfügbar (`llm:openrouter:<id>`, `harness:openrouter:<id>`).

**Kostensenkung (2026-12-09, Terra 6.1, dieselben drei Stücke).** Optionen im Methodennamen nach `+` (siehe `OPTIONS` in [scaneval/runners/harness.py](scaneval/runners/harness.py)); `extra.cost_by_stage` im Log zeigt die Kosten pro Schritt. Die Transkription macht rund 85–90 % der Kosten aus.

| Variante | Nachtigall | Cat | Butterfly | Kosten (3 Stücke) |
|---|---|---|---|---|
| Fotos, Ausgangsstand (`high`) | 97,0 % / 0,32 $ | 99,0 % / 0,39 $ | 84,6 % / 1,05 $ | 1,76 $ |
| Fotos, `medium+aux=low` | 97,3 % | 98,6 % | 86,0 % | 1,18 $ |
| **Fotos, `medium+aux=low+tight+crop=2576`** | **98,2 % / 0,18 $** | **98,1 % / 0,19 $** | **87,9 % / 0,52 $** | **0,89 $** |
| Fotos, `low+aux=low` | 94,7 % | 91,8 % | 79,9 % | 0,81 $ |
| PDFs, Ausgangsstand (`high`) | 99,1 % / 0,22 $ | 100 % / 0,22 $ | 100 % / 0,64 $ | 1,08 $ |
| PDFs, `high+pdf=single` (ein Aufruf) | 100 % / 0,06 $ | 100 % / 0,07 $ | 26 % (Abbruch nach T. 31) | 0,24 $ |
| **PDFs, `medium+aux=low+pdf=pages`** | **98,9 % / 0,08 $** | **99,9 % / 0,09 $** | **99,4 % / 0,26 $** | **0,42 $** |

Empfohlener Stand: `harness:openai:gpt-6.1-terra:medium+aux=low+tight+crop=2576+pdf=pages` (Fotos und PDFs). `effort: low` kostet zu viel Genauigkeit.

## Neue Fotos (2026-12-10)

Fotos neu vom PDF gedruckt und mit Artefakten fotografiert (Knicke, zerknüllt, Schatten, Flecken, Kritzeleien, Doppelseiten); alle Ground Truths geprüft. Ältere Foto-Zahlen sind damit nicht vergleichbar. Harness v5 erkennt mehrere Seiten pro Foto.

Butterfly-Foto, `harness:openai:gpt-6.1-terra:medium+aux=low+tight+crop=2576` (`runs/2026-12-10_photos-a`, `-b`):

| | Lauf a | Lauf b | Kosten |
|---|---|---|---|
| ohne `+warp` | 95,6 % | 92,9 % | 0,32–0,39 $ |
| mit `+warp` | 92,5 % | 97,8 % | 0,28–0,30 $ |

- Die Streuung zwischen Läufen (±3 Punkte) ist größer als der Unterschied zwischen den Varianten.
- Fehler sind fast immer eine ganze Notenzeile eines Systems, die um eine Linienposition verschoben gelesen wird, und treffen in jedem Lauf andere Stellen.
- Kostenlose Simulation mit den vier Läufen: Mehrheit pro Takt und Stimme aus 3 Lesungen 97,5–98,2 %, aus 4 Lesungen 99,0 %. Bei 2 Lesungen weichen 6–13 % der Takt-Stimmen-Zellen ab; außerhalb davon bleibt nur ein echter Fehler (Takt 65, Sopran 1) übrig, die übrigen „gleich falsch“ gelesenen Zellen sind nur eine andere Schreibweise (Akkord statt zwei Stimmen).

**Kostenlose Prüfkanäle gegen verschobene Notenzeilen (2026-12-10, Prototypen in `experiments/2026-12-10_checks/`):**
- *Harmonische Plausibilität* (wird eine Stimme um ±1 Stufe verschoben weniger dissonant?): Trefferquote auf Zufallsniveau, Butterfly hat zu viele echte Reibungen. Verworfen.
- *Notenkopf-Anker* (Notenköpfe in den begradigten Zeilen finden, Linienposition gegen die Lesung abgleichen): schlägt fast nie fälschlich an (GT selbst: 0–2 von 398 Zellen), findet aber nur 6–36 % der verschobenen Noten. Gründe: nur etwa die Hälfte der Notenköpfe wird erkannt (825 von 1710), und das am stärksten betroffene, verschattete System wird gar nicht begradigt (12 von 14 Systemen).

**I Sing you sing, Foto (2026-12-10, `runs/2026-12-10_isys`, mittlere Artefakte, Doppelseiten):** 43,6 % (0,34 $). Diagnose:
1. Auf den Seiten 3–4 wurden keine Taktnummern verortet; die Systeme zählten ab Takt 1 und `_merge` verwarf sie als Duplikate (halbe Partitur weg). → v6: solche Einheiten werden ab dem vorigen Takt weiternummeriert.
2. Tonart in 7 von 13 Systemen falsch gelesen (0, 1, −2 statt 2 Kreuze). → v6: erwartete Tonart aus der Übersicht im Prompt; eine abweichende Tonart gilt nur, wenn die nächsten zwei Systeme sie bestätigen.
3. Der enge Zuschnitt (`tight`) hielt einen großen Fleck für Hintergrund und schnitt den Systemanfang samt Schlüssel und Vorzeichen ab. → Flecken innerhalb der Noten trennen den Zuschnitt nicht mehr.
4. Ein einzelner 2/4-Takt (T. 19) wurde übersehen.

Kostenlos nachgerechnet mit den gespeicherten Lesungen: 1. → 75,7 %, 1.+2. → 83,4 % (3. lässt sich ohne neuen Lauf nicht nachrechnen).

**I Sing you sing mit v6 (`runs/2026-12-10_isys-v6`):** 80,4 % (0,38 $). Nummerierung (bis T. 96) und Tonart stimmen jetzt überall; die Tonart-Erwartung im Prompt reichte, der Code musste nichts zurücksetzen. Rest: ein System (S. 4 oben, T. 81–87) mit durchgehend halbierten Notenwerten (182 der Fehler, Nachfrage hat es nicht behoben), der übersehene 2/4-Takt in T. 19 (78), verschobene Notenzeilen (±1 Stufe, ~40).

**Taktart-Prüfung (harness-v7, ohne Modellaufruf):** Hat fast jeder Takt eines Systems die falsche Länge, wird zuerst geprüft, ob er zur Anfangstaktart passt (dann fehlte nur der Wechsel zurück, z. B. nach einem 2/4-Takt: `time=` wird eingefügt). Sonst werden exakt halbierte bzw. verdoppelte Notenwerte zurückskaliert. Einzelne kurze Takte bleiben unberührt. Kostenlos nachgerechnet: I Sing v6-Lauf 80,4 → 92,2 %, erster Lauf (mit v6-Regeln) 83,4 → 90,8 %; auf allen 15 früheren Harness-Läufen ändert die Regel nichts.

**Restfehler I Sing you sing nach v7 (92,2 %, 114 Notenfehler, kostenlos nachgerechnet):**
- Das stärkste verschmierte System (T. 15–22): rund 50 Fehler. Der 2/4-Takt in T. 19 hat im Bild winzige, unscharfe Ziffern; das Modell las 4/4 und verdoppelte die Notenwerte passend dazu (für den Code unsichtbar). Dazu zwei verschobene Notenzeilen und ein falsch gelesener punktierter Rhythmus in T. 20.
- Verschobene Notenzeilen (±1 Stufe) im Rest: etwa 25.
- Übersehene gedruckte Vorzeichen: 14, fast alle Kreuze (D#, A#, C#), die im Fleck oder in der Unschärfe verschwinden.
- Synkopen mit Haltebögen (T. 50–52, 60, 78, 95) falsch verteilt: etwa 25 Zählfehler, wobei die Metrik eine falsche Dauer mehrfach zählt (Dauer + fehlend + überzählig + Bogen).
- Gemeinsamer Nenner: Bildqualität. Auf einem Doppelseiten-Foto hat eine Seite nur gut 2000 px Breite; Ausschnitte sind sichtbar unscharf.

## Opus-5.5-Agent und homr (2026-12-11)

**Opus 5.5 als Agent auf den Crucifixus-Fotos** (separater Chat, mit Shell, homr, eigenen Werkzeugen; `runs/2026-12-11_opus-crucifixus`): mit unserer Metrik **99,59 %** (3 Tonhöhenfehler / 732 Noten, Rhythmus, Pausen, Takte 100 %). Rund 25 min und grob 13–15 $ — Referenz für das Machbare, kein Produktweg. Crucifixus ist damit nicht mehr unberührt.

**homr** (quelloffene Notenerkennung, Vision-Transformer, **Lizenz AGPL-3.0**; installiert getrennt in `.homr.nosync`, Prototypen in `experiments/2026-12-11_homr/`), kostenlos, ca. 5 s pro System auf der CPU:
- Auf ganzen Seiten liest homr alle Notenzeilen als eine lange Zeile ohne Stimmenzuordnung; die Zuordnung über Seiten ist unzuverlässig. Auf unseren Systemausschnitten erkennt es in 27 von 28 Fällen genau die richtige Zahl Notenzeilen.
- **Butterfly** (homr allein, aus Systemausschnitten): 86,8 % — nur **16 Tonhöhenfehler** (Terra: 31–116), Verluste fast nur durch übersehene Taktstriche und eine fehlende Notenzeile.
- **Kombination** (Terra liefert Struktur und Rhythmus, homr die Tonhöhen, wo beide denselben Rhythmus lesen): Butterfly 92,5 → **99,0 %**, 95,6 → 96,9 %, 97,8 → 98,9 %, 92,9 → 98,0 %. In strittigen Zellen hatte homr 23-mal recht, Terra 2-mal.
- **I Sing you sing** (Doppelseiten, unscharf, Flecken): homr allein 41 %, Kombination 92,2 → 88,2 % (schlechter). In strittigen Zellen hatte Terra 63-mal recht, homr 4-mal. homr braucht offenbar genug Auflösung.
- Folgerung: homr ist ein starker zweiter Kanal für Tonhöhen, aber kein blinder Ersatz. Widersprüche zwischen beiden markieren zuverlässig Problemstellen; wer recht hat, hängt von der Bildqualität ab und braucht einen Schiedsrichter (gezielte Nachfrage, Harmonik, Nutzer).

### Schiedsrichter für Terra-homr-Widersprüche (2026-12-11)

Prototyp in `experiments/2026-12-11_arbiter/`.
- **Daten:** 119 Streitstellen (Takt × Stimme mit gleichem Rhythmus, aber anderen Tonhöhen) aus 4 Butterfly-Läufen und I Sing v7. Davon hatten 102 einen Zoom-Ausschnitt; bei den übrigen 17 fanden sich die Taktstriche oder Notenzeilen nicht sicher.
- **Ausschnitt:** eine Notenzeile, ein Takt plus etwas Rand, begradigt, Linienabstand 60 px, Linien orange nachgezeichnet und mit ihrer Tonhöhe beschriftet. Taktstriche über Hough-Linien, die alle Notenzeilen kreuzen.
- **Frage:** zwei Lesarten (Reihenfolge zufällig), Antwort „1“, „2“ oder „keine“. Ein Aufruf pro Stelle.

| Modell | richtig | „keine“ | aktiv falsch | Kosten (102 Stellen) |
|---|---|---|---|---|
| Terra (low) | **89/102** | 8 | 6 | 0,15 $ |
| Haiku 5.5 | 80/102 | 16 | 6 | 0,06 $ |
| Luna | 67/102 | 7 | 28 | 0,04 $ |

- Terra entscheidet Butterfly zu 74/79 richtig, I Sing zu 15/23; 5 der I-Sing-Fehler sind ehrliches „keine“.
- Die Angabe „sicher“ taugt nichts: Terra sagt fast immer sicher, Luna liegt auch bei „sicher“ oft falsch.
- **Notengenauigkeit**, Terra-Schiedsrichter mit homr als Rückfall bei offenen Stellen:

| Lauf | Terra | + Schiedsrichter | homr immer | bestmöglich |
|---|---|---|---|---|
| a, warp | 92,5 % | 98,9 % | 99,0 % | 99,1 % |
| a | 95,6 % | 97,0 % | 96,9 % | 97,0 % |
| b, warp | 97,8 % | 98,5 % | 98,9 % | 99,0 % |
| b | 92,9 % | 98,1 % | 98,0 % | 98,1 % |

- Mit Rückfall auf Terra sind es bei I Sing 92,2 %, also kein Verlust gegenüber vorher (homr immer: 88,2 %).
- **Folgerung:** Terra als Schiedsrichter ist robust gegenüber der Bildqualität. Bei Butterfly kommt es nah an „homr immer“ heran, bei I Sing verschlechtert es nichts. Kosten etwa 2–4 Cent pro Stück. Kleine Modelle reichen nicht. Offene Stellen („keine“, kein Ausschnitt) sollten als unsicher markiert werden statt geraten.

### Eingebaut: Option `+homr` (harness-v8)

- **Ablauf:** homr liest jedes System parallel zur Transkription (`scaneval/homr.py`). Nach der Reparaturrunde sucht `scaneval/arbiter.py` die Streitstellen, schneidet sie aus und lässt sie von einem Schiedsrichter-Aufruf entscheiden (Terra, `effort: low`). Bei „homr“ werden die Tonhöhen der Zelle ersetzt.
- **Unsicher:** „keine“ und Stellen ohne Ausschnitt bleiben, wie Terra sie gelesen hat. Sie stehen in `log.json`/`extra` unter `arbiter.uncertain`. Details und Ausschnitte liegen in `work/.../homr/`.
- **Voraussetzung:** homr ist separat installiert (`.homr.nosync` oder `$SCANEVAL_HOMR`); ohne homr bricht die Option beim Start ab.
- **Nachgespielt** auf den gespeicherten Läufen (`experiments/2026-12-11_arbiter/replay.py`, zusammen 9 Cent):

| Lauf | vorher | mit `+homr` |
|---|---|---|
| Butterfly a, warp | 92,5 % | 97,7 % |
| Butterfly a | 95,6 % | 97,0 % |
| Butterfly b, warp | 97,8 % | 98,9 % |
| Butterfly b | 92,9 % | 96,3 % |
| I Sing v7 | 92,2 % | 92,4 % |

- **Offen:**
  - Die Taktstrich-Erkennung schlägt bei einigen Systemen fehl: dort gibt es keinen Ausschnitt, die Stelle wird als unsicher markiert.
  - Systeme, bei denen homr eine andere Taktzahl liest, werden nicht geprüft.
  - Ein echter Lauf mit `+homr` steht noch aus.

### Weitere OMR-Kanäle geprüft (2026-12-11)

- **Legato** (ICLR 2026) wird ausgelassen.
  - Die Gewichte sind gesperrt und hängen an Llama 3.2 Vision. Dessen Lizenz schließt EU-Nutzer bei den Multimodal-Modellen aus.
  - Mit 11 Mrd. Parametern ist es für den Mac zu groß.
- **Audiveris** als dritter Prüfer wird nicht verfolgt: Auf Fotos lag es im Benchmark bei 0–20 %, und es steht ebenfalls unter AGPL.
- Kommerzielle Notenprogramme haben neue, eigene OMR-Modelle, aber keine öffentliche Programmierschnittstelle. Messbar wären sie nur über einen manuellen Upload (Exporte unter `runs/2026-12-11_extern/`, neutral benannt).

### Erster echter Lauf mit `+homr` (2026-12-11, `runs/2026-12-11_homr-run`)

- **Butterfly-Fotos**, `…+tight+crop=2576+warp+homr`: **98,2 %**, 36 Fehler auf 2005 Noten, 0,39 $ (davon Schiedsrichter 1,7 Cent), 172 s.
  - Zum Vergleich ohne homr: 92,5 % und 97,8 %.
  - 8 Streitstellen: 6-mal homr, 2-mal Terra, keine unsicher.
- **Fehler gefunden und behoben:** Eine Fehlentscheidung (m45 S1) kam von einer nur geschätzten Notenzeile. Die oberste Notenzeile war nicht erkannt und aus der Nachbarzeile extrapoliert worden; die beschrifteten Hilfslinien lagen daneben.
  - Neu: Geschätzte Notenzeilen bekommen keine Hilfslinien, die Tonhöhen der Linien stehen stattdessen im Text.
  - Nachentschieden ist die Stelle richtig; das wären 3 Fehler weniger.
- **Restfehler:**
  - Rhythmus in m62, m65 und m66.
  - Verschiebungen in m42 S1 und m45 T, die nicht geprüft wurden, weil homr dort einen anderen Rhythmus liest. homr hatte die Tonhöhen richtig.
  - **Idee:** Bei gleicher Notenzahl auch ohne gleichen Rhythmus vergleichen.

### Vergleich bei gleicher Notenzahl (arbiter, 2026-12-11)

Streitstellen werden jetzt auch dann gefunden, wenn homr dieselbe Folge von Noten und Pausen liest, aber andere Dauern. Der Rhythmus bleibt immer der von Terra. Nachgespielt (`replay.py`, 12 Cent):

| Lauf | vorher | nur gleicher Rhythmus | gleiche Notenzahl |
|---|---|---|---|
| Butterfly a, warp | 92,5 % | 97,7 % | **97,9 %** |
| Butterfly a | 95,6 % | 97,0 % | **97,5 %** |
| Butterfly b, warp | 97,8 % | 98,9 % | **99,1 %** |
| Butterfly b | 92,9 % | 96,3 % | **96,9 %** |
| I Sing v7 | 92,2 % | 92,4 % | 92,4 % |

Bei I Sing finden sich 13 Streitstellen, 9 davon ohne Ausschnitt. Die Taktstrich-Erkennung ist dort die Engstelle.

### Ortung über homrs Notenpositionen (2026-12-11)

- **Hinweis aus einer zweiten Instanz:** homr schreibt die Bildposition jeder Note und Pause als Kommentar in sein MusicXML. `scaneval/homr.py` liest sie ein (`xml_positions`) und ordnet sie den Ereignissen aus dem Log zu (`attach_positions`). Die Zuordnung richtet die Folgen aus, weil die Taktgrenzen in beiden Ausgaben abweichen können. Ergebnis: 4019 von 4062 Ereignissen haben eine Position.
- **Ausschnitt:** vom halben Weg zum Vortakt bis zum halben Weg zum Folgetakt, mit einer Markierung über jeder Note.
- **Prüfungen:** alle Positionen vorhanden; x aufsteigend; Takt liegt zwischen seinen Nachbarn; die y-Werte liegen der richtigen Notenzeile am nächsten. Fällt eine Prüfung durch, gibt es keinen Ausschnitt.
- Die Taktstriche sind nur noch Rückfall, wenn gar keine Positionen vorliegen.
- **Verworfen:**
  - Ein unbegradigter Ausschnitt für Systeme ohne erkannte Notenzeilen verschlechterte I Sing (92,2 → 91,5 %). homr lag dort auf der falschen Notenzeile, und es gab keine Prüfung dafür.
  - Neu: Weicht homr im Median um mehr als 4 Tonstufen ab, gilt die Lesung nicht als Gegenstimme.
- **Nachgespielt** (Schiedsrichter-Entscheidungen schwanken zwischen Wiederholungen um etwa 0,1–0,3 Punkte):

| Lauf | ohne homr | Taktstriche | Notenpositionen |
|---|---|---|---|
| Butterfly a, warp | 92,5 % | 97,9 % | **98,7–99,0 %** |
| Butterfly a | 95,6 % | 97,5 % | 97,4–97,6 % |
| Butterfly b, warp | 97,8 % | 99,1 % | **99,15 %** |
| Butterfly b | 92,9 % | 96,9 % | **98,3–98,4 %** |
| I Sing | 92,2 % | 92,4 % | 92,2 % |

- Butterfly: keine Streitstelle mehr ohne Ausschnitt, außer einer.
- I Sing: 4 von 8 Stellen bleiben offen, alle im verschmierten System p1s3, wo die Notenzeilen nicht gefunden werden.

### Robustere Notenzeilen-Suche (staffwarp-v2, 2026-12-11)

Umgesetzt in einer zweiten Instanz.
- **Linienabstand:** wird pro Streifen in 0,60–1,30 × dem globalen Wert gesucht (vorher 0,88–1,13). Am oberen Seitenrand staucht die Perspektive den Abstand, die oberste Notenzeile war deshalb nie ein Kandidat.
- **Gezielte Suche:** Fehlt danach eine Notenzeile, wird sie um homrs Notenpositionen dieser Stimme gesucht.
- **Wirkung:** 41 von 41 Systembildern vollständig, vorher 36.
- **Nachgespielt:** Butterfly 99,0 / 97,5 / 99,15 / 98,3 %, also unverändert im Rahmen der Schwankung. I Sing 92,2 → 92,3 %: Das verschmierte System p1s3 bekommt jetzt begradigte Ausschnitte, und es schadet nicht mehr.
- Die warp-Bilder, die das LLM liest, ändern sich dadurch ebenfalls. Ob das der Notengenauigkeit hilft, zeigt erst ein bezahlter Lauf.

### Zweiter echter Lauf mit +homr (staffwarp-v2, Notenpositionen), 2026-12-11

- **Ergebnis:** Butterfly-Foto **97,76 %** (45 Fehler, $0,349, 139 s). Der erste Lauf kam auf 98,20 % mit 36 Fehlern.
- **Ursache der Differenz:** Der Unterschied kommt fast ganz aus Terras eigener Lesung, die von Lauf zu Lauf schwankt.
  - m81 als 6/8 statt 3/8 gelesen: 5 Stimmen, 10 Fehler.
  - Rhythmus in m61, m62 und m65: 18 Fehler.
  - p2s3 in B1 und T um eine Stufe zu tief.
- **Schiedsrichter:** 11 Streitstellen, alle mit Ausschnitt (9× homr, 1× llm, 1× neither), $0,016.
- **Von homr aus noch erreichbar, aber verpasst** (13 Fehler):
  - p2s3 B1, m31/33/37: homr liest das Bass-System mit Violinschlüssel (konstanter Versatz von 12 Stufen). Die 4-Stufen-Regel verwirft die Lesung. Nach einer Schlüssel-Korrektur wäre sie richtig gewesen.
  - p4s2 S2, m69: homr hat in den oberen zwei Zeilen 7 statt 8 Takte, deshalb wird diese Zeile übersprungen.
  - m31 T: Der Schiedsrichter antwortete „neither“.

### Schlüssel-Korrektur für homr (2026-12-11)

- **Regel:** Liegt homrs Lesung einer Stimme in einem System bei mindestens 60 % der Noten (mindestens 4 Noten) um denselben Betrag von ≥ 4 Stufen daneben, gilt das als falsch gelesener Schlüssel (`clef_offsets`).
  - Der Versatz wird herausgerechnet.
  - Der Ausschnitt nimmt dann den üblichen Schlüssel der Stimme, und homrs Vorzeichen werden verworfen.
  - Kleine gleichbleibende Versätze werden nicht korrigiert, weil sie genauso gut ein Fehler des LLM sein können.
- **Nachgespielt:**

| Lauf | vorher | jetzt |
|---|---|---|
| Butterfly a, warp | 99,0 % | 99,0 % |
| Butterfly a | 97,5 % | 97,6 % |
| Butterfly b, warp | 99,15 % | 99,15 % |
| Butterfly b | 98,3 % | 98,4 % |
| I Sing | 92,3 % | 92,6 % |
| zweiter echter Lauf | 97,76 % | 97,96 % |

- **Zweiter echter Lauf:** B1, m33/37 werden jetzt richtiggestellt. m31 B1 bleibt falsch, weil homr dort einen anderen Rhythmus liest.
- **I Sing p1s3:** Stimme P2 hatte den gleichen Schlüsselfehler. 3 von 4 Stellen gingen an homr.

## Chilly (Chili con Carne), erster Lauf (2026-12-11)

- **Stück:** 5 Stimmen, 97 Takte, 4434 Noten. Tonartwechsel in m64, m68, m72 und m79, viele Sechzehntel mit Pausen.
- **Lauf:** Foto, `…+warp+homr` → **76,3 %** (1052 Fehler), 0,75 $, 355 s.
- **Fehlerart:** Fast nur Tonhöhe, Rhythmus und Text stimmen (Text 98,9 %). Terra liest in ganzen Systemen Stimmen um 1–3 Stufen daneben (m17–20, m29–32, m49–52 und m61–80). Teilweise schreibt es in mehreren Stimmen fast dieselben Töne.
- **Auflösung ist nicht die Ursache:** Der Linienabstand in den Ausschnitten liegt bei 14 px, ähnlich wie bei Butterfly (13 px).
- **Fehler in `_stabilize_keys` (behoben):** Ein Tonartwechsel mitten im System wurde nicht ins nächste System übernommen. Dadurch wurden in p5s1 und p5s2 richtig gelesene Tonarten (−4, +3) auf 0 zurückgesetzt. Das betrifft nur Vorzeichen, also wenige Fehler.
- **homr ist hier besser als Terra, deckt aber zu wenig ab:**
  - Wo homrs Rhythmusgestalt zum GT passt (292 Zellen), stimmen homrs Tonhöhen in 278 Zellen, Terras nur in 262.
  - 166 der 485 Zellen erreicht homr gar nicht: In 126 Zellen weicht die Taktzahl der Zeile ab, 40 Zellen liegen in Systemen ohne homr-Ergebnis.
  - Der Schiedsrichter sah 51 Streitstellen, davon 27 ohne Ausschnitt.

### Chilly: homr-Abdeckung und Begradigung (2026-12-11)

- **Taktzahl weicht ab:** Hat homr in einer Zeile andere Takte als das LLM, werden seine Noten über die Folge (Pause/Note, Akkordgröße, Notenwert) den LLM-Takten neu zugeordnet (`resegment`).
  - Ein so zugeordneter Takt zählt nur, wenn mindestens die Hälfte seiner Töne mit dem LLM übereinstimmt.
  - Ohne diese Schranke fiel I Sing von 92,6 auf 91,8 %, weil Noten im falschen Takt landeten.
- **Seite 5:** homr bricht auf der stark zerknitterten Seite 5 ab oder liest fast nichts, auch nicht in anderer Skalierung. Diese Lücke bleibt offen.
- **Hauptbefund:** Terras Fehler liegen fast nur in den Systemen, die nicht begradigt wurden (12 von 24). Ursache sind gewellte Notenzeilen mit örtlichen Steigungen von 10–15 %. Der Linienfilter (waagrechtes Öffnen mit 25 px) verliert dort die Linien.
- **staffwarp-v3:**
  - Der Linienfilter öffnet mit Linien-Kernen in 7 Neigungen (±24 %).
  - Doppelte Spuren derselben Notenzeile werden zusammengeführt.
  - Auf ganzen Seiten werden jetzt 17 von 24 Chilly-Systemen begradigt, vorher 13. Butterfly (14/14) und I Sing (12/13) bleiben unverändert.
- **Nachgespielt (nur Schiedsrichter):** Butterfly unverändert, I Sing 92,6 %, Chilly 76,3 → 77,0 %. Ob die zusätzliche Begradigung Terras Lesung verbessert, zeigt erst ein echter Lauf.

## Fehlerliste und Normal-Prüfung (2026-12-11)

Details in `experiments/2026-12-11_triage/FEHLERLISTE.md`.
- Systeme, die gerade und vollständig vorliegen, kommen auf 96 % (Chilly 99,7 %). Ihre Fehler sind meist Rhythmus.
- Nicht normale Systeme kommen auf 71 % (Chilly 68,6 %). Ihre Fehler sind fast nur Tonhöhen, um 1–3 Stufen daneben.
- Das Problem zerfällt also in zwei Teile:
  - Bilder normal machen: Das löst die Tonhöhenfehler.
  - Rhythmus auf normalen Bildern absichern.

### Normal-Prüfung im Harness (harness-v9, 2026-12-11)

- **Prüfung:** Bei Fotos wird jedes Systembild, das das LLM liest, geprüft (`staffwarp.quality`): Alle Notenzeilen müssen gefunden sein, Krümmung und Schräglage unter 1 Linienabstand liegen und die Linien auf über 60 % der Breite erkannt sein.
- **Ausgabe:**
  - Nicht normale Systeme stehen mit Taktbereich unter `uncertain` in log.json und extra („pitches uncertain“).
  - Dazu kommen die Streitstellen, die der Schiedsrichter nicht entscheiden konnte.
  - Für jedes System stehen `normal` und `warped` im Log.
- **Begradigung:** Scheitert sie auf der ganzen Seite, wird das System allein noch einmal versucht. Das bringt bei Chilly 1 System mehr (p4s4).
- **Gegenprobe:** An den gespeicherten Läufen trifft die eingebaute Prüfung bei allen 65 Systemen dieselbe Entscheidung wie die Fehlerliste: normal 96 %, nicht normal 71 %.
- **Offen:** Die Metrik wertet die Unsicher-Markierung noch nicht aus. Sie zählt markierte Fehler genauso wie unmarkierte.

### Chilly Seiten 1–3 mit harness-v9 und staffwarp-v3 (2026-12-11)

- **Lauf:** `experiments/2026-12-11_triage/run_pages.py chilly 3 2026-12-11_chilly-v9`. Bewertet gegen das GT bis m48. Nicht in results.jsonl eingetragen.
- **Ergebnis:** m1–48 **95,3 %** (94 Fehler). Der erste Lauf kam auf demselben Ausschnitt auf 91,7 %.
  - Rhythmus, Takte und Taktarten sind fehlerfrei.
- **Begradigt:** 10 von 12 Systemen. p1s4, p3s1 und p3s4 sind jetzt gerade und fehlerfrei (vorher 4, 4 und 1 Fehler).
- **Markiert:** Alle 94 Fehler liegen in den 3 als nicht normal markierten Systemen:
  - p2s1: 41 Fehler
  - p2s3: 5 Fehler
  - p2s4: 48 Fehler
- **Außerhalb der markierten Systeme: 0 Fehler.**

### Zweistufige Begradigung und Teilstücke (staffwarp-v4, harness-v10, 2026-12-11)

- **`staffwarp.straighten`:** Pro System wird nur so viel Aufwand getrieben wie nötig. Jede Stufe kommt nur zum Zug, wenn die vorige kein normales Bild liefert:
  1. einstufig wie bisher;
  2. eine grobe Verformungsfläche aus allen sicher gesehenen Linienstücken, die Seite damit entzerren, dann erneut die Notenzeilen suchen;
  3. das grob entzerrte System in 2, dann 3 senkrechten Teilstücken begradigen, die wieder zusammengesetzt werden.
- **Gegenprobe** (kostenlos, gespeicherte Seiten, `experiments/2026-12-11_triage/straighten_check.py`):

| Stück | normal vorher | normal jetzt |
|---|---|---|
| Chilly | 9/24 | **14/24** (5× zweistufig) |
| Butterfly | 12/14 | 13/14 |
| I Sing | 10/13 | 10/13 |

- Kein System wird schlechter.
- **Drittel verworfen:** Teilstücke brachten zunächst 2 weitere Systeme. An den Nähten lag aber ein Drittel um 1–2 Linienabstände versetzt: Die Linien laufen durch, die Noten springen. Das hätte die Tonhöhen still verfälscht. Eine Nahtprüfung verwirft jetzt jede Naht mit mehr als 0,4 Linienabständen Versatz, damit bleibt derzeit kein Teilstück-Ergebnis übrig.
- Vergleichsbilder: `experiments/2026-12-11_triage/visuals/straighten/`.

### Chilly komplett mit harness-v10 (2026-12-11)

- **Ergebnis:** **93,3 %** (296 Fehler) statt 76,3 % (1052). Kosten 0,72 $, Laufzeit 453 s. Der Text liegt bei 98,8 %.
- **Fehlerart:** Bis auf einen Haltebogen sind alle Fehler falsche Tonhöhen.
- **Seite 5:** 540 → 17 Fehler. Die zweistufige Begradigung macht p5s1 bis p5s3 normal.
- **Markierung:** 269 der 297 Fehler liegen in den 9 als unsicher markierten Systemen. Außerhalb davon sind es 28 Fehler, verteilt auf p4s3 (8), p5s2 (7), p5s1 (6), p6s3 (5) und Einzelfehler.
- **Schlechter als im ersten Lauf:** p6s1 (55 → 70) und p6s4 (69 → 85). Das Bild ist dort weitgehend gerade, die Fehler sind echte Fehllesungen von Terra in 5 ♭. Beide Systeme sind markiert.

### Die 28 Fehler außerhalb markierter Systeme (Chilly v10)

- **Befund:** In 9 der 10 betroffenen Zellen (Takt × Stimme) hatte homr richtig gelesen.
  - 6 Zellen bekamen keinen Ausschnitt. Sie waren damit schon als einzelne Zellen unsicher markiert, nur nicht als ganzes System.
  - In 3 Zellen hat der Schiedsrichter Terra recht gegeben, obwohl homr richtig lag.
- **Fixes in `arbiter.py`:**
  - Die Reihenfolge der homr-Positionen darf um bis zu 1,5 Linienabstände rückwärts springen. Akkord- und Zweitstimmen-Köpfe stehen leicht versetzt.
  - Die Ausschnittgrenzen gehen von min/max der Positionen aus.
  - Liegen Positionen vor, sind Taktstriche als Rückfall erlaubt, wenn mindestens 70 % der Noten des Takts innerhalb der Taktstrich-Grenzen liegen. Auf begradigten Bildern sind Taktstriche verlässlicher.
- **Nachgespielt:**

| Lauf | Ergebnis |
|---|---|
| Chilly v10 | 93,3 → 93,9 % |
| Butterfly b | 98,75 % |
| I Sing | 92,7 % |

- **Weiter offen:**
  - 4 Zellen bleiben ohne Ausschnitt (homr ohne Positionen, Taktstriche passen nicht).
  - m53 S1: Der Schiedsrichter entscheidet bei klarem Bild falsch.
  - m60 Bass: 6 Fehler, homr liest dort einen anderen Rhythmus.

## Metrik mit Markierung und Neu-Lese-Test (2026-12-11, ab hier in Git)

### Metrik (`scaneval/marking.py`)

- Der Harness gibt `uncertain_spots` aus: Taktbereich und Stimme, bei ganzen Systemen ohne Stimme.
- `runlog.record` schreibt daraus `metrics.marking`: Anteil markierter Noten, Genauigkeit außerhalb und innerhalb der Markierung.
- **Chilly v10:**

| Markierung | markiert | außerhalb | innerhalb |
|---|---|---|---|
| Systeme + Zellen | 41,6 % | 99,46 % (14 Fehler) | 84,7 % |
| nur Zellen (Schiedsrichter unentschieden) | 5,2 % | 95,5 % | 53,2 % |

- Die Zellen-Markierung ist viel treffsicherer als die System-Markierung. Die System-Markierung fängt die Fehler zwar ein, markiert dafür aber 40 % des Stücks.

### Neu-Lese-Test (`experiments/2026-12-11_triage/reread.py`)

- **Aufbau:** Pro Stimme eines markierten Systems bekommt Terra den einzelnen Notenzeilen-Streifen in zwei Hälften mit beschrifteten Linien, dazu seine eigene Transkription. Der Auftrag lautet, nur die Tonhöhen zu korrigieren. Eine Antwort zählt pro Takt nur, wenn der Rhythmus unverändert ist.
- **Umfang:** 4 Systeme, 20 Aufrufe, 0,27 $.
- **Ergebnis:**

| System | Fehler vorher | Fehler nachher |
|---|---|---|
| p2s1 | 13 | 12 |
| p2s4 | 32 | 26 |
| p4s1 | 38 | 30 |
| p6s4 | 85 | 22 |

- Das Stück steigt damit von 93,3 auf 95,1 %.
- Von 27 geänderten Zellen wurden 21 besser, 4 schlechter und 2 blieben gleich. Keine Antwort änderte den Rhythmus.
- **Befund:** Die Streifen sind nicht wirklich gerade. Die echten Linien wellen sich um bis zu einen Linienabstand unter den Hilfslinien (`visuals/neulesen_*_streifen.jpg`). Die Spur folgt kurzen Wellen nicht, und die Restabweichung (`staffwarp.residual`) zeigt das nicht an. Das Neu-Lesen hilft trotzdem, sein Potenzial ist mit wirklich geraden Streifen vermutlich höher.

### Spur folgt kurzen Wellen (staffwarp-v5, 2026-12-11)

- **Ursache:** Die Spur einer Notenzeile entsteht durch Verketten von Treffern pro Streifen. Biegt das Papier steil, reißt die Kette ab oder hängt an einem falschen Treffer (ein Balken ersetzt die fünfte Linie). Die Lücke wurde bisher gerade überbrückt, sodass die Spur bis zu einem Linienabstand neben den echten Linien lief (Chilly p6s4, Tenor).
- **Korrektur zu vorher:** Die Aussage „die Restabweichung meldet fast null“ war falsch gelesen. Der Wert war wegen eines anderen Streifenformats gar nicht aussagekräftig.
- **`_refine`:** Die grobe Spur gibt nur noch einen Korridor von ±2,5 Linienabständen vor. Darin wird per dynamischer Programmierung der Pfad mit der insgesamt stärksten Fünf-Linien-Antwort gesucht, der sich pro Streifen höchstens 0,8 Linienabstände bewegt.
- **Unabhängiges Maß** (`experiments/2026-12-11_triage/trace_error.py`): Anteil der Streifen, in denen die Spur mehr als einen halben Linienabstand neben der stärksten Antwort liegt. Gemessen auf den alten Systembildern:

| Stück | vorher | nachher |
|---|---|---|
| Chilly | 3,2 % | 3,0 % |
| I Sing | 1,5 % | 0,8 % (p1s3: 25 % → 2 %) |
| Butterfly | 0,9 % | 0,9 % |

- **Von den Seiten neu begradigt** (`straighten_check.py`): Chilly 17/24 normal (v4: 14), Butterfly 13/14, I Sing 10/13.
- **p2s4:** Sieht jetzt gerade aus, einschließlich Tenor und Knick rechts (`visuals/spur_v5_p2s4_seite.jpg`). Die Normal-Prüfung meldet trotzdem bend 1,7 und tilt 2,8. Ob die Prüfung oder das Bild recht hat, ist noch ungeklärt.
- **Offen:** ein echter Lauf mit v5. Die gespeicherten Systembilder stammen noch von v4.

### Chilly komplett mit staffwarp-v5 (2026-12-12, Nachtlauf)

- **Ergebnis:** **96,84 %** (140 Fehler) für 0,635 $ in 448 s. v10/v4 lag bei 93,3 %, der erste Lauf bei 76,3 %.
- **Markierung:** 22,1 % der Noten markiert (v10: 41,6 %). Außerhalb der Markierung 99,74 % (9 Fehler), innerhalb 86,6 %.
- **Größte Gewinne:** p6s4 85 → 3, p2s4 32 → 0, p6s1 70 → 46.
- **p2s4:** hat 0 Fehler und ist trotzdem als nicht normal markiert. Die Normal-Prüfung ist dort also zu streng.
- **Verbleibende Fehler:** fast alle in p6s1 (46), p4s1 (39), p4s4 (31) und p2s1 (11).

## Nachtarbeit 2026-12-12: Gegenlesen, feinere Markierung (harness-v11)

Zehn weitere Instanzen haben den Code des Vortags gegengelesen (jeder Fund von einer zweiten Instanz nachgeprüft) und vier Fragen untersucht. Die Berichte liegen unter `experiments/2026-12-12_night/*/REPORT.md`, die Rohdaten in `workflow_result.json`.

### Behobene Fehler (alle bestätigt)

- **Schiedsrichter:**
  - Die Hilfslinien für Tenor-Zeilen (treble8) waren eine Oktave zu tief beschriftet (`line_pitches`).
  - Triolen aus homr (`note_12`) passten nie zu ScoreText (`8t`).
  - Beschriftung und Markierungen schrumpften beim Verkleinern des Ausschnitts mit.
  - `resegment` veränderte die Lesungen des Aufrufers.
  - Ein fehlgeschlagener Schiedsrichter-Aufruf brach den ganzen Lauf ab.
  - Der Akkord-Vergleich beim Zurückschreiben lief in falscher Reihenfolge.
  - Der Taktstrich-Rückfall zählte Noten ohne Position als Widerspruch.
- **Harness:**
  - Ein Fehler im zweiten Kanal oder in der Rhythmus-Reparatur verwarf die bezahlte Transkription.
  - Ein Tonartwechsel in den letzten beiden Systemen wurde immer zurückgesetzt.
  - Als Ganzes gelesene Seiten wurden nie markiert.
  - Der homr-Zwischenspeicher wurde bei erneutem Lauf in denselben Ordner mit alten Bildern verwendet.
- **Metrik `marking`:**
  - Ganze fehlende oder überzählige Takte wurden nicht mitgezählt.
  - Bei gleichnamigen Stimmen (3 Stücke) wurden Fehler der falschen Stimme zugeordnet.
  - Markierungen wurden nach Taktnummer statt nach der Takt-Zuordnung der Auswertung angewandt.
  - Jetzt gilt immer: markierte + unmarkierte Fehler = Notenfehler der Auswertung (`consistent`).

### Befunde der Untersuchungen

- **I Sing:** Die Rhythmusfehler sind echte Fehllesungen.
  - p4s1 wurde mit halbierten Notenwerten gelesen. Das behebt `_fix_rhythm_scale` seit harness-v7 (80,4 → 92,2 %).
  - Der Rest: ein überlesener 2/4-Takt (m19, 35 Fehler) und einzelne Punktierungen und Bögen.
  - Die Vermutung „verschobener Takt“ in FEHLERLISTE.md war falsch.
- **p2s4 (Chilly):** Die Normal-Prüfung hatte recht. Der Bass sitzt links 1,3–2 Linienabstände zu tief, weil er dort nicht verfolgt, sondern vom Tenor übertragen wurde.
- **Nicht begradigte Systeme:** Bei 6 von 11 zerteilt eine Falte die Spur in Stücke unter 35 % der Breite, die alle verworfen werden. Prototypen dazu werden gerade in `staffwarp.py` übertragen (v6).

### Markierung pro Zelle (Takt × Stimme) statt pro System

- **Regel:** Eine Zelle gilt als abgesichert, wenn homr sie Note für Note bestätigt (Folge, Notenwerte, Linienlage). Sie gilt auch, wenn der Schiedsrichter auf einem normalen Bild homr recht gibt und der Rhythmus übereinstimmt. Alles andere wird markiert, mit Grund.
- **Umsetzung:** `arbiter.second_channel(..., status=...)` liefert den Status je Zelle, `harness._uncertain_spots` macht daraus die Markierung.
- **Nachgespielt** (`experiments/2026-12-12_night/replay_marking.py`):

| Lauf | Markierung | markiert | außerhalb | innerhalb |
|---|---|---|---|---|
| Chilly v5 | pro Zelle | 10,5 % | 99,82 % (7 Fehler) | 77,3 % |
| Chilly v5 | pro System | 21,9 % | 99,74 % (9 Fehler) | 89,3 % |
| Butterfly run2 | pro Zelle | 18,4 % | **100 %** (0 Fehler) | 88,9 % |
| Butterfly run2 | pro System | 0,1 % | 98,1 % (38 Fehler) | – |

- **Einschränkung:** Die Regel wurde an genau diesen beiden Stücken entwickelt. Die Läufe über weitere Stücke stehen weiter unten.

### Chilly mit staffwarp-v6 und harness-v11 (2026-12-12)

- **Ergebnis:** **99,55 %** (20 Fehler auf 4434 Noten) für 0,558 $ in 443 s. Das sind 2,3 ct pro System, das Ziel liegt bei etwa 1,3 ct.
- **Markierung pro Zelle:** 6,2 % der Noten markiert. Außerhalb **99,98 %** (1 Fehler), innerhalb 93,1 % (19 Fehler).
- **Verlauf an diesem Stück:**

| Stand | Ergebnis |
|---|---|
| erster Lauf | 76,3 % |
| harness-v10 | 93,3 % |
| staffwarp-v5 | 96,8 % |
| staffwarp-v6 | 99,55 % |

- **Die vormals schlechtesten Systeme:** p6s1 46 → 1, p4s1 39 → 4, p4s4 31 → 0, p2s1 11 → 0.
- **Kosten nach Schritt:** Transkription 0,46 $, Systeme finden 0,04 $, Schiedsrichter 0,03 $, Reparatur 0,02 $, Überblick 0,01 $.
- **Vorbehalt:** Die Schwellen in v6 und die Markierungsregel wurden an Chilly, Butterfly und I Sing eingestellt. Es ist ein einzelner Lauf.

### staffwarp-v6 (Übertrag der Prototypen durch eine weitere Instanz)

- **Spurstücke verbinden:** Stücke einer Notenzeile werden über Falten hinweg verbunden, bevor die Mindestlänge geprüft wird.
- **Dritte Stufe:** Die grob entzerrte Seite wird mit ihren eigenen Spuren noch einmal entzerrt.
- **Nachziehen („polish“):** Ein begradigtes Bild wird entlang der darauf gefundenen Spuren noch einmal begradigt. Das Ergebnis wird nur behalten, wenn es danach normal ist.
- **Normal-Prüfung:** Sie sieht jetzt ins Bild (Linien neben der Spur, Sprung um eine Linie, Abdeckung über die Bildbreite) und kennt den Linienabstand begradigter Bilder.
- **Gespeicherte Seiten:** Chilly 24/24, Butterfly 14/14, I Sing 12/13 Systeme normal (v5: 17, 13, 10).
- **Zuordnung der Notenzeilen:** Stimmen die gemeldeten Systemgrenzen nicht, werden die Zeilen der Reihe nach den Systemen zugeordnet (`_by_order`).

### Gegenprobe auf allen Stücken des Entwicklungssatzes (Fotos, 2026-12-12)

Methode: `harness:openai:gpt-6.1-terra:medium+aux=low+tight+crop=2576+warp+homr`. Aufgeführt ist jeweils der letzte Lauf. Die Läufe `dev-a` und `dev-b` liefen vor den drei Struktur-Korrekturen unten, `dev-c` und `dev-d` danach.

| Stück | Noten | Genauigkeit | Fehler | markiert | außerhalb der Markierung | ct/System | Lauf |
|---|---|---|---|---|---|---|---|
| nachtigall | 438 | 99,77 % | 1 | 0,7 % | 100 % | 1,7 | dev-a |
| everybody-wants-to-be-a-cat | 779 | 99,36 % | 5 | 1,8 % | 100 % | 1,5 | dev-a |
| mondlicht | 1095 | 99,36 % | 7 | 23,7 % | 99,88 % (1) | 1,6 | dev-a |
| we-will-rock-you | 892 | 100 % | 0 | 18,8 % | 100 % | 1,8 | dev-a |
| walking-in-the-air | 1076 | 100 % | 0 | 0,0 % | 100 % | 1,5 | dev-a |
| space-oddity | 1324 | 98,72 % | 17 | 2,4 % | 99,61 % (5) | 1,9 | dev-a |
| love-of-my-life | 782 | 100 % | 0 | 0,5 % | 100 % | 1,0 | dev-c |
| hymn-of-axciom | 965 | 98,55 % | 14 | 24,2 % | 99,73 % (2) | 1,5 | dev-c |
| butterfly | 2005 | 99,00 % | 20 | 17,8 % | 100 % | 2,1 | dev-c |
| radio | 1876 | 98,77 % | 23 | 8,8 % | 99,94 % (1) | 1,8 | dev-c |
| chilly | 4434 | 99,55 % | 20 | 6,2 % | 99,98 % (1) | 2,3 | chilly-v6 |
| crucifixus | 732 | 90,71 % | 68 | 15,0 % | 100 % | 1,5 | dev-d |
| i-sing-you-sing | 1470 | 92,72 % | 107 | 42,6 % | 99,17 % (7) | 2,9 | dev-b |
| scarborough-fair | 2901 | 66,1 % | 983 | – | – | 2,3 | dev-b (Fotos unvollständig) |

**Zusammengefasst ohne Scarborough** (13 Stücke, 17 868 Noten): 282 Fehler = **98,4 %**. 11 von 13 Stücken liegen bei 98,5 % oder mehr, außerhalb der Markierung zusammen 17 Fehler.

**Drei Struktur-Fehler**, alle außerhalb der Stücke gefunden, an denen entwickelt wurde:

1. **Seitenreihenfolge:** Bei Radio und Crucifixus liegen die Fotos nicht in Seitenreihenfolge.
   - Die Seiten werden jetzt nach den Taktnummern an den Systemanfängen sortiert (`_order_sheets`).
   - Nach der Transkription wird die Reihenfolge gegen die Taktzahl pro System geprüft (`_reorder_units`), weil das Modell die Nummern auch falsch liest (Crucifixus).
   - Radio 56,7 → 98,8 %, Crucifixus 49,9 → 90,7 %.
2. **Doppelte Taktnummern:** Beanspruchten zwei Systeme dieselbe Taktnummer, verwarf das Zusammenfügen den zweiten Takt stillschweigend (`_resolve_overlaps`).
   - Love of my Life 98,5 → 100 %, Butterfly 97,1 → 99,0 %.
3. **Zuordnung bei Schräglage:** Auf stark schiefen Seiten überlappten die gemeldeten Systemgrenzen, das System wurde gar nicht begradigt.
   - Hymn 79,9 → 98,5 %.

**Bekannte Grenzen:**

- **Scarborough Fair:** Die 7 Fotos decken das Stück nicht ab. Die Systeme springen von Takt 23 auf Takt 77, das GT hat 201 Takte. Als Foto-Test ist das Stück so nicht brauchbar.
- **Crucifixus:** Ein System (Foto 2, oben) wird nicht gefunden. Die Seite ist stark zerknittert und perspektivisch verkleinert, 4 von 8 Zeilen bleiben ungesehen. Alle 68 Fehler liegen dort und sind markiert.
- **I Sing:** Rhythmus-Fehllesungen (2/4-Takt m19, Punktierungen) und das verschmierte System p1s3. 42,6 % sind markiert.
- **Mondlicht:** Die Text-Genauigkeit liegt nur bei 59,6 % (nicht untersucht).
- **Abstimmung:** Die Schwellen in staffwarp-v6 und die Markierungsregel wurden an Chilly, Butterfly und I Sing eingestellt. Die übrigen 10 Stücke sind dafür echte Gegenproben, die drei Struktur-Korrekturen wurden aber an ihnen entwickelt.

### Neu-Lese-Test für unbestätigte Zellen (`experiments/2026-12-12_night/reread2.py`), nicht eingebaut

- **Aufbau:** Pro System und Stimme mit unbestätigten Zellen ein Aufruf mit dem einzelnen Notenzeilen-Streifen. Änderungen werden nur in unbestätigten Zellen und nur bei gleichem Rhythmus übernommen.
- **Chilly v6:** 99,55 → 99,86 %. 3 Zellen richtiggestellt, 0 verschlechtert, +0,16 $.
- **Butterfly:** 99,00 → 98,90 %. 2 richtiggestellt, 5 verschlechtert, +0,30 $. Die markierten Zellen sind dort Rhythmus-Zweifel, ihre Tonhöhen stimmten schon.
- **„Neu-Lesen bestätigt“ als Entwarnung:** Die Markierung sinkt auf 0,9 % (Chilly) und 3,6 % (Butterfly), lässt aber 5 bzw. 6 Fehler unmarkiert.
- **Fazit:** Nur für Zellen mit Tonhöhen-Streit sinnvoll, nicht für Rhythmus-Zweifel. Dafür fehlt noch eine Regel.

### Kosten: Transkription ohne Denkschritt (`none` statt `medium`, 2026-12-12)

Methode: `harness:openai:gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr`, Läufe `2026-12-12_none` und `2026-12-12_none-b`. Die Übersicht je Stück steht in `experiments/2026-12-12_night/BERICHT.md`, die Zuordnung Stück → Lauf in `final_runs.json`.

| Einstellung | Genauigkeit (13 Stücke, 17 868 Noten) | markiert | außerhalb der Markierung | ct/System |
|---|---|---|---|---|
| medium | 98,42 % (282 Fehler) | 12,6 % | 99,89 % (17 Fehler) | 1,84 |
| none | 98,15 % (331 Fehler) | 12,7 % | 99,65 % (55 Fehler) | 1,09 |

- **Zwischenstufe `low`** (4 Stücke): Chilly 99,59 % für 0,38 $, Butterfly 98,80 %, Nachtigall und Walking in the Air 100 %.
- **`minimal`** wird vom Modell nicht unterstützt. Der Lauf `2026-12-12_minimal` enthält nur Fehlzeilen.
- **Schwächer mit `none`:** I Sing 92,7 → 86,1 %, Hymn 98,5 → 97,9 %. Von den 55 Fehlern außerhalb der Markierung liegen 36 bei I Sing.
- **Zwischenspeicher:** Überblick und Systemsuche waren in den `none`-Läufen teilweise zwischengespeichert. Ohne Zwischenspeicher kostet Chilly etwa 0,31 $ statt 0,27 $.
- **Zwei weitere Korrekturen aus diesem Lauf:**
  - Die Prüfung der Seitenreihenfolge zählte von der ersten Seite der jeweiligen Anordnung statt von der kleinsten Taktnummer (Love of my Life: 36 % → 100 %).
  - `clef_offsets` glich einen Versatz um eine ganze Oktave stillschweigend an. Solche Zellen bleiben jetzt unbestätigt (We Will Rock You: 26 unmarkierte Bass-Fehler im ersten `none`-Lauf).

- **Wiederholungen in der `none`-Zeile:** Love of my Life und We Will Rock You stammen aus `none-b`. Mit den ersten Läufen wären es 356 Fehler (98,0 %). Die Einwände der Berichtsprüfung stehen in `experiments/2026-12-12_night/report_verification.json` und sind in BERICHT.md eingearbeitet.

### Lauf mit dem Endstand über alle 14 Stücke (2026-12-12 vormittags, Lauf `2026-12-12_final-none`)

Methode: `harness:openai:gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr`, ein Lauf je Stück, alle mit demselben Code (Commit 6e57892, harness-v11).

| Stück | Noten | Genauigkeit | Fehler | markiert | Fehler außerhalb | ct/System |
|---|---|---|---|---|---|---|
| nachtigall | 438 | 100 % | 0 | 0,2 % | 0 | 1,1 |
| everybody-wants-to-be-a-cat | 779 | 100 % | 0 | 0,0 % | 0 | 1,0 |
| we-will-rock-you | 892 | 100 % | 0 | 18,8 % | 0 | 1,0 |
| love-of-my-life | 782 | 100 % | 0 | 0,5 % | 0 | 0,9 |
| walking-in-the-air | 1076 | 100 % | 0 | 0,0 % | 0 | 1,0 |
| chilly | 4434 | 98,96 % | 46 | 6,2 % | 11 | 1,3 |
| mondlicht | 1095 | 98,90 % | 12 | 28,7 % | 1 | 1,0 |
| butterfly | 2005 | 98,50 % | 30 | 17,8 % | 0 | 1,6 |
| radio | 1876 | 98,35 % | 31 | 9,3 % | 15 | 1,2 |
| hymn-of-axciom | 965 | 97,51 % | 24 | 23,6 % | 10 | 1,3 |
| scarborough-fair (neue Fotos) | 2901 | 96,28 % | 108 | 25,9 % | 5 | 1,3 |
| space-oddity | 1324 | 95,85 % | 55 | 5,3 % | 5 | 0,9 |
| crucifixus | 732 | 94,26 % | 42 | 14,1 % | 0 | 1,5 |
| i-sing-you-sing | 1470 | 88,71 % | 166 | 44,6 % | 20 | 1,7 |

- **Zusammen (14 Stücke, 20 769 Noten):** 514 Fehler = **97,53 %**, 14,9 % markiert, außerhalb der Markierung 67 Fehler (99,62 %), 2,40 $ = 1,22 ct pro System.
- **Die 13 Stücke der Nacht:** 406 Fehler = 97,73 %. Die aus Einzelläufen zusammengesetzte Zahl der Nacht war 98,15 %. Der Unterschied ist Schwankung zwischen Läufen: Chilly 16 → 46 Fehler (p6s4 Bass, 33 Fehler), Space Oddity 5 → 55, Butterfly 14 → 30, Radio 16 → 31, dafür I Sing 204 → 166.
- **Scarborough Fair** ist mit den 10 neuen Fotos (IMG_6062–6071) vollständig: 28 Systeme bis Takt 201, lückenlos nummeriert.

### harness-v12: Oktav-Ausrutscher korrigieren

- **Fehlerbild:** Terra schreibt ohne Denkschritt gelegentlich eine Stimme in einem ganzen System eine Oktave daneben. Zweimal gesehen: We Will Rock You Bass (26 Noten), Space Oddity Tenor (49 Noten).
- **Korrektur** (`arbiter.octave_slips`, `shift_octave`): Weichen in einem System mindestens 80 % der Noten einer Stimme um genau eine Oktave von homr ab und stimmt dieselbe Stimme in mindestens zwei anderen Systemen, wird die Oktave im Text korrigiert und als Fix vermerkt.
- **Kostenlos nachgespielt** auf den gespeicherten Läufen (`experiments/2026-12-12_night/replay_free.py`): Space Oddity 55 → 6 Fehler, We Will Rock You (erster `none`-Lauf) 26 → 0, alle anderen 12 Stücke unverändert.
- Mit der Korrektur nachgespielt liegen die 14 Stücke bei 465 Fehlern = 97,76 %, die 13 Stücke bei 357 = 98,00 %. Das ist nachgespielt, nicht neu gemessen.

### Schlüssel pro Stimme und Befund zu I Sing (2026-12-12 mittags)

- **Schlüssel pro Stimme:** Der Überblick fragt jetzt je Stimme den Schlüssel ab (`treble`, `bass`, `treble8`), und jede Systemanfrage nennt ihn. Bisher entschied das Modell pro System neu, ob eine Tenor-Zeile eine Oktave tiefer klingt. Noch nicht mit einem bezahlten Lauf gemessen. Die Oktav-Korrektur aus harness-v12 bleibt als Netz.
- **I Sing, Endstand-Lauf (166 Fehler):** 97 davon in zwei Systemen.
  - p1s3 (48): verschmiert, wird nicht begradigt. Der 2/4-Takt m19 wurde mit m20 zu einem Takt verschmolzen.
  - p3s1 (49): In zwei Takten sitzt die Punktierung in allen fünf Stimmen an der falschen Note (z. B. `4~ 4 8 4.~` statt `4.~ 4 8 4~`). Die Taktsumme stimmt, deshalb greift keine Prüfung. Die Metrik zählt jede verschobene Note doppelt (fehlend + überzählig).
- **Wer hat beim Rhythmus recht?** (`experiments/2026-12-12_night/rhythm_who_is_right.py`, 14 Stücke, kostenlos): In 146 Zellen liest homr dieselben Noten wie Terra, aber andere Notenwerte. Terra hat in 129 recht, homr in 3, beide falsch in 14. homr taugt also nicht als zweite Lesung für den Rhythmus.
- **Taktzahl-Vergleich** (`measure_count_check.py`): Der Vergleich der Taktzahl von Terra mit homr und den Taktstrichen findet die Rhythmus-Systeme nicht (2 von 24 getroffen, 2 Fehlalarme).

### Messung der Schlüssel-Vorgabe und Korrektur am Schlüssel-Abgleich (2026-12-12 nachmittags)

- **Lauf `2026-12-12_clef`** (4 Stücke, `none`, 0,43 $): Die Schlüssel wurden überall richtig bestimmt (Tenor `treble8`, Bass `bass`). Kein Oktav-Ausrutscher. Space Oddity 99,55 %, Love of my Life und We Will Rock You 100 %, Hymn 95,4 %. Ein Lauf belegt bei einem seltenen Fehler keine Wirkung.
- **Fehler im Schlüssel-Abgleich gefunden** (Hymn p2s2): Terra schrieb den Sopran eines ganzen Systems eine Quinte zu hoch. `clef_offsets` hielt den festen Versatz für einen Schlüsselfehler von homr, glich homr an, und 17 falsche Zellen galten als bestätigt.
- **Korrektur:** Ein fester Versatz gilt nur noch als homr-Schlüsselfehler, wenn homr in diesem System einen anderen Schlüssel liest als sonst für diese Stimme. Andernfalls wird nichts angeglichen, die Zellen bleiben unbestätigt und werden markiert.
- **Verworfen:** In diesem Fall automatisch homrs Tonhöhen zu übernehmen. Nachgespielt half das bei Hymn (−17 Fehler) und Chilly p6s4 (−20), verschlechterte aber We Will Rock You (+19), weil dort homr daneben lag.
- **Kostenlos nachgespielt:** Die Fehlerzahlen bleiben gleich, aber die Fehler außerhalb der Markierung sinken: Hymn 20 → 3, Chilly (Endstand-Lauf) 11 → 2. We Will Rock You: markierter Anteil 18,8 → 20,2 %.
- **Offen:** Solche Systeme mit einem Schiedsrichter-Aufruf pro System entscheiden lassen, statt sie nur zu markieren.

### harness-v13: Abstimmung pro System bei festem Versatz (2026-12-12)

- **Regel:** Weicht eine Stimme in einem ganzen System um einen festen Betrag von homr ab und liest homr dort seinen üblichen Schlüssel, sieht sich der Schiedsrichter bis zu drei Takte dieser Zeile an (die mit den meisten Noten). Bei mindestens zwei Stimmen für eine Seite und Mehrheit gilt das Ergebnis für das ganze System.
  - Mehrheit für homr: Die Tonhöhen des Systems werden aus homr übernommen. Die Zellen bleiben markiert, weil die Vorzeichen dann von homr stammen.
  - Mehrheit für Terra: homr wird um den Versatz angeglichen und kann wieder bestätigen.
  - Keine Mehrheit: Nichts wird geändert, die Zellen bleiben markiert.
- **Nachgespielt mit echten Schiedsrichter-Aufrufen** (`REPLAY_PAID=1 replay_free.py`, zusammen etwa 4 ct), alle drei bekannten Fälle richtig entschieden:

| Fall | Abstimmung | Fehler vorher | Fehler nachher | Fehler außerhalb der Markierung |
|---|---|---|---|---|
| Hymn p2s2 Sopran (Lauf `clef`) | 3:0 für homr | 44 | 27 | 3 |
| Chilly p6s4 Bass (Endstand-Lauf) | 2:0 für homr | 46 | 26 | 2 |
| We Will Rock You p2s1 Alt | für Terra | 0 | 0 | 0 |

- **Nicht belegt:** Es sind drei Fälle, an denen die Regel auch entwickelt wurde. Einen eigenen Unit-Test für die Abstimmung gibt es nicht, weil sie echte Bildausschnitte braucht.

### Verbleibende Fehler in Hymn of Acxiom (2026-12-12)

Verglichen über vier Läufe (mittel, zweimal `none`, `clef` mit System-Abstimmung: 14, 20, 24, 27 Fehler). Bilder: `experiments/2026-12-12_night/hymn_m*.jpg`.

- **Zwei Noten oder zwei Stimmen auf einer Zeile (Divisi):** in allen vier Läufen falsch in m17 (Alt, Tenor) und m48 (Sopran, Tenor), dazu m26, m65, m72. Etwa 11 der 27 Fehler. Solche Zellen vergleicht der zweite Kanal nicht, deshalb greift dort auch die System-Abstimmung nicht.
- **Auflösungszeichen in 5 ♭:** m66–69 Sopran, D♮ wird als D♭ gelesen (7 Fehler). Nach der System-Abstimmung stammen die Tonhöhen aus homr, das die Auflösungszeichen nicht liefert. Terra hatte sie an diesen Noten gelesen (`Dn5`), nur am falschen Buchstaben.
- **Einzelfehler:** 7, ohne Muster.
- **Geprüft und verworfen:** Der Eindruck, die Notenlinien seien im oberen Teil von Seite 2 gestaucht. Das Verhältnis von Notenkopf zu Linienabstand ist in allen Systemen gleich (0,86–1,00).
- **Vorzeichen bei der System-Abstimmung:** Werden die Tonhöhen eines Systems aus homr übernommen, bleiben jetzt Terras Vorzeichen Note für Note erhalten (`arbiter.printed_alters`). Nachgespielt: Hymn 27 → 21 Fehler, Chilly (Endstand-Lauf) 26 → 17.

## Geteilte Stimmen als eigene Zeilen (harness-v14, 2026-12-12)

Vorgabe des Nutzers: Stehen auf einer Zeile zwei oder drei Noten gleichzeitig (Akkord oder zweite Stimme), bekommt jede einen eigenen, für sich singbaren Verlauf.

- **Regel** (`scaneval/divisi.py`):
  - Teilt sich eine Stimme irgendwo im Stück, bekommt sie eine Zusatzzeile „<Name> 1“ für die oberen Noten, bei drei Noten zusätzlich „<Name> 2“ für die mittleren. Mehr als drei Zeilen pro Stimme gibt es nicht.
  - Die Stimme selbst behält die unteren Noten und läuft durch.
  - Wo die Stimme nicht geteilt ist, singt die Zusatzzeile dieselben Noten wie die Stimme.
  - In einem Takt mit mehreren Stimmen pausiert eine Zeile nur dort, wo keine Stimme singt. Hat ihre eigene Stimme eine Pause, folgt sie den Noten der anderen.
- **Ausgabe:** Der Harness schreibt zusätzlich `prediction.split.musicxml` in den Arbeitsordner und vermerkt die Zusatzzeilen in `extra.lines_added`.
- **Ground Truths:** `benchmark/gt/` bleibt die verlustfreie Quelle. Die aufgeteilten Fassungen liegen in `benchmark/gt_split/` (6 Stücke haben geteilte Stimmen: Butterfly, Hymn, Mondlicht, Radio, Scarborough Fair, We Will Rock You). In den aufgeteilten Stimmen fehlen Bögen und Crescendo-Gabeln, weil sie auf entfernte Noten zeigen würden. Die beiden Test-Stücke sind nicht umgewandelt.
- **Auswertung** (`evaluate.evaluate_files`, Standard `split=True`): Beide Seiten werden nach derselben Regel aufgeteilt. Ein zusammengehöriges Stimmenpaar bekommt so viele Zusatzzeilen, wie eine der beiden Seiten braucht. Eine übersehene geteilte Stelle kostet damit die Noten dieser Stelle, nicht eine ganze Zeile. `split=False` ist die Zählweise bis 2026-12-12. `metrics.divisi_split` hält fest, welche gilt.
- **Wirkung auf die Zahlen** (Endstand-Lauf, 14 Stücke, `experiments/2026-12-12_night/divisi_export.py`): bisher 514 Fehler auf 20 769 Noten = 97,53 %, aufgeteilt 536 auf 26 438 = 97,97 %.
  - Noten in geteilten Stimmen zählen jetzt zwei- bis dreifach, Fehler dort ebenso (Mondlicht 12 → 55 Fehler, weil der Bass drei Zeilen hat).
  - Zahlen vor und nach der Umstellung sind deshalb nicht direkt vergleichbar.
- **Bekannte Unschärfe:** Kreuzen sich zwei Stimmen, ordnet die Regel einen Takt mit zwei Stimmen nach der mittleren Tonhöhe zu, einen Akkord nach der Tonhöhe jeder Note. Liest Terra dieselbe Stelle als Akkord und steht sie in der Ground Truth als zwei Stimmen, können einzelne Noten vertauscht landen (Mondlicht Tenor, 2 Stellen).
- **Noch nicht getan:** Der zweite Kanal vergleicht weiterhin vor der Aufteilung, geteilte Zellen prüft er also noch nicht gegen homr.

### Kreuzende Stimmen: Zuordnung nach Halsrichtung (2026-12-12)

- **Regel:** Bei zwei Stimmen mit eigenem Rhythmus auf einer Zeile ist die Stimme mit den Hälsen nach oben die obere („<Name> 1“), die mit den Hälsen nach unten die Hauptstimme, auch wenn sie sich kreuzen. Ohne Halsangabe entscheidet die mittlere Tonhöhe. Akkorde an einem Hals werden weiter nach Tonhöhe verteilt.
- **Ground Truth:** In 317 Takten mit zwei Stimmen sind die Hälse fast immer angegeben, etwa 23 Takte kreuzen wirklich (Mondlicht, Scarborough Fair). Die Reihenfolge der Stimmen in der Datei ist nicht verlässlich (Mondlicht: 18 Takte mit der unteren Stimme zuerst).
- **Terra:** Die Formatbeschreibung verlangt jetzt, die Stimme mit den Hälsen nach oben zuerst zu schreiben. `scoretext.parse` setzt daraus die Halsrichtung, `from_score` schreibt in dieser Reihenfolge.
- **Beispiel Scarborough Fair, Tenor m23:** Hälse oben `B3 C4 A3`, Hälse unten `G3 A3 C4`. Die untere Stimme endet über der oberen und bleibt trotzdem in ihrer Zeile.
- **Gespeicherte Läufe:** Mondlicht 55 → 51 Fehler, Scarborough Fair 57 → 69, zusammen 544 auf 26 436 Noten = 97,94 %. Die gespeicherten Vorhersagen enthalten noch keine Halsrichtung und werden an Kreuzungen nach Tonhöhe verteilt. Ob Terra die Reihenfolge einhält, zeigt erst ein neuer Lauf.

### Gesamtlauf mit harness-v14 (Lauf `2026-12-12_v14`, 14 Stücke, `none`)

Zählweise mit eigenen Zeilen für geteilte Stimmen. Der Endstand-Lauf vom Vormittag (`final-none`) ist zum Vergleich in derselben Zählweise nachgerechnet.

| Stück | Noten | Fehler `final-none` | Fehler v14 | Genauigkeit v14 | markiert | Fehler außerhalb | ct/System |
|---|---|---|---|---|---|---|---|
| nachtigall | 438 | 0 | 0 | 100 % | 0,2 % | 0 | 1,1 |
| everybody-wants-to-be-a-cat | 779 | 0 | 0 | 100 % | 0,0 % | 0 | 1,0 |
| we-will-rock-you | 1290 | 0 | 0 | 100 % | 18,4 % | 0 | 1,0 |
| love-of-my-life | 782 | 0 | 0 | 100 % | 0,0 % | 0 | 0,9 |
| walking-in-the-air | 1076 | 0 | 1 | 99,91 % | 0,0 % | 1 | 1,0 |
| space-oddity | 1324 | 55 | 5 | 99,62 % | 1,7 % | 4 | 0,9 |
| scarborough-fair | 4441 | 69 | 17 | 99,62 % | 18,8 % | 0 | 1,2 |
| radio | 3246 | 51 | 23 | 99,29 % | 7,7 % | 0 | 1,4 |
| chilly | 4434 | 46 | 49 | 98,89 % | 6,2 % | 13 | 1,4 |
| butterfly | 2773 | 43 | 31 | 98,88 % | 17,3 % | 8 | 1,7 |
| hymn-of-axciom | 1489 | 21 | 18 | 98,79 % | 20,1 % | 0 | 1,2 |
| mondlicht | 1976 | 51 | 33 | 98,33 % | 27,6 % | 0 | 0,9 |
| crucifixus | 732 | 42 | 51 | 93,03 % | 13,8 % | 3 | 1,5 |
| i-sing-you-sing | 1470 | 166 | 195 | 86,73 % | 46,4 % | 22 | 1,7 |

- **Zusammen:** 423 Fehler auf 26 250 Noten = **98,39 %** (`final-none` in derselben Zählweise: 544 = 97,94 %). 14,2 % markiert, außerhalb der Markierung 51 Fehler = 99,77 %. 2,38 $ = 1,21 ct pro System.
- **Ohne I Sing und Crucifixus:** 177 Fehler auf 24 048 Noten = 99,26 %. Die beiden Stücke tragen 246 der 423 Fehler.
- **Kein Oktav-Ausrutscher bei den Tenören**, eine Oktav-Korrektur griff (I Sing p3s3 Sopran 1). Die System-Abstimmung griff in diesem Lauf nicht.
- **Kreuzungen:** Scarborough Fair hat mit der Vorgabe „Hälse nach oben zuerst“ 17 Fehler (vorher 69 in derselben Zählweise). Einzeln nachgeprüft habe ich die Kreuzungstakte nicht.
- **Die Notenzahl pro Stück kann zwischen Läufen leicht schwanken:** Liest Terra irgendwo fälschlich drei Noten übereinander, bekommt die Stimme auf beiden Seiten eine Zeile mehr (Hymn: 1489 statt 1675).
- **Einzelläufe:** Die Unterschiede je Stück mischen Wirkung der Änderungen und Schwankung zwischen Läufen (Chilly p3s1 hatte diesmal 16 Fehler, sonst 0).

### Geteilte Stellen: Bestätigung durch homr und Prüfer-Test (2026-12-12 abends)

- **Voice in Stücken:** Stimmen eines Takts, die nie gleichzeitig klingen und dieselbe Halsrichtung haben, gelten als eine Stimme (`divisi._join_sequential`). Mondlicht bekam dadurch fälschlich eine dritte Bass-Zeile: 33 → 16 Fehler, Lauf v14 zusammen 406 auf 26 068 Noten = 98,44 %.
- **Bestätigung durch homr** (`arbiter.voices_pitches`, in `second_channel`): Zellen mit zwei Stimmen (`&`) wurden bisher nie verglichen und waren immer markiert. Jetzt gelten sie als bestätigt, wenn homr dieselben Tonhöhen im Takt hat. Ein Notenkopf mit zwei Hälsen darf dabei einfach oder doppelt zählen. Kreuzen sich die Stimmen, bleibt die Zelle markiert, weil homr die Zuordnung zu den Zeilen nicht belegt.
  - Kostenlose Messung vorab (`divisi_homr_check.py`): In 402 von 445 geteilten Zellen hatte homr dieselben Tonhöhen, Terra war in allen richtig.
  - Nachgespielt auf Lauf v14: markierter Anteil 14,2 → **9,4 %**, Fehler außerhalb der Markierung 51 → 53 (99,78 %). Hymn 20,1 → 9,9 %, Scarborough Fair 18,8 → 6,9 %, Mondlicht 27,6 → 6,7 %, bei allen dreien 0 Fehler außerhalb.
- **Prüfer-Test** (`divisi_checker.py`, 62 unbestätigte Zellen, 0,14 $): Terra liest nur den einen Takt der einen Zeile neu, ohne die erste Lesung zu sehen.

| Ergebnis des Prüfers | Zellen | davon richtig |
|---|---|---|
| gleich wie die erste Lesung | 33 | 32 |
| gleich wie homr, gegen die erste Lesung | 20 | 20 |
| anders als beide | 9 | 2 |

  - Verglichen wurden Tonbuchstaben je Takt. In der Gruppe „gleich wie homr“ ist die erste Lesung teils wirklich falsch (Hymn m28 Tenor, Mondlicht m38 Bass), teils hat Terra nur einen gemeinsamen Notenkopf in beiden Stimmen ausgeschrieben, was nach der Aufteilung kein Fehler ist.
  - Nicht eingebaut. Als Bestätigung („Prüfer gleich erste Lesung“) wäre er sofort nutzbar. Zum Korrigieren fehlen dem Prüfer Text, Bögen und Vorzeichen.

### harness-v15: Prüfer für geteilte Stellen als Bestätigung

- **Eingebaut** in `arbiter.second_channel` (`check_divided`, `check_prompt`, `check_agrees`): Geteilte Zellen, die weder homr noch der Schiedsrichter absichert, liest das Modell als einzelnen Takt einer Zeile neu, ohne die erste Lesung zu sehen. Stimmen die Tonbuchstaben überein, gilt die Zelle als bestätigt. Bei zwei Stimmen muss jede Stimme für sich übereinstimmen, damit auch Kreuzungen abgesichert sind. Eine abweichende Antwort ändert nichts. Protokoll je Lauf: `homr/divided_checks.json`.
- **Nachgespielt auf Lauf v14** mit echten Aufrufen (0,11 $ einschließlich der üblichen Schiedsrichter-Aufrufe): 49 Zellen geprüft, 31 bestätigt. Markierter Anteil 9,4 → **8,8 %**, Fehler außerhalb der Markierung 53 → 55 (beide neu bei Hymn). Mondlicht 6,7 → 3,9 % markiert, Scarborough Fair 6,9 → 5,0 %.
- **Stand zusammen (nachgespielt, nicht neu gemessen):** 402 Fehler auf 26 068 Noten = 98,46 %, 8,8 % markiert, außerhalb 99,77 %.
- **Zur Mondlicht-Zeile:** `experiments/2026-12-12_night/mondlicht_m4_bass.jpg` zeigt Takt 4 im Bass. Im Notenbild stehen zwei Stimmen, die Datei speichert die untere als „Stimme 1“ (erste Takthälfte) und „Stimme 3“ (zweite Takthälfte).

### I Sing You Sing mit neuen Fotos (Lauf `2026-12-12_isys-new`)

- **Neue Aufnahmen:** vier Fotos, eine Seite pro Foto (IMG_6074–6077), mit Flecken und leichten Wellen. Die alten zwei Fotos zeigten je zwei Seiten und sind im Ordner geblieben.
- **Ergebnis:** **100 %** (0 Fehler auf 1470 Noten) statt 86,7 % (195 Fehler) im letzten Lauf mit den alten Fotos. Text 98,9 %, keine Bogenfehler. 5,4 % markiert, 0,17 $ = 1,3 ct pro System, 171 s.
- **Befund:** Die Fehler bei I Sing kamen von der Aufnahme, nicht von der Erkennung. In den alten Fotos war ein System etwa 1750 Pixel breit und unscharf, die Punktierungen waren kaum zu sehen (`experiments/2026-12-12_night/isys_p3s1_alt_neu.jpg`).
- **Stand über 14 Stücke damit** (Lauf v14 nachgespielt mit harness-v15, I Sing aus dem neuen Lauf): 207 Fehler auf 26 068 Noten = 99,2 %. Ohne Crucifixus (51 Fehler in einem nicht gefundenen System): 99,4 %. Das mischt Läufe verschiedener Stände und ist kein eigener Gesamtlauf.

### Schwankungsmessung: nicht gelaufen (2026-12-12)

Die Läufe `2026-12-12_v15-a` und `-b` sind bei allen 14 Stücken sofort abgebrochen: Das OpenAI-Konto hat kein Guthaben mehr („You have no credits remaining“). Kosten 0 $. In `runs/results.jsonl` stehen dafür 28 Fehlzeilen mit 0 %. Für die Wiederholung neue Lauf-Namen verwenden.

### OpenRouter als Ausweichweg (2026-12-12)

- **Methode:** `harness:openrouter:openai/gpt-6.1-terra:none+aux=low+tight+crop=2576+warp+homr`, Schlüssel `OPENROUTER_API_KEY` im Schlüsselbund.
- **Bilder:** Der OpenRouter-Pfad schickt Bilder für OpenAI-Modelle jetzt mit `detail: original`, wie der direkte Pfad. Ohne die Angabe verkleinert der Dienst große Bilder.
- **Test** (Lauf `2026-12-12_openrouter-test`): Nachtigall 100 %, Hymn 98,6 % (23 Fehler auf 1675 Noten). Das liegt im Rahmen der direkten Läufe. Der Lauf brach beim Speichern ab, weil der Schrägstrich im Modellnamen im Dateinamen landete (behoben in `runlog.record`). Ausgewertet wurden die fertigen Vorhersagen aus dem Arbeitsordner. Die Kosten dieses Laufs wurden deshalb nicht gespeichert, geschätzt 0,25 $.
- **Preisabweichung:** OpenRouter meldet für dieselben Token etwa 25 % höhere Kosten als die eigene Preistabelle in `llm.py` (Eingabe effektiv 1,25 $ statt 1,00 $ pro Million Token, an einem Aufruf mit 3240 Token gemessen). Ob das ein Aufschlag von OpenRouter ist oder die Tabelle für OpenAI zu niedrig liegt, ist offen. Im zweiten Fall wären alle Kostenangaben in diesem Dokument um etwa ein Viertel zu niedrig.

### Schwankung zwischen zwei Durchgängen (Läufe `2026-12-12_var-a` und `-b`, über OpenRouter)

- **Aufbau:** Je Stück die Seite mit den bisher meisten Fehlern und eine zufällig gezogene (`experiments/2026-12-12_night/variance_pages.json`), zweimal mit demselben Stand (harness-v15, `none`). Läufer: `variance_pages.py`, Auswertung Seite für Seite gegen die passenden GT-Takte: `variance_rescore.py`. Kosten laut OpenRouter 1,67 $ und 0,79 $ (der zweite Durchgang profitiert vom Zwischenspeicher), dazu 0,06 $ Probelauf.
- **Ergebnis auf 25 Seiten mit 10 162 Noten** (ohne die drei unten genannten): Durchgang A 114 Fehler = 98,88 %, Durchgang B 102 Fehler = 99,00 %. Unterschied 0,12 Punkte.
- **Je Seite:** im Mittel 1,6 Fehler Unterschied, höchstens 8 (Mondlicht S. 6: 16 und 8). 15 der 25 Seiten haben in beiden Durchgängen dieselbe Fehlerzahl.
- **Nicht verwertbar:** Scarborough Fair S. 8 (271 und 90 Fehler) und beide Seiten von Crucifixus (128 und 144). Einzelne Seiten aus der Stückmitte laufen ohne den Zusammenhang des Stücks: Die Tonart-Absicherung des Harness setzt eine Tonart zurück, die von der Anfangstonart abweicht. Bei Mondlicht ließ sich das in der Auswertung rückgängig machen, bei Scarborough S. 8 nicht sauber (in Durchgang A las Terra zusätzlich ein System in der falschen Tonart). Crucifixus S. 3 hat in beiden Durchgängen genau 51 Fehler, im Gesamtlauf 0. Die Ursache ist ungeklärt und liegt am Seiten-Verfahren, nicht an der Schwankung.
- **Folgerung:** Unterschiede unter etwa 0,2 Punkten über alle Stücke oder unter etwa 10 Fehlern je Stück sind Rauschen. Größere Sprünge in einzelnen Stücken kamen bisher von seltenen Ausrutschern über ein ganzes System (Oktave, fester Versatz, Tonart), die je 20 bis 50 Fehler kosten.
- **Grenze des Verfahrens:** Einzelne Seiten sind kein Ersatz für ganze Stücke. Absolute Zahlen aus diesem Test sind mit den Gesamtläufen nicht vergleichbar.

## Perspektive, Schärfen, saubere Linien (staffwarp-v7, harness-v16, 2026-12-13)

Anlass: Das zerknitterte, schräg fotografierte System von Crucifixus (Takt 14–18) wurde nie begradigt, 45 der 51 Fehler des Stücks lagen dort.

- **Ursache:** Die Liniensuche sieht die Linien aller acht Zeilen. Das Zusammensetzen zu Notenzeilen scheitert bei den oberen vier, weil die Zeilen durch die Perspektive wie ein Fächer auseinanderlaufen (bis 12 % Steigung) und der obere Teil des Blatts unscharf ist (`experiments/2026-12-12_night/crucifixus_warum_nicht_begradigt.jpg`).
- **Perspektiv-Ausgleich** (`scaneval/perspective.py`, `rectify`): Ein Notenblatt ist ein Rechteck. Die Fluchtpunkte der Notenlinien und der Taktstriche werden aus dem Notenbild geschätzt, die Seite wird so umgerechnet, dass beide Scharen wieder parallel, waagrecht und senkrecht liegen. Der Blattrand wird nicht gebraucht.
  - Als senkrechte Linien zählen nur Linien innerhalb der Notenfläche, je Position einmal, mindestens vier über ein Drittel der Breite. Vorher zählten auch Fotorand, Papierkante und mehrfach gefundene Klammern, was „Everybody Wants to Be a Cat“ S. 2 zu einem Trapez verzog (`experiments/2026-12-13_perspective/everybody_p2_fehlschlag.jpg`).
- **Schablone aus dem Seitenaufbau** (`layout_hints`): Alle Systeme einer Seite haben dieselben Zeilenabstände. Ein vollständig gefundenes System liefert die Abstände, fehlende Zeilen der anderen Systeme werden an den vorhergesagten Stellen gezielt gesucht.
- **Schärfen** (`sharpen`): Unscharfmaske mit breitem Radius. Auf der entzerrten Crucifixus-Seite steigt der Anteil der Streifen mit deutlichem Fünf-Linien-Muster in den vier oberen Zeilen von 36 auf 65–70 %. Ein enger Radius bewirkt nichts.
- **Saubere Linien** (`staffwarp.draw_lines`): Bei Systemen, deren Linien nur schwach zu sehen sind (Abdeckung unter 0,9), werden die fünf Linien entlang der Spur eingezeichnet.
- **Einsatz:** Perspektive, Schärfen und Schablone sind die letzte Stufe von `straighten()` und werden nur versucht, wenn ein System sonst nicht normal wird. Blind auf alle 58 Seiten angewandt gewann der Ausgleich 3 Seiten und verlor 4 (`check_all.py`).
- **Kostenlose Gegenprobe** (`check_straighten.py`, 197 Systeme): kein System verloren, 3 gewonnen. Die Perspektiv-Stufe greift einmal (Crucifixus), Linien werden bei 7 Systemen eingezeichnet.
- **Crucifixus bezahlt** (Lauf `2026-12-13_cruc-v7`, OpenRouter, 0,12 $): **99,73 %**, 2 Fehler auf 732 Noten, vorher 51. Das zerknitterte System hat 2 statt 45 Fehler und bleibt markiert (im verkleinerten Bild der Normal-Prüfung liegt die Abdeckung bei 0,58).
- **Nicht gemessen:** ob die eingezeichneten Linien bei den anderen 5 betroffenen Systemen (Butterfly, I Sing, Scarborough Fair, We Will Rock You) etwas ändern.
- **Verworfen:** nur die Schwärze-Maxima als Linienmaske (erster Versuch lieferte zu dünne Linien, Erkennung fiel von 36 auf 18 %).

### Gesamtlauf mit harness-v16 (Lauf `2026-12-13_v16`, 14 Stücke, `none`, über OpenRouter)

| Stück | Noten | Fehler v14 | Fehler v16 | Genauigkeit | markiert | Fehler außerhalb | ct/System |
|---|---|---|---|---|---|---|---|
| nachtigall | 438 | 0 | 0 | 100 % | 0,2 % | 0 | 1,3 |
| everybody-wants-to-be-a-cat | 779 | 0 | 0 | 100 % | 0,0 % | 0 | 1,2 |
| we-will-rock-you | 1290 | 0 | 0 | 100 % | 15,0 % | 0 | 1,3 |
| i-sing-you-sing (neue Fotos) | 1470 | 195 (alte Fotos) | 2 | 99,86 % | 6,1 % | 0 | 1,5 |
| walking-in-the-air | 1076 | 1 | 2 | 99,81 % | 0,0 % | 2 | 1,2 |
| crucifixus | 732 | 51 | 2 | 99,73 % | 11,5 % | 1 | 1,7 |
| radio | 3246 | 23 | 12 | 99,63 % | 4,8 % | 1 | 1,4 |
| scarborough-fair | 4441 | 17 | 17 | 99,62 % | 4,9 % | 0 | 1,7 |
| space-oddity | 1324 | 5 | 6 | 99,55 % | 1,8 % | 4 | 1,0 |
| mondlicht | 1794 | 16 | 9 | 99,50 % | 3,7 % | 0 | 1,3 |
| chilly | 4434 | 49 | 23 | 99,48 % | 5,8 % | 8 | 1,4 |
| butterfly | 2773 | 31 | 57 | 97,94 % | 14,5 % | 26 | 1,8 |
| love-of-my-life | 782 | 0 | 20 | 97,44 % | 0,5 % | 19 | 1,1 |
| hymn-of-axciom | 1809 | 18 | 55 | 96,96 % | 12,5 % | 22 | 1,8 |

Die Spalte „Fehler v14“ ist der Lauf `2026-12-12_v14`, in der heutigen Zählweise nachgerechnet.

- **Zusammen:** 205 Fehler auf 26 388 Noten = **99,22 %** (v14: 406 Fehler). 6,5 % markiert, außerhalb der Markierung 83 Fehler = 99,66 %. Kosten laut OpenRouter 2,79 $ = 1,42 ct pro System.
- **11 von 14 Stücken liegen bei 99,5 % oder mehr.** Die drei übrigen tragen 132 der 205 Fehler, jeweils durch einzelne Ausrutscher:
  - Love of my Life: Der Überblick las die Tonart als 5 statt 4 ♭, 20 Noten auf G falsch. Behoben in harness-v17, siehe unten.
  - Hymn: Sopran in p2s2 wieder um 2 bis 4 Stufen daneben (18), Bass in p2s1 (18, zählt dreifach, weil Terra dort fälschlich eine dritte Zeile ansetzte), ein fehlender Takt.
  - Butterfly: ein fehlender Takt in p4s1 und Rhythmusfehler in p4s2.
- **Eingezeichnete Linien:** Die betroffenen Systeme haben gleich viele oder weniger Fehler als im Lauf v14 (Butterfly p2s3 2 → 2, p3s1 0 → 0, I Sing p1s3 0 → 0, We Will Rock You p2s2 0 → 0, Scarborough Fair p8s2 6 → 0).
- **Kosten:** 1,42 ct pro System ist die tatsächliche Abrechnung von OpenRouter und liegt knapp über dem Ziel von etwa 1,3 ct.

### harness-v17: Anfangstonart gegen homr prüfen

- homr schreibt für jede Notenzeile die Vorzeichnung in sein Protokoll. Über 28 gespeicherte Läufe der 14 Stücke war die Mehrheit dieser Lesungen immer die richtige Anfangstonart (mindestens 71 % der Zeilen).
- `harness._key_from_second_reading`: Hat homr in den Systemen der Anfangstonart eine klare Mehrheit (mindestens 70 % von mindestens 10 Zeilen) für eine andere Tonart als der Überblick, gilt homrs Tonart. Da die Tonhöhen wie gedruckt notiert werden, korrigiert das die betroffenen Noten.
- Kostenlos nachgespielt auf dem Lauf v16: Love of my Life 20 → 2 Fehler, alle anderen Stücke unverändert, zusammen 187 Fehler = 99,29 %.

### harness-v18: Taktzahl gegen homrs Taktstrich-Zählung, Vorzeichen beim Schiedsrichter (2026-12-13)

Anlass: die 8 fehlerreichsten Systeme des Laufs v16 (`experiments/2026-12-13_perspective/top_fehler/`), die 132 der 204 Fehler tragen.

- **Fehlende Takte** (Butterfly p3s3/p4s1, Hymn p1s4/p2s1): Die Systemsuche las die erste Taktnummer eines Systems um eins falsch (60 statt 59, 51 statt 50). Das System davor bekam dadurch die Vorgabe, einen Takt früher oder später zu enden, und Terra erfand oder strich einen Takt.
  - `harness._counts_from_second_reading`: Sind sich mindestens drei Notenzeilen von homr über die Taktzahl eines Systems einig, korrigiert das die erwartete letzte Taktnummer und die erste des Folgesystems. Weicht Terras Taktzahl davon ab, wird das System mit dieser Angabe neu gelesen.
  - In allen gespeicherten Fällen mit einstimmiger homr-Zählung und anderer Taktzahl bei Terra (6 Fälle in drei Läufen) hatte homr recht.
- **Vorzeichen** (Hymn p2s2): Gibt der Schiedsrichter homr recht, wurden homrs Vorzeichen übernommen. homr liefert dort aber kein einziges Auflösungszeichen (130 Noten). Jetzt bleibt ein Vorzeichen, das Terra gesehen hat, an derselben Note erhalten, sofern homr dort kein eigenes hat. Vorzeichen, die nur die Tonart wiederholen, zählen nicht (`arbiter.printed_alters(body, key)`).
- **Nicht gebaut:** die Erweiterung der System-Abstimmung auf ungleichmäßigen Versatz. Die Fehler in Hymn p2s2 waren Vorzeichen, kein Versatz.
- **Gemessen** (Lauf `2026-12-13_v18`, OpenRouter, 0,36 $):

| Stück | Fehler v16 | Fehler v18 | Fehler außerhalb der Markierung v16 → v18 |
|---|---|---|---|
| hymn-of-axciom | 55 | 24 | 22 → 0 |
| butterfly | 57 | 35 | 26 → 1 |

  - Bei Hymn griff die Taktzahl-Korrektur (p2s1: 28 → 0 Fehler, p2s2: 18 → 2).
  - Bei Butterfly waren die Taktnummern in diesem Lauf von selbst richtig. p4s1 hat weiter 18 Fehler (Notenwerte).
- **Ein Testlauf hing** einmal 10 Minuten bei voller Last. Danach lief dieselbe Testreihe wiederholt normal (247 Tests, 53 s). Ursache nicht gefunden.

## Foto-Schranke durchgespielt (2026-12-13, `experiments/2026-12-13_gate/`)

Frage: Lassen sich schlechte Aufnahmen ohne Modellaufruf erkennen, um den Nutzer um ein neues Foto zu bitten?

- **Aufbau** (`gate_metrics.py`, kostenlos): 66 Seiten, alle 14 Stücke aus dem Lauf v16 plus die alten I-Sing-Fotos (zwei Seiten pro Foto, Lauf v14) als bekannt schlechte Aufnahme. Je Seite Bildmerkmale ohne Modell, daneben die Fehler der Seite im Lauf. Zusammen 399 Fehler.
- **Ergebnis je Regel:**

| Regel | abgelehnte Seiten | deren Anteil an allen Fehlern | davon Seiten mit höchstens 2 Fehlern |
|---|---|---|---|
| A: Linienabstand unter 12 Pixel | 8 | 62 % | 3 |
| B: Notenlinie breiter als 0,36 Linienabstände (unscharf) | 6 | 62 % | 1 |
| C: schwächste Zeile unter 65 % klar | 11 | 49 % | 6 |
| D: Fächer über 12 % oder Neigung über 4 % | 10 | 15 % | 8 |

- **Befund:**
  - Auflösung und Schärfe sagen Fehler gut vorher. Alle 8 Seiten unter 12 Pixel Linienabstand stammen von Fotos mit zwei Seiten pro Bild (I Sing alt, Butterfly). Einzelseiten-Fotos liegen bei 13 bis 25 Pixel.
  - Perspektive und Wölbung taugen nicht als Ablehngrund: Solche Seiten werden inzwischen fast immer richtig gelesen.
  - Butterfly ist das letzte Stück mit zwei Seiten pro Foto. Seine Seite 4 hatte im Lauf v16 51 Fehler.
- **Nicht gebaut.** Als erste Stufe käme Regel A oder B in Frage („bitte näher heran oder eine Seite pro Foto“). Eine zweite Stufe nach der Lesung („dieses System ist unsicher, bitte noch einmal fotografieren“) ist nicht durchgespielt.

### Butterfly mit neuen Fotos (Lauf `2026-12-13_butterfly-new`, harness-v18, OpenRouter)

- **Neue Aufnahmen:** fünf Fotos, eine Seite pro Foto (IMG_6092–6096). Die alten drei Fotos zeigten fünf Seiten, also teils zwei pro Bild, sauber, aber waagrecht gewellt. Sie liegen weiter im Ordner.
- **Ergebnis:** **99,93 %**, 2 Fehler auf 2773 Noten (eine Vorschlagsnote mit falschem Vorzeichen in Takt 38, in beiden Sopran-1-Zeilen gezählt). Mit den alten Fotos waren es 35 bis 57 Fehler. 1,3 % markiert (vorher 14,5 %), 0,25 $ = 1,8 ct pro System.
- **Befund:** Die Vorhersage der Foto-Schranke trifft zu. Das letzte Stück mit zwei Seiten pro Foto war auch das letzte Stück unter 99 %.
- **Stand über 14 Stücke** (Lauf v16, darin Butterfly und Hymn durch die neueren Läufe ersetzt, Love of my Life mit nachgespielter Tonart-Korrektur): rund 100 Fehler auf 26 400 Noten = etwa 99,6 %. Zusammengesetzt aus Läufen verschiedener Stände.

### Foto-Schranke eingebaut (harness-v19, `scaneval/gate.py`)

- **Messung ohne Modell** (`gate.check(gray)`): Notenzeilen suchen, daraus Linienabstand in Pixel und Breite der Notenlinien im Verhältnis zum Linienabstand.
- **Ablehngründe:**

| Grund | Schwelle | Meldung an den Nutzer |
|---|---|---|
| `too_small` | Linienabstand unter 12 Pixel | Noten zu klein, bitte eine Seite pro Foto und näher heran |
| `blurred` | Linienbreite über 0,36 Linienabstände | Foto unscharf, bitte ruhig halten und auf die Noten scharfstellen |
| `no_staves` | keine Notenzeile gefunden | keine Noten gefunden, bitte das Blatt ganz und aufrecht fotografieren |

- **Im Harness:** Die Schranke läuft für jedes Foto nach der Vorverarbeitung und vor Überblick, Systemsuche und Transkription. Das Ergebnis steht immer in `work/.../gate.json` und in `extra.gate` / `extra.gate_rejected`. Mit der Option `+gate` bricht der Lauf bei einem abgelehnten Foto ab, bevor diese Aufrufe gemacht werden. Ohne die Option läuft er weiter, damit sich weiterhin alles messen lässt. Der winzige Aufruf, der prüft, ob eine Seite auf dem Kopf steht, liegt in der Vorverarbeitung und damit vor der Schranke.
- **Probe:**

| Fotos | Anzahl | abgelehnt |
|---|---|---|
| aktuelle Fotos aller 14 Stücke | 62 | 0 |
| alte Fotos von I Sing und Butterfly | 5 | 4 (das fünfte zeigt nur eine Seite und besteht) |
| alte, unvollständige Fotos von Scarborough Fair | 7 | 1 (Linienabstand 11,5 Pixel) |

- **Grenzen:** Die Schwellen stammen von einer Kamera mit 4032 Pixeln Breite. Fehlende Seiten erkennt die Schranke nicht. Das ginge nach der Systemsuche über Lücken in den Taktnummern (Scarborough Fair alt: Sprung von Takt 23 auf 77) und ist nicht gebaut.

## 13.12.2026: Einbau-Schnittstelle (harness-v20)

- Neu: `scaneval/api.py` mit `recognize(photos=… | pdf=…, workdir=…)` und dem Kommando `scaneval recognize`. Beschreibung in [LIGHTSCORE.md](LIGHTSCORE.md).
- Runner: Seitenspeicher am Dateiinhalt (`source.json`), Foto-Schranke vor dem Orientierungsaufruf, Fehler als Ergebnis mit Kosten, ausgefallene Systeme unter `failed_units`, `second_reading`, Fortschritt, Abbruch, Frist. Jeder Lauf arbeitet auf einer Kopie des Runners.
- Unabhängige Prüfung durch drei Gegenleser mit Gegenprobe: 26 bestätigte Punkte, davon behoben alle bis auf drei, die als offen in LIGHTSCORE.md stehen (homr rechnet ein laufendes System zu Ende, keine freigehaltene Lücke bei ausgefallenem System ohne Taktnummern, `pdf=single` wird von `recognize` abgelehnt statt unterstützt). Rohdaten der Prüfung: Workflow-Protokoll der Sitzung.
- Freie Gegenprobe an den 62 aktuellen Fotos: 60 Seiten pixelgleich zur bisherigen Vorverarbeitung, alle Schranken-Urteile gleich. Zwei Seiten (Mondlicht IMG_5917, Nachtigall IMG_5929) liegen im Zwischenspeicher noch mit 3000 px Kantenlänge aus einem älteren Stand.
- Probe: zwei alte Butterfly-Fotos mit je zwei Seiten werden in 8 s ohne Modellaufruf abgelehnt. Nachtigall von Fotos über `recognize` (OpenRouter): 99,77 % (1/438, Alt T. 17, als unsicher gemeldet), 0,114 $, 92 s.
- Tests: 276.

## 13.12.2026: zweiter Gesamtlauf (harness-v20) und Tonart-Regel (v21)

- Lauf `2026-12-13_v20`, 14 Stücke von Fotos, OpenRouter: **98,74 %** (332/26 254), markiert 5,1 %, außerhalb 144 Fehler, 2,71 $ = 1,38 ct/System, Median 364 s.
- Besser als v16: Butterfly 57 → 0 (neue Fotos), Love of my Life 20 → 0 (Tonart-Prüfung), Hymn 55 → 19 (Taktzahl-Prüfung).
- Schlechter: Chilly 23 → 191, Scarborough Fair 17 → 58 (p8s3, Bass, alle markiert), Radio 12 → 41 (verstreut, 1 außerhalb), Crucifixus 2 → 8.
- Chilly: p5s2 las den Wechsel 3 Kreuze → 0 als −3. `_stabilize_keys` hielt das für die geltende Tonart und setzte die richtig gelesenen p5s3 und p5s4 (key=0) auf −3 zurück: 175 Tonhöhenfehler, 130 außerhalb der Markierung. Neue Regel: Ein Wechsel mitten im System, dem die beiden folgenden Systemanfänge übereinstimmend widersprechen, wird auf deren Tonart korrigiert. Nachgerechnet aus den gespeicherten Lesungen: 64 Fehler (24 davon Bass in p6s4), Gesamtlauf damit 205 Fehler = 99,22 %.
- Folgerung: Die zusammengesetzten 99,6 % haben sich nicht bestätigt. Zwei Gesamtläufe liegen bei 99,2 % und 98,7 % (99,2 % mit v21 nachgerechnet); die Streuung je Stück kommt von Ausrutschern einzelner Systeme.
- Tests: 277.
