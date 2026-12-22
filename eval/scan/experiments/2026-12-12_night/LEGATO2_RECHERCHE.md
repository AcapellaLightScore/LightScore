# Legato 2 als Zweitleser: Recherche vom 2026-12-12 (Kurzfassung)

Quelle: Web-Recherche einer weiteren Instanz. "Verifiziert" heißt dort: auf der Primärquelle gelesen. Nichts wurde installiert.

- **Existenz:** Legato 2 (arXiv 2607.05769, Code https://github.com/guang-yng/legato, Gewichte https://huggingface.co/guang-yang/legato-2, zugangsbeschränkt). YOLO schneidet Systeme, ein Vision-Sprachmodell schreibt ABC je System.
- **Lizenz:** Code MIT. Transcriber-Gewichte unter der Llama 3.2 Community License, deren Nutzungsrichtlinie Firmen mit Hauptsitz in der EU die Rechte an den multimodalen Modellen nicht gewährt (https://dev.meta.ai/llama/llama3_2/use-policy). Segmenter AGPL-3.0.
- **Eignung:** Kein Liedtext im Training, keine Notenpositionen, keine Tests auf Handyfotos oder Vokalmusik. Taktwechsel an falscher Stelle und zu kurze Takte sind von den Autoren bestätigte Schwächen (Issue 10).
- **Betrieb:** 1,9 GB, auf Apple Silicon nur CPU, etwa 13-16 s pro System, etwa 6 GB RAM.
- **homr:** Code AGPL-3.0 mit Zusatzerlaubnis für Closed-Source-Apps (https://github.com/liebharc/homr/blob/main/LICENSE_EXCEPTION.md, FAQ: LICENSE_FAQ.md), Gewichte CC BY-SA 4.0. Rechtlich zu prüfen.
- **Alternativen:** Kein permissiv lizenzierter Leser für Chorsysteme mit Text gefunden. SMT (MIT, Ausgabe Humdrum) ist auf Klavier und Streichquartett trainiert, für Vokalsatz ungetestet.
- **Fazit:** Kein Ersatz für homr. Als Rhythmus-Zweitlesung höchstens ein Experiment.
