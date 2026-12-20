# Gemini Helium against Terra, first pages (prepared 2026-12-20, not run yet)

Owner's question: how does the new Gemini Helium (released 2026-12-18) read our scores? A selection of
first pages instead of whole pieces.

- **Model:** `google/gemini-helium` over OpenRouter, 1.50 / 7.50 $ per million tokens (Terra 1.00 /
  5.00 $). Thinking cannot be switched off; the lowest level is `minimal` (Terra runs with `none`).
- **What is compared:** the whole harness with Helium in Terra's place (overview, locating, reading,
  arbiter, clef question), homr as second reading as always. Page 1 is the only page the models see.
- **Pages:** 10, development pieces only, photos first. 7 photos (Chilly, Crucifixus, Hymn of Axciom,
  Radio, Scarborough Fair, Mondlicht, In the Bleak) and 3 PDFs (Feeling Good, Daft Punk, Misty).
- **Scoring:** GT and prediction cut to the measures of page 1. Check of the cut: the stored full Terra
  runs, cut the same way, have 0-6 errors on nearly every page. Only In the Bleak (40, photo) and
  Feeling Good (28) leave much to gain, so most pages can show that Helium is worse, cheaper or
  faster, but hardly that it reads better.
- **Image size:** Gemini turns an image into at most 1120 tokens by default. Whether OpenRouter can
  raise that (`ultra_high`, 2240) is not documented. If small signs are missed, look here first.
- **Guards:** 240 s and 16,000 output tokens per call, one retry (Gemini 4 Neon thought for 30 minutes
  over one page on 2026-12-09).
- **Checked without cost:** stored Terra answers sent through the whole path for Misty (PDF) and
  Crucifixus (photo): 0 errors each.

Commands: see the head of `page1.py`. Results go to `$SCANEVAL_DATA/runs/2026-12-20_helium-page1`.
