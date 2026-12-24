> **Überholt.** Dieses Briefing beschreibt den Stand vom 9.12.2026. Der aktuelle Stand steht in [LIGHTSCORE.md](LIGHTSCORE.md).

# Briefing für ein Review: Scan Eval (Stand 2026-12-09)

Kurzfassung für eine Zweitmeinung. Details stehen in [LOGBUCH.md](LOGBUCH.md) und im Code.

## Ziel

LightScore ist eine Probe-App für A-cappella-Chöre. Nutzer sollen Noten als **PDF oder Handyfoto** hochladen; daraus wird MusicXML. Dieser Benchmark vergleicht Methoden nach **Genauigkeit, Kosten und Zeit**.

- Ziel Genauigkeit: 99,9 % der Noten.
- Ziel Kosten: langfristig etwa **0,20 $ pro Stück** (5–10 Seiten).
- Später geplant: Qualitätsstufen in der App (gutes PDF / Scan / schlechtes Foto) und eine optionale Rückfrage-Runde an den Nutzer bei unklaren Stellen (Bildausschnitt plus Multiple Choice).

## Datensatz

- 15 Stücke in `leicht/`, `mittel/`, `schwer/`, je mit PDF, Handyfotos (Bohemian Rhapsody: Scan) und MusicXML-Ground-Truth (Transkriptionen, als vertrauenswürdig eingestuft).
- Manifest: `benchmark/manifest.yaml`. Test-Split (nicht zum Entwickeln verwenden): wie-kann-es-sein, sandman, der-affe.
- Entwickelt und gemessen wurde bisher nur an **Nachtigall (leicht), Everybody wants to be a Cat (mittel), Butterfly (schwer)**.

## Metrik ([scaneval/evaluate.py](scaneval/evaluate.py))

Ereignisbasiert pro Notenzeile und Takt, unabhängig von Stimmen- und Akkord-Notation. Takte werden per Needleman-Wunsch ausgerichtet. Fehlerklassen: Tonhöhe, Dauer, fehlend, überzählig. **Notengenauigkeit = 1 − Fehler / Noten der Ground Truth.** Getrennt erfasst werden Liedtext, Haltebögen, Pausen, Takte und Vorzeichen; dazu gibt es Wilson-Konfidenzintervalle. Ein Selbsttest mit eingeschleusten Fehlern zählt 598 von 600 Fällen exakt.

## Zwischenformat ScoreText ([scaneval/scoretext.py](scaneval/scoretext.py))

Die Modelle schreiben kein MusicXML, sondern eine Zeile pro Takt, z. B. `m12 | S: C5/4"Nach-" Ab4/8 | A: R`. Der Code übersetzt das deterministisch nach MusicXML. Hin- und Rückweg mit allen 15 Ground Truths ist verlustfrei.

Wichtig ist der Modus **`pitch_mode="written"`**: Das Modell schreibt nur gedruckte Vorzeichen; Tonart, Geltung bis zum Taktstrich und Haltebögen wendet der Code an (`WrittenAccidentals`). Das hat eine ganze Fehlerklasse beseitigt, bei der Modelle die Tonart vergaßen oder Auflösungszeichen über den Taktstrich hinaus fortführten.

## Methoden und Ergebnisse

1. **Audiveris 5.11 (klassische Notenerkennung):** PDFs 65–100 %, Fotos meist unbrauchbar. Dient nur als Vergleich.
2. **LLM solo** ([scaneval/runners/llm_solo.py](scaneval/runners/llm_solo.py)): ein Aufruf, alle Seiten als Bilder.
   - GPT-6.1 Terra: PDFs 98,8–100 % für 5–15 Cent; Fotos 0–57 %. Ursachen: gedrehte Fotos, vergessene Tonart, Abbruch nach wenigen Takten.
   - Luna 6: unbrauchbar. Sol 6.1: gleich gut wie Terra, aber dreimal so teuer.
   - Gemini 4 Neon (über OpenRouter): verbrauchte 65.000 Denk-Token ohne Antwort, 1 $ pro Lauf. Direkter Google-Zugang durch eine Richtlinie der Organisation blockiert.
   - Sonnet 5.5 (Seite 1 von I sing you sing): PDF gleich gut wie Terra, Foto schlechter, zwölffache Kosten.
   - **Entscheidung: weiter mit Terra.**
3. **Harness** ([scaneval/runners/harness.py](scaneval/runners/harness.py), [scaneval/preprocess.py](scaneval/preprocess.py)):
   - Fotos: Vierteldrehung und Schräglage per OpenCV; „auf dem Kopf?“ per Mini-Aufruf; Kontrastausgleich.
   - Übersichtsaufruf (Stimmen, Tonart, Takt); Verortung der Systeme pro Seite durch das Modell. Die Notenlinien-Erkennung per OpenCV war auf gewölbten Fotos unzuverlässig.
   - Jedes System als vergrößerter Ausschnitt einzeln transkribiert (geschriebene Vorzeichen).
   - Prüfung über das ganze Stück (Taktdauern, fehlende Stimmen und Takte, Lücken); bei Problemen eine gezielte Nachfrage pro System.
   - PDFs: ein Aufruf pro Seite (`pdf=pages`).
   - Optionen im Methodennamen nach `+`.

**Aktueller Stand mit `harness:openai:gpt-6.1-terra:medium+aux=low+tight+crop=2576+pdf=pages`:**

| | Nachtigall | Cat | Butterfly |
|---|---|---|---|
| Foto | 98,2 % · 0,18 $ | 98,1 % · 0,19 $ | 87,9 % · 0,52 $ |
| PDF | 98,9 % · 0,08 $ | 99,9 % · 0,09 $ | 99,4 % · 0,26 $ |

- Etwa 85–90 % der Kosten entfallen auf die Transkription; Übersicht, Verortung und Nachfragen sind Nebensache.
- Die Restfehler bei Fotos sind fast nur falsch gelesene Linienpositionen (±1–2 Stufen), verteilt über viele Systeme. Butterfly hat 6 Notenzeilen pro System, daher weniger Vergrößerung.
- `effort: low` beim Transkribieren kostet zu viel Genauigkeit. Ein einziger Aufruf für das ganze PDF ist billig, Terra bricht dabei aber zufällig ab (Butterfly nach Takt 31).

## Offene Fragen, zu denen eine Zweitmeinung hilft

1. **Methodik:** Ist die Metrik fair und aussagekräftig (Ausrichtung, Fehlerklassen, Umgang mit Divisi und geteilten Notenzeilen)? Gibt es blinde Flecken?
2. **Überanpassung:** Prompt- und Harness-Änderungen entstanden an den drei Entwicklungsstücken. Wie messen wir sauber, ohne den Test-Split zu verbrauchen? Der nächste geplante Schritt ist ein Lauf über alle 12 Nicht-Test-Stücke (geschätzt 5–8 $).
3. **Restfehler bei Fotos:** Was hilft am meisten gegen falsch gelesene Linienpositionen? Ideen: Systeme zusätzlich links/rechts teilen, mehrere Lesungen abstimmen, Entzerrung der Seitenwölbung, stärkeres Modell nur für markierte Systeme, Notenköpfe per Bildverarbeitung vorab verorten.
4. **Kosten Richtung 0,20 $:** Offen sind OpenAIs Abrechnung für Anfragen ohne Eile (etwa 50 % Rabatt), bei PDFs zuerst ein einziger Aufruf mit Rückfall auf seitenweise bei Abbruch, Zwischenspeichern gleichbleibender Anweisungen und kleinere Bilder.
5. **Weg zu 99,9 %:** Ist das mit LLMs realistisch, oder braucht es die Rückfrage-Runde an den Nutzer als festen Bestandteil? Wie erkennt man unsichere Stellen zuverlässig?
6. **Architektur und Code:** Ist der Harness-Aufbau sinnvoll für den späteren App-Einsatz (Latenz, Robustheit, Fehlerbehandlung)?

## Wichtige Dateien

- `scaneval/evaluate.py`, `scaneval/events.py`: Metrik.
- `scaneval/scoretext.py`: Format, Parser, `WrittenAccidentals`.
- `scaneval/llm.py`: Anbieter Anthropic, OpenAI, Gemini, OpenRouter; Wiederholungen bei Serverfehlern; Preistabelle.
- `scaneval/runners/llm_solo.py`, `scaneval/runners/harness.py`, `scaneval/preprocess.py`: Methoden.
- `runs/results.jsonl`: alle Läufe mit Kosten, Zeit und Kennzahlen. Fehlerlisten pro Lauf als `*.errors.json`; Ausschnitte und Logs unter `runs/<lauf>/work/`.
- Tests: `uv run pytest -q` (161 Tests).

## Hinweise für die Arbeit im Projekt

- Läufe kosten Geld. Vor kostenpflichtigen Läufen bitte nachfragen.
- API-Schlüssel liegen im macOS-Schlüsselbund (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`) und werden pro Befehl geladen, z. B. `OPENAI_API_KEY="$(security find-generic-password -s OPENAI_API_KEY -w)" uv run scaneval run ...`. Schlüssel nie ausgeben.
- Test-Split nicht zum Entwickeln verwenden.
