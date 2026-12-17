# Eight new PDF test pieces, harness-v29 (2026-12-17)

Run `2026-12-17_v29-newpdf`, started by the owner. PDF only, split test, cost 1.67 $ for 8 pieces
(3–41 ct per piece, 19–116 s).

| piece | notes | errors | lyrics | cost |
|---|---|---|---|---|
| Down to the River (SA/TB, 1 p.) | 100 % | 0 / 247 | 100 % | 3 ct |
| Let It Snow (SA/TB, repeat) | 99.66 % | 2 / 593 | 100 % | 7 ct |
| Lot Like Christmas (SA/TB, pickup) | **2.9 %** | 500 / 515 | 0 % | 14 ct |
| The Rose (SATB + piano) | 100 % | 0 / 608 | 99.6 % | 12 ct |
| Brahms (SATB + piano, 18 p.) | 100 % | 0 / 1067 | 100 % | 38 ct |
| Feeling Good (solo + SATB) | **90.7 %** | 338 / 3635 | 99.9 % | 19 ct |
| Overjoyed (SSAATTBB + solo) | 99.65 % | 14 / 4048 | 99.4 % | 33 ct |
| Dance With Somebody (TTBB + solo) | 97.6 % | 128 / 5365 | 99.1 % | 41 ct |

## Lot Like Christmas: PDF pages put in a wrong order

The harness reordered the pages as [4, 5, 2, 3, 1] and numbered everything after that, so 500 of 515
notes were wrong. The page order check exists for photos, which may come in any order. It compares
the located first-measure numbers with the measure counts of the readings.

Page 1 starts with a pickup. Its first system holds three measures (pickup, m1, m2), but the next
system is located at m3. From there every system of the right order was one measure off. Pages 4 and
5 (one measure per system) happened to fit the counts better.

harness-v30 changes two things:
- **A PDF's pages are never reordered.** No stored PDF run was ever reordered; only photos were
  (Crucifixus, Radio), where it is right.
- **A pickup is recognized.** If the first system holds exactly one measure more than the next
  system's number allows, it starts at m0. This triggers on exactly the pieces whose GT starts with
  m0: Lot Like Christmas, In the Bleak (PDF), Love of my Life, Wie kann es sein. Note errors are
  unchanged on the dev pieces (free replay).

Free replay without the second channel, in the right order: 25 errors in 515 notes. The reading
itself was fine.

## Feeling Good: a key change read as the old key

At m39 the key changes from six sharps to one. Terra read six for the systems starting at m39 and
m45, which gave 8 measures × 5 parts of wrong notes. At m1 it read five sharps instead of six.

homr read the right key signature on every staff of those systems. The opening-key check (v17) only
looks at the start of the piece. The per-note sign disputes (built, off) would not help here: a key
misread puts no sign in front of a note.

harness-v30 checks every system's key against homr. If a clear majority of the system's staves
(≥ 70 % of ≥ 2) has another key than Terra has in effect at the system's first measure, homr's key
is written there. Pitches are written as printed, so the notes follow. `ARBITER_SYSTEM_KEYS=0`
switches it off.

Measured on 954 systems of four runs (`system_keys.py`):

| case | systems | right |
|---|---|---|
| homr and Terra agree | 949 | |
| clear majority differs | 3 | homr all 3 (Feeling Good m1, m39, m45) |
| weak majority differs | 2 | Terra both (not touched) |

Free replay (`replay_v30.py`): Feeling Good 358 → 26 errors before the second channel.

Lot Like Christmas and Feeling Good moved to dev (held-back rule).

## Other findings

- **Piano** (Brahms, The Rose): locate counted the piano staves with the system (6 staves) and homr
  read all 6 staves. Terra ignored the piano as told, and the voices are 100 %. The soft piano score
  shows `piano_read: False`. homr's reading of the piano staves is there, free, and is the next step
  (owner's decision: piano by homr only).
- **Dance With Somebody:** the intro lines "Single Tenor" / "Single Bass" (own staves, m2–7) were
  written into Tenor 1 and Bass. The GT has them as parts of their own. 88 extra notes; the GT's
  two lines count as missing measures. This is a convention question for the owner: should a solo
  line from a section be its own part, or go into its section?
- **Overjoyed:** 14 errors, mostly in two measures (Solo m62, Alto m57). Changing staff sets (5
  staves, later T1/T2/BT/BS) caused no trouble.
- **Sign disputes** (off) on this run: 46 disputes. They would not have fixed Feeling Good's key; the
  per-system key check does.
- **Escalation** (dry run): 46 of 141 systems marked, 184 cells. Lot Like Christmas and Feeling Good
  are better rerun with v30 first.

## Rerun with harness-v30 (owner, `2026-12-17_v30-rerun`, 20 ct)

| piece | v29 | v30 | after the scoring fix below |
|---|---|---|---|
| Lot Like Christmas | 2.9 % (500 errors) | 96.3 % (19), lyrics 91.3 % | **99.2 % (4), lyrics 100 %** |
| Feeling Good | 90.7 % (338) | **99.04 % (35)**, lyrics 99.1 % | unchanged |

- **Lot Like Christmas:** the pickup was recognized (p1s1 starts at m0) and the pages kept their
  order. The 15 remaining "missing" notes were a scoring artefact. The evaluation split the S/A
  staff of the GT by the divisi convention, so the alto line took the soprano's notes where the
  alto rests (m16, m17, m19). The reading's alto, with its real rests, then counted those notes as
  missing.
  - Fix: when one side has two voices on a staff and the other a line per voice (closed scores, the
    In the Bleak path), each voice keeps its own rests (`divisi.split(own_rests=True)`).
  - Rescored all stored runs (`rescore.py`): only Lot Like Christmas changes (19 → 4, lyrics 15 → 0;
    v29 run 500 → 492). With the old split, In the Bleak and If Music give the same numbers.
- **Feeling Good:** in this run Terra read the key change at m39 correctly. The v21 stabilizer set
  it back to six sharps ("key=1 read, kept key=6"), because the system after the next starts in
  another key again. The new system key check restored it from homr. The 35 errors left are mostly
  in the solo line (m2, m18, m19, m29: small notes with tiny lyrics).

## Dance With Somebody: intro lines (owner, 2026-12-17)

The owner decided that the intro's upper staff is a tenor and the lower one a bass, as the score
says at the start of each phrase. In the GT copy they are now merged into Tenor 1 (m2–7) and Bass
(m4–7). Tenor 1 was chosen because "Single Tenor" names no tenor line; the reading also put it there
in the first system. Rescored v29: **97.6 % → 98.86 %** (128 → 62 errors), measures 100 %.

Of the remaining errors:
- 48 (24 missing, 24 extra) are m5–7: in the second system the reading put the single tenor into
  Tenor 2, not Tenor 1. Which tenor sings it is not printed.
- 30 are tie errors.

Clap and VP (vocal percussion) are to be read later as percussion lines (owner).
