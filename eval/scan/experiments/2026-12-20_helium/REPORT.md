# Gemini Helium against Terra, first pages (2026-12-20)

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

## Result (owner's run, 4.14 $): Helium is far behind, Terra stays

Helium at `minimal`. Terra: the stored full runs (harness v27, v30, v34), cut to the same pages; no
fresh Terra run was made, so time and cost are not compared page by page.

| page 1 | Helium errors | Terra errors (stored) | Helium cost |
|---|---|---|---|
| Chilly, photo | 106 / 621 | 0 | 103 ct |
| Crucifixus, photo | 18 / 174 | 0 | 32 ct |
| Hymn of Axciom, photo | 125 / 762 | 4 | 65 ct |
| Radio, photo | 173 / 441 | 6 | 43 ct |
| Scarborough Fair, photo | 62 / 434 | 0 | 43 ct |
| Mondlicht, photo | 22 / 221 | 0 | 24 ct |
| In the Bleak, photo | 153 / 211 | 40 | 22 ct |
| Feeling Good, PDF | 309 / 978 | 28 | 50 ct |
| Daft Punk, PDF | 0 / 185 | 0 | 16 ct |
| Misty, PDF | 4 / 135 | 0 | 16 ct |
| **all** | **972 / 4162 (76.7 % right)** | **78 / 4172 (98.1 % right)** | **41 ct per page** |

- **Cost:** 2.80 $ of the 4.14 $ went into 804 arbiter questions (one per disputed note, about 190
  thinking tokens each, although asked with effort low). Helium and homr disagree much more often than
  Terra and homr do (Crucifixus: 40 disputes on one page, Terra 5 in the whole piece). The reading
  itself cost 2.9 ct per system. The estimate before the run (0.70-1.20 $) had left the disputes out.
- **Reading:** asked again, Helium sided with homr in 416 of 439 disputes. Where homr does not settle
  it, the errors stay: the tenor in Radio (166 of 194 listed errors), solo and bass in Feeling Good (many notes an
  octave off), In the Bleak (two voices per staff).
- **Clean PDFs with simple staves** (Daft Punk, Misty) are fine; photos and dense pages are not.
- **Not tested:** a higher thinking level (dearer still) and a higher image resolution. Gemini reduces
  an image to at most 1120 tokens by default, which may be the reason for the pitch errors; unproven.
